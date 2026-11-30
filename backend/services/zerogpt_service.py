"""
services/zerogpt_service.py — ZeroGPT client for AI-detection scoring.

Key contract: every result carries `ok`. When ok is False the score is
UNKNOWN (None), never 0. Callers must treat that as "unverified".

Set ZEROGPT_API_KEY to use the official paid API (recommended). Without it the
client falls back to the unofficial web endpoint, which can break without notice.
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx

ZEROGPT_ENDPOINT = "https://api.zerogpt.com/api/detect/detectText"

_BASE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
}


def _headers() -> dict[str, str]:
    h = dict(_BASE_HEADERS)
    key = os.getenv("ZEROGPT_API_KEY", "").strip()
    if key:
        h["ApiKey"] = key
    else:
        h["Origin"] = "https://www.zerogpt.com"
        h["Referer"] = "https://www.zerogpt.com/"
    return h


def sanitize_text_for_detector(text: str) -> str:
    """
    Produce the *detector view* of a text. Use ONLY for text sent to the detector,
    never for text returned to the user (it flattens quotes, dashes and line breaks).
    """
    if not text:
        return ""
    s = re.sub(r"[\u00A0\u200B-\u200D\u202F\uFEFF\u2009\u200A\u3000]", " ", text)
    s = re.sub(r"[\u2010\u2011\u2012]", "-", s)
    s = re.sub(r"[\u2018\u2019\u201A\u201B]", "'", s)
    s = re.sub(r"[\u201C\u201D\u201E\u201F]", '"', s)
    s = re.sub(r"[ \t]+", " ", s)
    paragraphs = [p.strip() for p in s.split("\n") if p.strip()]
    return "\n\n".join(paragraphs).strip()


def check_zerogpt(text: str) -> dict[str, Any]:
    """
    Returns a dict with:
      ok: bool                      True only if a real score was obtained
      fake_percentage / ai_percentage: float | None
      feedback: str
      ai_words, text_words: int
      flagged_sentences: list[str]
      error: str (when ok is False)
    """
    clean = sanitize_text_for_detector(text)
    base: dict[str, Any] = {
        "ok": False,
        "fake_percentage": None,
        "ai_percentage": None,
        "ai_words": 0,
        "text_words": len(clean.split()),
        "flagged_sentences": [],
    }
    if not clean:
        return {**base, "ok": True, "fake_percentage": 0.0, "ai_percentage": 0.0, "feedback": "Empty text"}

    try:
        with httpx.Client(headers=_headers(), timeout=20) as client:
            resp = client.post(ZEROGPT_ENDPOINT, json={"input_text": clean})
        if resp.status_code != 200:
            return {**base, "error": f"HTTP {resp.status_code}", "feedback": "Detector unavailable"}

        payload = resp.json()
        data = payload.get("data") or {}
        if "fakePercentage" not in data:
            return {**base, "error": "Unexpected response shape", "feedback": "Detector unavailable"}

        pct = float(data["fakePercentage"])
        flagged = data.get("h") or data.get("sentences") or []
        return {
            "ok": True,
            "fake_percentage": pct,
            "ai_percentage": pct,
            "feedback": data.get("feedback") or ("Human Written" if pct < 20 else "AI/GPT Generated"),
            "ai_words": int(data.get("aiWords", 0) or 0),
            "text_words": int(data.get("textWords", base["text_words"]) or base["text_words"]),
            "flagged_sentences": [s for s in flagged if isinstance(s, str) and s.strip()],
        }
    except Exception as exc:  # network, JSON, cast errors
        return {**base, "error": str(exc), "feedback": "Detector unreachable"}
