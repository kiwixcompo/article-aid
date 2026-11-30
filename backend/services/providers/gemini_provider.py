"""
services/providers/gemini_provider.py — Google Gemini AI provider implementation.
Operates as an optional free-tier provider when GEMINI_API_KEY is configured.
"""
from __future__ import annotations
import os
import time
from typing import Optional, Dict, Any, Generator, Union
import httpx
from config import get_settings
from services.providers.base import (
    BaseProvider,
    AuthenticationError,
    QuotaExceededError,
    TransientError,
    ProviderError,
    resolve_env_variable,
)

settings = get_settings()


def get_gemini_key(custom_key: Optional[str] = None) -> str:
    """Resolve Gemini key strictly from custom argument or GEMINI_API_KEY env/settings."""
    resolved = resolve_env_variable("GEMINI_API_KEY", custom_key)
    if resolved:
        return resolved
    return getattr(settings, "gemini_api_key", "").strip()


def get_gemini_model(custom_model: Optional[str] = None) -> str:
    """Resolve Gemini model name."""
    resolved = resolve_env_variable("GEMINI_MODEL", custom_model)
    if resolved:
        return resolved
    return getattr(settings, "gemini_model", "gemini-2.5-flash").strip() or "gemini-2.5-flash"


class GeminiProvider(BaseProvider):
    DEFAULT_MODEL = "gemini-2.5-flash"
    RECOMMENDED_MODELS = [
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    ]

    @property
    def name(self) -> str:
        return "gemini"

    @property
    def display_name(self) -> str:
        return "Google AI Studio (Gemini Flash & Gemma 3 Free Tier)"

    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        return bool(get_gemini_key(custom_key))

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return get_gemini_model()

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[str, Generator[str, None, None]]:
        key = get_gemini_key(api_key)
        if not key:
            raise AuthenticationError(
                "Gemini API key is not configured. Get a free key at https://aistudio.google.com/app/apikey and set GEMINI_API_KEY in backend/.env.",
                provider="gemini"
            )

        requested_model = (model or "").strip()
        if requested_model and requested_model.startswith(("gemini-", "gemma-")):
            active_model = requested_model
        else:
            active_model = get_gemini_model()

        # Fold optional system instruction into content so both Gemini Flash and Gemma 3 IT
        # (which does not accept developer/systemInstruction fields) work reliably.
        system_msg = (kwargs.get("system") or "").strip()
        effective_prompt = f"{system_msg}\n\n---\n\n{prompt}" if system_msg else prompt
        temperature = kwargs.get("temperature", 0.4)

        candidate_models = [active_model]
        for fb in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
            if fb not in candidate_models:
                candidate_models.append(fb)

        max_retries = 2
        last_exception = None

        for idx, cand_model in enumerate(candidate_models):
            is_last_cand = idx == len(candidate_models) - 1
            for attempt in range(max_retries + 1):
                try:
                    # 1. Try official google-genai SDK
                    try:
                        from google import genai
                        from google.genai import types as genai_types
                        client = genai.Client(api_key=key)
                        cfg = genai_types.GenerateContentConfig(temperature=temperature)
                        if stream:
                            def _stream():
                                res = client.models.generate_content_stream(
                                    model=cand_model, contents=effective_prompt, config=cfg
                                )
                                for chunk in res:
                                    if chunk.text:
                                        yield chunk.text
                            return _stream()

                        resp = client.models.generate_content(
                            model=cand_model, contents=effective_prompt, config=cfg
                        )
                        return resp.text or ""
                    except ImportError:
                        pass
                    except Exception as sdk_err:
                        err_msg = str(sdk_err).lower()
                        if "api_key" in err_msg or "unauthorized" in err_msg or "403" in err_msg:
                            raise AuthenticationError(f"Gemini authentication failed: {sdk_err}", provider="gemini")
                        if "429" in err_msg or "quota" in err_msg or "resource_exhausted" in err_msg:
                            if not is_last_cand:
                                last_exception = QuotaExceededError(f"Google AI Studio quota reached on {cand_model}: {sdk_err}", provider="gemini")
                                break
                            raise QuotaExceededError(f"Gemini quota exhausted: {sdk_err}", provider="gemini")
                        if "404" in err_msg or "not_found" in err_msg:
                            if not is_last_cand:
                                last_exception = sdk_err
                                break

                    # 2. Direct REST fallback via httpx
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent?key={key}"
                    payload = {
                        "contents": [{"parts": [{"text": effective_prompt}]}],
                        "generationConfig": {"temperature": temperature}
                    }

                    with httpx.Client(timeout=45.0) as client:
                        r = client.post(url, json=payload)
                        if r.status_code in (401, 403):
                            raise AuthenticationError(f"Gemini API key is invalid or unauthorized (HTTP {r.status_code})", provider="gemini")
                        if r.status_code == 429:
                            if not is_last_cand:
                                last_exception = QuotaExceededError(f"Google AI Studio rate limit / quota exceeded on {cand_model} (HTTP 429)", provider="gemini")
                                break
                            raise QuotaExceededError("Gemini rate limit / quota exceeded (HTTP 429)", provider="gemini")
                        if r.status_code in (400, 404) and not is_last_cand:
                            last_exception = TransientError(f"Google AI Studio HTTP {r.status_code} on {cand_model}: {r.text[:150]}", provider="gemini", status_code=r.status_code)
                            break
                        if r.status_code >= 500:
                            raise TransientError(f"Gemini service unavailable (HTTP {r.status_code})", provider="gemini", status_code=r.status_code)

                        r.raise_for_status()
                        data = r.json()
                        candidates = data.get("candidates") or []
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            if parts:
                                return parts[0].get("text", "") or ""
                        return ""

                except (AuthenticationError, QuotaExceededError):
                    raise
                except Exception as exc:
                    last_exception = exc
                    if attempt < max_retries:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    if not is_last_cand:
                        break
                    raise TransientError(f"Gemini request failed: {exc}", provider="gemini")

        if isinstance(last_exception, QuotaExceededError):
            raise last_exception
        raise TransientError(f"Gemini request failed: {last_exception}", provider="gemini")

    def test_connection(self, api_key: Optional[str] = None) -> Dict[str, Any]:
        key = get_gemini_key(api_key)
        if not key:
            return {
                "connected": False,
                "provider": "gemini",
                "error": "API key missing in backend/.env (Optional)",
                "model": get_gemini_model(),
            }
        try:
            active_model = get_gemini_model()
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
            with httpx.Client(timeout=10.0) as client:
                r = client.get(url)
                if r.status_code == 200:
                    models = [
                        m.get("name", "").replace("models/", "")
                        for m in r.json().get("models", [])
                        if any(k in m.get("name", "") for k in ("flash", "gemma"))
                    ]
                    return {
                        "connected": True,
                        "provider": "gemini",
                        "default_model": active_model,
                        "available_models": models[:6],
                        "free_tier": True,
                    }
                return {
                    "connected": False,
                    "provider": "gemini",
                    "error": f"HTTP {r.status_code}: {r.text[:100]}",
                    "model": active_model,
                }
        except Exception as exc:
            return {
                "connected": False,
                "provider": "gemini",
                "error": str(exc),
                "model": get_gemini_model(),
            }
