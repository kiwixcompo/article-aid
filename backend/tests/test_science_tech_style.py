"""
Tests for Science & Technology Section Excellence Guide and Universal Model Style Enforcement.
"""
import os
import sys
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402
from services import drafting_service  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_science_tech_guide_has_all_sections_and_classifications():
    expected_keys = {
        "title_keywords",
        "abstract",
        "introduction",
        "literature_review",
        "methodology",
        "results",
        "discussion",
        "conclusion",
        "references",
    }
    guide = drafting_service.SCIENCE_TECH_EXCELLENCE_GUIDE
    assert set(guide.keys()) == expected_keys

    for key, sec in guide.items():
        assert sec["heading"]
        assert sec["what_makes_best"]
        assert len(sec["how_to_write"]) >= 3
        assert len(sec["reviewer_checklist"]) >= 2
        assert len(sec["what_to_do"]) >= 1
        assert len(sec["what_not_to_do"]) >= 1


def test_section_prompts_inject_exact_section_excellence_rules():
    profile = {"journal_name": "IEEE Access", "citation_style": "IEEE", "word_limits": {"default": 600}}
    refs = []

    abs_prompt = drafting_service.build_section_prompt(
        section_name="Abstract",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
        article_title="Edge-Deployed Quantized Transformers for Cardiac Telemetry",
    )
    assert "ACTIVE SECTION EXCELLENCE STANDARD (Abstract" in abs_prompt
    assert "Never include bibliographic citations" in abs_prompt

    meth_prompt = drafting_service.build_section_prompt(
        section_name="Methodology",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
        article_title="Edge-Deployed Quantized Transformers for Cardiac Telemetry",
    )
    assert "ACTIVE SECTION EXCELLENCE STANDARD (Methodology" in meth_prompt
    assert "SI units" in meth_prompt

    res_prompt = drafting_service.build_section_prompt(
        section_name="Results and Analysis",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
        article_title="Edge-Deployed Quantized Transformers for Cardiac Telemetry",
    )
    assert "ACTIVE SECTION EXCELLENCE STANDARD (Results" in res_prompt
    assert "ablation" in res_prompt.lower()


def test_universal_system_directive_enforced_across_providers_and_routes(client):
    # Verify GET /api/drafting/style-guide
    sg_res = client.get("/api/drafting/style-guide")
    assert sg_res.status_code == 200
    assert "abstract" in sg_res.json()["sections"]
    assert "methodology" in sg_res.json()["sections"]

    # Create temp project
    proj = client.post(
        "/api/projects/",
        json={
            "title": "Low-Power Edge Inference for Telemetry",
            "sections": [{"name": "Methodology", "word_limit": 500}],
        },
    ).json()
    project_id = proj["id"]
    section_id = client.get(f"/api/projects/{project_id}/sections").json()[0]["id"]

    captured_calls = []

    class FakeModelProvider:
        def generate(self, prompt, model, stream=False, api_key=None, **kwargs):
            captured_calls.append({"prompt": prompt, "model": model, "system": kwargs.get("system")})
            return "We partitioned the dataset into 70% training and 30% testing splits on an ARM Cortex-M7 at 216 MHz."

    try:
        with patch.dict("services.llm_service.PROVIDER_REGISTRY", {"fake_model": FakeModelProvider}):
            # Check /api/drafting/outline passes system directive
            with patch.dict("routers.drafting.PROVIDER_REGISTRY", {"fake_model": FakeModelProvider}):
                out_res = client.post(
                    "/api/drafting/outline",
                    json={"project_id": project_id, "provider": "fake_model", "model": "any-model-x"},
                )
                assert out_res.status_code == 200

                # Check /api/drafting/section passes system directive
                sec_res = client.post(
                    "/api/drafting/section",
                    json={
                        "project_id": project_id,
                        "section_id": section_id,
                        "provider": "fake_model",
                        "model": "any-model-y",
                        "verify_human": False,
                    },
                )
                assert sec_res.status_code == 200

                # Check /api/drafting/revise passes system directive
                rev_res = client.post(
                    "/api/drafting/revise",
                    json={
                        "project_id": project_id,
                        "section_id": section_id,
                        "action": "alter",
                        "current_text": "We tested the model.",
                        "provider": "fake_model",
                        "model": "any-model-z",
                        "verify_human": False,
                    },
                )
                assert rev_res.status_code == 200

        assert len(captured_calls) == 3
        for call in captured_calls:
            sys_msg = call["system"] or ""
            assert "Science & Technology manuscript" in sys_msg
            assert "NON-NEGOTIABLE RULES FOR ALL MODELS" in sys_msg
            assert len(sys_msg) <= 3500  # Fits comfortably within Groq's 3500-char compact system limit & all models
        assert "ACTIVE SECTION (Methodology" in (captured_calls[1]["system"] or "")
        assert "ACTIVE SECTION (Methodology" in (captured_calls[2]["system"] or "")
    finally:
        client.delete(f"/api/projects/{project_id}")


def test_clean_human_voice_forbids_error_injection_across_prompts():
    from services import pre_ai_guard, humanize_prompts, zerogpt_loop_humanizer

    sys_dir = drafting_service.get_universal_system_directive("Methodology", "APA", "B")
    _, h_user = humanize_prompts.HumanizationPromptManager.build_prompt("Test text for humanizer.")
    prompts_to_check = [
        sys_dir,
        drafting_service.GHOST_DRAFTER_SYSTEM,
        pre_ai_guard.PRE_2016_CONVERSION_SYSTEM,
        pre_ai_guard.PRE_2016_SURGICAL_SYSTEM,
        zerogpt_loop_humanizer.REWRITE_SYSTEM_PROMPT,
        h_user,
    ]
    for p in prompts_to_check:
        low = p.lower()
        assert "imperfections" not in low
        assert "awkward phrasing" not in low
        assert "in the other hand" not in low

    assert "zero errors" in sys_dir.lower()
    assert "clean grammar & consistency guarantee" in drafting_service.GHOST_DRAFTER_SYSTEM.lower()
    assert "zero errors" in pre_ai_guard.PRE_2016_CONVERSION_SYSTEM.lower()


def test_onset_ai_tell_sanitizer_and_burstiness_guard():
    from services import pre_ai_guard

    ai_like = (
        "It is important to note that edge devices delve into sensor fusion (Pravdin, 2015), highlighting the need for low latency.\n\n"
        "Moreover, the framework can seamlessly utilize 0.5 mm meshes across six cores.\n\n"
        "Additionally, this pivotal approach underscores strong performance across clinical datasets."
    )
    sanitized = pre_ai_guard.sanitize_ai_tells(ai_like)
    low = sanitized.lower()
    assert "it is important to note that" not in low
    assert "delve into" not in low
    assert "seamlessly" not in low
    assert "utilize" not in low
    assert "pivotal" not in low
    assert "underscores" not in low
    assert "(Pravdin, 2015)" in sanitized
    assert "0.5 mm" in sanitized
    assert sanitized.startswith("Edge devices examine")
    # First stock opener allowed, stacked second removed cleanly
    assert "Moreover," in sanitized
    assert not sanitized.splitlines()[-1].startswith("Additionally,")

    # Monotone flat cadence + participial tail triggers needs_onset_rewrite
    monotone = (
        "The baseline model processed the raw telemetry input with fixed sampling intervals across every clinical trial.\n"
        "The proposed encoder filtered high-frequency sensor noise using standard wavelet decomposition steps during testing.\n"
        "The edge processor executed quantized matrix operations under strict thermal limits across multiple benchmark runs.\n"
        "The evaluation suite recorded improved diagnostic accuracy across all test cohorts, highlighting the potential of this method."
    )
    audit_flat = pre_ai_guard.compute_human_cadence_audit(monotone)
    assert audit_flat["needs_onset_rewrite"] is True

    # Clean bursty Science & Tech prose passes cleanly
    bursty_human = (
        "We evaluated solver scaling on a 915,000-vertex grid at 0.5 mm resolution with a 0.005 ms time step across six Xeon E5-2620 v2 cores (Pravdin et al., 2015).\n\n"
        "Electrical execution achieved a 4x speedup. Coupled electromechanical execution dropped to 2x because mass-spring convergence required extra iterations.\n\n"
        "These constraints reflect hardware bandwidth limits rather than discretization error (Chebbi et al., 2016)."
    )
    audit_human = pre_ai_guard.compute_human_cadence_audit(bursty_human)
    assert audit_human["tell_count"] == 0
    assert audit_human["sentence_cv"] > 0.25

    def fake_rewriter(system, user, temp, m_override):
        return bursty_human

    out, meta = pre_ai_guard.enforce_clean_human_onset(
        monotone,
        section_name="Results",
        allow_llm_rewrite=True,
        generate_fn=fake_rewriter,
    )
    assert meta["onset_rewritten"] is True
    assert "915,000-vertex" in out

