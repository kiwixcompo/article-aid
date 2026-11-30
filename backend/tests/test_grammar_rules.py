import pytest
from services.grammar.rule_engine import RuleEngine
from services.grammar.tones import get_tone

E = RuleEngine()


def run(text, tone="neutral"):
    return E.check(text, get_tone(tone))


def fix(text, tone="neutral", rule=None):
    return [(i.original, i.replacement) for i in run(text, tone) if rule is None or i.rule_id == rule]


def test_repeated_word():
    assert ("the the", "the") in fix("I saw the the cat.", rule="repeated_word")
    assert not fix("He had had enough.", rule="repeated_word")


def test_double_space_and_space_before_punct():
    assert fix("Hello  world.", rule="multi_space") == [("  ", " ")]
    assert (" ,", ",") in fix("Yes , sir.", rule="space_before_punct")


def test_missing_space_after_comma():
    assert (",", ", ") in fix("Apples,pears and plums.", rule="missing_space_after")


def test_a_an():
    assert ("a", "an") in fix("She ate a apple.", rule="a_an")
    assert ("an", "a") in fix("It is an university.", rule="a_an")
    assert ("a", "an") in fix("Wait an hour." if False else "Wait a hour.", rule="a_an")
    assert not fix("An unusual idea and a useful one, an hour later.", rule="a_an")
    assert not fix("She joined an MBA program.", rule="a_an")          # acronyms skipped


def test_sentence_case_and_pronoun_i():
    assert ("t", "T") in fix("It ended. then we left.", rule="sentence_case")
    assert not fix("We read Smith et al. and left.", rule="sentence_case")
    assert not fix("Use e.g. apples and pears.", rule="sentence_case")
    assert ("i", "I") in fix("Yesterday i went home.", rule="pronoun_i")
    assert not fix("See item (i) above.", rule="pronoun_i")


def test_confusions():
    f = dict(fix("I could of left. Definately recieve it, alot.", rule="confusion"))
    assert f["could of"] == "could have"
    assert f["Definately"] == "Definitely"
    assert f["recieve"] == "receive"
    assert f["alot"] == "a lot"


def test_contractions_depend_on_tone():
    assert ("don't", "do not") in fix("We don't know.", "academic", "contraction")
    assert not fix("We don't know.", "friendly", "contraction")
    assert ("I'm", "I am") in fix("I'm sure.", "formal", "contraction")
    assert ("Can't", "Cannot") in fix("Can't stop.", "academic", "contraction")


def test_exclamation_depends_on_tone():
    assert fix("Great result!", "formal", "exclamation") == [("!", ".")]
    assert not fix("Great result!", "friendly", "exclamation")


def test_wordiness_and_informal():
    assert ("In order to", "To") in fix("In order to win, we ran.", "neutral", "wordy")
    assert ("gonna", "going to") in fix("We are gonna test it.", "academic", "informal")
    assert not fix("We are gonna test it.", "informal", "informal")


def test_hedging_only_for_confident_tones():
    assert fix("I think we should maybe launch.", "confident", "hedge")
    assert not fix("I think we should maybe launch.", "academic", "hedge")
    assert all(r is None for _, r in fix("I think so.", "confident", "hedge"))


def test_passive_and_long_sentence():
    assert fix("The data was collected by the team.", "business", "passive")
    assert not fix("The data was collected by the team.", "academic", "passive")
    long = " ".join(["word"] * 60) + "."
    assert any(i.rule_id == "long_sentence" for i in run(long, "business"))


def test_clean_text_has_no_correctness_issues():
    text = "The committee reviewed the proposal carefully. It approved the budget on Tuesday."
    assert not [i for i in run(text, "formal") if i.category == "correctness"]


def test_issue_spans_match_text():
    text = "i think the the plan is a unusual idea,but we dont know."
    for i in run(text, "formal"):
        assert text[i.start:i.end] == i.original and i.start < i.end


def test_missing_apostrophe_is_tone_aware():
    assert ("dont", "do not") in fix("We dont know.", "academic", "missing_apostrophe")
    assert ("dont", "don't") in fix("We dont know.", "friendly", "missing_apostrophe")
    assert ("Cant", "Cannot") in fix("Cant stop.", "formal", "missing_apostrophe")
    assert not fix("He did not know.", "friendly", "missing_apostrophe")
