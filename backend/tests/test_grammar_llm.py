import json
from services.grammar.llm_checker import LLMChecker, ground_edits, parse_llm_json, build_prompt
from services.grammar.text_utils import split_sentences
from services.grammar.tones import get_tone

TEXT = "They was happy with the 18.4% gain. The team reviewed it twice."
LOOKUP = {0: (0, "They was happy with the 18.4% gain."), 1: (36, "The team reviewed it twice.")}


def edit(**kw):
    base = {"s": 0, "original": "They was", "replacement": "They were", "category": "correctness",
            "type": "grammar", "severity": "error", "explanation": "Agreement."}
    base.update(kw)
    return base


def test_parse_variants():
    assert parse_llm_json('{"issues":[{"s":0}]}') == [{"s": 0}]
    assert parse_llm_json('```json\n{"issues":[{"s":1}]}\n```') == [{"s": 1}]
    assert parse_llm_json('Sure! {"issues":[{"s":2}]} done') == [{"s": 2}]
    assert parse_llm_json("[{\"s\":3}]") == [{"s": 3}]
    assert parse_llm_json("not json at all") == []
    assert parse_llm_json("") == []


def test_grounding_trims_to_minimal_span_with_correct_offsets():
    [i] = ground_edits([edit()], LOOKUP)
    assert (i.original, i.replacement) == ("was", "were")
    assert TEXT[i.start:i.end] == "was"
    assert i.source == "llm"


def test_hallucinated_span_dropped():
    assert ground_edits([edit(original="They is")], LOOKUP) == []


def test_number_changes_dropped():
    e = edit(original="the 18.4% gain", replacement="the 20% gain")
    assert ground_edits([e], LOOKUP) == []


def test_noop_and_bad_sentence_index_dropped():
    assert ground_edits([edit(replacement="They was")], LOOKUP) == []
    assert ground_edits([edit(s=9)], LOOKUP) == []
    assert ground_edits([edit(s="x")], LOOKUP) == []


def test_non_local_rewrite_dropped():
    assert ground_edits([edit(original="They", replacement="x" * 400)], LOOKUP) == []


def test_category_and_severity_normalised():
    [i] = ground_edits([edit(category="bogus", severity="bogus")], LOOKUP)
    assert i.category == "correctness" and i.severity == "warning"


def test_occurrence_selects_nth_match():
    lk = {0: (0, "a b a b")}
    [i] = ground_edits([{"s": 0, "original": "a", "replacement": "x", "occurrence": 1}], lk)
    assert i.start == 4


def test_checker_end_to_end_and_error_isolation():
    calls = []

    def gen(prompt, temp):
        calls.append(prompt)
        return json.dumps({"issues": [edit()]})

    spans = split_sentences(TEXT)
    issues, meta = LLMChecker(gen).check(TEXT, spans, get_tone("formal"))
    assert len(issues) == 1 and meta["errors"] == []
    assert "Formal" in calls[0] and "[0] They was" in calls[0]

    def boom(prompt, temp):
        raise RuntimeError("rate limited")

    issues, meta = LLMChecker(boom).check(TEXT, spans, get_tone("formal"))
    assert issues == [] and meta["errors"]


def test_chunking_and_cap():
    text = " ".join(f"Sentence number {i} has some words in it." for i in range(60))
    spans = split_sentences(text)
    chk = LLMChecker(lambda p, t: '{"issues":[]}', max_chunk_words=40, max_chunks=3)
    _, meta = chk.check(text, spans, get_tone("neutral"))
    assert meta["chunks"] > 3 and meta["skippedChunks"] == meta["chunks"] - 3


def test_prompt_contains_tone_guidance():
    p = build_prompt([(0, "Hi.")], get_tone("confident"))
    assert "Confident" in p and "hedges" in p
