"""Shared data model for grammar issues."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, asdict
from typing import Optional

CATEGORIES = ("correctness", "clarity", "engagement", "delivery")
SEVERITIES = ("error", "warning", "suggestion")


def make_issue_id(start: int, end: int, original: str, replacement: Optional[str], rule: str) -> str:
    raw = f"{start}:{end}:{original}:{replacement}:{rule}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


@dataclass
class Issue:
    """A single suggestion anchored to [start, end) in the ORIGINAL text.

    replacement=None means "advice only": there is no safe mechanical fix.
    """
    id: str
    start: int
    end: int
    original: str
    replacement: Optional[str]
    category: str          # correctness | clarity | engagement | delivery
    type: str              # spelling | grammar | punctuation | wordiness | tone ...
    severity: str          # error | warning | suggestion
    message: str
    source: str            # rules | languagetool | llm
    confidence: float = 0.8
    rule_id: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["confidence"] = round(float(d["confidence"]), 2)
        return d


def build_issue(start, end, original, replacement, category, type_, severity, message,
                source, confidence=0.8, rule_id="") -> Issue:
    if category not in CATEGORIES:
        category = "correctness"
    if severity not in SEVERITIES:
        severity = "suggestion"
    return Issue(
        id=make_issue_id(start, end, original, replacement, rule_id or type_),
        start=start, end=end, original=original, replacement=replacement,
        category=category, type=type_, severity=severity, message=message,
        source=source, confidence=confidence, rule_id=rule_id,
    )
