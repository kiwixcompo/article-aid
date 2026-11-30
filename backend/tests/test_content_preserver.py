"""
Round-trip tests for ContentPreserver.

Assumed API (matches how the pipeline calls it):
    protect(text, custom_keywords=None) -> (masked_text, token_map)
    restore(text, token_map)            -> (restored_text, missing_tokens)
Adjust the unpacking if your implementation differs.
"""
import pytest

cp_mod = pytest.importorskip("services.content_preserver")
CP = cp_mod.ContentPreserver

SAMPLE = ("Patient outcomes improved by 18.4% across trials (Johnson et al., 2022; p < 0.01). "
          "A second study [1] enrolled n = 240 adults using a neural network classifier.")


def test_round_trip_is_lossless():
    masked, token_map = CP.protect(SAMPLE, custom_keywords=["neural network"])
    restored, missing = CP.restore(masked, token_map)
    assert restored == SAMPLE
    assert not missing


def test_round_trip_without_keywords():
    masked, token_map = CP.protect(SAMPLE)
    restored, _ = CP.restore(masked, token_map)
    assert restored == SAMPLE


def test_citation_is_masked_before_llm_sees_it():
    masked, token_map = CP.protect(SAMPLE)
    assert "Johnson et al., 2022" not in masked
    assert token_map                       # something was protected


def test_custom_keyword_is_masked():
    masked, _ = CP.protect(SAMPLE, custom_keywords=["neural network"])
    assert "neural network" not in masked


def test_surviving_tokens_restore_after_rewording():
    masked, token_map = CP.protect(SAMPLE)
    reworded = masked.replace("improved", "rose").replace("enrolled", "recruited")
    restored, missing = CP.restore(reworded, token_map)
    assert "(Johnson et al., 2022" in restored or "Johnson et al., 2022" in restored
    assert "18.4%" in restored
    assert "rose" in restored
    assert not missing


def test_dropped_token_is_reported_missing():
    masked, token_map = CP.protect(SAMPLE)
    victim = next(iter(token_map))
    damaged = masked.replace(victim, "")
    _, missing = CP.restore(damaged, token_map)
    assert missing, "restore() should report tokens the LLM dropped"


def test_empty_text():
    masked, token_map = CP.protect("")
    restored, _ = CP.restore(masked, token_map)
    assert restored == ""


def test_text_without_protectable_content_is_unchanged():
    plain = "The committee met on Tuesday and discussed the schedule."
    masked, token_map = CP.protect(plain)
    restored, _ = CP.restore(masked, token_map)
    assert restored == plain
