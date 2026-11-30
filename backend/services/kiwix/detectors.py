"""Optional hook for a real AI detector (ZeroGPT, GPTZero, Originality, Copyleaks, your own).
Implement `check` so it returns an overall score 0..1 (or None if unreachable) and the sentences it flags."""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Protocol


@dataclass
class DetectorResult:
    score: Optional[float]
    flagged_sentences: list[str] = field(default_factory=list)
    ok: bool = True
    raw: Optional[Dict[str, Any]] = None


class Detector(Protocol):
    def check(self, text: str) -> DetectorResult: ...


class HttpDetector:
    """Generic adapter: supply the request function and a parser for the vendor response."""
    def __init__(self, call: Callable[[str], dict], parse: Callable[[dict], DetectorResult]):
        self.call, self.parse = call, parse

    def check(self, text: str) -> DetectorResult:
        return self.parse(self.call(text))


class ZeroGPTDetector:
    """Adapter wrapping ArticleAid's live ZeroGPT detector service."""

    def __init__(
        self,
        check_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
        throttle_sec: float = 1.0,
    ):
        self.check_fn = check_fn
        self.throttle_sec = throttle_sec
        self._calls = 0
        self.last_report: Optional[Dict[str, Any]] = None
        self.last_checked_text: Optional[str] = None

    def check(self, text: str) -> DetectorResult:
        if self._calls > 0 and self.throttle_sec > 0:
            time.sleep(self.throttle_sec)
        self._calls += 1

        if self.check_fn is None:
            from services.zerogpt_service import check_zerogpt
            fn = check_zerogpt
        else:
            fn = self.check_fn

        try:
            report = fn(text)
        except Exception as exc:
            report = {
                "ok": False,
                "fake_percentage": None,
                "ai_percentage": None,
                "feedback": "Detector unreachable",
                "error": str(exc),
                "flagged_sentences": [],
            }

        self.last_report = report
        self.last_checked_text = text

        if not report.get("ok", False):
            return DetectorResult(score=None, flagged_sentences=[], ok=False, raw=report)

        pct = report.get("fake_percentage")
        if pct is None:
            pct = report.get("ai_percentage")
        if pct is None:
            return DetectorResult(score=None, flagged_sentences=[], ok=False, raw=report)

        flagged = [s for s in (report.get("flagged_sentences") or []) if isinstance(s, str) and s.strip()]
        return DetectorResult(
            score=float(pct) / 100.0,
            flagged_sentences=flagged,
            ok=True,
            raw=report,
        )
