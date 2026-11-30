"""Tests for Pre-2016 scholarly voice prompts, ZeroGPT verification guard, and drafting endpoints."""

import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure backend directory is importable regardless of pytest CWD
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from models.project import Project  # noqa: E402
from models.reference import Reference  # noqa: E402
from models.section import Section  # noqa: E402
from services import drafting_service, pre_ai_guard  # noqa: E402
from services.llm_service import GroqProvider  # noqa: E402


def _make_sample_project_data():
    profile = {
        "journal_name": "Biomedical Signal Processing and Control",
        "citation_style": "APA",
        "word_limits": {"Introduction": 500, "Methodology": 600, "References": 400},
        "notes": "Focus on quantitative reproducibility.",
    }
    references = [
        {
            "authors": ["Cayir, O.", "Kaya, A."],
            "year": 2023,
            "title": "Side-channel emissions in wearable XR headsets",
            "formatted_apa": "Cayir, O., & Kaya, A. (2023). Side-channel emissions in wearable XR headsets.",
            "abstract": "Investigates hardware sensor leakages in head-mounted displays.",
        },
        {
            "authors": ["Pravdin, S."],
            "year": 2015,
            "title": "Parallel simulation of anisotropic myocardial tissue",
            "formatted_apa": "Pravdin, S. (2015). Parallel simulation of anisotropic myocardial tissue.",
            "abstract": "Develops CUDA solvers for ventricular wall mechanics.",
        },
    ]
    return profile, references


# ---------------------------------------------------------------------------
# 1. Prompt & Persona Tests
# ---------------------------------------------------------------------------


def test_pre_ai_persona_replaces_gpt_tropes():
    profile, refs = _make_sample_project_data()
    section_prompt = drafting_service.build_section_prompt(
        section_name="Introduction",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
        article_title="Wearable XR Sensor Security",
        focus_directives="Hardware side channels",
    )
    outline_prompt = drafting_service.build_outline_prompt(
        title="Wearable XR Sensor Security",
        topic="Sensor attack surfaces in head-mounted displays",
        journal_profile=profile,
        references=refs,
    )
    revise_prompt = drafting_service.build_revision_prompt(
        action="alter",
        current_text="Existing text about wearable headsets (Cayir & Kaya, 2023).",
        section_name="Introduction",
        journal_profile=profile,
        references=refs,
        article_title="Wearable XR Sensor Security",
        focus_directives="Emphasize IMU timing",
        remove_directives="Gaming anecdotes",
    )

    assert drafting_service.SENIOR_SCHOLAR_PERSONA == drafting_service.PRE_AI_SCHOLAR_PERSONA
    for prompt in (section_prompt, outline_prompt, revise_prompt):
        lower = prompt.lower()
        assert "ghost-drafter for academic and technical journal/conference papers" in lower
        assert "voice profiles" in lower
        assert "concreteness requirements" in lower
        assert "maintain the manuscript's current apa citation style strictly" in lower
        assert "cite in bracketed numeric style" not in lower
        assert "{" not in prompt.split("SOURCES PROVIDED:")[0]  # All header placeholders filled
        assert "30+ years" not in lower
        assert "senior academic scholar" not in lower
        assert "publication-grade" not in lower

    assert "System-Design Paper" in section_prompt or "system-design paper" in section_prompt
    assert "PRIORITY FOCUS: Emphasize IMU timing" in revise_prompt
    assert "STRICTLY REMOVE/OMIT: Gaming anecdotes" in revise_prompt

    # Numeric IEEE journal preserves numeric style when requested
    ieee_profile = {**profile, "citation_style": "IEEE"}
    ieee_prompt = drafting_service.build_section_prompt(
        section_name="Introduction",
        journal_profile=ieee_profile,
        previous_sections=[],
        references=refs,
        article_title="Wearable XR Sensor Security",
    )
    assert "cite strictly in ieee numeric style" in ieee_prompt.lower()


def test_build_revision_prompt_variants():
    profile, refs = _make_sample_project_data()
    expand_p = drafting_service.build_revision_prompt(
        action="expand",
        current_text="Short text.",
        section_name="Methodology",
        journal_profile=profile,
        references=refs,
        target_limit=600,
    )
    shorten_p = drafting_service.build_revision_prompt(
        action="shorten",
        current_text="Longer text to trim down.",
        section_name="Methodology",
        journal_profile=profile,
        references=refs,
        target_limit=600,
    )
    assert "Expand and enrich" in expand_p
    assert "Condense and tighten" in shorten_p


def test_references_section_detection_and_prompt():
    assert drafting_service.is_references_section("References") is True
    assert drafting_service.is_references_section("Bibliography & Works Cited") is True
    assert drafting_service.is_references_section("Reference List") is True
    assert drafting_service.is_references_section("Introduction") is False
    assert drafting_service.is_references_section("Methodology") is False

    profile, refs = _make_sample_project_data()
    ref_prompt = drafting_service.build_section_prompt(
        section_name="References",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
    )
    assert "### Verified References Dossier:" in ref_prompt
    assert "Cayir, O., Kaya, A. (2023)" in ref_prompt


# ---------------------------------------------------------------------------
# 2. Prose Cleaning & Citation Recovery
# ---------------------------------------------------------------------------


def test_clean_generated_prose_and_citation_recovery():
    raw = (
        "Here is the revised section:\n\n"
        "## Introduction\n"
        "1. Introduction  Virtual\u2011reality headsets\u2014often deployed in clinics\u2014contain **dense** sensor\u202farrays.\n"
        "Furthermore, hardware attacks remain poorly studied.\n\n"
        "ASSUMPTIONS/PLACEHOLDERS: Topic assumed as XR security."
    )
    cleaned = pre_ai_guard._clean_generated_prose(raw)
    assert "Here is the revised" not in cleaned
    assert "##" not in cleaned
    assert "1. Introduction" not in cleaned
    assert "ASSUMPTIONS/PLACEHOLDERS" not in cleaned
    assert "**" not in cleaned
    assert "\u2011" not in cleaned
    assert "\u202f" not in cleaned
    assert "\u2014" not in cleaned
    assert "Virtual-reality headsets, often deployed in clinics, contain dense sensor arrays." in cleaned

    orig = "Sensors leak inertial traces (Cayir et al., 2023) during active rendering [1]."
    rewritten = "Sensors leak inertial traces during active rendering [1]."
    recovered, still_missing, count = pre_ai_guard.recover_missing_citations(
        orig, rewritten, ["(Cayir et al., 2023)", "[1]"]
    )
    assert "(Cayir et al., 2023)" in recovered
    assert "[1]" in recovered
    assert still_missing == []
    assert count == 1


def test_all_llm_providers_accept_system_and_temperature_kwargs():
    import inspect
    from services.llm_service import PROVIDER_REGISTRY

    for name, cls in PROVIDER_REGISTRY.items():
        sig = inspect.signature(cls.generate)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        assert has_var_kw, f"{name} provider.generate must accept **kwargs for unified system/temperature support"


def test_nvidia_nim_falls_back_when_reasoning_returns_empty_content(monkeypatch):
    from services.providers.nvidia_provider import NvidiaNimProvider

    calls = []

    class FakeResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._json = json_data
            self.text = json.dumps(json_data)

        def json(self):
            return self._json

        def raise_for_status(self):
            pass

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None, **kw):
            calls.append(json["model"])
            if len(calls) == 1:
                return FakeResp(200, {"choices": [{"message": {"content": "", "reasoning_content": "thinking..."}}]})
            return FakeResp(200, {"choices": [{"message": {"content": "Concrete 2000s-2010s human prose."}}]})

    monkeypatch.setattr("services.providers.nvidia_provider.httpx.Client", FakeClient)
    out = NvidiaNimProvider().generate(
        prompt="Draft section.",
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        api_key="nvapi-test",
        temperature=0.8,
    )
    assert out == "Concrete 2000s-2010s human prose."
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# 3. pre_ai_guard.ensure_human_written State Machine
# ---------------------------------------------------------------------------


def test_guard_skips_references_section(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("ZeroGPT should never be called on References section")

    monkeypatch.setattr(pre_ai_guard, "check_zerogpt", _boom)
    sample = "1. Pravdin, S. (2015). Parallel simulation of anisotropic myocardial tissue."
    res = pre_ai_guard.ensure_human_written(sample, section_name="References")
    assert res["text"] == sample
    assert res["refined"] is False
    assert res["verified"] is True


def test_guard_returns_unverified_when_zerogpt_unavailable(monkeypatch):
    monkeypatch.setattr(
        pre_ai_guard,
        "check_zerogpt",
        lambda txt: {
            "ok": False,
            "error": "rate limited",
            "fake_percentage": None,
            "ai_percentage": None,
            "flagged_sentences": [],
        },
    )
    monkeypatch.setattr(pre_ai_guard.time, "sleep", lambda _: None)
    sample = "Wearable headsets log inertial measurements at high rates (Cayir et al., 2023). Therefore isolation matters."
    res = pre_ai_guard.ensure_human_written(sample, section_name="Introduction")
    assert res["verified"] is False
    assert res["ai_percent"] is None
    assert res["text"] == sample


def test_guard_passes_immediately_at_zero_percent(monkeypatch):
    monkeypatch.setattr(
        pre_ai_guard,
        "check_zerogpt",
        lambda txt: {
            "ok": True,
            "fake_percentage": 0.0,
            "ai_percentage": 0.0,
            "feedback": "Your Text is Human Written",
            "flagged_sentences": [],
        },
    )
    sample = (
        "Wearable headsets record inertial motion for interaction purposes (Cayir et al., 2023). "
        "It is necessary to isolate these readings cleanly."
    )
    res = pre_ai_guard.ensure_human_written(sample, section_name="Introduction")
    assert res["verified"] is True
    assert res["ai_percent"] == 0.0
    assert res["refined"] is False
    assert res["text"] == sample


def test_guard_converts_and_surgically_reaches_zero_with_regression_guard(monkeypatch):
    original = (
        "Virtual reality platforms integrate high-resolution cameras for spatial tracking purposes across many surgical training centres (Cayir et al., 2023). "
        "Yet these architectural mechanisms create unprecedented attack surfaces across firmware layers during clinical sessions."
    )
    converted = (
        "Headsets generally gather image and inertial telemetry for spatial tracking purposes inside clinical rooms (Cayir et al., 2023). "
        "Nevertheless, shared sensor interfaces expose low-level timing leaks across firmware layers during prolonged use."
    )

    def fake_generate(system_prompt: str, user_prompt: str, temperature: float = 0.25, model_override=None) -> str:
        if "Rewrite ONLY" in user_prompt and "shared sensor interfaces" in user_prompt:
            return "1. Unfortunately, shared hardware buses reveal subtle timing patterns across firmware layers during prolonged clinical operation."
        return converted

    def fake_check(txt: str):
        if "unprecedented attack surfaces" in txt:
            return {
                "ok": True,
                "fake_percentage": 100.0,
                "flagged_sentences": [
                    "Virtual reality platforms integrate high-resolution cameras for spatial tracking purposes across many surgical training centres (Cayir et al., 2023).",
                    "Yet these architectural mechanisms create unprecedented attack surfaces across firmware layers during clinical sessions.",
                ],
            }
        if "shared sensor interfaces" in txt:
            return {
                "ok": True,
                "fake_percentage": 45.0,
                "flagged_sentences": [
                    "Nevertheless, shared sensor interfaces expose low-level timing leaks across firmware layers during prolonged use.",
                ],
            }
        return {"ok": True, "fake_percentage": 0.0, "flagged_sentences": []}

    monkeypatch.setattr(pre_ai_guard, "check_zerogpt", fake_check)
    monkeypatch.setattr(pre_ai_guard.time, "sleep", lambda _: None)

    res = pre_ai_guard.ensure_human_written(
        original,
        section_name="Introduction",
        target_ai_percent=0.0,
        generate_fn=fake_generate,
    )
    assert res["verified"] is True
    assert res["ai_percent"] == 0.0
    assert res["refined"] is True
    assert "(Cayir et al., 2023)" in res["text"]
    assert "shared hardware buses" in res["text"]


def test_guard_discards_regression_and_catches_jialinyyzz_error(monkeypatch):
    original = (
        "Multichannel acquisition systems record raw biometric streams continuously for diagnostic evaluation purposes in cardiology (Pravdin, 2015). "
        "However, calibration drift still disrupts overnight experiments."
    )

    def fake_generate(system_prompt: str, user_prompt: str, temperature: float = 0.25, model_override=None) -> str:
        if "Rewrite ONLY" in user_prompt:
            return "1. Acquisition modules log biometric signals for bedside monitoring purposes (Pravdin, 2015)."
        return (
            "Acquisition modules log biometric signals for bedside monitoring purposes in clinical cardiology evaluation (Pravdin, 2015). "
            "Unfortunately, slow baseline drift interrupts overnight measurements."
        )

    def fake_check(txt: str):
        if "continuously" in txt:
            return {
                "ok": True,
                "fake_percentage": 50.0,
                "flagged_sentences": [
                    "Multichannel acquisition systems record raw biometric streams continuously for diagnostic evaluation purposes in cardiology (Pravdin, 2015)."
                ],
            }
        # Candidate scores WORSE than 50% -> must be discarded!
        return {"ok": True, "fake_percentage": 90.0, "flagged_sentences": [txt]}

    monkeypatch.setattr(pre_ai_guard, "check_zerogpt", fake_check)
    monkeypatch.setattr(pre_ai_guard.time, "sleep", lambda _: None)

    import services.providers.jialinyyzz_provider as jp

    monkeypatch.setattr(
        jp,
        "JialinyyzzSpaceProvider",
        MagicMock(side_effect=RuntimeError("ZeroGPU quota exhausted")),
    )

    res = pre_ai_guard.ensure_human_written(
        original,
        section_name="Methodology",
        target_ai_percent=0.0,
        use_jialinyyzz_fallback=True,
        generate_fn=fake_generate,
    )
    assert res["verified"] is True
    assert res["ai_percent"] == 50.0
    assert res["text"] == original
    assert res["fallback_used"] is False


# ---------------------------------------------------------------------------
# 4. GroqProvider GPT-OSS Reasoning Effort & Empty-Content Handling
# ---------------------------------------------------------------------------


def test_groq_provider_gpt_oss_payload_and_empty_fallback(monkeypatch):
    captured_calls = []
    monkeypatch.setattr("services.llm_service.get_provider_key", lambda name, override=None: "test-groq-key")

    class FakeCompletions:
        def create(self, **kwargs):
            captured_calls.append(kwargs)
            if len(captured_calls) == 1:
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=""))])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Grounded scholarly output."))])

    class FakeGroqClient:
        def __init__(self, api_key=None, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr("groq.Groq", FakeGroqClient)
    provider = GroqProvider()
    out = provider.generate(
        prompt="Draft a paragraph.",
        model="openai/gpt-oss-120b",
        stream=False,
        reasoning_effort="low",
        max_tokens=2048,
    )

    assert out == "Grounded scholarly output."
    assert len(captured_calls) == 2
    first_call = captured_calls[0]
    assert first_call["model"] == "openai/gpt-oss-120b"
    assert first_call["reasoning_format"] == "parsed"
    assert first_call["reasoning_effort"] == "low"
    assert first_call["max_completion_tokens"] == 2048


# ---------------------------------------------------------------------------
# 5. FastAPI /api/drafting Router Integration Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_drafting_router_section_revise_and_background_verify(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    TestSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    import database as db_mod
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", TestSessionLocal)

    async with TestSessionLocal() as seed_db:
        project = Project(
            title="Acoustic Ventricular Modeling",
            journal_name="PLOS ONE",
            journal_profile_json=json.dumps({"journal_name": "PLOS ONE", "citation_style": "APA"}),
        )
        seed_db.add(project)
        await seed_db.flush()

        intro = Section(project_id=project.id, name="Introduction", order_index=1, word_limit=400, content="")
        refs_sec = Section(project_id=project.id, name="References", order_index=2, word_limit=400, content="")
        ref = Reference(
            project_id=project.id,
            raw_text="Pravdin (2015)",
            formatted_apa="Pravdin, S. (2015). Parallel cardiac solver.",
            metadata_json=json.dumps({"title": "Parallel cardiac solver", "authors": ["Pravdin, S."], "year": 2015}),
        )
        seed_db.add_all([intro, refs_sec, ref])
        await seed_db.commit()
        project_id = project.id
        intro_id = intro.id
        refs_id = refs_sec.id

    class FakeProvider:
        def generate(self, prompt, model=None, stream=False, api_key=None, **kwargs):
            return "## Introduction\n\nCardiac wall mechanics depend on fiber orientation across the ventricular wall in numerical simulations (Pravdin, 2015)."

    import routers.drafting as drafting_router
    monkeypatch.setattr(drafting_router, "_get_provider", lambda name: FakeProvider())

    monkeypatch.setattr(
        pre_ai_guard,
        "check_zerogpt",
        lambda txt: {
            "ok": True,
            "fake_percentage": 0.0,
            "ai_percentage": 0.0,
            "feedback": "Your Text is Human Written",
            "flagged_sentences": [],
        },
    )

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # A. Synchronous section draft with ZeroGPT verification
            r_sync = await client.post(
                "/api/drafting/section",
                json={
                    "project_id": project_id,
                    "section_id": intro_id,
                    "provider": "groq",
                    "model": "openai/gpt-oss-120b",
                    "verify_human": True,
                    "verify_in_background": False,
                },
            )
            assert r_sync.status_code == 200
            d_sync = r_sync.json()
            assert d_sync["verified"] is True
            assert d_sync["ai_percent"] == 0.0
            assert "## Introduction" not in d_sync["content"]
            assert "(Pravdin, 2015)" in d_sync["content"]

            # B. Queued background verification on /revise
            r_rev = await client.post(
                "/api/drafting/revise",
                json={
                    "project_id": project_id,
                    "section_id": intro_id,
                    "action": "alter",
                    "current_text": "Cardiac wall mechanics depend on fiber orientation (Pravdin, 2015).",
                    "provider": "groq",
                    "model": "openai/gpt-oss-120b",
                    "focus_directives": "Keep concise",
                    "verify_human": True,
                    "verify_in_background": True,
                },
            )
            assert r_rev.status_code == 200
            d_rev = r_rev.json()
            assert d_rev["background_verification"] == "queued"

            r_status = await client.get(f"/api/drafting/section/{intro_id}/check-status")
            assert r_status.status_code == 200
            assert r_status.json()["status"] == "done"
            assert r_status.json()["verified"] is True
            assert r_status.json()["ai_percent"] == 0.0

            # C. Manual background verify strips HTML & skips References
            r_bg_refs = await client.post(
                f"/api/drafting/section/{refs_id}/verify-background",
                json={"text": "1. Pravdin, S. (2015). Parallel cardiac solver."},
            )
            assert r_bg_refs.status_code == 200
            assert r_bg_refs.json()["status"] == "skipped"

            r_bg_intro = await client.post(
                f"/api/drafting/section/{intro_id}/verify-background",
                json={"text": "<p>Cardiac wall mechanics depend on fiber orientation across the ventricular wall in numerical simulations (Pravdin, 2015).</p>"},
            )
            assert r_bg_intro.status_code == 200
            assert r_bg_intro.json()["status"] == "queued"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_research_year_range_and_verifiable_relevance_filter(monkeypatch):
    from services import research_service

    fake_papers = [
        {
            "title": "Outdated XR privacy paper",
            "authors": ["Alice A."],
            "year": 2015,
            "doi": "10.1000/old",
            "url": "https://doi.org/10.1000/old",
            "abstract": "Security of wearable XR headsets.",
            "citation_count": 50,
        },
        {
            "title": "Modern XR sensor privacy study",
            "authors": ["Bob B."],
            "year": 2022,
            "doi": "10.1000/good",
            "url": "https://doi.org/10.1000/good",
            "abstract": "Evaluates wearable XR headset inertial leakage.",
            "citation_count": 12,
        },
        {
            "title": "Unrelated agricultural soil paper",
            "authors": ["Carol C."],
            "year": 2022,
            "doi": "10.1000/offtopic",
            "url": "https://doi.org/10.1000/offtopic",
            "abstract": "Nitrogen runoff in wheat fields.",
            "citation_count": 90,
        },
        {
            "title": "Modern XR paper without verifiable link or author",
            "authors": [],
            "year": 2022,
            "doi": None,
            "url": "",
            "abstract": "Wearable XR headset security.",
            "citation_count": 5,
        },
    ]
    monkeypatch.setattr(research_service, "search_openalex", lambda *a, **kw: fake_papers)
    monkeypatch.setattr(research_service, "search_semantic_scholar", lambda *a, **kw: [])
    monkeypatch.setattr(research_service, "search_arxiv", lambda *a, **kw: [])

    out = research_service.auto_research_topic(
        title="Wearable XR Headset Security",
        limit=10,
        year_from=2020,
        year_to=2024,
    )
    assert len(out) == 1
    assert out[0]["title"] == "Modern XR sensor privacy study"
    assert out[0]["year"] == 2022


def test_researcher_we_voice_and_grounding_in_prompt():
    profile, refs = _make_sample_project_data()
    prompt = drafting_service.build_section_prompt(
        section_name="Methodology",
        journal_profile=profile,
        previous_sections=[],
        references=refs,
        article_title="Wearable XR Headset Security",
    )
    lower = prompt.lower()
    assert 'first-person plural "we"' in lower
    assert "ground every section directly in what each cited reference actually examined" in lower


def test_repair_markdown_tables_fixes_destabilized_structure():
    from services.table_utils import repair_markdown_tables

    broken = (
        "Table 1. Parameter summary.\n"
        "| Parameter | Value | Unit | | Sample size | 42 | subjects |\n"
        "| Latency | 18 ms\n"
        "We evaluated these metrics in detail."
    )
    fixed = repair_markdown_tables(broken)
    lines = fixed.splitlines()
    assert "| Parameter | Value | Unit |" in lines
    assert "| --- | --- | --- |" in lines
    assert "| Sample size | 42 | subjects |" in lines
    assert "| Latency | 18 ms |  |" in lines
    assert "We evaluated these metrics in detail." in lines


def test_restore_and_repair_tables_preserves_dropped_or_masked_tables():
    from services.table_utils import protect_markdown_tables, restore_and_repair_tables

    original = (
        "We summarized the configurations below.\n\n"
        "Table 1. Cohort summary.\n\n"
        "| Group | Size | Mean |\n"
        "| --- | --- | --- |\n"
        "| AR | 21 | 84.2% |\n"
        "| Control | 21 | 71.0% |\n\n"
        "These baseline counts remained fixed."
    )
    masked, tbl_map = protect_markdown_tables(original)
    assert "[[TABLE_BLOCK_0]]" in masked
    assert "| AR |" not in masked

    # Rewriter kept prose and Table 1 caption, but omitted table block
    rewritten_missing_table = (
        "In this work, we summarized the experimental groups.\n\n"
        "Table 1. Cohort summary.\n\n"
        "Baseline sample counts did not change."
    )
    restored = restore_and_repair_tables(original, rewritten_missing_table, tbl_map)
    assert "| Group | Size | Mean |" in restored
    assert "| --- | --- | --- |" in restored
    assert "| AR | 21 | 84.2% |" in restored
    assert "| Control | 21 | 71.0% |" in restored


def test_repair_tables_and_figures_restores_scattered_figures_and_tables():
    from services.table_utils import restore_and_repair_tables_and_figures

    original = (
        "We observed significant gains across cohorts.\n\n"
        "Fig. 1. Latency distribution across edge devices.\n\n"
        "Table 1. Benchmark summary.\n\n"
        "| Device | Latency | Score |\n"
        "| --- | --- | --- |\n"
        "| EdgeA | 12 ms | 91.5% |"
    )
    scattered = (
        "We noted strong gains across cohorts. Fig. 1. Latency distribution across edge devices.\n"
        "Table 1. Benchmark summary.\n"
        "| Device | Latency | Score | | EdgeA | 12 ms | 91.5% |"
    )
    fixed = restore_and_repair_tables_and_figures(original, scattered)
    assert "\n\nFig. 1. Latency distribution across edge devices.\n\n" in fixed
    assert "| Device | Latency | Score |" in fixed
    assert "| --- | --- | --- |" in fixed
    assert "| EdgeA | 12 ms | 91.5% |" in fixed


def test_clever_provider_accepts_writing_style(monkeypatch):
    from services import humanize_service

    captured = {}

    def fake_kiwix(**kwargs):
        captured.update(kwargs)
        return {
            "success": True,
            "humanized": "Simple clear sentence with citations kept intact (Smith, 2020).",
            "humanizedText": "Simple clear sentence with citations kept intact (Smith, 2020).",
            "rewritten": "Simple clear sentence with citations kept intact (Smith, 2020).",
        }

    monkeypatch.setattr(humanize_service, "run_kiwix_pipeline", fake_kiwix)
    res = humanize_service.HumanizationService.humanize(
        text="Original academic paragraph (Smith, 2020).",
        provider="clever",
        style="clear_structured",
        tone="clear_structured",
        verify_zerogpt=False,
    )
    assert res["provider"] == "clever"
    assert res["writingStyle"] == "clear_structured"
    assert captured["tone"] == "academic"
    assert captured["intensity"] == "balanced"


def test_humanize_dual_versions_selects_lowest_ai_best_pick(monkeypatch):
    from services import humanize_service
    from services import pre_ai_guard

    monkeypatch.setattr(
        pre_ai_guard,
        "ensure_human_written",
        lambda **kw: {
            "text": "Version one human scholarly prose (Smith, 2020).",
            "zerogpt": {"ok": True, "fake_percentage": 18.0, "flagged_sentences": ["s1"]},
        },
    )
    monkeypatch.setattr(
        humanize_service,
        "run_kiwix_pipeline",
        lambda **kw: {
            "humanized": "Version two varied scholarly prose (Smith, 2020).",
            "zerogpt": {"ok": True, "fake_percentage": 0.0, "flagged_sentences": []},
        },
    )

    out = humanize_service.HumanizationService.humanize_dual_versions(
        text="Original AI paragraph (Smith, 2020).",
        writing_style="clear_structured",
        provider="groq",
    )
    assert out["success"] is True
    assert out["writing_style"] == "clear_structured"
    assert len(out["versions"]) == 2
    assert out["recommended_index"] == 1
    assert out["versions"][0]["is_best_pick"] is False
    assert out["versions"][1]["is_best_pick"] is True
    assert out["versions"][1]["ai_percent"] == 0.0


def test_humanize_dual_versions_never_returns_unchanged_original_when_guard_returns_input(monkeypatch):
    from services import humanize_service, pre_ai_guard

    original = (
        "In this study, we evaluated the efficacy and acceptance of an augmented reality "
        "conversational agent for individualized retail marketing within urban shopping malls. "
        "Furthermore, it is crucial to note that consumers utilize interactive AI tools to leverage personalization [1, 5]."
    )

    monkeypatch.setattr(
        pre_ai_guard,
        "ensure_human_written",
        lambda **kwargs: {
            "text": original,
            "zerogpt": {"ok": True, "fake_percentage": 100.0, "flagged_sentences": [original]},
        },
    )
    monkeypatch.setattr(
        humanize_service.provider_manager,
        "generate",
        lambda **kwargs: (
            "We tested an augmented reality shopping assistant inside busy city retail centres "
            "to gauge shopper uptake. Because visitors increasingly expect tailored guidance, "
            "these interactive tools noticeably shift how people browse storefronts [1, 5]."
        ),
    )
    monkeypatch.setattr(
        humanize_service,
        "run_kiwix_pipeline",
        lambda **kwargs: {
            "humanized": (
                "Field trials across city malls examined shopper responses to an AR conversational guide. "
                "Personalization remains central to retail engagement when digital kiosks operate in physical stores [1, 5]."
            ),
            "zerogpt": {"ok": True, "fake_percentage": 14.0, "flagged_sentences": []},
        },
    )
    monkeypatch.setattr(
        humanize_service,
        "check_zerogpt",
        lambda txt: {"ok": True, "fake_percentage": 18.0, "flagged_sentences": []},
    )

    res = humanize_service.HumanizationService.humanize_dual_versions(
        text=original,
        writing_style="normal",
        provider="auto",
    )
    assert res["success"] is True
    assert res["versions"][0]["text"].strip() != original.strip()
    assert res["versions"][1]["text"].strip() != original.strip()
    assert res["versions"][0]["text"].strip() != res["versions"][1]["text"].strip()
