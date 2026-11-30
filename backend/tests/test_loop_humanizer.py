"""Tests for the detector-feedback loop: revert-to-best, ok:False handling, no sanitizing of output."""
import pytest

from services import zerogpt_loop_humanizer as loop

INPUT = ("Furthermore, it is pivotal to examine clinical outcomes across the sampled cohorts "
         "in this particular study of adult patients.")


def rewrite_text(tag: str) -> str:
    # Similar length each time so the 60%-length guard never trips by accident.
    return (f"{tag} we examined clinical outcomes across the sampled cohorts "
            f"in this particular study of adult patients.")


def report(score, flagged=("A flagged sentence here.",)):
    return {"ok": True, "fake_percentage": score, "ai_percentage": score,
            "feedback": "x", "flagged_sentences": list(flagged)}


def failed(error="HTTP 503"):
    return {"ok": False, "fake_percentage": None, "ai_percentage": None,
            "feedback": "Detector unavailable", "error": error, "flagged_sentences": []}


class FakePreserver:
    """Identity preserver, isolates the loop from ContentPreserver internals."""
    @staticmethod
    def protect(text, custom_keywords=None):
        return text, {}

    @staticmethod
    def restore(text, token_map):
        return text, []


@pytest.fixture
def harness(monkeypatch):
    state = {"llm_outputs": [], "llm_calls": 0, "checks": [], "check_calls": 0}

    def fake_generate(**kwargs):
        i = state["llm_calls"]
        state["llm_calls"] += 1
        return state["llm_outputs"][i], "groq", "test-model", {}

    def fake_check(text):
        i = state["check_calls"]
        state["check_calls"] += 1
        state.setdefault("checked_texts", []).append(text)
        return state["checks"][i]

    class FakeManager:
        generate = staticmethod(fake_generate)

    class FakeAnalyzer:
        @staticmethod
        def analyze(text, original_text=None):
            return {"overall_score": 80}

    monkeypatch.setattr(loop, "provider_manager", FakeManager)
    monkeypatch.setattr(loop, "check_zerogpt", fake_check)
    monkeypatch.setattr(loop, "ContentPreserver", FakePreserver)
    monkeypatch.setattr(loop, "WritingQualityAnalyzer", FakeAnalyzer)
    monkeypatch.setattr(loop.time, "sleep", lambda s: None)
    return state


def run(**kw):
    return loop.run_zerogpt_loop_pipeline(INPUT, **kw)


# ---------------------------------------------------------------- ok:False
def test_initial_detector_failure_is_unverified_not_zero(harness):
    harness["llm_outputs"] = [rewrite_text("First")]
    harness["checks"] = [failed()]
    r = run()
    assert r["success"] is True
    assert r["verified"] is False
    assert r["finalAiPercent"] is None
    assert r["zerogpt"]["ok"] is False
    assert r["zerogpt"]["fake_percentage"] is None
    assert harness["llm_calls"] == 1          # no refinement attempted
    assert r["humanized"] == rewrite_text("First")


def test_detector_failure_midloop_keeps_best_and_stops(harness):
    harness["llm_outputs"] = [rewrite_text("First"), rewrite_text("Second")]
    harness["checks"] = [report(60), failed("HTTP 429")]
    r = run(max_iterations=3, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("First")
    assert r["finalAiPercent"] == 60
    assert r["verified"] is True
    assert harness["llm_calls"] == 2           # stopped after the failed check
    last = r["iterationLog"][-1]
    assert last["ai_percent"] is None and last["accepted"] is False


def test_verify_false_skips_detector_entirely(harness):
    harness["llm_outputs"] = [rewrite_text("First")]
    r = run(verify=False)
    assert harness["check_calls"] == 0
    assert r["zerogpt"] is None
    assert r["finalAiPercent"] is None
    assert r["verified"] is False
    assert r["humanized"] == rewrite_text("First")


# ---------------------------------------------------------- revert-to-best
def test_worse_candidate_is_discarded_and_better_one_accepted(harness):
    harness["llm_outputs"] = [rewrite_text("First"), rewrite_text("Worse"), rewrite_text("Better")]
    harness["checks"] = [report(60), report(80), report(10)]
    r = run(max_iterations=3, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("Better")
    assert r["finalAiPercent"] == 10
    assert [s.get("accepted") for s in r["iterationLog"]] == [None, False, True]


def test_all_candidates_worse_returns_initial_rewrite(harness):
    harness["llm_outputs"] = [rewrite_text("First"), rewrite_text("W1"), rewrite_text("W2")]
    harness["checks"] = [report(50), report(70), report(55)]
    r = run(max_iterations=2, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("First")
    assert r["finalAiPercent"] == 50
    assert all(s.get("accepted") is False for s in r["iterationLog"][1:])


def test_equal_score_is_not_an_improvement(harness):
    harness["llm_outputs"] = [rewrite_text("First"), rewrite_text("Same")]
    harness["checks"] = [report(40), report(40)]
    r = run(max_iterations=1, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("First")


def test_stops_as_soon_as_target_met(harness):
    harness["llm_outputs"] = [rewrite_text("First"), rewrite_text("Better"), rewrite_text("Unused")]
    harness["checks"] = [report(60), report(8), report(0)]
    r = run(max_iterations=5, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("Better")
    assert harness["llm_calls"] == 2           # one rewrite + one refinement
    assert harness["check_calls"] == 2


def test_no_refinement_when_initial_already_under_target(harness):
    harness["llm_outputs"] = [rewrite_text("First")]
    harness["checks"] = [report(5)]
    r = run(target_ai_percent=15)
    assert harness["llm_calls"] == 1
    assert r["finalAiPercent"] == 5


def test_no_refinement_without_flagged_sentences(harness):
    harness["llm_outputs"] = [rewrite_text("First")]
    harness["checks"] = [report(70, flagged=())]
    r = run(max_iterations=3)
    assert harness["llm_calls"] == 1
    assert r["finalAiPercent"] == 70


def test_too_short_candidate_is_discarded_without_detector_call(harness):
    harness["llm_outputs"] = [rewrite_text("First"), "Too short.", rewrite_text("Better")]
    harness["checks"] = [report(60), report(10)]
    r = run(max_iterations=2, target_ai_percent=15)
    assert r["humanized"] == rewrite_text("Better")
    assert harness["check_calls"] == 2         # short candidate never reached the detector
    assert r["iterationLog"][1]["accepted"] is False


def test_max_iterations_is_clamped_to_five(harness):
    harness["llm_outputs"] = [rewrite_text("First")] + [rewrite_text(f"C{i}") for i in range(10)]
    harness["checks"] = [report(90)] + [report(95)] * 10
    run(max_iterations=99, target_ai_percent=0)
    assert harness["llm_calls"] == 1 + 5


def test_zero_iterations_means_single_pass(harness):
    harness["llm_outputs"] = [rewrite_text("First")]
    harness["checks"] = [report(90)]
    run(max_iterations=0)
    assert harness["llm_calls"] == 1


# --------------------------------------------------------- output integrity
def test_output_is_not_sanitized_but_detector_gets_its_own_view(harness):
    curly = "\u201cWe\u201d examined it\u2019s outcomes across the sampled cohorts in this particular study of adults."
    harness["llm_outputs"] = [curly]
    harness["checks"] = [report(5)]
    r = run()
    assert r["humanized"] == curly             # user text untouched
    assert "\u201c" in r["humanized"]


def test_paragraph_breaks_preserved(harness):
    p1, p2 = rewrite_text("Alpha"), rewrite_text("Beta")
    harness["llm_outputs"] = [p1, p2]
    harness["checks"] = [report(5)]
    text = INPUT + "\n\n" + INPUT
    r = loop.run_zerogpt_loop_pipeline(text)
    assert r["humanized"] == p1 + "\n\n" + p2


def test_provider_failure_on_paragraph_falls_back_to_original(monkeypatch, harness):
    class Boom:
        @staticmethod
        def generate(**kw):
            raise RuntimeError("llm down")
    monkeypatch.setattr(loop, "provider_manager", Boom)
    harness["checks"] = [report(5)]
    r = run()
    assert r["humanized"] == INPUT
    assert r["failedParagraphs"] == 1


def test_empty_input_rejected():
    r = loop.run_zerogpt_loop_pipeline("   ")
    assert r["success"] is False


def test_clean_llm_output_strips_fences_and_preamble():
    raw = "```text\nHere is the rewritten text:\nBody goes here.\n```"
    assert "Body goes here." in loop._clean_llm_output(raw)
    assert not loop._clean_llm_output(raw).startswith("```")
    assert loop._clean_llm_output("Here is the result:\nActual text.") == "Actual text."
