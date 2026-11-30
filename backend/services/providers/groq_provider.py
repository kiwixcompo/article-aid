"""
services/providers/groq_provider.py — Primary Groq AI provider implementation.
Reuses existing application Groq API credentials and configuration.
"""
from __future__ import annotations
import os
import time
from typing import Optional, Dict, Any, Generator, Union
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


def get_groq_key(custom_key: Optional[str] = None) -> str:
    """Resolve Groq key from custom argument, environment, or settings."""
    resolved = resolve_env_variable("GROQ_API_KEY", custom_key)
    if resolved:
        return resolved
    return getattr(settings, "groq_api_key", "").strip()


class GroqProvider(BaseProvider):
    DEFAULT_MODEL = "openai/gpt-oss-120b"
    FALLBACK_MODEL = "openai/gpt-oss-20b"

    @property
    def name(self) -> str:
        return "groq"

    @property
    def display_name(self) -> str:
        return "Groq (Primary Free Engine)"

    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        return bool(get_groq_key(custom_key))

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[str, Generator[str, None, None]]:
        key = get_groq_key(api_key)
        if not key:
            raise AuthenticationError(
                "Groq API key is not configured. Please set GROQ_API_KEY in backend/.env.",
                provider="groq"
            )

        active_model = model or self.DEFAULT_MODEL
        low_active = active_model.lower()
        if any(
            tok in low_active
            for tok in ("llama-3.1-8b-instant", "llama3-8b", "orpheus", "whisper", "playai", "-tts", "llama-guard", "prompt-guard")
        ):
            active_model = self.DEFAULT_MODEL

        from groq import Groq

        # Controlled retry loop for transient network glitches
        max_retries = 2
        last_exception = None

        for attempt in range(max_retries + 1):
            try:
                client = Groq(api_key=key, timeout=45.0, max_retries=0)
                system_msg = kwargs.get("system")
                messages = []
                if system_msg:
                    messages.append({"role": "system", "content": str(system_msg)})
                messages.append({"role": "user", "content": prompt})

                if stream:
                    def _stream():
                        try:
                            resp = client.chat.completions.create(
                                model=active_model,
                                messages=messages,
                                stream=True,
                                temperature=kwargs.get("temperature", 0.4),
                            )
                        except Exception as e:
                            # Fallback model attempt on stream
                            resp = client.chat.completions.create(
                                model=self.FALLBACK_MODEL,
                                messages=messages,
                                stream=True,
                                temperature=kwargs.get("temperature", 0.4),
                            )
                        for chunk in resp:
                            delta = chunk.choices[0].delta.content
                            if delta:
                                yield delta
                    return _stream()

                candidate_models = [active_model]
                for fb in [self.DEFAULT_MODEL, self.FALLBACK_MODEL, "qwen/qwen3.8-27b"]:
                    if fb not in candidate_models:
                        candidate_models.append(fb)

                response = None
                last_call_err = None

                for candidate in candidate_models:
                    try:
                        # For models that use internal reasoning (like gpt-oss-120b and gpt-oss-20b),
                        # reasoning_format="parsed" separates internal chain-of-thought so choices[0].message.content
                        # contains the actual answer, and max_completion_tokens ensures reasoning tokens do not exhaust the budget.
                        call_kwargs = {
                            "model": candidate,
                            "messages": messages,
                            "temperature": kwargs.get("temperature", 0.4),
                            "max_completion_tokens": kwargs.get("max_tokens", 4096),
                            "reasoning_format": "parsed",
                        }
                        try:
                            response = client.chat.completions.create(**call_kwargs)
                        except Exception as parse_err:
                            # Fallback only if reasoning_format itself is rejected by the endpoint
                            if "reasoning_format" in str(parse_err).lower():
                                call_kwargs.pop("reasoning_format", None)
                                response = client.chat.completions.create(**call_kwargs)
                            else:
                                raise parse_err
                        break
                    except Exception as inner_err:
                        last_call_err = inner_err
                        err_str = str(inner_err).lower()
                        # If model is not found, 404, terms-gated, decommissioned, or rate-limited (429), try next Groq model
                        if (
                            "429" in err_str
                            or "rate_limit" in err_str
                            or "tokens per day" in err_str
                            or "tpd" in err_str
                            or "model_not_found" in err_str
                            or "model_terms_required" in err_str
                            or "requires terms acceptance" in err_str
                            or "decommissioned" in err_str
                            or "not_supported" in err_str
                            or "404" in err_str
                        ):
                            continue
                        else:
                            raise inner_err

                if not response:
                    if last_call_err:
                        raise last_call_err
                    raise Exception("Groq failed to return a response.")

                content = response.choices[0].message.content or ""
                return content

            except Exception as exc:
                err_str = str(exc).lower()
                last_exception = exc

                # Non-transient errors: do not retry
                if "401" in err_str or "invalid_api_key" in err_str or "unauthorized" in err_str:
                    raise AuthenticationError(f"Groq API key authentication failed: {exc}", provider="groq")
                if "403" in err_str or "forbidden" in err_str:
                    raise AuthenticationError(f"Groq access forbidden: {exc}", provider="groq")
                if "429" in err_str or "rate limit" in err_str or "tokens per minute" in err_str:
                    raise QuotaExceededError(f"Groq rate limit reached. Please wait a moment: {exc}", provider="groq")

                # Transient errors: retry with backoff if attempts remain
                if attempt < max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue

                raise TransientError(f"Groq request failed after retries: {exc}", provider="groq")

        raise TransientError(f"Groq request failed: {last_exception}", provider="groq")

    def test_connection(self, api_key: Optional[str] = None) -> Dict[str, Any]:
        """Verify Groq API status without consuming significant quota."""
        key = get_groq_key(api_key)
        if not key:
            return {
                "connected": False,
                "provider": "groq",
                "error": "API key missing in backend/.env",
                "model": self.DEFAULT_MODEL,
            }
        try:
            from groq import Groq
            client = Groq(api_key=key, timeout=10.0)
            models_data = client.models.list()
            available = [m.id for m in models_data.data if "gpt" in m.id or "llama" in m.id]
            return {
                "connected": True,
                "provider": "groq",
                "default_model": self.DEFAULT_MODEL,
                "available_models": available[:5],
                "free_tier": True,
            }
        except Exception as exc:
            return {
                "connected": False,
                "provider": "groq",
                "error": str(exc),
                "model": self.DEFAULT_MODEL,
            }
