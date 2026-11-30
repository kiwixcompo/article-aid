from services.grammar.text_utils import (split_sentences, readability, trim_edit, match_case,
                                         ends_with_abbrev, syllables)
from services.grammar.protected import find_protected_spans, violates_protection


def sents(t):
    return [t[s:e] for s, e in split_sentences(t)]


def test_split_basic():
    assert sents("One. Two! Three?") == ["One.", "Two!", "Three?"]


def test_split_respects_abbreviations():
    t = "Johnson et al. found a link. See Fig. 3 for details, e.g. the trend."
    assert sents(t) == ["Johnson et al. found a link.", "See Fig. 3 for details, e.g. the trend."]


def test_split_decimals_and_newlines():
    assert sents("It rose 3.5 percent.\nNext line here.") == ["It rose 3.5 percent.", "Next line here."]


def test_split_spans_are_exact():
    t = "  Hello there.   General Kenobi.  "
    for s, e in split_sentences(t):
        assert t[s:e] == t[s:e].strip()


def test_ends_with_abbrev():
    assert ends_with_abbrev("see Dr. Smith", 6)
    assert not ends_with_abbrev("It was done. Then", 11)


def test_syllables_and_readability():
    assert syllables("cat") == 1 and syllables("table") == 2 and syllables("beautiful") >= 3
    easy = readability("The cat sat. The dog ran. We had fun.")
    hard = readability("Notwithstanding considerable methodological heterogeneity, investigators demonstrated "
                       "statistically significant improvements.")
    assert easy["fleschReadingEase"] > hard["fleschReadingEase"]
    assert readability("")["words"] == 0


def test_match_case():
    assert match_case("The", "a") == "A"
    assert match_case("THE", "a") == "A"
    assert match_case("the", "A") == "A"


def test_trim_edit_minimal_span():
    assert trim_edit("they was going to the store", "they were going to the store") == (5, "was", "were")


def test_trim_edit_pure_insertion_keeps_anchor():
    off, o, r = trim_edit("cat", "the cat")
    assert (o, r) == ("cat", "the cat")


def test_trim_edit_deletion_swallows_gap():
    off, o, r = trim_edit("very very big", "very big")
    assert r == "" and o == " very" and off == 4


def test_trim_edit_identical_is_none():
    assert trim_edit("same words", "same words") is None


def test_protected_citations_numbers_urls():
    t = "Gains of 18.4% (Johnson et al., 2022; p < 0.01) were seen [1, 2] at https://x.org/a."
    spans = [t[s:e] for s, e in find_protected_spans(t)]
    assert any("Johnson et al." in s for s in spans)
    assert "18.4%" in spans and "[1, 2]" in spans
    assert any(s.startswith("https://x.org") for s in spans)


def test_protection_allows_edit_that_keeps_span():
    t = "The 18.4% increase were large."
    prot = find_protected_spans(t)
    # fix inside text, not touching the number
    assert not violates_protection(t.index("were"), t.index("were") + 4, "was", t, prot)
    # edit spanning the number but preserving it is fine
    s = t.index("18.4%")
    assert not violates_protection(s, s + len("18.4% increase were"), "18.4% increase was", t, prot)
    # edit altering the number is rejected
    assert violates_protection(s, s + 5, "20%", t, prot)
