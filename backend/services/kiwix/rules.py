"""Deterministic transformation layer."""
from __future__ import annotations
import random
import re
from .config import HumanizerConfig
from . import lexicon as L


def match_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


def _words_to_int(s: str) -> int | None:
    parts = re.split(r"[-\s]+", s.lower().strip())
    total = 0
    for p in parts:
        if p in L.TENS:
            total += L.TENS[p]
        elif p in L.NUM_WORDS:
            total += L.NUM_WORDS[p]
        else:
            return None
    return total


_NUM = (r"(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
        r"|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)")
_UNITS = r"(?:minute|hour|day|week|month|year|percent|time|item|second)s?"


class RuleEngine:
    def __init__(self, cfg: HumanizerConfig):
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)

    # ---- public --------------------------------------------------------
    def apply(self, text: str) -> str:
        """Everything except connectors (those are applied once per document)."""
        t = text
        if self.cfg.strip_markdown:
            t = self.strip_markdown(t)
        t = t.replace("’", "'").replace("“", '"').replace("”", '"')
        if self.cfg.expand_contractions:
            t = self.expand_contractions(t)
        if self.cfg.british_english:
            t = self.british(t)
        t = self.flatten(t)
        if self.cfg.digits_for_numbers:
            t = self.numbers(t)
        t = self.punctuation(t)
        return t

    # ---- steps ---------------------------------------------------------
    @staticmethod
    def strip_markdown(t: str) -> str:
        t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
        t = re.sub(r"\*\*(.+?)\*\*", r"\1", t, flags=re.S)
        t = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", t)
        t = t.replace("**", "")
        return t

    @staticmethod
    def expand_contractions(t: str) -> str:
        pat = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(L.CONTRACTIONS, key=len, reverse=True)) + r")\b", re.I)
        return pat.sub(lambda m: match_case(m.group(0), L.CONTRACTIONS[m.group(0).lower()]), t)

    def british(self, t: str) -> str:
        # -our
        def _our_sub(m: re.Match) -> str:
            stem = m.group(1)
            ur = "UR" if stem.isupper() else "ur"
            return stem + ur + (m.group(2) or "")

        our = re.compile(r"\b(" + "|".join(L.OUR_STEMS) + r")r(s|ed|ing|able|ful|ite)?\b", re.I)
        t = our.sub(_our_sub, t)

        # -ize / -ization
        def ize(m: re.Match) -> str:
            w = m.group(0)
            if w.lower() in L.IZE_EXCEPTIONS:
                return w
            rep = "IS" if m.group(2).isupper() else ("Is" if m.group(2)[0].isupper() else "is")
            return re.sub(r"iz", lambda _: rep, w, count=1, flags=re.I) if m.group(2).lower() == "iz" else w

        t = re.sub(r"\b(\w{3,}?)(iz)(e|es|ed|ing|ation|ations|er|ers)\b", ize, t, flags=re.I)

        # direct swaps
        pat = re.compile(r"\b(" + "|".join(L.WORD_SWAPS) + r")\b", re.I)
        t = pat.sub(lambda m: match_case(m.group(0), L.WORD_SWAPS[m.group(0).lower()]), t)

        # while -> whilst (conjunction positions only)
        t = re.sub(r"(^|[.!?]\s+)While\b", r"\1Whilst", t, flags=re.M)
        t = re.sub(r",\s+while\b", ", whilst", t)
        t = re.sub(r"\bamong\b", lambda m: "amongst" if self.rng.random() < 0.5 else "among", t)
        return t

    @staticmethod
    def flatten(t: str) -> str:
        pat = re.compile(r"\b(" + "|".join(L.FLATTEN) + r")\b", re.I)
        return pat.sub(lambda m: match_case(m.group(0), L.FLATTEN[m.group(0).lower()]), t)

    @staticmethod
    def numbers(t: str) -> str:
        t = re.sub(r"\ba decade\b", "10 years", t, flags=re.I)

        def decades(m):
            n = _words_to_int(m.group(1))
            return f"{n * 10} years" if n is not None else m.group(0)

        t = re.sub(rf"\b({_NUM})\s+decades\b", decades, t, flags=re.I)

        def digits(m):
            n = _words_to_int(m.group(1))
            return str(n) if n is not None else m.group(0)

        return re.sub(rf"\b({_NUM})(?=[- ]{_UNITS}\b)", digits, t, flags=re.I)

    def punctuation(self, t: str) -> str:
        # em dash handling
        def dash(m):
            return " – " if self.rng.random() < self.cfg.endash_rate else ", "

        t = re.sub(r"\s*—\s*", dash, t)
        t = re.sub(r"\s+-\s+", " – ", t)
        # apostrophes inside words -> curly
        t = re.sub(r"(?<=\w)'(?=\w)", "’", t)
        t = re.sub(r"(?<=s)'(?=\s)", "’", t)  # plural possessive
        # double quotes -> curly single (British style)
        t = re.sub(r'"([^"\n]+)"', r"‘\1’", t)
        t = re.sub(r"(?<![\w’])'(?=\w)", "‘", t)
        t = t.replace("'", "’")
        t = re.sub(r"[ \t]{2,}", " ", t)
        return t.strip()

    # ---- document-level --------------------------------------------------
    def inject_connectors(self, paragraphs: list[str]) -> list[str]:
        out, last = [], None
        starters = tuple(c.rstrip(",").split()[0] for c in L.CONNECTORS) + (
            "However", "Furthermore", "Therefore", "Moreover", "Additionally", "Whilst", "Although", "And", "But", "Yet")
        for i, p in enumerate(paragraphs):
            first = p.split(" ", 1)[0].strip(",") if p else ""
            if (i == 0 or not p or len(p.split()) < 12 or first in starters
                    or first not in L.SAFE_LOWER_START or self.rng.random() > self.cfg.connector_rate):
                out.append(p)
                continue
            choices = [c for c in L.CONNECTORS if c != last]
            c = self.rng.choice(choices)
            last = c
            out.append(f"{c} {p[0].lower()}{p[1:]}")
        return out

    # ---- fallback sentence fixes (used when no LLM is available) ---------
    @staticmethod
    def defang(sentence: str) -> str:
        s = sentence
        m = re.match(r"^Far from (?:being )?(.+?),\s+(.+)$", s, flags=re.S)
        if m:
            return f"Rather than being {m.group(1)}, {m.group(2)}"
        m = re.match(r"^Just as (.+?),\s+so too (.+)$", s, flags=re.S)
        if m:
            a = m.group(1)
            return f"{a[0].upper()}{a[1:]}. In the same way, {m.group(2)}"
        return s
