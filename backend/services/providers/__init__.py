"""
services/providers package — Centralized Multi-Provider AI Architecture.
"""

from services.providers.base import (
    BaseProvider,
    ProviderError,
    AuthenticationError,
    QuotaExceededError,
    TransientError,
    resolve_env_variable,
)
from services.providers.groq_provider import GroqProvider
from services.providers.gemini_provider import GeminiProvider
from services.providers.cloudflare_provider import CloudflareProvider
from services.providers.extended_providers import (
    OpenRouterProvider,
    HuggingFaceProvider,
    MistralProvider,
    CohereProvider,
    TogetherProvider,
    OllamaProvider,
    OfflineAlgorithmicProvider,
    TextHumanizeProvider,
    StealthHumanizerProvider,
)
from services.providers.manager import provider_manager, ProviderManager

__all__ = [
    "BaseProvider",
    "ProviderError",
    "AuthenticationError",
    "QuotaExceededError",
    "TransientError",
    "resolve_env_variable",
    "GroqProvider",
    "GeminiProvider",
    "CloudflareProvider",
    "OpenRouterProvider",
    "HuggingFaceProvider",
    "MistralProvider",
    "CohereProvider",
    "TogetherProvider",
    "OllamaProvider",
    "OfflineAlgorithmicProvider",
    "TextHumanizeProvider",
    "StealthHumanizerProvider",
    "provider_manager",
    "ProviderManager",
]
