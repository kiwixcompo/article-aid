"""Sentence splitting, readability, and small string helpers (no heavy deps)."""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

# Abbreviations whose trailing period never ends a sentence.
ABBREV = {
    "e.g", "i.e", "al", "vs", "cf", "fig", "figs", "eq", "eqs", "no", "dr", "mr", "mrs", "ms",
    "prof", "inc", "ltd", "jr", "sr", "st", "approx", "vol", "pp", "sec", "ref", "ca",
}
# Only non-terminal when the next word is lowercase.
SOFT_ABBREV = {"etc"}

_BOUNDARY = re.compile(r"([.!?]+[\"')\]]*)(\s+)")


def ends_with_abbrev(text: str, dot_idx: int, soft: bool = False) -> bool:
    """True if the '.' at dot_idx terminates an abbreviation or a single-letter initial."""
    m = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)$", text[max(0, dot_idx - 30):dot_idx])
    if not m:
        return False
    tok = m.group(1).lower()
    return tok in ABBREV or len(tok) == 1 or (soft and tok in SOFT_ABBREV)


def _split_line(line: str, offset: int) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    start = 0

    def push(s: int, e: int) -> None:
        seg = line[s:e]
        if not seg.strip():
            return
        lead = len(seg) - len(seg.lstrip())
        out.append((offset + s + lead, offset + s + len(seg.rstrip())))

    for m in _BOUNDARY.finditer(line):
        punct = m.group(1)
        nxt = line[m.end():m.end() + 1]
        if punct[0] == "." and punct.rstrip("\"')]") == ".":
            if ends_with_abbrev(line, m.start(1)):
                continue
            if nxt.islower():
                continue
        push(start, m.end(1))
        start = m.end()
    push(start, len(line))
    return out


def split_sentences(text: str) -> List[Tuple[int, int]]:
    """Return [(start, end)] character spans of sentences. Newlines always break sentences."""
    spans: List[Tuple[int, int]] = []
    pos = 0
    for line in text.split("\n"):
        if line.strip():
            spans.extend(_split_line(line, pos))
        pos += len(line) + 1
    return spans


_WORD_RE = re.compile(r"[A-Za-z0-9][\w'\u2019\-]*")


def words_of(text: str) -> List[str]:
    return _WORD_RE.findall(text)


def count_words(text: str) -> int:
    return len(words_of(text))


def syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def readability(text: str) -> dict:
    words = words_of(text)
    sents = split_sentences(text)
    n_w, n_s = len(words), max(len(sents), 1)
    if n_w == 0:
        return {"words": 0, "sentences": 0, "fleschReadingEase": None, "fleschKincaidGrade": None,
                "avgSentenceLength": 0.0, "avgWordLength": 0.0}
    syl = sum(syllables(w) for w in words)
    wps, spw = n_w / n_s, syl / n_w
    return {
        "words": n_w,
        "sentences": len(sents),
        "fleschReadingEase": round(206.835 - 1.015 * wps - 84.6 * spw, 1),
        "fleschKincaidGrade": round(0.39 * wps + 11.8 * spw - 15.59, 1),
        "avgSentenceLength": round(wps, 1),
        "avgWordLength": round(sum(len(w) for w in words) / n_w, 2),
    }


def match_case(src: str, repl: str) -> str:
    """Give `repl` the capitalisation pattern of `src`."""
    if not src or not repl:
        return repl
    if len(src) > 1 and src.isupper():
        return repl.upper()
    if src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl


def trim_edit(orig: str, repl: str) -> Optional[Tuple[int, str, str]]:
    """Shrink an edit to its minimal differing word span.

    Returns (offset_into_orig, new_orig, new_repl), or None if nothing changes.
    Models like to return whole phrases; users want to see just the changed words.
    """
    ow = list(re.finditer(r"\S+", orig))
    rw = list(re.finditer(r"\S+", repl))
    if [m.group() for m in ow] == [m.group() for m in rw]:
        return None
    if not ow:
        return (0, orig, repl)
    p = 0
    while p < len(ow) and p < len(rw) and ow[p].group() == rw[p].group():
        p += 1
    s = 0
    while s < len(ow) - p and s < len(rw) - p and ow[-1 - s].group() == rw[-1 - s].group():
        s += 1
    if p + s >= len(ow):               # pure insertion: keep one anchor word
        if p > 0:
            p -= 1
        elif s > 0:
            s -= 1
    o_start, o_end = ow[p].start(), ow[len(ow) - s - 1].end()
    if len(rw) - s - 1 >= p:
        new_repl = repl[rw[p].start():rw[len(rw) - s - 1].end()]
    else:
        new_repl = ""
    if new_repl == "" and o_start > 0 and orig[o_start - 1] == " ":
        o_start -= 1                   # swallow the gap left by a deletion
    new_orig = orig[o_start:o_end]
    if new_orig == new_repl:
        return None
    return (o_start, new_orig, new_repl)
