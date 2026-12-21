"""Detects the structural patterns that survived humanisation in sample 2
(the ** ** flagged regions): antithesis, 'Just as... so too', aphoristic closers,
AI-favoured vocabulary, uniform sentence rhythm."""
from __future__ import annotations
import re
import statistics
from dataclasses import dataclass, field

PATTERNS: list[tuple[str, str, float]] = [
    ("far_from", r"\bfar from\b", 1.0),
    ("not_x_but_y", r"\b(?:is|are|was|were|does|do|did)(?: not|n't)\b[^.;:!?]{0,80}[;,:–]\s*(?:it|they|this|that|but|rather)\b", 1.0),
    ("not_only", r"\bnot only\b.{0,100}\b(?:but|also)\b", 0.8),
    ("just_as_so_too", r"\bjust as\b.{0,160}\bso (?:too|do|can|does|is)\b", 1.0),
    ("em_dash", r"—", 0.5),
    ("ai_vocab", r"\b(?:delve[sd]?|tapestry|testament|realm|pivotal|underscore[sd]?|intricate|foster(?:s|ed|ing)?|leverag\w+|resonate[sd]?|seamless\w*|navigat(?:e|es|ing) the|multifaceted|paramount|cutting-edge)\b", 0.7),
    ("stock_phrase", r"\b(?:it(?:'s| is) worth noting|in today(?:'s)?|at the end of the day|it(?:'s| is) important to (?:note|remember)|paves? the way|in the ever-evolving)\b", 1.0),
    ("participial_tail", r",\s+(?:highlighting|underscoring|demonstrating|emphasizing|showcasing|paving the way|thereby ensuring|further illustrating)\b[^.;:!?]{4,140}[.!?]$", 0.7),
    ("para_stock_opener", r"^(?:Moreover|Furthermore|Additionally|In conclusion|In summary),\s+", 0.6),
    ("aphorism", r"\b(?:is|are) not (?:a |an |the )?[^.]{0,50}\.\s+It(?:'s| is) [^.]{0,60}\.$", 1.0),
]
_COMPILED = [(k, re.compile(p, re.I | re.S), w) for k, p, w in PATTERNS]
_TRICOLON = re.compile(r"\b\w+(?: \w+){0,2}, \w+(?: \w+){0,2},? (?:and|or) \w+(?: \w+){0,2}\b", re.I)


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z‘“\"'])", text.strip())
    return [p for p in parts if p]


def normalise(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


@dataclass
class Tell:
    kind: str
    sentence: str
    weight: float


@dataclass
class ScanResult:
    tells: list[Tell] = field(default_factory=list)
    words: int = 0
    low_variance_paragraphs: list[str] = field(default_factory=list)

    @property
    def per_100_words(self) -> float:
        return 100 * sum(t.weight for t in self.tells) / max(self.words, 1)

    @property
    def flagged_sentences(self) -> list[str]:
        seen, out = set(), []
        for t in self.tells:
            if t.sentence not in seen:
                seen.add(t.sentence)
                out.append(t.sentence)
        return out


def scan(text: str) -> ScanResult:
    res = ScanResult(words=len(text.split()))
    paragraphs = [p for p in re.split(r"\n{2,}", text) if p.strip()]
    tricolons = 0
    for para in paragraphs:
        sents = split_sentences(para)
        for s in sents:
            for kind, rx, w in _COMPILED:
                if rx.search(s):
                    res.tells.append(Tell(kind, s, w))
            if _TRICOLON.search(s) and tricolons < 3:
                tricolons += 1
                res.tells.append(Tell("tricolon", s, 0.3))
        # punchy closer: short last sentence after long ones
        if len(sents) >= 3 and len(sents[-1].split()) <= 8 and \
                statistics.mean(len(x.split()) for x in sents[:-1]) >= 18:
            res.tells.append(Tell("punchy_closer", sents[-1], 0.4))
        # rhythm too even
        lens = [len(x.split()) for x in sents]
        if len(lens) >= 4 and statistics.mean(lens) > 0:
            cv = statistics.pstdev(lens) / statistics.mean(lens)
            if cv < 0.25:
                res.low_variance_paragraphs.append(para)
    return res
