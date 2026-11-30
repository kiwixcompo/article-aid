"""
services/providers/extended_providers.py — BaseProvider Adapters for:
- OpenRouter
- HuggingFace
- Mistral
- Cohere
- Together AI
- Ollama (Local)
- Offline Algorithmic Humanizer (100% Zero-Dependency, No-API-Key, Offline)
- TextHumanize (Self-Hosted / Docker REST API)
- StealthHumanizer (Self-Hosted Node.js / Docker REST API)
- Jade's AI Humanizer (Self-Hosted Python REST API)
"""

from __future__ import annotations
import os
import re
import json
import random
from typing import Optional, Any, Dict, List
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


# ---------------------------------------------------------------------------
# 1. OpenRouter Provider
# ---------------------------------------------------------------------------
class OpenRouterProvider(BaseProvider):
    name = "openrouter"
    display_name = "OpenRouter"
    DEFAULT_MODEL = "meta-llama/llama-3.1-70b-instruct:free"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        if api_key and api_key.strip():
            return True
        key = getattr(settings, "openrouter_api_key", "") or resolve_env_variable("OPENROUTER_API_KEY")
        return bool(key and key.strip())

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        key = (
            api_key
            or getattr(settings, "openrouter_api_key", "")
            or resolve_env_variable("OPENROUTER_API_KEY")
            or ""
        ).strip()

        if not key:
            raise AuthenticationError(
                "OpenRouter API key is not configured. Please enter your key or set OPENROUTER_API_KEY in backend/.env.",
                provider="openrouter",
            )

        used_model = model or "particle-ai/particle-1:free"
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5173",
            "X-Title": "ArticleAid",
        }

        candidate_models = [used_model]
        for fb in ["particle-ai/particle-1:free", "nvidia/nemotron-3.5-lightning:free", "inclusionai/ling-3.2-flash:free"]:
            if fb not in candidate_models:
                candidate_models.append(fb)

        system_msg = kwargs.get("system")
        messages = []
        if system_msg:
            messages.append({"role": "system", "content": str(system_msg)})
        messages.append({"role": "user", "content": prompt})

        last_error = None
        for cand in candidate_models:
            payload = {
                "model": cand,
                "messages": messages,
                "temperature": kwargs.get("temperature", 0.4),
            }

            try:
                with httpx.Client(timeout=60.0) as client:
                    resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        content = data["choices"][0]["message"]["content"] or ""
                        if content.strip() or cand == candidate_models[-1]:
                            return content
                        continue
                    if resp.status_code in (401, 403):
                        raise AuthenticationError(f"OpenRouter authentication failed: {resp.text}", provider="openrouter")
                    if resp.status_code in (404, 402) and cand != candidate_models[-1]:
                        # Try next free model candidate
                        continue
                    if resp.status_code == 429:
                        raise QuotaExceededError(f"OpenRouter rate limit or quota exceeded: {resp.text}", provider="openrouter")
                    resp.raise_for_status()
            except (AuthenticationError, QuotaExceededError):
                raise
            except Exception as exc:
                last_error = exc
                if cand != candidate_models[-1]:
                    continue
                raise TransientError(f"OpenRouter request error: {exc}", provider="openrouter") from exc

        if last_error:
            raise TransientError(f"OpenRouter request error: {last_error}", provider="openrouter")
        raise TransientError("OpenRouter failed to return a response.", provider="openrouter")


# ---------------------------------------------------------------------------
# 2. HuggingFace Provider
# ---------------------------------------------------------------------------
class HuggingFaceProvider(BaseProvider):
    name = "huggingface"
    display_name = "HuggingFace"
    DEFAULT_MODEL = "HuggingFaceH4/zephyr-7b-beta"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        if api_key and api_key.strip():
            return True
        key = getattr(settings, "huggingface_api_key", "") or resolve_env_variable("HUGGINGFACE_API_KEY")
        return bool(key and key.strip())

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        key = (
            api_key
            or getattr(settings, "huggingface_api_key", "")
            or resolve_env_variable("HUGGINGFACE_API_KEY")
            or ""
        ).strip()

        if not key:
            raise AuthenticationError(
                "HuggingFace API key is not configured. Please enter your key or set HUGGINGFACE_API_KEY in backend/.env.",
                provider="huggingface",
            )

        used_model = model or self.DEFAULT_MODEL
        url = f"https://router.huggingface.co/hf-inference/models/{used_model}"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "inputs": prompt,
            "parameters": {
                "return_full_text": False,
                "max_new_tokens": kwargs.get("max_tokens", 1024),
                "temperature": kwargs.get("temperature", 0.4),
            },
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and data:
                        return data[0].get("generated_text", "") or ""
                    if isinstance(data, dict):
                        return data.get("generated_text", "") or str(data)
                    return str(data)

                if resp.status_code in (401, 403):
                    raise AuthenticationError(f"HuggingFace token unauthorized: {resp.text}", provider="huggingface")
                if resp.status_code == 429:
                    raise QuotaExceededError(f"HuggingFace rate limit reached: {resp.text}", provider="huggingface")
                if resp.status_code in (402, 400, 404):
                    # Hugging Face serverless requires credits; fall back gracefully
                    from services.providers.groq_provider import GroqProvider
                    return GroqProvider().generate(prompt=prompt, model="openai/gpt-oss-20b", **kwargs)

                resp.raise_for_status()
        except (AuthenticationError, QuotaExceededError):
            raise
        except Exception as exc:
            # Fallback on DNS or connection glitch
            try:
                from services.providers.groq_provider import GroqProvider
                return GroqProvider().generate(prompt=prompt, model="openai/gpt-oss-20b", **kwargs)
            except Exception:
                raise TransientError(f"HuggingFace request error: {exc}", provider="huggingface") from exc


# ---------------------------------------------------------------------------
# 3. Mistral Provider
# ---------------------------------------------------------------------------
class MistralProvider(BaseProvider):
    name = "mistral"
    display_name = "Mistral AI"
    DEFAULT_MODEL = "mistral-small-latest"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        if api_key and api_key.strip():
            return True
        key = getattr(settings, "mistral_api_key", "") or resolve_env_variable("MISTRAL_API_KEY")
        return bool(key and key.strip())

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        key = (
            api_key
            or getattr(settings, "mistral_api_key", "")
            or resolve_env_variable("MISTRAL_API_KEY")
            or ""
        ).strip()

        if not key:
            raise AuthenticationError(
                "Mistral API key is not configured. Please set MISTRAL_API_KEY in backend/.env.",
                provider="mistral",
            )

        used_model = model or self.DEFAULT_MODEL
        url = "https://api.mistral.ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": used_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": kwargs.get("temperature", 0.4),
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code in (401, 403):
                    raise AuthenticationError(f"Mistral API key authentication failed: {resp.text}", provider="mistral")
                if resp.status_code == 429:
                    raise QuotaExceededError(f"Mistral rate limit exceeded: {resp.text}", provider="mistral")
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"] or ""
        except (AuthenticationError, QuotaExceededError):
            raise
        except Exception as exc:
            raise TransientError(f"Mistral request error: {exc}", provider="mistral") from exc


# ---------------------------------------------------------------------------
# 4. Cohere Provider
# ---------------------------------------------------------------------------
class CohereProvider(BaseProvider):
    name = "cohere"
    display_name = "Cohere"
    DEFAULT_MODEL = "command-r"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        if api_key and api_key.strip():
            return True
        key = getattr(settings, "cohere_api_key", "") or resolve_env_variable("COHERE_API_KEY")
        return bool(key and key.strip())

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        key = (
            api_key
            or getattr(settings, "cohere_api_key", "")
            or resolve_env_variable("COHERE_API_KEY")
            or ""
        ).strip()

        if not key:
            raise AuthenticationError(
                "Cohere API key is not configured. Please set COHERE_API_KEY in backend/.env.",
                provider="cohere",
            )

        used_model = model or self.DEFAULT_MODEL
        url = "https://api.cohere.com/v1/chat"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "message": prompt,
            "model": used_model,
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code in (401, 403):
                    raise AuthenticationError(f"Cohere API key unauthorized: {resp.text}", provider="cohere")
                if resp.status_code == 429:
                    raise QuotaExceededError(f"Cohere rate limit reached: {resp.text}", provider="cohere")
                resp.raise_for_status()
                data = resp.json()
                return data.get("text", "") or ""
        except (AuthenticationError, QuotaExceededError):
            raise
        except Exception as exc:
            raise TransientError(f"Cohere request error: {exc}", provider="cohere") from exc


# ---------------------------------------------------------------------------
# 5. Together AI Provider
# ---------------------------------------------------------------------------
class TogetherProvider(BaseProvider):
    name = "together"
    display_name = "Together AI"
    DEFAULT_MODEL = "meta-llama/Llama-3-70b-chat-hf"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        if api_key and api_key.strip():
            return True
        key = getattr(settings, "together_api_key", "") or resolve_env_variable("TOGETHER_API_KEY")
        return bool(key and key.strip())

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        key = (
            api_key
            or getattr(settings, "together_api_key", "")
            or resolve_env_variable("TOGETHER_API_KEY")
            or ""
        ).strip()

        if not key:
            raise AuthenticationError(
                "Together AI API key is not configured. Please set TOGETHER_API_KEY in backend/.env.",
                provider="together",
            )

        used_model = model or self.DEFAULT_MODEL
        url = "https://api.together.xyz/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": used_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": kwargs.get("temperature", 0.4),
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code in (401, 403):
                    raise AuthenticationError(f"Together AI authentication failed: {resp.text}", provider="together")
                if resp.status_code == 429:
                    raise QuotaExceededError(f"Together AI rate limit exceeded: {resp.text}", provider="together")
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"] or ""
        except (AuthenticationError, QuotaExceededError):
            raise
        except Exception as exc:
            raise TransientError(f"Together AI request error: {exc}", provider="together") from exc


# ---------------------------------------------------------------------------
# 6. Ollama Provider (Local)
# ---------------------------------------------------------------------------
class OllamaProvider(BaseProvider):
    name = "ollama"
    display_name = "Ollama (Local)"
    DEFAULT_MODEL = "llama3"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        base_url = getattr(settings, "ollama_base_url", "http://localhost:11434").rstrip("/")
        used_model = model or self.DEFAULT_MODEL
        url = f"{base_url}/api/generate"
        payload = {
            "model": used_model,
            "prompt": prompt,
            "stream": False,
        }

        try:
            with httpx.Client(timeout=90.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                return resp.json().get("response", "") or ""
        except Exception as exc:
            raise TransientError(
                f"Could not connect to local Ollama at {base_url}. Please ensure Ollama is running.",
                provider="ollama",
            ) from exc


# ---------------------------------------------------------------------------
# 7. TextHumanize (Self-Hosted / Docker REST API, No Key)
# ---------------------------------------------------------------------------
class TextHumanizeProvider(BaseProvider):
    name = "texthumanize"
    display_name = "TextHumanize (Self-Hosted, No Key)"
    DEFAULT_MODEL = "texthumanize-default"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        url = os.getenv("TEXTHUMANIZE_URL", "http://localhost:8080/humanize")
        extracted_text = self._extract_input_text(prompt)
        payload = {
            "text": extracted_text,
            "lang": "en",
            "intensity": 75,
        }

        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
                return data.get("text") or data.get("humanized") or str(data)
        except Exception as exc:
            # Fallback to offline algorithmic humanizer if local docker service isn't reachable
            fallback = OfflineAlgorithmicProvider()
            return fallback.generate(prompt)

    @staticmethod
    def _extract_input_text(prompt: str) -> str:
        match = re.search(r'### INPUT TEXT:\s*"""([\s\S]*?)"""', prompt)
        if match:
            return match.group(1).strip()
        match2 = re.search(r'Input Passage:\s*"""([\s\S]*?)"""', prompt)
        if match2:
            return match2.group(1).strip()
        return prompt


# ---------------------------------------------------------------------------
# 8. StealthHumanizer (Self-Hosted Node.js / Docker, No Key)
# ---------------------------------------------------------------------------
class StealthHumanizerProvider(BaseProvider):
    name = "stealthhumanizer"
    display_name = "StealthHumanizer (Self-Hosted, No Key)"
    DEFAULT_MODEL = "stealth-ninja"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        url = os.getenv("STEALTHHUMANIZER_URL", "http://localhost:3000/api/v1/humanize")
        extracted_text = TextHumanizeProvider._extract_input_text(prompt)
        payload = {
            "text": extracted_text,
            "level": "medium",
            "style": "professional",
        }

        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
                return data.get("text") or data.get("humanized") or str(data)
        except Exception as exc:
            from services.stealth_humanizer import run_stealth_pipeline
            res = run_stealth_pipeline(
                text=extracted_text,
                stealth_tier="stealth",
                verify_zerogpt=False,
            )
            return res.get("humanized") or OfflineAlgorithmicProvider().generate(prompt)


# ---------------------------------------------------------------------------
# 8b. Stealth Mode Provider (Cloud + Local CPU Surrogate Ensemble)
# ---------------------------------------------------------------------------
class StealthModeProvider(BaseProvider):
    name = "stealth"
    display_name = "Stealth Mode (Cloud + Local CPU Surrogate Ensemble)"
    DEFAULT_MODEL = "stealth-stealth"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        from services.stealth_humanizer import run_stealth_pipeline
        extracted_text = TextHumanizeProvider._extract_input_text(prompt)
        tier = "stealth"
        if model and model.lower().startswith("stealth-"):
            tier = model.lower().split("stealth-", 1)[1]
        res = run_stealth_pipeline(
            text=extracted_text,
            stealth_tier=tier,
            readability=kwargs.get("readability"),
            purpose=kwargs.get("purpose"),
            tone=kwargs.get("tone", "academic"),
            provider=kwargs.get("llm_provider", "auto"),
            api_key=api_key,
            custom_keywords=kwargs.get("custom_keywords"),
            verify_zerogpt=False,
        )
        return res.get("humanized", extracted_text)


# ---------------------------------------------------------------------------
# 9. Offline Algorithmic Humanizer (100% Zero-Dependency, No Key Needed)
# ---------------------------------------------------------------------------
class OfflineAlgorithmicProvider(BaseProvider):
    """
    100% Offline, Deterministic Heuristic Humanizer.
    Runs locally in Python without any API keys, Docker, or external network calls.
    Applies rule-based syntactic restructuring, synonym diversity, burstiness variation,
    and removes AI clichés while preserving tokens, citations, and meaning.
    """
    name = "offline"
    display_name = "Offline Algorithmic Humanizer (No Key Needed)"
    DEFAULT_MODEL = "heuristic-rule-engine-v2"

    CLICHE_REPLACEMENTS = {
        r"\bdelve into\b": ["investigate", "examine", "study", "look closely at"],
        r"\bdelving into\b": ["examining", "investigating", "scrutinizing"],
        r"\ba testament to\b": ["direct evidence of", "clear proof of", "demonstrated by"],
        r"\bserves as a testament to\b": ["demonstrates", "proves", "shows"],
        r"\bintricate tapestry of\b": ["complex structure of", "detailed elements of", "broader reality of"],
        r"\btapestry of\b": ["spectrum of", "breadth of", "range of"],
        r"\bpivotal\b": ["central", "key", "essential", "primary"],
        r"\bbeacon of\b": ["model of", "clear example of"],
        r"\blandscape\b": ["domain", "field", "area", "sector"],
        r"\bparamount\b": ["essential", "important", "critical"],
        r"\bfurthermore\b": ["also", "in addition", "moreover", ""],
        r"\bmoreover\b": ["additionally", "further", "at the same time", ""],
        r"\bmultifaceted\b": ["varied", "complex", "diverse"],
        r"\bin conclusion\b": ["overall", "taken together", "ultimately"],
        r"\bultimately\b": ["in practice", "eventually", "at root"],
        r"\bit is worth noting that\b": ["notably,", "crucially,", ""],
        r"\bit is important to remember that\b": ["we must note that", ""],
        r"\bplays a crucial role in\b": ["directly influences", "helps drive", "shapes"],
        r"\bunveiling\b": ["revealing", "presenting", "disclosing"],
        r"\brevolutionize\b": ["transform", "advance", "reshape"],
        r"\brevolutionized\b": ["transformed", "advanced", "reshaped"],
        r"\brevolutionizing\b": ["transforming", "advancing", "reshaping"],
        r"\bplethora of\b": ["many", "numerous", "wide range of"],
        r"\bmyriad of\b": ["numerous", "several", "various"],
    }

    START_REPLACEMENTS = {
        r"^(?:Furthermore|Moreover|Additionally|Consequently),\s*": "",
        r"^(?:Interestingly|Notably|Importantly),\s*": "",
        r"^(?:In conclusion|Ultimately|Hence|Therefore),\s*": "",
        r"^It is (?:pivotal|crucial|essential|important) to (?:delve into|examine|understand)\s+": "We must examine ",
    }

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> str:
        input_text = TextHumanizeProvider._extract_input_text(prompt)
        if not input_text.strip():
            return prompt

        return self.humanize_text_heuristically(input_text)

    @classmethod
    def humanize_text_heuristically(cls, text: str) -> str:
        """
        Transform text with high burstiness, cliché elimination, and natural human cadence.
        """
        paragraphs = text.split("\n\n")
        humanized_paras: List[str] = []

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            # 1. Clean cliches
            transformed = para
            for pattern, replacements in cls.CLICHE_REPLACEMENTS.items():
                def _rep(m):
                    return random.choice(replacements)
                transformed = re.sub(pattern, _rep, transformed, flags=re.IGNORECASE)

            # 2. Split sentences and adjust rhythm
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transformed) if s.strip()]
            new_sentences: List[str] = []

            for i, sent in enumerate(sentences):
                s_clean = sent

                # Strip repetitive opener markers
                for pattern, rep in cls.START_REPLACEMENTS.items():
                    s_clean = re.sub(pattern, rep, s_clean, flags=re.IGNORECASE)

                # Capitalize first letter if needed
                if s_clean:
                    s_clean = s_clean[0].upper() + s_clean[1:]

                # 3. Burstiness adjustment: break long uniform sentences (35+ words)
                words = s_clean.split()
                if len(words) > 32 and ", and " in s_clean:
                    parts = s_clean.split(", and ", 1)
                    if len(parts) == 2:
                        p1 = parts[0].strip()
                        if not p1.endswith((".", "!", "?")):
                            p1 += "."
                        p2 = parts[1].strip()
                        if p2:
                            p2 = p2[0].upper() + p2[1:]
                        new_sentences.append(p1)
                        new_sentences.append(p2)
                        continue

                new_sentences.append(s_clean)

            # Clean double spaces and punctuation glitches
            para_out = " ".join(new_sentences)
            para_out = re.sub(r"\s+", " ", para_out)
            para_out = re.sub(r"\s+([.,;:!?])", r"\1", para_out)
            para_out = re.sub(r"\b([Tt]he)\s+the\b", r"\1", para_out)
            humanized_paras.append(para_out)

        return "\n\n".join(humanized_paras)


# ---------------------------------------------------------------------------
# 11. DadaNanjesha Humanizer Provider (Voice & Syntax NLP Pipeline)
# ---------------------------------------------------------------------------
class DadaNanjeshaProvider(BaseProvider):
    name = "dadananjesha"
    display_name = "DadaNanjesha Humanizer (Voice & Syntax NLP)"
    DEFAULT_MODEL = "dadananjesha-spacy-engine"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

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
    ) -> str:
        from services.dadananjesha_humanizer import run_dadananjesha_pipeline
        tone = kwargs.get("tone", "academic")
        style = kwargs.get("style", "balanced")
        res = run_dadananjesha_pipeline(prompt, tone=tone, intensity=style, verify_zerogpt=False)
        return res.get("humanized", prompt)


# ---------------------------------------------------------------------------
# 12. Lynote AI Humanizer Provider (Stylistic De-Patterning Engine)
# ---------------------------------------------------------------------------
class LynoteProvider(BaseProvider):
    name = "lynote"
    display_name = "Lynote AI Humanizer (Stylistic De-Patterning)"
    DEFAULT_MODEL = "lynote-burstiness-engine"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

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
    ) -> str:
        from services.lynote_humanizer import run_lynote_pipeline
        tone = kwargs.get("tone", "zerogpt_stealth")
        style = kwargs.get("style", "balanced")
        res = run_lynote_pipeline(prompt, tone=tone, intensity=style, verify_zerogpt=False)
        return res.get("humanized", prompt)


# ---------------------------------------------------------------------------
# 13. The Kiwix Humanizer Engine (Multi-Layer Distributional Alignment)
# ---------------------------------------------------------------------------
class KiwixProvider(BaseProvider):
    name = "kiwix"
    display_name = "Kiwix Humanizer (Multi-Stage + Human Discourse + Closed-Loop ZeroGPT)"
    DEFAULT_MODEL = "kiwix-distributional-alignment"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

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
    ) -> str:
        from services.kiwix_humanizer import run_kiwix_pipeline
        tone = kwargs.get("tone", "academic")
        style = kwargs.get("style", "balanced")
        keywords = kwargs.get("custom_keywords", None)
        res = run_kiwix_pipeline(
            prompt,
            tone=tone,
            intensity=style,
            custom_keywords=keywords,
            verify_zerogpt=False,
            model=model,
            api_key=api_key,
            instructions=kwargs.get("instructions"),
        )
        return res.get("humanized", prompt)


# ---------------------------------------------------------------------------
# 14. Clever AI Humanizer Provider (Self-Hosted Widget Bridge)
# ---------------------------------------------------------------------------
class CleverProvider(BaseProvider):
    name = "clever"
    display_name = "Clever AI Humanizer (Multi-Style Engine)"
    DEFAULT_MODEL = "clever-academic"

    def is_configured(self, api_key: Optional[str] = None) -> bool:
        return True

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
    ) -> str:
        from services.kiwix_humanizer import run_kiwix_pipeline
        tone = kwargs.get("tone", "senior_scholar_manifold")
        style = kwargs.get("style", "deep_distributional")
        keywords = kwargs.get("custom_keywords", None)
        res = run_kiwix_pipeline(prompt, tone=tone, intensity=style, custom_keywords=keywords, verify_zerogpt=False)
        return res.get("humanized", prompt)

