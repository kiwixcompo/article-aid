"""Spans the checker must never rewrite: citations, numbers, URLs, code, user keywords."""
from __future__ import annotations

import re
from typing import Iterable, List, Optional, Tuple

Span = Tuple[int, int]

_PATTERNS = [
    # (Smith et al., 2020), (Smith & Jones, 2019; Lee, 2021)
    r"\((?:[^()]*?\bet al\.?[^()]*?|[A-Z][A-Za-z\-']+(?:\s*(?:&|and)\s*[A-Z][A-Za-z\-']+)?,?\s*\d{4}[a-z]?(?:[;,][^()]*)?)\)",
    r"\[\d+(?:\s*[,\u2013\-]\s*\d+)*\]",                 # [1], [1, 2], [3-5]
    r"https?://[^\s)]+|www\.[^\s)]+",                    # URLs
    r"[\w.+-]+@[\w-]+\.[\w.-]+",                         # emails
    r"`[^`\n]+`",                                        # inline code
    r"\bp\s*[<>=\u2264\u2265]\s*0?\.\d+",                # p-values
    r"\b\d[\d,]*(?:\.\d+)?%?",                           # numbers / percentages
]
_COMPILED = [re.compile(p) for p in _PATTERNS]


def find_protected_spans(text: str, keywords: Optional[Iterable[str]] = None) -> List[Span]:
    spans: List[Span] = []
    for rx in _COMPILED:
        spans.extend((m.start(), m.end()) for m in rx.finditer(text))
    for kw in keywords or []:
        kw = (kw or "").strip()
        if kw:
            spans.extend((m.start(), m.end()) for m in re.finditer(re.escape(kw), text, re.I))
    return _merge(spans)


def _merge(spans: List[Span]) -> List[Span]:
    if not spans:
        return []
    spans = sorted(spans)
    out = [spans[0]]
    for s, e in spans[1:]:
        if s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def violates_protection(start: int, end: int, replacement: Optional[str],
                        text: str, protected: List[Span]) -> bool:
    """An edit may overlap a protected span only if it keeps that span's text verbatim."""
    for ps, pe in protected:
        if ps >= end or pe <= start:
            continue
        if ps >= start and pe <= end and replacement is not None and text[ps:pe] in replacement:
            continue
        return True
    return False
