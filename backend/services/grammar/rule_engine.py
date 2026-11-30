"""Deterministic, dependency-free rule engine (fast path, runs on every keystroke).

Grammarly's published architecture pairs ML models with hand-written syntax rules;
this is the rules half. Rules are tone-aware: a contraction is an error in 'academic'
and perfectly fine in 'friendly'.
"""
from __future__ import annotations

import re
from typing import List

from .models import Issue, build_issue
from .text_utils import ends_with_abbrev, match_case, split_sentences, count_words
from .tones import ToneProfile

SRC = "rules"

# --- unambiguous misspellings / confusions (correctness) --------------------
CONFUSIONS = [
    (r"\balot\b", "a lot", "'alot' is not a word."),
    (r"\bteh\b", "the", "Misspelling of 'the'."),
    (r"\brecieve(d|s)?\b", None, "Misspelling: 'receive' (i before e except after c)."),
    (r"\bdefinately\b", "definitely", "Common misspelling of 'definitely'."),
    (r"\bseperate(d|ly)?\b", None, "Misspelling: 'separate'."),
    (r"\boccured\b", "occurred", "Misspelling: 'occurred' has two r's."),
    (r"\boccurence(s)?\b", None, "Misspelling: 'occurrence'."),
    (r"\buntill\b", "until", "'until' has one 'l' at the end."),
    (r"\bwich\b", "which", "Misspelling of 'which'."),
    (r"\baccomodat(e|ed|es|ing|ion)\b", None, "Misspelling: 'accommodate' has two c's and two m's."),
    (r"\bacheive(d|s|ment)?\b", None, "Misspelling: 'achieve' (i before e)."),
    (r"\bbeleive(d|s)?\b", None, "Misspelling: 'believe'."),
    (r"\benviroment(s)?\b", None, "Misspelling: 'environment'."),
    (r"\bgoverment(s)?\b", None, "Misspelling: 'government'."),
    (r"\bindependant\b", "independent", "Misspelling: 'independent'."),
    (r"\bneccessary\b", "necessary", "Misspelling: 'necessary' has one c and two s's."),
    (r"\bpublically\b", "publicly", "Misspelling: 'publicly'."),
    (r"\bthier\b", "their", "Misspelling of 'their'."),
    (r"\btommorow\b", "tomorrow", "Misspelling of 'tomorrow'."),
    (r"\bwierd\b", "weird", "Misspelling of 'weird'."),
    (r"\b(could|should|would|must|might) of\b", "HAVE", "Use 'have', not 'of', after a modal verb."),
    (r"\bfor all intensive purposes\b", "for all intents and purposes", "The idiom is 'for all intents and purposes'."),
    (r"\bin regards to\b", "in regard to", "Use 'in regard to' (or 'regarding')."),
    (r"\byour welcome\b", "you're welcome", "'You're' (you are) is needed here."),
    (r"\bit's own\b", "its own", "Possessive 'its' has no apostrophe."),
    (r"\btheir is\b", "there is", "'There' introduces existence; 'their' is possessive."),
    (r"\birregardless\b", "regardless", "'Irregardless' is nonstandard; use 'regardless'."),
]
_SUFFIX_FIX = {
    "recieve": "receive", "seperate": "separate", "occurence": "occurrence", "accomodat": "accommodat",
    "acheive": "achieve", "beleive": "believe", "enviroment": "environment", "goverment": "government",
}

CONTRACTIONS = {
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "can't": "cannot", "won't": "will not",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not", "hasn't": "has not",
    "haven't": "have not", "hadn't": "had not", "wouldn't": "would not", "shouldn't": "should not",
    "couldn't": "could not", "i'm": "I am", "we're": "we are", "they're": "they are", "you're": "you are",
    "i've": "I have", "we've": "we have", "they've": "they have", "you've": "you have", "i'll": "I will",
    "we'll": "we will", "they'll": "they will", "you'll": "you will", "let's": "let us",
}
_NO_APOS = {
    "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "isnt": "isn't", "arent": "aren't",
    "wasnt": "wasn't", "werent": "weren't", "havent": "haven't", "hasnt": "hasn't",
    "hadnt": "hadn't", "couldnt": "couldn't", "shouldnt": "shouldn't", "wouldnt": "wouldn't", "cant": "can't",
}
_NO_APOS_RE = re.compile(r"\b(" + "|".join(_NO_APOS) + r")\b", re.I)
_CONTR_RE = re.compile(
    r"\b(" + "|".join(re.escape(k).replace("'", "['\u2019]") for k in CONTRACTIONS) + r")\b", re.I)

INFORMAL = [
    (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"), (r"\bgotta\b", "have to"),
    (r"\bkinda\b", "somewhat"), (r"\bsorta\b", "somewhat"), (r"\bdunno\b", "do not know"),
    (r"\blots of\b", "many"), (r"\ba lot of\b", "many"), (r"\bkids\b", "children"),
    (r"\byeah\b", "yes"), (r"\bnope\b", "no"), (r"\byep\b", "yes"),
]

WORDY = [
    (r"\bin order to\b", "to"), (r"\bdue to the fact that\b", "because"),
    (r"\bat this point in time\b", "now"), (r"\bat the present time\b", "currently"),
    (r"\bin the event that\b", "if"), (r"\bfor the purpose of\b", "for"),
    (r"\bhas the ability to\b", "can"), (r"\bis able to\b", "can"), (r"\bare able to\b", "can"),
    (r"\ba large number of\b", "many"), (r"\bthe vast majority of\b", "most"),
    (r"\bin spite of the fact that\b", "although"), (r"\bwith regard to\b", "regarding"),
    (r"\bprior to\b", "before"), (r"\bsubsequent to\b", "after"),
    (r"\bin close proximity to\b", "near"), (r"\bon a daily basis\b", "daily"),
    (r"\bin the near future\b", "soon"),
]

HEDGE_RE = re.compile(
    r"\b(I think|I guess|I feel like|I believe|sort of|kind of|a little bit|maybe|perhaps|might be able to|just)\b", re.I)
PASSIVE_RE = re.compile(
    r"\b(is|are|was|were|be|been|being)\s+(\w{3,}ed|written|taken|given|shown|seen|made|done|chosen|"
    r"driven|broken|spoken|known|found|built|held|used)\s+by\b", re.I)

_CONS_U = ("use", "usu", "uti", "ute", "uto", "ubi", "uku", "unic", "unif", "unit", "uniq", "univ",
           "union", "unis", "unil", "unan", "eu", "ewe", "one", "once")
_VOWEL_H = ("hour", "honest", "honor", "honour", "heir")


def _vowel_sound(word: str) -> bool:
    w = word.lower()
    if w.startswith(_VOWEL_H):
        return True
    if w.startswith(_CONS_U):
        return False
    return w[0] in "aeiou"


class RuleEngine:
    def check(self, text: str, tone: ToneProfile) -> List[Issue]:
        issues: List[Issue] = []
        for fn in (self._repeated_words, self._spacing, self._punctuation, self._a_an, self._capitalization,
                   self._confusions):
            issues.extend(fn(text))
        issues.extend(self._missing_apostrophe(text, tone))
        if not tone.allow_contractions:
            issues.extend(self._contractions(text))
        if not tone.allow_exclamations:
            issues.extend(self._exclamations(text))
        if tone.flag_informal:
            issues.extend(self._table(text, INFORMAL, "delivery", "word choice", "informal",
                                      "Informal wording; consider '{r}' for a {t} tone.", tone, 0.6))
        if tone.flag_wordiness:
            issues.extend(self._table(text, WORDY, "clarity", "wordiness", "wordy",
                                      "Wordy phrase; '{r}' says the same thing.", tone, 0.8))
        if tone.flag_hedging:
            issues.extend(self._hedging(text, tone))
        if tone.flag_passive:
            issues.extend(self._passive(text))
        issues.extend(self._long_sentences(text, tone))
        return issues

    # ---- correctness -----------------------------------------------------
    def _repeated_words(self, text):
        for m in re.finditer(r"\b([A-Za-z]+)([ \t]+)\1\b", text, re.I):
            if m.group(1).lower() in {"had", "that"}:
                continue
            yield build_issue(m.start(), m.end(), m.group(), m.group(1), "correctness", "repeated word",
                              "error", f"Repeated word: '{m.group(1)}'.", SRC, 0.95, "repeated_word")

    def _spacing(self, text):
        for m in re.finditer(r"(?<=\S)( {2,})(?=\S)", text):
            yield build_issue(m.start(), m.end(), m.group(), " ", "correctness", "spacing", "warning",
                              "Extra spaces.", SRC, 0.95, "multi_space")
        for m in re.finditer(r"(?<=[A-Za-z0-9)\]\"'])( +)([,;:!?]|\.(?!\.))(?=\s|$)", text):
            yield build_issue(m.start(), m.end(), m.group(), m.group(2), "correctness", "punctuation",
                              "warning", "Remove the space before the punctuation mark.", SRC, 0.9, "space_before_punct")

    def _punctuation(self, text):
        for m in re.finditer(r"(?<=[A-Za-z]),(?=[A-Za-z])|(?<=[a-z]{2});(?=[A-Za-z])", text):
            yield build_issue(m.start(), m.end(), m.group(), m.group() + " ", "correctness", "punctuation",
                              "warning", "Add a space after the punctuation mark.", SRC, 0.85, "missing_space_after")
        for m in re.finditer(r"(?<=[a-z]{2})\.(?=[A-Z][a-z]{2,})", text):
            yield build_issue(m.start(), m.end(), ".", ". ", "correctness", "punctuation", "warning",
                              "Add a space after the full stop.", SRC, 0.75, "missing_space_after_period")
        for m in re.finditer(r",{2,}", text):
            yield build_issue(m.start(), m.end(), m.group(), ",", "correctness", "punctuation", "error",
                              "Duplicate comma.", SRC, 0.95, "double_comma")
        for m in re.finditer(r"(?<![.\d])\.\.(?![.\d])", text):
            yield build_issue(m.start(), m.end(), "..", ".", "correctness", "punctuation", "warning",
                              "Two full stops; use one (or an ellipsis of three).", SRC, 0.8, "double_period")

    def _a_an(self, text):
        for m in re.finditer(r"\b(a|an)\s+([A-Za-z][A-Za-z'\u2019\-]*)", text, re.I):
            art, word = m.group(1), m.group(2)
            if len(word) == 1 or (word.isupper() and len(word) > 1):
                continue                       # acronyms/letters: pronunciation is ambiguous
            expected = "an" if _vowel_sound(word) else "a"
            if art.lower() != expected:
                yield build_issue(m.start(1), m.end(1), art, match_case(art, expected), "correctness",
                                  "article", "error", f"Use '{expected}' before '{word}'.", SRC, 0.85, "a_an")

    def _capitalization(self, text):
        for m in re.finditer(r"([.!?]+)([\"')\]]*)(\s+)([a-z][A-Za-z'\u2019\-]*)", text):
            if m.group(1) == "." and ends_with_abbrev(text, m.start(1), soft=True):
                continue
            s = m.start(4)
            yield build_issue(s, s + 1, text[s], text[s].upper(), "correctness", "capitalization", "error",
                              "Capitalise the first word of a sentence.", SRC, 0.85, "sentence_case")
        for m in re.finditer(r"(?<![\w.'\u2019(\-/])i(?=\s|['\u2019](?:m|ll|d|ve)\b|,|;|!|\?|$)", text):
            yield build_issue(m.start(), m.end(), "i", "I", "correctness", "capitalization", "error",
                              "The pronoun 'I' is always capitalised.", SRC, 0.9, "pronoun_i")

    def _confusions(self, text):
        for pat, repl, why in CONFUSIONS:
            for m in re.finditer(pat, text, re.I):
                src = m.group()
                if repl is None:
                    new = src
                    for bad, good in _SUFFIX_FIX.items():
                        if bad in src.lower():
                            new = re.sub(bad, good, src, flags=re.I)
                            break
                    if new == src:
                        continue
                    new = match_case(src, new)
                elif repl == "HAVE":
                    new = f"{src.split()[0]} have"
                else:
                    new = match_case(src, repl)
                yield build_issue(m.start(), m.end(), src, new, "correctness",
                                  "spelling" if " " not in src else "grammar", "error", why, SRC, 0.93, "confusion")

    def _missing_apostrophe(self, text, tone):
        for m in _NO_APOS_RE.finditer(text):
            src = m.group()
            short = _NO_APOS[src.lower()]
            target = CONTRACTIONS[short] if not tone.allow_contractions else short
            yield build_issue(m.start(), m.end(), src, match_case(src, target), "correctness", "punctuation",
                              "error", "Missing apostrophe in the contraction.", SRC, 0.9, "missing_apostrophe")

    # ---- tone-aware ------------------------------------------------------
    def _contractions(self, text):
        for m in _CONTR_RE.finditer(text):
            src = m.group()
            key = src.lower().replace("\u2019", "'")
            new = match_case(src, CONTRACTIONS[key])
            if key.startswith("i'"):
                new = CONTRACTIONS[key]
            yield build_issue(m.start(), m.end(), src, new, "delivery", "contraction", "suggestion",
                              "Contractions are too casual for this tone; spell it out.", SRC, 0.85, "contraction")

    def _exclamations(self, text):
        for m in re.finditer(r"!+", text):
            yield build_issue(m.start(), m.end(), m.group(), ".", "delivery", "exclamation", "suggestion",
                              "Exclamation marks read as informal in this tone.", SRC, 0.7, "exclamation")

    def _table(self, text, table, category, type_, rule_id, msg, tone, conf):
        for pat, repl in table:
            for m in re.finditer(pat, text, re.I):
                yield build_issue(m.start(), m.end(), m.group(), match_case(m.group(), repl), category, type_,
                                  "suggestion", msg.format(r=repl, t=tone.label.lower()), SRC, conf, rule_id)

    def _hedging(self, text, tone):
        for m in HEDGE_RE.finditer(text):
            yield build_issue(m.start(), m.end(), m.group(), None, "delivery", "hedging", "suggestion",
                              f"'{m.group()}' softens the message; state it directly for a {tone.label.lower()} tone.",
                              SRC, 0.4 if m.group().lower() == "just" else 0.55, "hedge")

    def _passive(self, text):
        for m in PASSIVE_RE.finditer(text):
            yield build_issue(m.start(), m.end(), m.group(), None, "clarity", "passive voice", "suggestion",
                              "Passive voice; consider naming the actor and using the active voice.",
                              SRC, 0.6, "passive")

    def _long_sentences(self, text, tone):
        for s, e in split_sentences(text):
            n = count_words(text[s:e])
            if n > tone.max_sentence_words:
                yield build_issue(s, e, text[s:e], None, "clarity", "long sentence", "suggestion",
                                  f"This sentence has {n} words; consider splitting it "
                                  f"(about {tone.max_sentence_words} suits a {tone.label.lower()} tone).",
                                  SRC, 0.6, "long_sentence")
