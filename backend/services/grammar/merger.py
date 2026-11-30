"""Merge issues from several engines: drop protected edits, dedupe, resolve overlaps, apply fixes."""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from .models import Issue
from .protected import Span, violates_protection

CAT_W = {"correctness": 1.0, "clarity": 0.7, "delivery": 0.6, "engagement": 0.5}
SRC_W = {"rules": 1.0, "languagetool": 0.95, "llm": 0.8}


def priority(i: Issue) -> float:
    return (CAT_W.get(i.category, 0.5) * 0.5 + SRC_W.get(i.source, 0.7) * 0.3
            + i.confidence * 0.2 + (0.1 if i.severity == "error" else 0.0))


def _overlap(a: Issue, b: Issue) -> bool:
    return a.start < b.end and b.start < a.end


def merge_issues(issues: List[Issue], text: str, protected: List[Span]) -> List[Issue]:
    # 1. discard edits that would damage citations / numbers / keywords
    ok = [i for i in issues
          if 0 <= i.start < i.end <= len(text)
          and text[i.start:i.end] == i.original
          and not violates_protection(i.start, i.end, i.replacement, text, protected)]

    # 2. agreement boost: identical edit from several engines is more trustworthy
    groups: Dict[Tuple[int, int, Optional[str]], List[Issue]] = defaultdict(list)
    for i in ok:
        groups[(i.start, i.end, i.replacement)].append(i)
    uniq: List[Issue] = []
    for grp in groups.values():
        best = max(grp, key=priority)
        if len({g.source for g in grp}) > 1:
            best.confidence = min(0.99, best.confidence + 0.1)
        uniq.append(best)

    # 3. greedy non-overlapping selection by priority
    kept: List[Issue] = []
    for i in sorted(uniq, key=lambda x: (-priority(x), x.start)):
        if not any(_overlap(i, k) for k in kept):
            kept.append(i)
    return sorted(kept, key=lambda x: (x.start, x.end))


def apply_issues(text: str, issues: List[Issue]) -> Tuple[str, List[str], List[str]]:
    """Apply fixable issues right-to-left. Returns (new_text, applied_ids, skipped_ids).
    An issue is skipped if its replacement is None, the text under it changed, or it overlaps one already applied."""
    applied, skipped = [], []
    last_start = len(text) + 1
    out = text
    for i in sorted(issues, key=lambda x: (x.start, x.end), reverse=True):
        if i.replacement is None or text[i.start:i.end] != i.original or i.end > last_start:
            skipped.append(i.id)
            continue
        out = out[:i.start] + i.replacement + out[i.end:]
        last_start = i.start
        applied.append(i.id)
    return out, applied, skipped
