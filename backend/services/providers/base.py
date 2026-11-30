"""
services/providers/base.py — Abstract Base Provider for AI Humanization and Generation.
"""
from __future__ import annotations
import os
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, Generator, Union


def resolve_env_variable(var_name: str, custom_val: Optional[str] = None) -> str:
    """Resolve an environment variable from argument, os.environ, or backend/.env file."""
    if custom_val and str(custom_val).strip():
        return str(custom_val).strip()

    val = os.getenv(var_name, "").strip()
    if val:
        return val

    try:
        from dotenv import dotenv_values
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        env_path = os.path.join(backend_dir, ".env")
        if os.path.exists(env_path):
            d = dotenv_values(env_path)
            if d.get(var_name):
                k = str(d[var_name]).strip()
                os.environ[var_name] = k
                return k
    except Exception:
        pass

    return ""


class ProviderError(Exception):
    """Base exception for AI provider failures."""
    def __init__(self, message: str, provider: str, status_code: Optional[int] = None, is_transient: bool = False):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.is_transient = is_transient


class AuthenticationError(ProviderError):
    """Raised for HTTP 401 / 403 or invalid API keys. (Non-transient, never retried)."""
    def __init__(self, message: str, provider: str):
        super().__init__(message, provider, status_code=401, is_transient=False)


class QuotaExceededError(ProviderError):
    """Raised for HTTP 429 or quota limit reached."""
    def __init__(self, message: str, provider: str):
        super().__init__(message, provider, status_code=429, is_transient=True)


class TransientError(ProviderError):
    """Raised for 5xx server errors, network dropouts, or timeouts (Eligible for retry/failover)."""
    def __init__(self, message: str, provider: str, status_code: Optional[int] = 500):
        super().__init__(message, provider, status_code=status_code, is_transient=True)


class BaseProvider(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier (e.g. 'groq', 'gemini', 'cloudflare')."""
        pass

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable display name."""
        pass

    @abstractmethod
    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        """Check if provider credentials are set."""
        pass

    @abstractmethod
    def is_free_tier(self) -> bool:
        """True if operating under verified free tier terms."""
        pass

    @abstractmethod
    def get_default_model(self) -> str:
        """Return default model identifier."""
        pass

    @abstractmethod
    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[str, Generator[str, None, None]]:
        """Generate text from prompt with error classification."""
        pass

    def test_connection(self, api_key: Optional[str] = None) -> Dict[str, Any]:
        """Test API connection and return status information."""
        try:
            if not self.is_configured(api_key):
                return {"status": "unconfigured", "message": f"{self.display_name} is not configured."}
            res = self.generate("Ping", api_key=api_key)
            return {"status": "ok", "message": "Connection verified"}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
