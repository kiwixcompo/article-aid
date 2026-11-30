"""
services/providers/manager.py — Centralized AI Provider Manager with Auto-Failover,
Multi-Provider Architecture, and Free-Only Policy.
"""
from __future__ import annotations
import time
from typing import Optional, Dict, Any, List, Tuple
from config import get_settings
from services.providers.base import (
    BaseProvider,
    ProviderError,
    AuthenticationError,
    QuotaExceededError,
    TransientError,
)
from services.providers.groq_provider import GroqProvider
from services.providers.gemini_provider import GeminiProvider
from services.providers.cloudflare_provider import CloudflareProvider
from services.providers.nvidia_provider import NvidiaNimProvider
from services.providers.jialinyyzz_provider import JialinyyzzSpaceProvider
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
    StealthModeProvider,
    DadaNanjeshaProvider,
    LynoteProvider,
    KiwixProvider,
    CleverProvider,
)

settings = get_settings()


class ProviderManager:
    def __init__(self):
        self._providers: Dict[str, BaseProvider] = {
            "stealth": StealthModeProvider(),
            "kiwix": KiwixProvider(),
            "jialinyyzz": JialinyyzzSpaceProvider(),
            "clever": CleverProvider(),
            "dadananjesha": DadaNanjeshaProvider(),
            "lynote": LynoteProvider(),
            "groq": GroqProvider(),
            "gemini": GeminiProvider(),
            "nvidia": NvidiaNimProvider(),
            "cloudflare": CloudflareProvider(),
            "openrouter": OpenRouterProvider(),
            "huggingface": HuggingFaceProvider(),
            "mistral": MistralProvider(),
            "cohere": CohereProvider(),
            "together": TogetherProvider(),
            "ollama": OllamaProvider(),
            "offline": OfflineAlgorithmicProvider(),
            "texthumanize": TextHumanizeProvider(),
            "stealthhumanizer": StealthHumanizerProvider(),
        }

    def get_provider(self, name: str) -> Optional[BaseProvider]:
        if not name:
            return None
        cleaned = name.lower().strip()
        # Aliases
        if cleaned in ("open_router", "open-router"):
            cleaned = "openrouter"
        if cleaned in ("hugging_face", "hugging-face", "hf"):
            cleaned = "huggingface"
        if cleaned in ("together_ai", "togetherai"):
            cleaned = "together"
        if cleaned in ("nvidia_nim", "nvidia-nim", "nim", "nvidia_build"):
            cleaned = "nvidia"
        if cleaned in ("jialinyyzz-space", "jialinyyzz_space", "jialinyyzz/humanizer", "humanizer-12b-space", "hf_humanizer"):
            cleaned = "jialinyyzz"
        if cleaned in ("google", "google_ai_studio", "gemma"):
            cleaned = "gemini"
        if cleaned in ("algorithmic", "local_offline", "no_key", "nokey"):
            cleaned = "offline"
        if cleaned in ("stealth_mode", "stealth-mode", "stealth_surrogate", "stealth-surrogate", "undetectable"):
            cleaned = "stealth"
        return self._providers.get(cleaned)

    def list_providers_status(self) -> List[Dict[str, Any]]:
        """Return status and configuration state for all supported providers."""
        statuses = []
        for key, p in self._providers.items():
            is_conf = p.is_configured()
            statuses.append({
                "id": p.name,
                "name": p.display_name,
                "configured": is_conf,
                "free_tier": p.is_free_tier(),
                "default_model": p.get_default_model(),
                "is_primary": p.name == "groq",
            })
        return statuses

    def generate(
        self,
        prompt: str,
        provider: str = "auto",
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Tuple[str, str, str, float]:
        """
        Execute generation with intelligent provider routing and automatic failover.
        Returns: (output_text, used_provider, used_model, elapsed_seconds)
        """
        start_time = time.time()
        free_only = getattr(settings, "humanizer_free_only", True)
        target_mode = (provider or "auto").lower().strip()

        # Handle specific provider request
        if target_mode != "auto":
            prov = self.get_provider(target_mode)
            if not prov:
                # If unknown, try checking if it matches any alias or fallback to auto
                available = list(self._providers.keys())
                raise ProviderError(
                    f"Unknown AI provider '{target_mode}'. Available: {', '.join(available)}",
                    provider=target_mode,
                )

            if not prov.is_configured(api_key):
                raise AuthenticationError(
                    f"Provider '{prov.display_name}' is not configured. Please enter your API key or configure it in settings.",
                    provider=target_mode,
                )

            if free_only and not prov.is_free_tier():
                raise ProviderError(
                    f"Provider '{prov.display_name}' is not permitted under free-only operating policy.",
                    provider=target_mode,
                )

            used_model = model or prov.get_default_model()
            exclude_offline = bool(kwargs.pop("exclude_offline", False))
            try:
                text = prov.generate(prompt=prompt, model=used_model, api_key=api_key, **kwargs)
                elapsed = time.time() - start_time
                return text, prov.name, used_model, elapsed
            except (QuotaExceededError, TransientError) as prov_err:
                # If specific provider hit 429 quota or connection drop, try graceful failover
                # to another configured free cloud provider (and optional offline fallback)
                failover_list = ["groq", "gemini", "nvidia", "openrouter", "cloudflare"]
                if not exclude_offline:
                    failover_list.append("offline")
                for fallback_candidate in failover_list:
                    if fallback_candidate == prov.name or fallback_candidate not in self._providers:
                        continue
                    fb_prov = self._providers[fallback_candidate]
                    if fb_prov.is_configured(None):
                        try:
                            fb_model = fb_prov.get_default_model()
                            text = fb_prov.generate(prompt=prompt, model=fb_model, **kwargs)
                            elapsed = time.time() - start_time
                            return text, fb_prov.name, fb_model, elapsed
                        except Exception:
                            continue
                raise prov_err

        # Auto Mode: Free cloud providers in reliability order, with optional offline fallback
        exclude_offline = bool(kwargs.pop("exclude_offline", False))
        priority_order = [
            "groq",
            "gemini",
            "nvidia",
            "openrouter",
            "cloudflare",
            "mistral",
            "together",
            "cohere",
            "huggingface",
            "ollama",
        ]
        if not exclude_offline:
            priority_order.append("offline")
        errors_encountered = []

        for p_name in priority_order:
            prov = self._providers.get(p_name)
            if not prov:
                continue
            if not prov.is_configured(api_key if p_name == target_mode else None):
                continue

            if free_only and not prov.is_free_tier():
                continue

            used_model = model if (model and not str(model).lower().startswith(("zerogpt-", "kiwix-", "iterative-"))) else prov.get_default_model()
            try:
                text = prov.generate(prompt=prompt, model=used_model, api_key=api_key, **kwargs)
                elapsed = time.time() - start_time
                return text, prov.name, used_model, elapsed
            except AuthenticationError as auth_err:
                errors_encountered.append(f"{prov.display_name}: {auth_err}")
                continue
            except (QuotaExceededError, TransientError) as trans_err:
                errors_encountered.append(f"{prov.display_name}: {trans_err}")
                continue
            except Exception as unk_err:
                errors_encountered.append(f"{prov.display_name}: {unk_err}")
                continue

        if exclude_offline:
            detail = "; ".join(errors_encountered) if errors_encountered else "No configured cloud LLM provider available."
            raise TransientError(f"Auto cloud generation failed: {detail}", provider="auto")

        # If all else failed, Offline Algorithmic Provider is guaranteed to succeed
        offline_prov = self._providers["offline"]
        text = offline_prov.generate(prompt=prompt)
        elapsed = time.time() - start_time
        return text, offline_prov.name, offline_prov.get_default_model(), elapsed


# Global singleton instance
provider_manager = ProviderManager()
