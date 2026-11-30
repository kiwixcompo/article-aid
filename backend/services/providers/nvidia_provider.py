"""
services/providers/nvidia_provider.py — NVIDIA NIM (Build API) provider implementation.
Operates on NVIDIA's free cardless prototyping tier via the OpenAI-compatible
https://integrate.api.nvidia.com/v1/chat/completions endpoint.
"""
from __future__ import annotations

import json
import time
from typing import Optional, Dict, Any, Generator, Union, List
import httpx

from config import get_settings
from services.providers.base import (
    BaseProvider,
    AuthenticationError,
    QuotaExceededError,
    TransientError,
    resolve_env_variable,
)

settings = get_settings()

NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

NVIDIA_RECOMMENDED_MODELS = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "google/gemma-3-12b-it",
    "mistralai/mistral-large-4-1t-a52b",
    "z-ai/glm-5.3-flash",
    "google/gemma-3-4b-it",
]

_FOREIGN_MODEL_PREFIXES = (
    "kiwix-",
    "clever-",
    "dadananjesha-",
    "lynote-",
    "zerogpt-",
    "iterative-",
    "heuristic-",
    "openai/gpt-oss-",
    "qwen/qwen3.8-",
    "gemini-",
    "gemma-",
    "jialinyyzz/",
)


def get_nvidia_key(custom_key: Optional[str] = None) -> str:
    """Resolve NVIDIA NIM API key from argument, environment, or settings."""
    resolved = resolve_env_variable("NVIDIA_API_KEY", custom_key)
    if resolved:
        return resolved
    return getattr(settings, "nvidia_api_key", "").strip()


def get_nvidia_model(custom_model: Optional[str] = None) -> str:
    """Resolve NVIDIA NIM model ID, guarding against foreign provider defaults."""
    raw = (custom_model or "").strip()
    if raw and "/" in raw and not raw.lower().startswith(_FOREIGN_MODEL_PREFIXES):
        return raw
    env_model = resolve_env_variable("NVIDIA_MODEL")
    if env_model and "/" in env_model:
        return env_model
    cfg_model = getattr(settings, "nvidia_model", "nvidia/nemotron-3.5-lightning-30b-a3b").strip()
    return cfg_model or "nvidia/nemotron-3.5-lightning-30b-a3b"


class NvidiaNimProvider(BaseProvider):
    """OpenAI-compatible client for NVIDIA NIM Build free prototyping endpoints."""

    DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"

    @property
    def name(self) -> str:
        return "nvidia"

    @property
    def display_name(self) -> str:
        return "NVIDIA NIM (Free Prototyping API)"

    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        return bool(get_nvidia_key(custom_key))

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return get_nvidia_model()

    @staticmethod
    def _build_messages(prompt: str, system_msg: Optional[str] = None) -> List[Dict[str, str]]:
        messages: List[Dict[str, str]] = []
        if system_msg and str(system_msg).strip():
            messages.append({"role": "system", "content": str(system_msg).strip()})
        messages.append({"role": "user", "content": prompt})
        return messages

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[str, Generator[str, None, None]]:
        key = get_nvidia_key(api_key)
        if not key:
            raise AuthenticationError(
                "NVIDIA NIM API key is not configured. Get a free key at https://build.nvidia.com and set NVIDIA_API_KEY.",
                provider="nvidia",
            )

        active_model = get_nvidia_model(model)
        messages = self._build_messages(prompt, kwargs.get("system"))
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
        }
        url = f"{NVIDIA_BASE_URL}/chat/completions"

        if stream:
            def _stream() -> Generator[str, None, None]:
                payload = {
                    "model": active_model,
                    "messages": messages,
                    "temperature": kwargs.get("temperature", 0.75),
                    "max_tokens": kwargs.get("max_tokens", 4096),
                    "stream": True,
                }
                with httpx.Client(timeout=60.0) as client:
                    with client.stream("POST", url, headers=headers, json=payload) as resp:
                        if resp.status_code in (401, 403):
                            raise AuthenticationError("NVIDIA NIM API key rejected.", provider="nvidia")
                        if resp.status_code == 429:
                            raise QuotaExceededError("NVIDIA NIM rate limit reached (HTTP 429).", provider="nvidia")
                        resp.raise_for_status()
                        for line in resp.iter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            raw_data = line.split(":", 1)[1].strip()
                            if raw_data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(raw_data)
                                delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
                                if delta:
                                    yield delta
                            except Exception:
                                continue

            return _stream()

        # Try requested model first; on 400/404/422/429/5xx, dynamically fall back to live models on the account
        candidate_models = [active_model]
        live_loaded = False
        primary_err: Optional[str] = None
        last_exc: Optional[Exception] = None
        idx = 0
        while idx < len(candidate_models):
            cand = candidate_models[idx]
            idx += 1
            is_reasoning = any(tag in cand.lower() for tag in ("reasoning", "thinking", "-r1", "qwq"))
            req_max_tokens = kwargs.get("max_tokens", 4096)
            if is_reasoning and req_max_tokens < 8192:
                req_max_tokens = 8192
            payload = {
                "model": cand,
                "messages": messages,
                "temperature": kwargs.get("temperature", 0.75),
                "max_tokens": req_max_tokens,
                "stream": False,
            }
            for attempt in range(2):
                try:
                    req_timeout = float(kwargs.get("timeout", 30.0))
                    with httpx.Client(timeout=req_timeout) as client:
                        resp = client.post(url, headers=headers, json=payload)
                        if resp.status_code in (401, 403):
                            raise AuthenticationError(
                                f"NVIDIA NIM authentication failed (HTTP {resp.status_code}): {resp.text[:150]}",
                                provider="nvidia",
                            )
                        if resp.status_code in (400, 404, 422, 429):
                            err_msg = f"NVIDIA NIM model '{cand}' returned HTTP {resp.status_code}: {resp.text[:180]}"
                            if primary_err is None:
                                primary_err = err_msg
                            last_exc = TransientError(err_msg, provider="nvidia", status_code=resp.status_code)
                            if not live_loaded:
                                live_loaded = True
                                for fb in self._get_live_fallback_models(key):
                                    if fb not in candidate_models:
                                        candidate_models.append(fb)
                            if idx < len(candidate_models):
                                break
                            if resp.status_code == 429:
                                raise QuotaExceededError(
                                    f"NVIDIA NIM rate limit reached (HTTP 429): {resp.text[:150]}",
                                    provider="nvidia",
                                )
                            break
                        if resp.status_code >= 500:
                            last_exc = TransientError(
                                f"NVIDIA NIM server error (HTTP {resp.status_code})",
                                provider="nvidia",
                                status_code=resp.status_code,
                            )
                            if attempt == 0:
                                time.sleep(1.0)
                                continue
                            if not live_loaded:
                                live_loaded = True
                                for fb in self._get_live_fallback_models(key):
                                    if fb not in candidate_models:
                                        candidate_models.append(fb)
                            break
                        resp.raise_for_status()
                        data = resp.json()
                        choices = data.get("choices") or []
                        if choices:
                            content = (choices[0].get("message") or {}).get("content") or ""
                            if content.strip():
                                return content
                        err_msg = f"NVIDIA NIM model '{cand}' returned empty content."
                        if primary_err is None:
                            primary_err = err_msg
                        last_exc = TransientError(err_msg, provider="nvidia")
                        if not live_loaded:
                            live_loaded = True
                            for fb in self._get_live_fallback_models(key):
                                if fb not in candidate_models:
                                    candidate_models.append(fb)
                        break
                except (AuthenticationError, QuotaExceededError):
                    raise
                except Exception as exc:
                    err_msg = f"NVIDIA NIM model '{cand}' error: {exc}"
                    if primary_err is None:
                        primary_err = err_msg
                    last_exc = exc
                    if isinstance(exc, httpx.TimeoutException):
                        if not live_loaded:
                            live_loaded = True
                            for fb in self._get_live_fallback_models(key):
                                if fb not in candidate_models:
                                    candidate_models.append(fb)
                        break
                    if attempt == 0:
                        time.sleep(0.8)
                        continue
                    if not live_loaded:
                        live_loaded = True
                        for fb in self._get_live_fallback_models(key):
                            if fb not in candidate_models:
                                candidate_models.append(fb)
                    break

        raise TransientError(primary_err or str(last_exc or "Unknown NVIDIA NIM error"), provider="nvidia")

    @staticmethod
    def _get_live_fallback_models(key: str) -> List[str]:
        """Fetch live chat-capable models from the user's NVIDIA NIM account."""
        skip_terms = ("embed", "rerank", "clip", "ocr", "deplot", "kosmos", "paligemma", "vila", "neva", "guard", "parse", "safety", "omni")
        preferred = (
            "meta/llama-3.3-70b-instruct",
            "meta/llama-3.1-70b-instruct",
            "meta/llama-3.1-8b-instruct",
            "nvidia/llama-3.3-nemotron-super-49b-v1",
            "nvidia/llama-3.1-nemotron-70b-instruct",
            "qwen/qwen2.5-72b-instruct",
            "mistralai/mistral-large-2-instruct",
            "google/gemma-2-27b-it",
        )
        priority_families = ("llama-3.3", "llama-3.1", "qwen2.5", "qwen3", "mistral", "gemma-2", "nemotron")
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(f"{NVIDIA_BASE_URL}/models", headers={"Authorization": f"Bearer {key}"})
                if r.status_code != 200:
                    return list(preferred[:4])
                live_ids = [
                    m.get("id")
                    for m in (r.json().get("data") or [])
                    if isinstance(m, dict)
                    and m.get("id")
                    and not any(s in m["id"].lower() for s in skip_terms)
                ]
                ordered: List[str] = [p for p in preferred if p in live_ids]
                # Prefer major instruct chat families before alphabetical niche endpoints
                for mid in live_ids:
                    low = mid.lower()
                    if (
                        mid not in ordered
                        and any(fam in low for fam in priority_families)
                        and not any(t in low for t in ("reasoning", "thinking", "-r1"))
                    ):
                        ordered.append(mid)
                for mid in live_ids:
                    if mid not in ordered and not any(t in mid.lower() for t in ("reasoning", "thinking", "-r1")):
                        ordered.append(mid)
                for mid in live_ids:
                    if mid not in ordered:
                        ordered.append(mid)
                return ordered[:8] if ordered else list(preferred[:4])
        except Exception:
            return list(preferred[:4])

    def test_connection(self, api_key: Optional[str] = None) -> Dict[str, Any]:
        key = get_nvidia_key(api_key)
        if not key:
            return {
                "connected": False,
                "provider": "nvidia",
                "error": "NVIDIA_API_KEY missing in backend/.env (Optional)",
                "model": get_nvidia_model(),
            }
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(
                    f"{NVIDIA_BASE_URL}/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
                if r.status_code == 200:
                    models = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
                    return {
                        "connected": True,
                        "provider": "nvidia",
                        "default_model": get_nvidia_model(),
                        "available_models": models[:6],
                        "free_tier": True,
                    }
                return {
                    "connected": False,
                    "provider": "nvidia",
                    "error": f"HTTP {r.status_code}: {r.text[:120]}",
                    "model": get_nvidia_model(),
                }
        except Exception as exc:
            return {
                "connected": False,
                "provider": "nvidia",
                "error": str(exc),
                "model": get_nvidia_model(),
            }
