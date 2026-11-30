"""LLM edit proposer, constrained so it cannot hallucinate edits.

The model returns {sentence number, exact original substring, replacement, ...}. Every edit is
re-grounded against the real text (substring must exist, numbers must survive, edit is trimmed to
its minimal word span). Anything that fails grounding is silently dropped.
This mirrors the "tag, don't rewrite" idea from GECToR: we only ever apply localized edits.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import CATEGORIES, SEVERITIES, Issue, build_issue
from .text_utils import count_words, trim_edit
from .tones import ToneProfile

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a meticulous copy editor. You receive numbered sentences and return ONLY a JSON object:
{"issues":[{"s":<sentence number>,"original":"<exact substring copied from that sentence>","replacement":"<corrected text>","category":"correctness|clarity|engagement|delivery","type":"<grammar|spelling|punctuation|word choice|wordiness|tone|...>","severity":"error|warning|suggestion","explanation":"<one short sentence>"}]}

RULES
- "original" must be copied EXACTLY from the sentence and be as SHORT as possible (a word or short phrase), never the whole sentence unless unavoidable.
- correctness = definite errors (grammar, spelling, punctuation, agreement, tense, missing/extra words). Report all of them.
- clarity = wordiness, ambiguity, awkward phrasing. engagement = vague or repetitive word choice. delivery = mismatch with the requested tone. Report these only when clearly beneficial, at most 2 per sentence.
- NEVER change citations, numbers, statistics, p-values, URLs, code, proper nouns, quoted speech, or technical terms.
- Do not rewrite valid stylistic choices. Do not change meaning. Do not add new facts.
- If a sentence is fine, omit it. If nothing is wrong return {"issues":[]}.
- Output JSON only: no markdown, no commentary."""

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def build_prompt(numbered: List[Tuple[int, str]], tone: ToneProfile) -> str:
    body = "\n".join(f"[{i}] {s}" for i, s in numbered)
    return (f"{SYSTEM_PROMPT}\n\nTARGET TONE: {tone.label}. {tone.llm_guidance}\n\n"
            f"SENTENCES:\n{body}\n\nJSON:")


def parse_llm_json(raw: str) -> List[Dict[str, Any]]:
    s = (raw or "").strip()
    s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s).strip()
    data = None
    for candidate in (s, s[s.find("{"):s.rfind("}") + 1] if "{" in s else "",
                      s[s.find("["):s.rfind("]") + 1] if "[" in s else ""):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
            break
        except Exception:
            continue
    if isinstance(data, dict):
        data = data.get("issues", [])
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def ground_edits(raw_edits: List[Dict[str, Any]], sentences: Dict[int, Tuple[int, str]]) -> List[Issue]:
    """sentences: {number: (absolute_start, sentence_text)}."""
    out: List[Issue] = []
    for e in raw_edits:
        try:
            s = int(e.get("s"))
            orig = str(e.get("original", ""))
            repl = str(e.get("replacement", ""))
        except (TypeError, ValueError):
            continue
        if s not in sentences or not orig.strip() or orig == repl or len(orig) > 240:
            continue
        s_start, s_text = sentences[s]
        occ = e.get("occurrence", 0)
        idx = -1
        for _ in range(int(occ) + 1 if isinstance(occ, int) and occ >= 0 else 1):
            idx = s_text.find(orig, idx + 1)
            if idx == -1:
                break
        if idx == -1:
            continue                                         # hallucinated span
        if sorted(_NUM_RE.findall(orig)) != sorted(_NUM_RE.findall(repl)):
            continue                                         # numbers must be untouched
        if abs(len(repl) - len(orig)) > max(40, 2 * len(orig)):
            continue                                         # not a local edit
        trimmed = trim_edit(orig, repl)
        if trimmed is None:
            continue
        shift, new_orig, new_repl = trimmed
        category = str(e.get("category", "correctness")).lower()
        category = category if category in CATEGORIES else "correctness"
        severity = str(e.get("severity", "suggestion")).lower()
        severity = severity if severity in SEVERITIES else "suggestion"
        if category == "correctness" and severity == "suggestion":
            severity = "warning"
        start = s_start + idx + shift
        out.append(build_issue(start, start + len(new_orig), new_orig, new_repl, category,
                               str(e.get("type", "grammar"))[:40], severity,
                               str(e.get("explanation", "Suggested improvement."))[:300], "llm",
                               0.8 if category == "correctness" else 0.6, "llm"))
    return out


class LLMChecker:
    """generate_fn(prompt, temperature) -> str. Injected so tests need no network."""

    def __init__(self, generate_fn: Callable[[str, float], str],
                 max_chunk_words: int = 220, max_chunks: int = 10):
        self.generate_fn = generate_fn
        self.max_chunk_words = max_chunk_words
        self.max_chunks = max_chunks

    def _chunks(self, sents: List[Tuple[int, int, str]]) -> List[List[int]]:
        chunks, cur, words = [], [], 0
        for i, (_, _, t) in enumerate(sents):
            n = count_words(t)
            if cur and words + n > self.max_chunk_words:
                chunks.append(cur)
                cur, words = [], 0
            cur.append(i)
            words += n
        if cur:
            chunks.append(cur)
        return chunks

    def check(self, text: str, sentence_spans: List[Tuple[int, int]],
              tone: ToneProfile) -> Tuple[List[Issue], Dict[str, Any]]:
        sents = [(s, e, text[s:e]) for s, e in sentence_spans]
        chunks = self._chunks(sents)
        meta: Dict[str, Any] = {"chunks": len(chunks), "skippedChunks": 0, "errors": []}
        if len(chunks) > self.max_chunks:
            meta["skippedChunks"] = len(chunks) - self.max_chunks
            chunks = chunks[: self.max_chunks]
        issues: List[Issue] = []
        for chunk in chunks:
            numbered = [(i, sents[i][2]) for i in chunk]
            lookup = {i: (sents[i][0], sents[i][2]) for i in chunk}
            try:
                raw = self.generate_fn(build_prompt(numbered, tone), 0.1)
                issues.extend(ground_edits(parse_llm_json(raw), lookup))
            except Exception as exc:
                logger.warning("LLM grammar chunk failed: %s", exc)
                meta["errors"].append(str(exc)[:200])
        return issues, meta
