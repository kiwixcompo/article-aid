"""
services/providers/cloudflare_provider.py — Cloudflare Workers AI provider implementation.
Operates as an optional free-tier provider utilizing Cloudflare's daily free Neurons allocation.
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


def get_cf_account_id(custom_id: Optional[str] = None) -> str:
    resolved = resolve_env_variable("CLOUDFLARE_ACCOUNT_ID", custom_id)
    if resolved:
        return resolved
    return getattr(settings, "cloudflare_account_id", "").strip()


def get_cf_api_token(custom_token: Optional[str] = None) -> str:
    resolved = resolve_env_variable("CLOUDFLARE_API_TOKEN", custom_token)
    if resolved:
        return resolved
    return getattr(settings, "cloudflare_api_token", "").strip()


def get_cf_model(custom_model: Optional[str] = None) -> str:
    resolved = resolve_env_variable("CLOUDFLARE_MODEL", custom_model)
    if resolved:
        return resolved
    return getattr(settings, "cloudflare_model", "@cf/meta/llama-3.1-8b-instruct").strip() or "@cf/meta/llama-3.1-8b-instruct"


class CloudflareProvider(BaseProvider):
    @property
    def name(self) -> str:
        return "cloudflare"

    @property
    def display_name(self) -> str:
        return "Cloudflare Workers AI (Optional Free Tier)"

    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        return bool(get_cf_account_id() and get_cf_api_token(custom_key))

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return get_cf_model()

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[str, Generator[str, None, None]]:
        account_id = get_cf_account_id()
        api_token = get_cf_api_token(api_key)

        if not account_id or not api_token:
            raise AuthenticationError(
                "Cloudflare credentials not configured. Please set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in backend/.env.",
                provider="cloudflare"
            )

        active_model = model or get_cf_model()
        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{active_model}"
        headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messages": [{"role": "user", "content": prompt}],
            "temperature": kwargs.get("temperature", 0.4),
        }

        max_retries = 2
        last_exception = None

        for attempt in range(max_retries + 1):
            try:
                with httpx.Client(timeout=45.0) as client:
                    resp = client.post(url, headers=headers, json=payload)

                    if resp.status_code in (401, 403):
                        raise AuthenticationError(f"Cloudflare authentication failed (HTTP {resp.status_code}): {resp.text[:150]}", provider="cloudflare")
                    if resp.status_code == 429:
                        raise QuotaExceededError("Cloudflare Workers AI rate limit or free daily Neurons allocation reached (HTTP 429)", provider="cloudflare")
                    if resp.status_code >= 500:
                        raise TransientError(f"Cloudflare service temporary error (HTTP {resp.status_code})", provider="cloudflare", status_code=resp.status_code)

                    resp.raise_for_status()
                    data = resp.json()
                    result = data.get("result", {})
                    response_text = result.get("response", "")
                    if not response_text and isinstance(result, str):
                        response_text = result
                    return response_text or ""

            except (AuthenticationError, QuotaExceededError):
                raise
            except Exception as exc:
                last_exception = exc
                if attempt < max_retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise TransientError(f"Cloudflare request failed: {exc}", provider="cloudflare")

        raise TransientError(f"Cloudflare request failed: {last_exception}", provider="cloudflare")

    def test_connection(self, api_key: Optional[str] = None) -> Dict[str, Any]:
        account_id = get_cf_account_id()
        api_token = get_cf_api_token(api_key)
        active_model = get_cf_model()

        if not account_id or not api_token:
            return {
                "connected": False,
                "provider": "cloudflare",
                "error": "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN missing in backend/.env (Optional)",
                "model": active_model,
            }

        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{active_model}"
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.post(url, headers=headers, json={"messages": [{"role": "user", "content": "ping"}]})
                if r.status_code == 200:
                    return {
                        "connected": True,
                        "provider": "cloudflare",
                        "default_model": active_model,
                        "free_tier": True,
                    }
                return {
                    "connected": False,
                    "provider": "cloudflare",
                    "error": f"HTTP {r.status_code}: {r.text[:100]}",
                    "model": active_model,
                }
        except Exception as exc:
            return {
                "connected": False,
                "provider": "cloudflare",
                "error": str(exc),
                "model": active_model,
            }
