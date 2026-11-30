"""
services/llm_service.py — Multi-provider LLM adapter with client API key support and friendly diagnostics.

Each provider can read its key from:
  1. Explicit `api_key` argument passed at runtime from request
  2. config.py / backend/.env
  3. os.environ
"""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from typing import Generator, Union, Optional
from config import get_settings

settings = get_settings()


def get_provider_key(provider_name: str, passed_key: Optional[str] = None) -> str:
    """Dynamically resolve API key from parameter, os.environ, or .env file."""
    if passed_key and passed_key.strip():
        return passed_key.strip()
    var_name = f"{provider_name.upper()}_API_KEY"
    val = os.getenv(var_name, "").strip()
    if val:
        return val
    try:
        from dotenv import dotenv_values
        env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
        if os.path.exists(env_path):
            d = dotenv_values(env_path)
            if d.get(var_name):
                k = d[var_name].strip()
                os.environ[var_name] = k
                return k
    except Exception:
        pass
    return getattr(settings, f"{provider_name.lower()}_api_key", "").strip()


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class LLMProvider(ABC):
    @abstractmethod
    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ) -> Union[str, Generator[str, None, None]]:
        """Generate text from the given prompt."""


# ---------------------------------------------------------------------------
# Groq
# ---------------------------------------------------------------------------

class GroqProvider(LLMProvider):
    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = get_provider_key("groq", api_key)

        if not key:
            raise ValueError(
                "Groq API key is missing. Please click the Key icon in the top bar to paste your free Groq key, "
                "or set GROQ_API_KEY in backend/.env. (Get a free key instantly at https://console.groq.com)"
            )

        if not model:
            model = "openai/gpt-oss-120b"

        from groq import Groq  # type: ignore

        try:
            client = Groq(api_key=key, timeout=45.0)
            messages = []
            if kwargs.get("system"):
                messages.append({"role": "system", "content": str(kwargs["system"])})
            messages.append({"role": "user", "content": prompt})

            req_temp = kwargs.get("temperature")
            max_tokens = kwargs.get("max_tokens", 4096)
            reasoning_effort = kwargs.get("reasoning_effort", "low")

            if stream:
                def _stream():
                    stream_kw = {"model": model, "messages": messages, "stream": True}
                    if req_temp is not None:
                        stream_kw["temperature"] = req_temp
                    try:
                        response = client.chat.completions.create(**stream_kw)
                    except Exception:
                        stream_kw["model"] = "openai/gpt-oss-120b"
                        response = client.chat.completions.create(**stream_kw)
                    for chunk in response:
                        delta = chunk.choices[0].delta.content
                        if delta:
                            yield delta

                return _stream()

            def _compact_user_prompt(raw_prompt: str, max_chars: int) -> str:
                if len(raw_prompt) <= max_chars:
                    return raw_prompt
                # First pass: shorten long abstract/excerpt lines while keeping every reference header & citation key
                lines = raw_prompt.splitlines()
                compacted_lines = []
                for ln in lines:
                    low = ln.lower()
                    if any(k in low for k in ("abstract:", "excerpt:", "summary:", "findings:", "snippet:")):
                        compacted_lines.append(ln[:180] + ("..." if len(ln) > 180 else ""))
                    elif len(ln) > 360:
                        compacted_lines.append(ln[:340] + "...")
                    else:
                        compacted_lines.append(ln)
                joined = "\n".join(compacted_lines)
                if len(joined) <= max_chars:
                    return joined
                # Second pass: keep head (task/instructions) and tail (section target/format)
                head_len = int(max_chars * 0.55)
                tail_len = max_chars - head_len - 40
                return joined[:head_len] + "\n\n[...trimmed for Groq token limit...]\n\n" + joined[-tail_len:]

            def _build_messages(use_max_chars: Optional[int] = None) -> list[dict]:
                msgs = []
                if kwargs.get("system"):
                    sys_txt = str(kwargs["system"])
                    if use_max_chars and len(sys_txt) > 3500:
                        sys_txt = sys_txt[:3500]
                    msgs.append({"role": "system", "content": sys_txt})
                u_prompt = _compact_user_prompt(prompt, use_max_chars) if use_max_chars else prompt
                msgs.append({"role": "user", "content": u_prompt})
                return msgs

            candidate_models = [model]
            for fb in ["llama-3.3-70b-versatile", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]:
                if fb not in candidate_models:
                    candidate_models.append(fb)

            response = None
            last_err = None
            content_out = ""
            active_messages = messages
            for cand in candidate_models:
                for retry_pass in range(2):
                    try:
                        call_kw = {
                            "model": cand,
                            "messages": active_messages,
                            "max_completion_tokens": max_tokens,
                        }
                        if req_temp is not None:
                            call_kw["temperature"] = req_temp
                        if "gpt-oss" in cand.lower():
                            call_kw["reasoning_format"] = "parsed"
                            call_kw["reasoning_effort"] = reasoning_effort
                        elif "qwen" in cand.lower():
                            call_kw["reasoning_effort"] = kwargs.get("qwen_reasoning_effort", "none")
                        try:
                            response = client.chat.completions.create(**call_kw)
                        except Exception as inner_e:
                            inner_s = str(inner_e).lower()
                            if "413" in inner_s or "request too large" in inner_s or "rate_limit" in inner_s:
                                raise inner_e
                            call_kw.pop("reasoning_format", None)
                            call_kw.pop("reasoning_effort", None)
                            response = client.chat.completions.create(**call_kw)

                        content_out = (response.choices[0].message.content or "").strip()
                        if content_out:
                            break
                    except Exception as e:
                        last_err = e
                        err_s = str(e).lower()
                        if ("413" in err_s or "request too large" in err_s or "itpm" in err_s) and retry_pass == 0:
                            m_lim = re.search(r"limit\s+(\d+)", err_s)
                            tok_limit = int(m_lim.group(1)) if m_lim else 6500
                            char_budget = max(7000, int(tok_limit * 2.7) - 3500)
                            active_messages = _build_messages(char_budget)
                            continue
                        if (
                            "413" in err_s
                            or "429" in err_s
                            or "request too large" in err_s
                            or "rate_limit" in err_s
                            or "tokens per day" in err_s
                            or "tpd" in err_s
                            or "model_not_found" in err_s
                            or "404" in err_s
                            or "timeout" in err_s
                        ):
                            break
                        raise e
                if content_out:
                    break

            if not response:
                if last_err:
                    raise last_err
                raise Exception("Groq failed to return a response.")

            return content_out
        except Exception as exc:
            err_msg = str(exc)
            if "Connection error" in err_msg or "APIConnectionError" in type(exc).__name__:
                raise ConnectionError(
                    f"Could not connect to Groq API. Please verify your internet connection. Detail: {err_msg}"
                ) from exc
            raise


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

class GeminiProvider(LLMProvider):
    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = get_provider_key("gemini", api_key)

        if not key:
            raise ValueError(
                "Google Gemini API key is missing. Please click the Key icon in the top bar to paste your Gemini key, "
                "or set GEMINI_API_KEY in backend/.env. (Get a free key at https://aistudio.google.com)"
            )

        # Support both Gemini Flash/Pro and Gemma 3 IT models on Google AI Studio
        if not model or not model.startswith(("gemini-", "gemma-")):
            model = "gemini-2.5-flash"

        sys_msg = (kwargs.get("system") or "").strip()
        effective_prompt = f"{sys_msg}\n\n---\n\n{prompt}" if sys_msg else prompt
        temp = kwargs.get("temperature")

        # 1. Try modern google-genai SDK
        try:
            from google import genai
            from google.genai import types as genai_types
            client = genai.Client(api_key=key)
            cfg = genai_types.GenerateContentConfig(temperature=temp) if temp is not None else None
            if stream:
                def _stream():
                    response = client.models.generate_content_stream(
                        model=model, contents=effective_prompt, **({"config": cfg} if cfg else {})
                    )
                    for chunk in response:
                        if chunk.text:
                            yield chunk.text

                return _stream()

            response = client.models.generate_content(
                model=model, contents=effective_prompt, **({"config": cfg} if cfg else {})
            )
            return response.text or ""
        except Exception:
            pass

        # 2. Try legacy google-generativeai SDK
        try:
            import google.generativeai as legacy_genai  # type: ignore
            legacy_genai.configure(api_key=key)
            genai_model = legacy_genai.GenerativeModel(model)

            if stream:
                def _legacy_stream():
                    response = genai_model.generate_content(effective_prompt, stream=True)
                    for chunk in response:
                        if chunk.text:
                            yield chunk.text

                return _legacy_stream()

            response = genai_model.generate_content(effective_prompt)
            return response.text or ""
        except Exception:
            pass

        # 3. Direct REST API fallback via httpx (with dynamic live model fallback on 400/404/429/503 & key sanitization)
        import httpx
        payload = {"contents": [{"parts": [{"text": effective_prompt}]}]}
        if temp is not None:
            payload["generationConfig"] = {"temperature": temp}
        normalized = model.replace("models/", "", 1) if model.startswith("models/") else model
        candidate_models = [normalized]
        live_loaded = False
        primary_err: Optional[str] = None
        last_exc: Optional[Exception] = None
        last_status: Optional[int] = None
        last_api_msg: str = ""
        idx = 0
        while idx < len(candidate_models):
            candidate = candidate_models[idx]
            idx += 1
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent?key={key}"
            try:
                resp = httpx.post(url, json=payload, timeout=90.0)
                if resp.status_code in (400, 404, 429, 503):
                    last_status = resp.status_code
                    try:
                        last_api_msg = resp.json().get("error", {}).get("message", "") or ""
                    except Exception:
                        last_api_msg = ""
                    if primary_err is None and last_api_msg:
                        primary_err = last_api_msg
                    if not live_loaded:
                        live_loaded = True
                        live_info = list_provider_models("gemini", key)
                        for fb in (live_info.get("models") or [])[:5]:
                            if fb and fb not in candidate_models:
                                candidate_models.append(fb)
                        for fb in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
                            if fb not in candidate_models:
                                candidate_models.append(fb)
                    if idx < len(candidate_models):
                        continue
                resp.raise_for_status()
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    raise ConnectionError("Gemini returned no candidates (possibly filtered by safety settings).")
                parts = candidates[0].get("content", {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                if not text:
                    raise ConnectionError("Gemini returned an empty text response.")
                return text
            except Exception as exc:
                last_exc = exc
                if isinstance(exc, httpx.HTTPStatusError):
                    last_status = exc.response.status_code
                    try:
                        last_api_msg = exc.response.json().get("error", {}).get("message", "") or ""
                    except Exception:
                        last_api_msg = ""
                    if primary_err is None and last_api_msg:
                        primary_err = last_api_msg
                    if last_status in (400, 404, 429, 503):
                        if not live_loaded:
                            live_loaded = True
                            live_info = list_provider_models("gemini", key)
                            for fb in (live_info.get("models") or [])[:5]:
                                if fb and fb not in candidate_models:
                                    candidate_models.append(fb)
                        if idx < len(candidate_models):
                            continue
                break

        safe_err = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1***", str(primary_err or last_api_msg or last_exc or "Unknown error"))
        if last_status == 429:
            raise ConnectionError(
                f"Gemini rate limit / quota exceeded (HTTP 429) for '{normalized}' and fallback models: {safe_err}. "
                "Please wait a moment, switch to another model or another provider."
            ) from last_exc
        if last_status in (401, 403):
            raise ConnectionError(
                f"Gemini API authentication failed (HTTP {last_status}): {safe_err}. Please check your Gemini API key."
            ) from last_exc
        raise ConnectionError(
            f"Gemini API request failed: {safe_err}"
        ) from last_exc


# ---------------------------------------------------------------------------
# OpenRouter
# ---------------------------------------------------------------------------

class OpenRouterProvider(LLMProvider):
    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = get_provider_key("openrouter", api_key)

        if not key:
            raise ValueError(
                "OpenRouter API key is missing. Please click the Key icon in the top bar to paste your OpenRouter key, "
                "or set OPENROUTER_API_KEY in backend/.env. (Get a free key at https://openrouter.ai)"
            )

        import httpx, json

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5173",
            "X-Title": "ArticleAid",
        }
        # Try requested model first; on 404/402/429/503, dynamically fall back to live free models from OpenRouter
        candidate_models = [model]
        live_fallbacks_loaded = False

        messages = []
        if kwargs.get("system"):
            messages.append({"role": "system", "content": str(kwargs["system"])})
        messages.append({"role": "user", "content": prompt})

        primary_err: Optional[str] = None
        last_exc: Optional[Exception] = None
        idx = 0
        while idx < len(candidate_models):
            cand = candidate_models[idx]
            idx += 1
            payload = {
                "model": cand,
                "messages": messages,
                "stream": stream,
            }
            if kwargs.get("temperature") is not None:
                payload["temperature"] = kwargs["temperature"]

            try:
                if stream:
                    def _stream(p_payload=payload):
                        with httpx.stream("POST", self.BASE_URL, json=p_payload, headers=headers, timeout=120) as r:
                            if r.status_code != 200:
                                err_text = r.read().decode("utf-8", errors="ignore")
                                raise ConnectionError(f"OpenRouter error ({r.status_code}): {err_text}")
                            for line in r.iter_lines():
                                if line.startswith("data: "):
                                    data = line[6:]
                                    if data.strip() == "[DONE]":
                                        break
                                    try:
                                        chunk = json.loads(data)
                                        delta = chunk["choices"][0]["delta"].get("content", "")
                                        if delta:
                                            yield delta
                                    except Exception:
                                        pass

                    return _stream()

                with httpx.Client(timeout=120) as client:
                    r = client.post(self.BASE_URL, json=payload, headers=headers)
                    if r.status_code == 200:
                        data = r.json()
                        content = data["choices"][0]["message"]["content"] or ""
                        if content.strip():
                            return content
                        err_msg = "OpenRouter returned an empty response."
                        if primary_err is None:
                            primary_err = f"Model '{cand}' returned an empty response."
                    else:
                        err_msg = ""
                        try:
                            err_data = r.json()
                            err_msg = err_data.get("error", {}).get("message", r.text)
                        except Exception:
                            err_msg = r.text

                        if primary_err is None:
                            primary_err = f"OpenRouter request failed for '{cand}' ({r.status_code}): {err_msg}"

                    if r.status_code in (404, 402, 429, 503) or r.status_code == 200:
                        if not live_fallbacks_loaded:
                            live_fallbacks_loaded = True
                            live_info = list_provider_models("openrouter", key)
                            for fb in ["openrouter/free", *(live_info.get("free_models") or [])[:4]]:
                                if fb and fb not in candidate_models:
                                    candidate_models.append(fb)
                        if idx < len(candidate_models):
                            last_exc = ConnectionError(f"Model '{cand}' returned {r.status_code}: {err_msg}")
                            continue

                    raise ConnectionError(primary_err or f"OpenRouter request failed ({r.status_code}): {err_msg}")

            except ConnectionError as ce:
                last_exc = ce
                if idx < len(candidate_models):
                    continue
                raise ConnectionError(primary_err or str(ce)) from ce
            except Exception as exc:
                last_exc = exc
                if idx < len(candidate_models):
                    continue
                raise ConnectionError(primary_err or f"OpenRouter request failed: {exc}") from exc

        raise ConnectionError(primary_err or str(last_exc or "OpenRouter request failed."))

        if last_exc:
            raise last_exc
        raise ConnectionError("OpenRouter failed to return a response.")


# ---------------------------------------------------------------------------
# Mistral
# ---------------------------------------------------------------------------

class MistralProvider(LLMProvider):
    BASE_URL = "https://api.mistral.ai/v1/chat/completions"

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = (
            api_key
            or settings.mistral_api_key
            or os.getenv("MISTRAL_API_KEY", "")
        ).strip()

        if not key:
            raise ValueError(
                "Mistral API key is missing. Please enter your key in the top bar or set MISTRAL_API_KEY in backend/.env."
            )

        import httpx, json

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        messages = []
        if kwargs.get("system"):
            messages.append({"role": "system", "content": str(kwargs["system"])})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        if kwargs.get("temperature") is not None:
            payload["temperature"] = kwargs["temperature"]

        try:
            if stream:
                def _stream():
                    with httpx.stream("POST", self.BASE_URL, json=payload, headers=headers, timeout=120) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            if line.startswith("data: "):
                                data = line[6:]
                                if data.strip() == "[DONE]":
                                    break
                                try:
                                    chunk = json.loads(data)
                                    delta = chunk["choices"][0]["delta"].get("content", "")
                                    if delta:
                                        yield delta
                                except Exception:
                                    pass

                return _stream()

            with httpx.Client(timeout=120) as client:
                r = client.post(self.BASE_URL, json=payload, headers=headers)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            raise ConnectionError(f"Mistral API request failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Cohere
# ---------------------------------------------------------------------------

class CohereProvider(LLMProvider):
    BASE_URL = "https://api.cohere.com/v1/chat"

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = (
            api_key
            or settings.cohere_api_key
            or os.getenv("COHERE_API_KEY", "")
        ).strip()

        if not key:
            raise ValueError("Cohere API key is missing. Please set COHERE_API_KEY in backend/.env.")

        import httpx, json

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        sys_msg = (kwargs.get("system") or "").strip()
        payload = {"message": prompt, "model": model, "stream": stream}
        if sys_msg:
            payload["preamble"] = sys_msg
        if kwargs.get("temperature") is not None:
            payload["temperature"] = kwargs["temperature"]

        try:
            if stream:
                def _stream():
                    with httpx.stream("POST", self.BASE_URL, json=payload, headers=headers, timeout=120) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            if line:
                                try:
                                    chunk = json.loads(line)
                                    if chunk.get("event_type") == "text-generation":
                                        yield chunk.get("text", "")
                                except Exception:
                                    pass

                return _stream()

            with httpx.Client(timeout=120) as client:
                r = client.post(self.BASE_URL, json=payload, headers=headers)
                r.raise_for_status()
                return r.json().get("text", "") or ""
        except Exception as exc:
            raise ConnectionError(f"Cohere request failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Together AI
# ---------------------------------------------------------------------------

class TogetherProvider(LLMProvider):
    BASE_URL = "https://api.together.xyz/v1/chat/completions"

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = (
            api_key
            or settings.together_api_key
            or os.getenv("TOGETHER_API_KEY", "")
        ).strip()

        if not key:
            raise ValueError("Together AI API key is missing. Please set TOGETHER_API_KEY in backend/.env.")

        import httpx, json

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        messages = []
        if kwargs.get("system"):
            messages.append({"role": "system", "content": str(kwargs["system"])})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        if kwargs.get("temperature") is not None:
            payload["temperature"] = kwargs["temperature"]

        try:
            if stream:
                def _stream():
                    with httpx.stream("POST", self.BASE_URL, json=payload, headers=headers, timeout=120) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            if line.startswith("data: "):
                                data = line[6:]
                                if data.strip() == "[DONE]":
                                    break
                                try:
                                    chunk = json.loads(data)
                                    delta = chunk["choices"][0]["delta"].get("content", "")
                                    if delta:
                                        yield delta
                                except Exception:
                                    pass

                return _stream()

            with httpx.Client(timeout=120) as client:
                r = client.post(self.BASE_URL, json=payload, headers=headers)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            raise ConnectionError(f"Together AI request failed: {exc}") from exc


# ---------------------------------------------------------------------------
# HuggingFace Inference API
# ---------------------------------------------------------------------------

class HuggingFaceProvider(LLMProvider):
    # Hugging Face unified OpenAI-compatible Inference Providers router
    CHAT_URL = "https://router.huggingface.co/v1/chat/completions"
    BASE_URL = "https://router.huggingface.co/hf-inference/models"

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        key = get_provider_key("huggingface", api_key)

        if not key:
            raise ValueError("HuggingFace API key is missing. Please set HUGGINGFACE_API_KEY in backend/.env.")

        import httpx, json

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        messages = []
        if kwargs.get("system"):
            messages.append({"role": "system", "content": str(kwargs["system"])})
        messages.append({"role": "user", "content": prompt})

        candidate_models = [model]
        for fb in ["meta-llama/Llama-3.3-70B-Instruct", "Qwen/Qwen2.5-72B-Instruct", "meta-llama/Llama-3.1-8B-Instruct"]:
            if fb and fb not in candidate_models:
                candidate_models.append(fb)

        if stream:
            def _stream():
                payload = {"model": model, "messages": messages, "stream": True}
                if kwargs.get("temperature") is not None:
                    payload["temperature"] = kwargs["temperature"]
                with httpx.stream("POST", self.CHAT_URL, json=payload, headers=headers, timeout=90) as r:
                    if r.status_code != 200:
                        err_text = r.read().decode("utf-8", errors="ignore")
                        raise ConnectionError(f"HuggingFace Router error ({r.status_code}): {err_text}")
                    for line in r.iter_lines():
                        if line.startswith("data: "):
                            data = line[6:]
                            if data.strip() == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                                delta = chunk["choices"][0]["delta"].get("content", "")
                                if delta:
                                    yield delta
                            except Exception:
                                pass

            return _stream()

        primary_err: Optional[str] = None
        last_exc: Optional[Exception] = None
        for cand in candidate_models:
            payload = {
                "model": cand,
                "messages": messages,
                "max_tokens": kwargs.get("max_tokens", 2048),
                "stream": False,
            }
            if kwargs.get("temperature") is not None:
                payload["temperature"] = kwargs["temperature"]
            try:
                with httpx.Client(timeout=90) as client:
                    r = client.post(self.CHAT_URL, json=payload, headers=headers)
                    if r.status_code == 200:
                        data = r.json()
                        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                        if content.strip():
                            return content
                        err_msg = f"HuggingFace model '{cand}' returned empty content."
                    else:
                        try:
                            err_msg = r.json().get("error", {}).get("message") or r.text[:200]
                        except Exception:
                            err_msg = r.text[:200]
                        err_msg = f"HuggingFace Router ({r.status_code}) for '{cand}': {err_msg}"

                    if r.status_code == 402:
                        raise ConnectionError(
                            "HuggingFace free monthly Inference Providers credits are exhausted (HTTP 402). "
                            "Please switch to Google AI Studio (Gemini), OpenRouter (:free), NVIDIA NIM, or Groq in the provider bar, "
                            "or add HuggingFace Inference credits."
                        )
                    if primary_err is None:
                        primary_err = err_msg
                    if r.status_code in (400, 404, 422, 429, 503):
                        continue
                    raise ConnectionError(primary_err)
            except ConnectionError:
                raise
            except Exception as exc:
                last_exc = exc
                if primary_err is None:
                    primary_err = f"HuggingFace Router error for '{cand}': {exc}"
                continue

        raise ConnectionError(primary_err or f"HuggingFace request failed: {last_exc}")


# ---------------------------------------------------------------------------
# Ollama (local)
# ---------------------------------------------------------------------------

class OllamaProvider(LLMProvider):
    @property
    def base_url(self):
        return settings.ollama_base_url.rstrip("/")

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        import httpx, json

        # Fast connection check
        try:
            with httpx.Client(timeout=3.0) as check_client:
                check_client.get(f"{self.base_url}/api/tags")
        except Exception:
            raise ConnectionError(
                f"Cannot connect to local Ollama service at {self.base_url}. "
                "Make sure Ollama is running ('ollama serve') or switch to a free cloud provider (Groq / Gemini) in the top bar."
            )

        url = f"{self.base_url}/api/generate"
        payload = {"model": model, "prompt": prompt, "stream": stream}
        if kwargs.get("system"):
            payload["system"] = str(kwargs["system"])
        if kwargs.get("temperature") is not None:
            payload["options"] = {"temperature": kwargs["temperature"]}

        if stream:
            def _stream():
                with httpx.stream("POST", url, json=payload, timeout=300) as r:
                    r.raise_for_status()
                    for line in r.iter_lines():
                        if line:
                            try:
                                chunk = json.loads(line)
                                token = chunk.get("response", "")
                                if token:
                                    yield token
                            except Exception:
                                pass

            return _stream()

        with httpx.Client(timeout=300) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            return r.json().get("response", "") or ""


# ---------------------------------------------------------------------------
# NVIDIA NIM (Build API — Free Cardless Prototyping Tier)
# ---------------------------------------------------------------------------

class NvidiaProvider(LLMProvider):
    """NVIDIA NIM adapter using the unified NvidiaNimProvider backend."""

    def generate(
        self,
        prompt: str,
        model: str,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs,
    ):
        from services.providers.nvidia_provider import NvidiaNimProvider
        from services.providers.base import AuthenticationError

        nim = NvidiaNimProvider()
        try:
            return nim.generate(prompt=prompt, model=model, stream=stream, api_key=api_key, **kwargs)
        except AuthenticationError as ae:
            raise ValueError(str(ae)) from ae
        except Exception as exc:
            raise ConnectionError(f"NVIDIA NIM request failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

PROVIDER_REGISTRY: dict[str, type[LLMProvider]] = {
    "groq": GroqProvider,
    "gemini": GeminiProvider,
    "nvidia": NvidiaProvider,
    "openrouter": OpenRouterProvider,
    "mistral": MistralProvider,
    "cohere": CohereProvider,
    "together": TogetherProvider,
    "huggingface": HuggingFaceProvider,
    "ollama": OllamaProvider,
}


def _gemini_model_sort_key(name: str) -> tuple:
    """Sort newer Gemini versions first (e.g. 3.x > 2.5 > 2.0 > 1.5), then Gemma, then others."""
    low = name.lower()
    is_gemini = 0 if low.startswith("gemini-") else (1 if low.startswith("gemma-") else 2)
    is_preview_or_exp = 1 if any(tag in low for tag in ("exp", "preview", "lite", "001", "latest")) else 0
    m = re.search(r"(\d+)(?:\.(\d+))?", low)
    major = -int(m.group(1)) if m else 0
    minor = -int(m.group(2) or 0) if m else 0
    tier_rank = 0 if "pro" in low else (1 if "flash" in low else 2)
    return (is_gemini, major, minor, tier_rank, is_preview_or_exp, low)


def _is_reasoning_model(model_id: str, entry: Optional[dict] = None) -> bool:
    """Detect reasoning/thinking-capable models from live API metadata or current model IDs."""
    low = (model_id or "").lower()
    if entry and isinstance(entry, dict):
        params = [str(p).lower() for p in (entry.get("supported_parameters") or [])]
        if "reasoning" in params or "include_reasoning" in params:
            return True
        desc = str(entry.get("description") or "").lower()
        if "reasoning" in desc or "thinking" in desc:
            return True
    return any(
        tag in low
        for tag in (
            "reasoning",
            "thinking",
            "deepseek-r1",
            "-r1",
            "qwq",
            "magistral",
            "gpt-oss",
            "o1-",
            "o3-",
            "o4-",
            "gemini-2.5-pro",
            "gemini-2.5-flash",
            "gemini-3",
            "nemotron-3",
        )
    )


def list_provider_models(provider_name: str, passed_key: Optional[str] = None) -> dict:
    """
    Query live available models from the provider API when supported and a key is available.
    Returns {"provider": str, "models": list[str], "free_models": list[str],
             "paid_models": list[str], "reasoning_models": list[str], "live": bool}.
    Never raises or leaks keys.
    """
    import httpx

    provider = (provider_name or "").lower().strip()
    key = get_provider_key(provider, passed_key) if provider not in ("ollama",) else ""

    def _empty():
        return {
            "provider": provider,
            "models": [],
            "free_models": [],
            "paid_models": [],
            "reasoning_models": [],
            "live": False,
        }

    try:
        if provider == "gemini":
            if not key:
                return _empty()
            models: list[str] = []
            reasoning_ids: list[str] = []
            page_token: Optional[str] = None
            for _ in range(5):
                params = {"key": key, "pageSize": 100}
                if page_token:
                    params["pageToken"] = page_token
                resp = httpx.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params=params,
                    timeout=12.0,
                )
                resp.raise_for_status()
                payload = resp.json()
                for entry in payload.get("models") or []:
                    methods = entry.get("supportedGenerationMethods") or []
                    if "generateContent" not in methods:
                        continue
                    raw_name = (entry.get("name") or "").replace("models/", "", 1).strip()
                    if not raw_name:
                        continue
                    # Skip non-text-generation specialized endpoints and retired/deprecated Gemini slugs
                    low_raw = raw_name.lower()
                    if any(skip in low_raw for skip in ("embedding", "imagen", "veo", "aqa", "tts", "audio")):
                        continue
                    if low_raw.startswith(("gemini-1.", "gemini-2.0")) or low_raw in (
                        "gemini-2.5-flash-lite",
                        "gemma-3-27b-it",
                    ):
                        continue
                    if raw_name not in models:
                        models.append(raw_name)
                    if _is_reasoning_model(raw_name, entry) and raw_name not in reasoning_ids:
                        reasoning_ids.append(raw_name)
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
            models.sort(key=_gemini_model_sort_key)
            return {
                "provider": provider,
                "models": models,
                "free_models": list(models),
                "paid_models": [],
                "reasoning_models": reasoning_ids,
                "live": bool(models),
            }

        if provider == "groq" and key:
            resp = httpx.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=12.0,
            )
            resp.raise_for_status()
            skip_tokens = ("whisper", "orpheus", "playai", "-tts", "llama-guard", "prompt-guard")
            entries = [
                m
                for m in (resp.json().get("data") or [])
                if isinstance(m, dict)
                and m.get("id")
                and m.get("active", True) is not False
                and not any(tok in m["id"].lower() for tok in skip_tokens)
            ]

            def _groq_sort_key(mid: str) -> tuple[int, str]:
                low = mid.lower()
                if low == "openai/gpt-oss-120b":
                    return (0, low)
                if low == "openai/gpt-oss-20b":
                    return (1, low)
                if low.startswith("qwen/"):
                    return (2, low)
                if "llama-3.3" in low:
                    return (3, low)
                if low.startswith("llama-3.1"):
                    return (4, low)
                return (10, low)

            ids = sorted((m["id"] for m in entries), key=_groq_sort_key)
            reasoning_ids = [m["id"] for m in entries if _is_reasoning_model(m["id"], m)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": list(ids),
                "paid_models": [],
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }

        if provider == "nvidia" and key:
            resp = httpx.get(
                "https://integrate.api.nvidia.com/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=12.0,
            )
            resp.raise_for_status()
            skip_terms = ("embed", "rerank", "clip", "ocr", "deplot", "kosmos", "paligemma", "vila", "neva", "guard", "parse", "safety")
            entries = [
                m
                for m in (resp.json().get("data") or [])
                if isinstance(m, dict) and m.get("id") and not any(s in m["id"].lower() for s in skip_terms)
            ]
            # Sort standard instruct models before -reasoning models so default selection never hits empty reasoning content
            ids = sorted(
                (m["id"] for m in entries),
                key=lambda mid: (1 if _is_reasoning_model(mid) else 0, mid.lower()),
            )
            reasoning_ids = [m["id"] for m in entries if _is_reasoning_model(m["id"], m)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": list(ids),
                "paid_models": [],
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }

        if provider == "openrouter":
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            resp = httpx.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=12.0)
            resp.raise_for_status()
            free_ids: list[str] = []
            paid_ids: list[str] = []
            reasoning_ids: list[str] = []
            for m in resp.json().get("data") or []:
                if not isinstance(m, dict) or not m.get("id"):
                    continue
                mid = m["id"]
                pricing = m.get("pricing") or {}
                try:
                    is_zero = float(pricing.get("prompt", 1)) == 0.0 and float(pricing.get("completion", 1)) == 0.0
                except (TypeError, ValueError):
                    is_zero = False
                if mid.endswith(":free") or mid == "openrouter/free" or is_zero:
                    free_ids.append(mid)
                else:
                    paid_ids.append(mid)
                if _is_reasoning_model(mid, m):
                    reasoning_ids.append(mid)
            if "openrouter/free" in free_ids:
                free_ids.remove("openrouter/free")
                free_ids.insert(0, "openrouter/free")
            paid_slice = paid_ids[:150]
            combined = free_ids + paid_slice
            return {
                "provider": provider,
                "models": combined,
                "free_models": free_ids,
                "paid_models": paid_slice,
                "reasoning_models": [r for r in reasoning_ids if r in combined],
                "live": bool(combined),
            }

        if provider == "mistral" and key:
            resp = httpx.get(
                "https://api.mistral.ai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=12.0,
            )
            resp.raise_for_status()
            entries = [m for m in (resp.json().get("data") or []) if isinstance(m, dict) and m.get("id")]
            ids = sorted(m["id"] for m in entries)
            reasoning_ids = [m["id"] for m in entries if _is_reasoning_model(m["id"], m)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": [],
                "paid_models": list(ids),
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }

        if provider == "together" and key:
            resp = httpx.get(
                "https://api.together.xyz/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=12.0,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_entries = data if isinstance(data, list) else (data.get("data") or [])
            entries = [
                m
                for m in raw_entries
                if isinstance(m, dict) and m.get("id") and m.get("type") in (None, "chat", "language")
            ]
            ids = [m["id"] for m in entries[:150]]
            reasoning_ids = [m["id"] for m in entries[:150] if _is_reasoning_model(m["id"], m)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": [],
                "paid_models": list(ids),
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }

        if provider == "huggingface":
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            resp = httpx.get("https://router.huggingface.co/v1/models", headers=headers, timeout=12.0)
            resp.raise_for_status()
            entries = [m for m in (resp.json().get("data") or []) if isinstance(m, dict) and m.get("id")]
            ids = sorted(m["id"] for m in entries)[:150]
            reasoning_ids = [mid for mid in ids if _is_reasoning_model(mid)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": list(ids),
                "paid_models": [],
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }

        if provider == "ollama":
            resp = httpx.get("http://localhost:11434/api/tags", timeout=4.0)
            resp.raise_for_status()
            ids = [m["name"] for m in (resp.json().get("models") or []) if isinstance(m, dict) and m.get("name")]
            reasoning_ids = [mid for mid in ids if _is_reasoning_model(mid)]
            return {
                "provider": provider,
                "models": ids,
                "free_models": list(ids),
                "paid_models": [],
                "reasoning_models": reasoning_ids,
                "live": bool(ids),
            }
    except Exception:
        return _empty()

    return _empty()
