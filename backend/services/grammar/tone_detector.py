"""Lightweight, deterministic tone profiler.

Scores text on three axes (formality, confidence, warmth), names the closest preset, and
measures how well the text matches the user's TARGET tone. Heuristic by design: transparent,
instant and testable. It is a guide, not a ground truth.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List

from .text_utils import count_words, readability, split_sentences, words_of
from .tones import TONES, ToneProfile

_FORMAL = {"therefore", "consequently", "thus", "hence", "whereas", "moreover", "nevertheless", "notwithstanding",
           "regarding", "pursuant", "herein", "furthermore", "accordingly", "subsequently", "utilize", "demonstrate",
           "indicate", "constitute", "methodology", "significant", "analysis", "examine", "hypothesis"}
_INFORMAL = {"gonna", "wanna", "gotta", "kinda", "sorta", "yeah", "yep", "nope", "dunno", "stuff", "things", "guys",
             "cool", "awesome", "super", "totally", "basically", "literally", "pretty", "lots", "kids", "okay", "ok",
             "btw", "lol", "hey", "hi"}
_HEDGES = {"maybe", "perhaps", "probably", "possibly", "somewhat", "might", "guess", "think", "seems", "sort", "kind",
           "just", "apparently", "likely", "unsure"}
_BOOST = {"definitely", "certainly", "clearly", "always", "never", "must", "will", "absolutely", "undoubtedly",
          "ensure", "guarantee", "proven", "strongly", "decisive"}
_WARM = {"thanks", "thank", "please", "appreciate", "happy", "glad", "great", "love", "welcome", "hope", "wonderful",
         "excited", "enjoy", "sorry", "cheers", "delighted", "grateful"}
_CONTR_RE = re.compile(r"\b\w+['\u2019](?:t|s|re|ve|ll|d|m)\b", re.I)
_FIRST = {"i", "me", "my", "mine", "we", "our", "us"}
_SECOND = {"you", "your", "yours"}


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def profile(text: str) -> Dict[str, float]:
    words = [w.lower() for w in words_of(text)]
    n = max(len(words), 1)
    per100 = lambda c: c * 100.0 / n
    sents = max(len(split_sentences(text)), 1)

    contr = per100(len(_CONTR_RE.findall(text)))
    informal = per100(sum(w in _INFORMAL for w in words))
    formal = per100(sum(w in _FORMAL for w in words))
    hedge = per100(sum(w in _HEDGES for w in words))
    boost = per100(sum(w in _BOOST for w in words))
    warm = per100(sum(w in _WARM for w in words))
    second = per100(sum(w in _SECOND for w in words))
    first = per100(sum(w in _FIRST for w in words))
    excl = text.count("!") / sents
    avg_wl = sum(len(w) for w in words) / n
    avg_sl = n / sents

    f = 0.5 + (avg_wl - 4.6) * 0.35
    f -= min(0.3, 0.06 * contr) + min(0.3, 0.08 * informal) + min(0.2, 0.15 * excl) + min(0.15, 0.05 * second)
    f += min(0.2, 0.05 * formal) + _clamp((avg_sl - 17) / 100, -0.15, 0.15)
    c = 0.6 + 0.05 * boost - 0.07 * hedge
    w = 0.3 + 0.08 * warm + 0.1 * excl + 0.03 * second + 0.015 * first
    return {"formality": round(_clamp(f), 2), "confidence": round(_clamp(c), 2), "warmth": round(_clamp(w), 2)}


_AXIS_W = {"formality": 2.0, "confidence": 1.0, "warmth": 1.0}


def _distance(a: Dict[str, float], b: Dict[str, float]) -> float:
    tot = sum(_AXIS_W.values())
    return math.sqrt(sum(_AXIS_W[k] * (a[k] - b[k]) ** 2 for k in _AXIS_W) / tot)


def _target_vec(t: ToneProfile) -> Dict[str, float]:
    return {"formality": t.formality, "confidence": t.confidence, "warmth": t.warmth}


def analyze_tone(text: str, target: ToneProfile) -> dict:
    n = count_words(text)
    scores = profile(text)
    tvec = _target_vec(target)
    detected = min(TONES.values(), key=lambda t: _distance(scores, _target_vec(t)))
    match = int(round(100 * _clamp(1 - _distance(scores, tvec) / 0.5)))
    reliable = n >= 25

    msgs: List[str] = []
    if not reliable:
        msgs.append("Add more text (25+ words) for a reliable tone reading.")
    else:
        d = scores["formality"] - target.formality
        if d > 0.2:
            msgs.append(f"Reads more formal than the {target.label} target; use simpler words or contractions.")
        elif d < -0.2:
            msgs.append(f"Reads more casual than the {target.label} target; avoid slang and contractions.")
        d = scores["confidence"] - target.confidence
        if d < -0.2:
            msgs.append("Sounds hesitant; remove hedges and state points directly.")
        elif d > 0.25:
            msgs.append("Sounds more assertive than the target; soften absolutes if needed.")
        d = scores["warmth"] - target.warmth
        if d < -0.25:
            msgs.append("Sounds more distant than the target; address the reader and add courtesy.")
        elif d > 0.25:
            msgs.append("Sounds warmer than the target; trim exclamations and personal asides.")
        rd = readability(text)
        fre = rd["fleschReadingEase"]
        lo, hi = target.fre_range
        if fre is not None and fre < lo - 10:
            msgs.append(f"Hard to read (Flesch {fre}); target is {lo}-{hi}. Shorten sentences.")
        elif fre is not None and fre > hi + 10:
            msgs.append(f"Simpler than the target reading level (Flesch {fre}; target {lo}-{hi}).")
        if not msgs:
            msgs.append(f"The text fits a {target.label} tone well.")

    return {"target": target.id, "targetLabel": target.label, "detected": detected.id,
            "detectedLabel": detected.label, "scores": scores, "targetScores": tvec,
            "match": match if reliable else None, "reliable": reliable, "messages": msgs}
