"""Orchestrator: protect -> rules -> LanguageTool -> (LLM) -> merge -> score -> tone report.

mode="fast": rules (+ LanguageTool if installed). Offline, milliseconds; safe for as-you-type use.
mode="full": fast + LLM edit proposer for context-dependent errors and tone-driven rewrites.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional

from .languagetool_engine import LanguageToolEngine
from .llm_checker import LLMChecker
from .merger import apply_issues, merge_issues
from .models import CATEGORIES, Issue
from .protected import find_protected_spans
from .rule_engine import RuleEngine
from .text_utils import count_words, readability, split_sentences
from .tone_detector import analyze_tone
from .tones import get_tone

_SEV_W = {"error": 1.0, "warning": 0.6, "suggestion": 0.25}
CACHE_TTL = 600


def compute_score(issues: List[Issue], words: int) -> int:
    if words == 0:
        return 100
    density = sum(_SEV_W.get(i.severity, 0.25) for i in issues) / words * 100
    return int(round(100 * math.exp(-density / 10)))


def _default_llm_generate(provider: str, model: Optional[str], api_key: Optional[str]) -> Callable[[str, float], str]:
    def gen(prompt: str, temperature: float) -> str:
        from services.providers.manager import provider_manager   # lazy: keeps fast mode import-free
        out, *_ = provider_manager.generate(prompt=prompt, provider=provider or "groq", model=model,
                                            api_key=api_key, temperature=temperature)
        return out
    return gen


class GrammarChecker:
    def __init__(self, languagetool: Optional[LanguageToolEngine] = None, cache_size: int = 64,
                 llm_factory: Optional[Callable[..., Callable[[str, float], str]]] = None):
        self.rules = RuleEngine()
        self._lt: Dict[str, LanguageToolEngine] = {}
        if languagetool:
            self._lt[languagetool.language] = languagetool
        self.llm_factory = llm_factory or _default_llm_generate
        self._cache: "OrderedDict[str, tuple]" = OrderedDict()
        self._cache_size = cache_size

    def _lt_for(self, language: str) -> LanguageToolEngine:
        if language not in self._lt:
            self._lt[language] = LanguageToolEngine(language)
        return self._lt[language]

    # ------------------------------------------------------------------
    def check(self, text: str, tone: str = "neutral", mode: str = "fast", provider: str = "groq",
              model: Optional[str] = None, api_key: Optional[str] = None,
              keywords: Optional[List[str]] = None, language: str = "en-US",
              use_languagetool: bool = True) -> Dict[str, Any]:
        t0 = time.time()
        text = text or ""
        tone_profile = get_tone(tone)
        mode = "full" if mode == "full" else "fast"

        cache_key = None
        if mode == "full":
            cache_key = hashlib.sha256(json.dumps(
                [text, tone_profile.id, mode, provider, model, sorted(keywords or []), language],
                ensure_ascii=False).encode()).hexdigest()
            hit = self._cache.get(cache_key)
            if hit and time.time() - hit[0] < CACHE_TTL:
                self._cache.move_to_end(cache_key)
                return {**hit[1], "cached": True}

        protected = find_protected_spans(text, keywords)
        sentence_spans = split_sentences(text)
        raw: List[Issue] = []
        engines: Dict[str, Any] = {}

        r = self.rules.check(text, tone_profile)
        raw.extend(r)
        engines["rules"] = len(r)

        if use_languagetool and text.strip():
            lt = self._lt_for(language)
            if lt.available:
                found = lt.check(text, tone_profile)
                raw.extend(found)
                engines["languagetool"] = len(found)
            else:
                engines["languagetool"] = "unavailable"
        else:
            engines["languagetool"] = "skipped"

        llm_meta: Dict[str, Any] = {}
        if mode == "full" and text.strip():
            checker = LLMChecker(self.llm_factory(provider, model, api_key))
            found, llm_meta = checker.check(text, sentence_spans, tone_profile)
            raw.extend(found)
            engines["llm"] = len(found)
            engines["llmMeta"] = llm_meta
            if llm_meta.get("errors") and not found:
                engines["llm"] = "failed"
        else:
            engines["llm"] = "skipped"

        issues = merge_issues(raw, text, protected)
        words = count_words(text)
        counts = {c: sum(1 for i in issues if i.category == c) for c in CATEGORIES}
        corrected, applied, _ = apply_issues(
            text, [i for i in issues if i.category == "correctness" and i.confidence >= 0.75])

        result = {
            "success": True,
            "text": text,
            "tone": tone_profile.id,
            "mode": mode,
            "issues": [i.to_dict() for i in issues],
            "counts": counts,
            "score": compute_score(issues, words),
            "correctedText": corrected,
            "autoFixedIds": applied,
            "toneReport": analyze_tone(text, tone_profile),
            "readability": readability(text),
            "engines": engines,
            "wordCount": words,
            "processingTime": round(time.time() - t0, 3),
            "cached": False,
        }
        if cache_key and not (llm_meta.get("errors") and engines.get("llm") == "failed"):
            self._cache[cache_key] = (time.time(), result)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return result

    @staticmethod
    def apply(text: str, issues: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Stateless apply: the client sends back the issue dicts it wants applied."""
        objs = []
        for d in issues:
            try:
                objs.append(Issue(**{k: d[k] for k in Issue.__dataclass_fields__ if k in d}))
            except Exception:
                continue
        new_text, applied, skipped = apply_issues(text, objs)
        return {"text": new_text, "applied": applied, "skipped": skipped}


grammar_checker = GrammarChecker()
