from __future__ import annotations
import importlib.util
import logging
import os
import re
from typing import Optional, Protocol

logger = logging.getLogger(__name__)


class LLMClient(Protocol):
    def complete(self, system: str, user: str, temperature: float = 0.9) -> str: ...


class AnthropicClient:
    def __init__(self, model: str, api_key: str | None = None, max_tokens: int = 4000):
        import anthropic  # lazy import
        self.client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        self.model, self.max_tokens = model, max_tokens

    def complete(self, system: str, user: str, temperature: float = 0.9) -> str:
        r = self.client.messages.create(
            model=self.model, max_tokens=self.max_tokens, temperature=temperature,
            system=system, messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()


STYLE_SYSTEM = """You are a ghost-drafter rewriting an article section so it reads like a paper written by a human researcher in the 2000s–2010s, before generative AI.
Preserve every fact, name, figure, citation style (keep `(Author, Year)` or `[1]` as given — never alter citation format), and argument order. Add no new claims.

HOUSE STYLE
- Measured academic register ("It is well recognised that...", "Studies suggest...", "It should be noted that", "Based on...", "According to..."). Use "we" for authors' actions and passive for procedures.
- Mix sentence lengths unevenly: combine 8–12 word statements with 35–55 word sentences containing subordinate clauses. Never leave 5 consecutive sentences of similar length.
- Plain, concrete terms; state numbers with units and spacing; preserve every `__AID_TOKEN_x__` placeholder untouched.
- Never use contractions. Do not use em dashes (use commas, brackets, or a spaced en dash sparingly).
- Occasional mild redundancy or signposting ("As mentioned above", "In this section...") is authentic; do not polish it into slick marketing prose.

AVOID (typical LLM tells)
- "Far from being X, Y", "not X but Y", "not only... but also" (>1), rhetorical questions, rule-of-three habits, moralizing paragraph wrap-ups.
- Words/phrases: delve, tapestry, landscape (figurative), realm, pivotal, crucial (>1), paramount, leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "it is worth noting", "it is important to note that", "a testament to", "paves the way", "navigate the complexities".
- Markdown, bullet points outside methods, bold/italic text inside paragraphs, headings.

Return only the rewritten paragraphs separated by blank lines. Keep roughly 85-100% of the original length."""

HEADING_SYSTEM = ("Rewrite the article heading into a plainer 2-6 word heading. It must differ from the original wording "
                  "but keep the meaning. British spelling. No markdown, no trailing punctuation. Return the heading only.")

FIX_SYSTEM = STYLE_SYSTEM + """

You will receive one paragraph and a list of FLAGGED sentences. Rewrite the whole paragraph so that
each flagged sentence is restructured as plain, direct statements with a different grammatical shape
(no antithesis, no 'far from', no 'just as... so too', no aphoristic ending). Keep the other sentences
mostly as they are. Return only the paragraph."""


_PSEUDO_MODEL_PREFIXES = (
    "kiwix-",
    "clever-",
    "dadananjesha-",
    "lynote-",
    "syntactic-",
    "wordnet-",
    "cadence-",
    "statistical-",
    "heuristic-",
    "zerogpt-",
    "iterative-",
)


def _clean_llm_output(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    s = re.sub(
        r"^(?:Here\s+is|Below\s+is|The\s+following\s+is|Rewritten\s+(?:text|paragraph|section)|Revised\s+(?:text|paragraph|section)|Output)\s*:[^\n]*\n+",
        "",
        s,
        flags=re.IGNORECASE,
    )
    return s.strip()


def _key_for_provider(provider_name: str, explicit_provider: str, raw_key: Optional[str]) -> Optional[str]:
    if not raw_key or not str(raw_key).strip():
        return None
    k = str(raw_key).strip()
    if explicit_provider == provider_name:
        return k
    if provider_name == "groq" and k.startswith("gsk_"):
        return k
    if provider_name == "openrouter" and k.startswith("sk-or-"):
        return k
    if provider_name == "gemini" and k.startswith("AIza"):
        return k
    if provider_name == "nvidia" and k.startswith("nvapi-"):
        return k
    if provider_name == "huggingface" and k.startswith("hf_"):
        return k
    if provider_name == "anthropic" and k.startswith("sk-ant-"):
        return k
    return None


class ArticleAidLLMClient:
    """
    Implements the Kiwix LLMClient protocol backed by ArticleAid's configured
    cloud providers (Groq, OpenRouter, Gemini, etc.) and optional Anthropic SDK.
    Never routes to the heuristic 'offline' provider so system prompts are never echoed.
    """

    CLOUD_PRIORITY = (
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
    )

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        instructions: Optional[str] = None,
        author_sample: Optional[str] = None,
        section_type: Optional[str] = None,
    ):
        self.explicit_provider = (provider or "").lower().strip()
        raw_model = (model or "").strip()
        if raw_model and not raw_model.lower().startswith(_PSEUDO_MODEL_PREFIXES) and raw_model.lower() != "default":
            self.explicit_model: Optional[str] = raw_model
        else:
            self.explicit_model = None
        self.api_key = api_key
        self.instructions = (instructions or "").strip() or None
        self.author_sample = (author_sample or "").strip() or None
        self.section_type = (section_type or "").strip() or None

        self.last_provider: Optional[str] = None
        self.last_model: Optional[str] = None

    def _anthropic_available(self) -> Optional[AnthropicClient]:
        if importlib.util.find_spec("anthropic") is None:
            return None
        key = _key_for_provider("anthropic", self.explicit_provider, self.api_key) or os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not key:
            return None
        want_anthropic = (
            self.explicit_provider == "anthropic"
            or (self.explicit_model and "claude" in self.explicit_model.lower())
            or (isinstance(self.api_key, str) and self.api_key.startswith("sk-ant-"))
        )
        if not want_anthropic and os.getenv("ANTHROPIC_API_KEY", "").strip():
            want_anthropic = True
        if not want_anthropic:
            return None
        model_name = self.explicit_model if (self.explicit_model and "claude" in self.explicit_model.lower()) else os.getenv("HUMANIZER_MODEL", "claude-sonnet-4-5")
        try:
            return AnthropicClient(model=model_name, api_key=key)
        except Exception as exc:
            logger.warning("Failed to initialize AnthropicClient: %s", exc)
            return None

    def is_available(self) -> bool:
        if self._anthropic_available() is not None:
            return True
        from services.providers.manager import provider_manager
        for p_name in self.CLOUD_PRIORITY:
            prov = provider_manager.get_provider(p_name)
            if not prov:
                continue
            key = _key_for_provider(p_name, self.explicit_provider, self.api_key)
            if prov.is_configured(key):
                return True
        return False

    def _enrich_system(self, system: str) -> str:
        # Never append long prose notes to tiny heading prompt
        if system == HEADING_SYSTEM:
            return system
        extra = []
        if self.section_type:
            extra.append(f"Section context: {self.section_type}.")
        if self.author_sample:
            # Give brief rhythm reference without overriding Kiwix style rules
            excerpt = self.author_sample[:500].replace("\n", " ").strip()
            extra.append(f"Author cadence reference (rhythm only): \"{excerpt}\"")
        if self.instructions:
            extra.append(f"Additional user instructions: {self.instructions}")
        if not extra:
            return system
        return system + "\n\nCONTEXT:\n" + "\n".join(extra)

    def complete(self, system: str, user: str, temperature: float = 0.9) -> str:
        full_system = self._enrich_system(system)

        # 1. Optional Anthropic path
        anth = self._anthropic_available()
        if anth is not None:
            try:
                out = _clean_llm_output(anth.complete(full_system, user, temperature=temperature))
                if out:
                    self.last_provider = "anthropic"
                    self.last_model = anth.model
                    return out
            except Exception as exc:
                logger.warning("Anthropic Kiwix LLM call failed: %s", exc)

        # 2. ArticleAid Cloud Provider Pool (explicitly prioritize Groq; avoid dead/slow fallbacks)
        from services.providers.manager import provider_manager

        order = list(self.CLOUD_PRIORITY)
        if self.explicit_provider in order:
            order.remove(self.explicit_provider)
            order.insert(0, self.explicit_provider)
        elif self.explicit_model:
            mod_low = self.explicit_model.lower()
            inferred = None
            if mod_low.startswith(("gemini-", "gemma-")):
                inferred = "gemini"
            elif mod_low.startswith(("nvidia/", "google/gemma-", "mistralai/", "z-ai/", "minimaxai/", "moonshotai/")):
                inferred = "nvidia"
            elif ":free" in mod_low:
                inferred = "openrouter"
            if inferred and inferred in order:
                order.remove(inferred)
                order.insert(0, inferred)
        if self.explicit_provider != "ollama" and "ollama" in order:
            order.remove("ollama")

        last_err: Optional[Exception] = None
        for p_name in order:
            prov = provider_manager.get_provider(p_name)
            if not prov:
                continue
            key = _key_for_provider(p_name, self.explicit_provider, self.api_key)
            if not prov.is_configured(key):
                continue
            # If Groq was already attempted and exhausted TPM, do not bounce into HuggingFace just to recurse back to Groq
            if last_err is not None and p_name == "huggingface" and "groq" in order:
                continue

            chosen_model = (
                self.explicit_model
                if (self.explicit_model and (self.explicit_provider == p_name or self.explicit_provider in ("", "auto", "kiwix", "kiwix_humanizer", "the_kiwix_humanizer_engine", "clever")))
                else None
            ) or prov.get_default_model()

            try:
                if p_name in ("groq", "nvidia", "openrouter", "gemini"):
                    raw = prov.generate(
                        prompt=user,
                        system=full_system,
                        model=chosen_model,
                        api_key=key,
                        temperature=temperature,
                        max_tokens=4096,
                    )
                else:
                    raw = prov.generate(
                        prompt=f"{full_system}\n\n---\n\n{user}",
                        model=chosen_model,
                        api_key=key,
                        temperature=temperature,
                        max_tokens=4096,
                    )

                cleaned = _clean_llm_output(raw if isinstance(raw, str) else "".join(raw))
                if cleaned:
                    self.last_provider = p_name
                    self.last_model = chosen_model
                    return cleaned
            except Exception as exc:
                last_err = exc
                logger.warning("Kiwix LLM provider '%s' failed: %s", p_name, exc)
                continue

        if last_err:
            raise last_err
        raise RuntimeError("No cloud LLM provider is configured or available for Kiwix humanization.")
