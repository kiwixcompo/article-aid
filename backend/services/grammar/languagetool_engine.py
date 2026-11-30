"""Optional LanguageTool integration (open-source rule + n-gram checker).

pip install language_tool_python   (needs Java 17+; first run downloads LanguageTool)
Set LT_SERVER_URL to use a remote/self-hosted LanguageTool server instead.
Everything degrades gracefully when it is unavailable.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import List, Optional

from .models import Issue, build_issue
from .tones import ToneProfile

logger = logging.getLogger(__name__)

_QUIET_FOR_CASUAL = ["PASSIVE_VOICE", "TOO_LONG_SENTENCE", "COMMA_COMPOUND_SENTENCE"]


def _g(obj, *names, default=None):
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
        if isinstance(obj, dict) and n in obj:
            return obj[n]
    return default


class LanguageToolEngine:
    def __init__(self, language: str = "en-US"):
        self.language = language
        self._tool = None
        self._lock = threading.Lock()
        self._failed = False
        self.error: Optional[str] = None

    @property
    def available(self) -> bool:
        return self._get_tool() is not None

    def _get_tool(self):
        if self._tool is not None:
            return self._tool
        if self._failed:
            return None
        with self._lock:
            if self._tool is not None:
                return self._tool
            try:
                import language_tool_python as ltp
                url = os.getenv("LT_SERVER_URL", "").strip()
                self._tool = ltp.LanguageTool(self.language, remote_server=url) if url else ltp.LanguageTool(self.language)
            except Exception as exc:                       # missing package, no Java, no network
                self._failed = True
                self.error = str(exc)
                logger.warning("LanguageTool unavailable: %s", exc)
                return None
        return self._tool

    def check(self, text: str, tone: ToneProfile) -> List[Issue]:
        tool = self._get_tool()
        if tool is None:
            return []
        try:
            with self._lock:
                try:
                    tool.disabled_rules = set(_QUIET_FOR_CASUAL) if tone.formality < 0.4 else set()
                except Exception:
                    pass
                matches = tool.check(text)
        except Exception as exc:
            logger.warning("LanguageTool check failed: %s", exc)
            return []

        out: List[Issue] = []
        for m in matches:
            start = int(_g(m, "offset", default=0))
            length = int(_g(m, "errorLength", "error_length", default=0))
            if length <= 0:
                continue
            end = start + length
            reps = _g(m, "replacements", default=[]) or []
            rule = str(_g(m, "ruleId", "rule_id", default=""))
            itype = str(_g(m, "ruleIssueType", "rule_issue_type", default="")).lower()
            cat_id = str(_g(m, "category", default="")).upper()
            category, type_, severity = "correctness", "grammar", "error"
            if itype == "misspelling" or cat_id == "TYPOS":
                type_ = "spelling"
            elif itype in ("typographical", "whitespace") or cat_id in ("PUNCTUATION", "TYPOGRAPHY"):
                type_, severity = "punctuation", "warning"
            elif itype in ("style", "register", "locale-violation") or cat_id in ("STYLE", "REDUNDANCY", "PLAIN_ENGLISH"):
                category, type_, severity = "clarity", "style", "suggestion"
            issues_replacement = str(reps[0]) if reps else None
            out.append(build_issue(start, end, text[start:end], issues_replacement, category, type_, severity,
                                   str(_g(m, "message", default="Possible issue.")), "languagetool",
                                   0.9 if category == "correctness" else 0.65, rule))
        return out
