import json
import pytest
from services.grammar.checker import GrammarChecker, compute_score
from services.grammar.merger import merge_issues, apply_issues
from services.grammar.models import build_issue
from services.grammar.tone_detector import analyze_tone, profile
from services.grammar.tones import get_tone, list_tones, TONES


class NoLT:
    language = "en-US"
    available = False
    error = "no java"

    def check(self, *a):
        return []


def make(llm_json=None, raise_llm=False):
    def factory(provider, model, key):
        def gen(prompt, temp):
            if raise_llm:
                raise RuntimeError("down")
            return llm_json or '{"issues":[]}'
        return gen
    c = GrammarChecker(languagetool=NoLT(), llm_factory=factory)
    return c


def iss(start, end, orig, repl, src="rules", cat="correctness", conf=0.8, sev="error"):
    return build_issue(start, end, orig, repl, cat, "t", sev, "m", src, conf, "r")


# ----------------------------------------------------------------- merger
def test_overlap_resolution_prefers_higher_priority():
    text = "abcdefghij"
    a = iss(0, 5, "abcde", "X", "llm", "clarity", 0.6, "suggestion")
    b = iss(3, 8, "defgh", "Y", "rules", "correctness", 0.9)
    out = merge_issues([a, b], text, [])
    assert [i.id for i in out] == [b.id]


def test_duplicate_edits_from_two_engines_boost_confidence():
    text = "teh cat"
    a = iss(0, 3, "teh", "the", "rules", conf=0.8)
    b = iss(0, 3, "teh", "the", "languagetool", conf=0.8)
    [m] = merge_issues([a, b], text, [])
    assert m.confidence > 0.8


def test_stale_and_protected_issues_dropped():
    text = "Gain of 18.4% here"
    stale = iss(0, 4, "XXXX", "y")
    prot = iss(8, 13, "18.4%", "20%")
    assert merge_issues([stale, prot], text, [(8, 13)]) == []


def test_apply_issues_right_to_left_and_skips():
    text = "teh cat sat on teh mat"
    a, b = iss(0, 3, "teh", "the"), iss(15, 18, "teh", "the")
    advice = iss(4, 7, "cat", None)
    stale = iss(8, 11, "XXX", "y")
    new, applied, skipped = apply_issues(text, [a, b, advice, stale])
    assert new == "the cat sat on the mat"
    assert set(skipped) == {advice.id, stale.id}


# ------------------------------------------------------------------- tone
def test_tone_presets_valid():
    assert len(list_tones()) == len(TONES) >= 6
    assert get_tone("Professional").id == "business"
    assert get_tone("casual").id == "informal"
    with pytest.raises(KeyError):
        get_tone("sarcastic")


FORMAL = ("Notwithstanding considerable methodological heterogeneity, the investigators demonstrated "
          "statistically significant improvements. Consequently, the committee recommended further "
          "analysis of the underlying mechanisms and subsequent validation across independent cohorts.")
CASUAL = ("Hey! Thanks so much, you guys are awesome. I'm super excited and we're gonna have lots of fun, "
          "it's totally gonna be great, okay? Hope you can come, I'd love that!")


def test_formality_orders_texts_correctly():
    assert profile(FORMAL)["formality"] > profile(CASUAL)["formality"] + 0.3
    assert profile(CASUAL)["warmth"] > profile(FORMAL)["warmth"]


def test_tone_match_reflects_target():
    good = analyze_tone(FORMAL, get_tone("academic"))
    bad = analyze_tone(FORMAL, get_tone("informal"))
    assert good["match"] > bad["match"]
    assert any("formal" in m.lower() for m in bad["messages"])
    assert analyze_tone(CASUAL, get_tone("informal"))["detected"] in {"informal", "friendly"}


def test_tone_unreliable_on_short_text():
    r = analyze_tone("Short text.", get_tone("formal"))
    assert r["reliable"] is False and r["match"] is None


# ---------------------------------------------------------------- checker
def test_fast_mode_end_to_end():
    c = make()
    text = "i think the the report was wrote by a expert. We dont know, alot of it (Smith et al., 2020)."
    r = c.check(text, tone="formal", mode="fast")
    assert r["success"] and r["engines"]["llm"] == "skipped" and r["engines"]["languagetool"] == "unavailable"
    for i in r["issues"]:
        assert text[i["start"]:i["end"]] == i["original"]
    cats = {i["category"] for i in r["issues"]}
    assert "correctness" in cats
    assert "Smith et al., 2020" in r["correctedText"]           # protected citation intact
    assert "the the" not in r["correctedText"]
    assert r["score"] < 100
    assert set(r["counts"]) == {"correctness", "clarity", "engagement", "delivery"}


def test_tone_changes_issues():
    c = make()
    text = "We don't think it's ready, but it's close!"
    academic = {i["rule_id"] for i in c.check(text, "academic")["issues"]}
    friendly = {i["rule_id"] for i in c.check(text, "friendly")["issues"]}
    assert "contraction" in academic and "contraction" not in friendly
    assert "exclamation" in academic and "exclamation" not in friendly


def test_full_mode_merges_llm_and_caches():
    text = "They was happy with the 18.4% gain."
    llm = json.dumps({"issues": [{"s": 0, "original": "They was", "replacement": "They were",
                                  "category": "correctness", "type": "grammar", "severity": "error",
                                  "explanation": "Agreement."}]})
    c = make(llm)
    r = c.check(text, "neutral", mode="full")
    assert r["engines"]["llm"] == 1
    assert any(i["source"] == "llm" and i["replacement"] == "were" for i in r["issues"])
    assert "They were happy" in r["correctedText"] and "18.4%" in r["correctedText"]
    assert c.check(text, "neutral", mode="full")["cached"] is True


def test_llm_failure_degrades_to_rules_and_is_not_cached():
    c = make(raise_llm=True)
    text = "I saw the the dog."
    r = c.check(text, "neutral", mode="full")
    assert r["engines"]["llm"] == "failed"
    assert any(i["source"] == "rules" for i in r["issues"])
    assert c.check(text, "neutral", mode="full")["cached"] is False


def test_empty_and_clean_text():
    c = make()
    assert c.check("", "neutral")["score"] == 100
    r = c.check("The committee approved the budget on Tuesday afternoon.", "formal")
    assert r["issues"] == [] and r["score"] == 100


def test_stateless_apply_roundtrip():
    c = make()
    text = "I saw the the dog."
    r = c.check(text, "neutral")
    out = GrammarChecker.apply(text, r["issues"])
    assert "the the" not in out["text"] and out["applied"]
    out2 = GrammarChecker.apply("I saw a dog.", r["issues"])      # text changed -> nothing applies
    assert out2["text"] == "I saw a dog." and out2["applied"] == []


def test_score_monotonic():
    a = [iss(0, 1, "a", "b")]
    assert compute_score([], 100) > compute_score(a, 100) > compute_score(a * 5, 100)
    assert compute_score(a, 1000) > compute_score(a, 10)


def test_unknown_tone_raises():
    with pytest.raises(KeyError):
        make().check("hello there", tone="nonsense")
