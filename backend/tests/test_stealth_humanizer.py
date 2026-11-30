"""
Tests for Stealth Mode humanizer:
  1. Local CPU ONNX multi-detector surrogate ensemble (StealthSurrogateEnsemble)
  2. Cloud + Surrogate Best-of-N pipeline (run_stealth_pipeline)
  3. ProviderManager & HumanizationService routing + basic/stealth/undetectable tiers
  4. FastAPI /api/humanize/{profiles,surrogate-analyze,process} endpoints
  5. Real quantized CPU ONNX end-to-end discrimination check
"""
from __future__ import annotations

from typing import List
from fastapi.testclient import TestClient

from main import app
import services.humanize_service as humanize_service
import services.stealth_humanizer as sh
from services.stealth_surrogate import (
    FLUENCY_PPL_CEIL,
    StealthSurrogateEnsemble,
    _split_word_windows,
    _strip_tokens_for_semantic,
    get_stealth_surrogate,
)
from services.providers.manager import provider_manager


# ---------------------------------------------------------------------------
# Helpers & Fixtures
# ---------------------------------------------------------------------------
AI_TEXT_SAMPLE = (
    "In today's rapidly evolving academic landscape, it is crucial to note that "
    "federated learning plays a pivotal role in safeguarding clinical patient data "
    "(Smith et al., 2021). Furthermore, decentralized optimization frameworks foster "
    "seamless cross-institutional collaboration, underscoring their transformative "
    "potential across 42 hospitals with p < 0.001. Moreover, this multifaceted "
    "paradigm serves as a testament to privacy-preserving medical innovation."
)

HUMAN_TEXT_SAMPLE = (
    "Hospitals rarely share raw patient charts across state lines, yet federated "
    "training lets forty-two clinics fit one shared diagnostic model without moving "
    "records off local servers (Smith et al., 2021). In our benchmark runs (p < 0.001), "
    "local gradient averaging matched centralized training within one percentage point."
)

LONG_DOC_WITH_TABLE = (
    "Early wireless sensor networks struggled with battery depletion during continuous "
    "telemetry broadcasts across rural watersheds (Chen et al., 2019). Field trials across "
    "18 monitoring stations showed duty-cycling reduced radio draw by 43.5% without losing "
    "peak flood alerts at https://example.org/hydrology using the StealthRL protocol.\n\n"
    "| Node Tier | Duty Cycle (%) | Battery Life (Days) |\n"
    "| :--- | :---: | ---: |\n"
    "| Relay-A | 12.5 | 184 |\n"
    "| Edge-B | 6.0 | 312 |\n\n"
    "Subsequent hardware revisions shifted packet aggregation directly onto low-power "
    "microcontrollers so upstream gateways only woke during threshold crossings. Operators "
    "reported fewer dropped frames once seasonal canopy interference stabilized in late "
    "autumn measurements across the valley."
)


def _make_fake_surrogate(score_map=None, default_risk=0.72, sim_default=0.88):
    score_map = score_map or {}

    def clf_fn(spec_key: str, texts: List[str]) -> List[float]:
        out = []
        for t in texts:
            val = None
            for substr, s in score_map.items():
                if substr in t:
                    val = s
                    break
            if val is None:
                val = default_risk
            # slightly differentiate models so per-clf keys remain realistic
            offset = {"fakespot": 0.0, "tmr": -0.02, "e5_small": 0.02}.get(spec_key, 0.0)
            out.append(max(0.01, min(0.99, val + offset)))
        return out

    def curv_fn(text: str):
        for substr, s in score_map.items():
            if substr in text:
                disc = -0.6 + 2.2 * s
                ppl = 135.0 if s < 0.35 else 38.0
                return disc, ppl
        return 0.9, 55.0

    def sim_fn(ref: str, cands: List[str]) -> List[float]:
        res = []
        for c in cands:
            if "DRIFT_OFF_TOPIC" in c:
                res.append(0.42)
            else:
                res.append(sim_default)
        return res

    return StealthSurrogateEnsemble(
        custom_classifier_fn=clf_fn,
        custom_curvature_fn=curv_fn,
        custom_similarity_fn=sim_fn,
    )


# ---------------------------------------------------------------------------
# 1. Surrogate Ensemble Unit Tests
# ---------------------------------------------------------------------------
def test_split_word_windows_and_semantic_strip():
    long_text = " ".join([f"Sentence {i} discusses experimental measurements." for i in range(60)])
    windows = _split_word_windows(long_text, window_words=80)
    assert len(windows) >= 4
    assert all(len(w.split()) <= 85 for w in windows)

    raw_tokens = "Metrics __AID_TOKEN_0__ and [[TABLE_BLOCK_1]] improved."
    cleaned = _strip_tokens_for_semantic(raw_tokens)
    assert "__AID_TOKEN_" not in cleaned
    assert "TABLE_BLOCK" not in cleaned
    assert "Metrics and improved." == cleaned


def test_discrepancy_to_ai_prob_monotonic_and_bounded():
    low = StealthSurrogateEnsemble.discrepancy_to_ai_prob(-0.9, 140.0)
    mid = StealthSurrogateEnsemble.discrepancy_to_ai_prob(0.65, 65.0)
    high = StealthSurrogateEnsemble.discrepancy_to_ai_prob(1.7, 30.0)
    assert 0.0 <= low < mid < high <= 1.0


def test_evaluate_batch_weighted_scoring_and_fluency_guard():
    def clf_fn(key: str, texts: List[str]) -> List[float]:
        return [0.20 if "clean" in t else 0.25 for t in texts]

    def curv_fn(text: str):
        if "garbled" in text:
            return -0.5, FLUENCY_PPL_CEIL + 320.0
        return -0.5, 95.0

    ens = StealthSurrogateEnsemble(
        custom_classifier_fn=clf_fn,
        custom_curvature_fn=curv_fn,
        custom_similarity_fn=lambda ref, cands: [0.91 for _ in cands],
    )
    rows = ens.evaluate_batch(["clean prose sample", "garbled prose sample"], reference_text="orig")
    assert len(rows) == 2
    assert rows[1]["stealth_risk_percent"] > rows[0]["stealth_risk_percent"]
    assert rows[0]["classifiers"].keys() == {"fakespot", "tmr", "e5_small"}
    assert rows[0]["semantic_similarity"] == 0.91


def test_find_flagged_sentences_short_context_and_ordering():
    seen_windows = []

    def clf_fn(key: str, texts: List[str]) -> List[float]:
        seen_windows.extend(texts)
        return [0.82 if "predictable pattern" in t else 0.18 for t in texts]

    ens = StealthSurrogateEnsemble(custom_classifier_fn=clf_fn)
    passage = (
        "Clinicians logged daily outcomes carefully. "
        "It worked well. "
        "This highlights a predictable pattern across sites.\n\n"
        "A secondary predictable pattern emerged in ward two during morning checks."
    )
    flagged = ens.find_flagged_sentences(passage, threshold=0.55, max_sentences=5)
    assert len(flagged) == 2
    assert all(item["ai_percent"] >= 55.0 for item in flagged)
    # Verify short middle sentence ("It worked well.") received neighbor context
    short_windows = [w for w in seen_windows if "It worked well." in w]
    assert any("Clinicians logged daily outcomes carefully." in w for w in short_windows)


def test_similarity_fallback_without_minilm(monkeypatch):
    ens = StealthSurrogateEnsemble()
    monkeypatch.setattr(ens._pool, "get", lambda **kw: (_ for _ in ()).throw(RuntimeError("no onnx")))
    sims = ens.compute_similarities(
        "clinical trial lowered blood pressure significantly",
        ["clinical trial lowered blood pressure", "unrelated galaxy telescope spectra"],
    )
    assert sims[0] > sims[1]
    assert 0.0 <= sims[1] <= 1.0


# ---------------------------------------------------------------------------
# 2. run_stealth_pipeline Unit Tests
# ---------------------------------------------------------------------------
def test_best_of_n_rejects_cliche_and_low_similarity_candidates():
    cliche_cand = (
        "Furthermore, in today's landscape of research, it is crucial to note __AID_TOKEN_0__ "
        "delves into a rich tapestry of distributed methods across __AID_TOKEN_1__ clinics, "
        "underscoring multifaceted clinical privacy benefits that foster seamless cross-site "
        "collaboration across hospital deployments without transferring patient charts."
    )
    drift_cand = (
        "DRIFT_OFF_TOPIC completely unrelated astrophysics story __AID_TOKEN_0__ __AID_TOKEN_1__ "
        "measuring distant pulsar radio emissions through interferometric arrays and cold silicon "
        "detectors far outside clinical informatics across forty-two mountain observatories."
    )
    clean_cand = (
        "Clinics pooled model updates locally while keeping sensitive patient charts on internal "
        "hospital servers __AID_TOKEN_0__, and distributed optimization closely matched "
        "centralized diagnostic accuracy across __AID_TOKEN_1__ hospital benchmarks without moving "
        "raw clinical records across state boundaries."
    )

    surrogate = _make_fake_surrogate(
        score_map={
            "delves into a tapestry": 0.14,  # low raw detector score, but full of AI cliché tells
            "DRIFT_OFF_TOPIC": 0.08,         # low detector score, but low semantic similarity
            "Clinics pooled model updates": 0.16,
            "safeguarding clinical": 0.92,
        }
    )

    calls = {"idx": 0}
    cands = [cliche_cand, drift_cand, clean_cand]

    def fake_llm(system, user, provider, model, api_key, temp):
        if "Extract ONLY the exact factual claims" in system:
            return "- Clinics keep records on local servers __AID_TOKEN_0__ __AID_TOKEN_1__"
        if "expressing ONLY the exact facts" in system:
            return clean_cand
        val = cands[calls["idx"] % len(cands)]
        calls["idx"] += 1
        return val

    res = sh.run_stealth_pipeline(
        text=AI_TEXT_SAMPLE,
        stealth_tier="stealth",
        readability="university",
        purpose="academic paper",
        verify_zerogpt=False,
        max_iterations=0,
        surrogate=surrogate,
        llm_fn=fake_llm,
    )
    assert res["success"] is True
    assert "Clinics pooled model updates" in res["humanized"]
    assert "(Smith et al., 2021)" in res["humanized"]
    assert "42" in res["humanized"] or "p < 0.001" in res["humanized"]
    assert res["surrogateMetrics"]["after"]["stealth_risk_percent"] < res["surrogateMetrics"]["before"]["stealth_risk_percent"]


def test_blind_distill_compose_wins_when_strongest():
    surrogate = _make_fake_surrogate(
        score_map={
            "Direct rewrite": 0.61,
            "Forty-two clinics": 0.09,
            "safeguarding clinical": 0.90,
        }
    )

    def fake_llm(system, user, provider, model, api_key, temp):
        if "Extract ONLY the exact factual claims" in system:
            return "- Forty-two hospitals trained shared weights locally __AID_TOKEN_0__ __AID_TOKEN_1__."
        if "expressing ONLY the exact facts" in system:
            return (
                "Forty-two clinics trained shared weights locally without copying patient charts "
                "across hospital boundaries __AID_TOKEN_0__. Cross-site averaging protected patient "
                "privacy and preserved diagnostic precision across every participating ward __AID_TOKEN_1__."
            )
        return (
            "Direct rewrite kept similar framing across forty-two clinics without exporting raw "
            "patient charts __AID_TOKEN_0__ while evaluating diagnostic precision across participating "
            "medical centers __AID_TOKEN_1__ carefully."
        )

    res = sh.run_stealth_pipeline(
        text=AI_TEXT_SAMPLE,
        stealth_tier="stealth",
        max_iterations=0,
        verify_zerogpt=False,
        surrogate=surrogate,
        llm_fn=fake_llm,
    )
    assert "Forty-two clinics trained shared weights" in res["humanized"]
    assert res["chunkTelemetry"][0]["winner"] == "blind_reauthor"


def test_surgical_mutation_is_monotonic_and_respects_similarity_guard():
    # Pass 0 produces sentence 1 still flagged; round 1 proposes regression/drift (rejected);
    # round 2 proposes cleaner rewrite (accepted).
    two_sent = (
        "Hospital networks kept local patient records on premise while averaging model gradients. "
        "NEEDS_SURGERY uniform sentence triggers local classifier flags consistently."
    )
    surrogate = _make_fake_surrogate(
        score_map={
            "DRIFT_OFF_TOPIC": 0.05,
            "NEEDS_SURGERY": 0.85,
            "PATCHED_CLEAN": 0.12,
            "Hospital networks": 0.18,
        }
    )

    surg_round = {"n": 0}

    def fake_llm(system, user, provider, model, api_key, temp):
        if "FLAGGED SENTENCES TO REWRITE" in user:
            surg_round["n"] += 1
            if surg_round["n"] == 1:
                return "1. DRIFT_OFF_TOPIC completely unrelated astrophysics story that violates similarity."
            return "1. PATCHED_CLEAN varied syntax drops predictability cleanly."
        if "Extract ONLY the exact factual claims" in system:
            return ""
        return two_sent

    res = sh.run_stealth_pipeline(
        text="Original federated medical prose discussing local training networks across hospitals for safety.",
        stealth_tier="stealth",
        max_iterations=2,
        target_ai_percent=10.0,
        verify_zerogpt=False,
        surrogate=surrogate,
        llm_fn=fake_llm,
    )
    assert "PATCHED_CLEAN" in res["humanized"]
    assert "DRIFT_OFF_TOPIC" not in res["humanized"]
    # Round 1 rejected, Round 2 accepted
    assert res["iterationLog"][1]["accepted"] is False
    assert res["iterationLog"][2]["accepted"] is True


def test_multi_chunk_preserves_markdown_table_citations_urls_and_keywords(monkeypatch):
    monkeypatch.setattr(sh, "check_zerogpt", lambda t: {
        "ok": False, "fake_percentage": None, "ai_percentage": None,
        "feedback": "Detector unreachable", "error": "timeout", "flagged_sentences": [],
    })
    surrogate = _make_fake_surrogate(default_risk=0.22)

    def fake_llm(system, user, provider, model, api_key, temp):
        if "Extract ONLY the exact factual claims" in system:
            return ""
        # Echo placeholder tokens found in this chunk with reworded prose
        import re
        tokens = " ".join(re.findall(r"__AID_TOKEN_\d+__|\[\[TABLE_BLOCK_\d+\]\]", user))
        if "Early wireless sensor" in user or "__AID_TOKEN_" in user and "valley" not in user:
            return f"Field telemetry across rural basins trimmed radio consumption significantly {tokens}."
        return f"Updated microcontroller firmware held gateway nodes asleep until river gauges crossed thresholds {tokens}."

    res = sh.run_stealth_pipeline(
        text=LONG_DOC_WITH_TABLE,
        stealth_tier="basic",
        custom_keywords=["StealthRL"],
        verify_zerogpt=True,
        surrogate=surrogate,
        llm_fn=fake_llm,
    )
    out = res["humanized"]
    assert "(Chen et al., 2019)" in out
    assert "43.5%" in out
    assert "https://example.org/hydrology" in out
    assert "StealthRL" in out
    assert "| Relay-A | 12.5 | 184 |" in out
    assert out.count("| Relay-A | 12.5 | 184 |") == 1  # never duplicated across chunks
    assert res["verified"] is False
    assert res["finalAiPercent"] is None
    assert res["zerogpt"]["ok"] is False
    assert res["stealthTier"] == "basic"
    assert len(res["iterationLog"]) == 1  # basic = 0 surgical rounds


# ---------------------------------------------------------------------------
# 3. Service Routing & ProviderManager Integration
# ---------------------------------------------------------------------------
def test_humanize_service_stealth_routing_and_aliases(monkeypatch):
    captured = {}

    def fake_stealth(**kw):
        captured.update(kw)
        return {"success": True, "engine": "stealth", "humanized": "Stealth ok."}

    monkeypatch.setattr(humanize_service, "run_stealth_pipeline", fake_stealth)
    res = humanize_service.HumanizationService.humanize(
        text="Clinical systems need careful validation.",
        provider="stealth",
        llm_provider="gemini",
        model="stealth-basic",
        stealth_tier="basic",
        readability="doctorate",
        purpose="academic paper",
        verify_zerogpt=False,
    )
    assert res["humanized"] == "Stealth ok."
    assert captured["stealth_tier"] == "basic"
    assert captured["readability"] == "doctorate"
    assert captured["purpose"] == "academic paper"
    assert captured["provider"] == "gemini"
    assert captured["model"] is None  # stealth-basic sentinel does not leak to backbone
    assert captured["max_iterations"] is None  # basic preserves surgical_rounds=0

    assert provider_manager.get_provider("stealth").name == "stealth"
    assert provider_manager.get_provider("undetectable").name == "stealth"
    assert provider_manager.get_provider("stealth_surrogate").name == "stealth"


# ---------------------------------------------------------------------------
# 4. FastAPI Endpoints (/profiles, /surrogate-analyze, /process)
# ---------------------------------------------------------------------------
def test_fastapi_stealth_endpoints(monkeypatch):
    fake_surrogate = _make_fake_surrogate(default_risk=0.29)
    monkeypatch.setattr("routers.humanize.get_stealth_surrogate", lambda: fake_surrogate)
    monkeypatch.setattr(
        humanize_service,
        "run_stealth_pipeline",
        lambda **kw: {
            "success": True,
            "engine": "stealth",
            "provider": "stealth",
            "model": f"stealth-{kw.get('stealth_tier') or 'stealth'}",
            "original": kw["text"],
            "humanized": "Rewritten naturally across clinics.",
            "rewritten": "Rewritten naturally across clinics.",
            "originalText": kw["text"],
            "humanizedText": "Rewritten naturally across clinics.",
            "wordCount": {"original": 6, "rewritten": 4},
            "processingTime": 0.15,
            "surrogateMetrics": {"before": {"stealth_risk_percent": 74.0}, "after": {"stealth_risk_percent": 29.0}},
        },
    )

    with TestClient(app) as client:
        r_prov = client.get("/api/humanize/providers")
        assert r_prov.status_code == 200
        ids = {p["id"] for p in r_prov.json()["providers"]}
        assert "stealth" in ids

        r_prof = client.get("/api/humanize/profiles")
        assert r_prof.status_code == 200
        prof = r_prof.json()
        assert {t["key"] for t in prof["stealth_tiers"]} == {"basic", "stealth", "undetectable"}
        assert len(prof["readabilities"]) == 5
        assert len(prof["purposes"]) == 10

        r_scan = client.post(
            "/api/humanize/surrogate-analyze",
            json={"text": AI_TEXT_SAMPLE, "original_text": HUMAN_TEXT_SAMPLE},
        )
        assert r_scan.status_code == 200
        scan_body = r_scan.json()
        assert scan_body["ok"] is True
        assert 0.0 < scan_body["stealth_risk_percent"] < 45.0
        assert set(scan_body["classifiers"].keys()) == {"fakespot", "tmr", "e5_small"}

        r_proc = client.post(
            "/api/humanize/process",
            json={
                "text": "Hospital AI deployment demands robust governance.",
                "provider": "stealth",
                "stealth_tier": "undetectable",
                "readability": "doctorate",
                "purpose": "academic paper",
                "verify_zerogpt": False,
            },
        )
        assert r_proc.status_code == 200
        body = r_proc.json()
        assert body["success"] is True
        assert body["engine"] == "stealth"
        assert "undetectable" in body["model"]


# ---------------------------------------------------------------------------
# 5. Live Local CPU Quantized ONNX Smoke Test
# ---------------------------------------------------------------------------
def test_real_cpu_onnx_surrogate_discriminates_ai_vs_human():
    ens = get_stealth_surrogate()
    raw_ai = (
        "In today's rapidly evolving healthcare landscape, artificial intelligence plays a "
        "pivotal role in transforming clinical decision-making workflows. Furthermore, machine "
        "learning algorithms leverage vast repositories of patient records to foster seamless "
        "diagnostic precision, underscoring their transformative potential across institutions. "
        "It is worth noting that these multifaceted frameworks paves the way for unprecedented "
        "efficiency gains while navigating intricate operational challenges."
    )
    human_prose = (
        "Hospital billing clerks rarely welcome another software dashboard, mostly because two "
        "extra clicks per chart add nearly forty minutes to an overnight shift. When St. Jude's "
        "piloted triage alerts in March 2016, nurses muted half the pop-ups inside ten days. "
        "Only after an intern trimmed alert triggers to abnormal lactate readings did floor adoption "
        "climb back above seventy percent."
    )
    batch = ens.evaluate_batch([raw_ai, human_prose], reference_text=raw_ai, include_gpt2=True)
    ai_res, hum_res = batch[0], batch[1]

    assert set(ai_res["classifiers"].keys()) == {"fakespot", "tmr", "e5_small"}
    if ai_res["gpt2_perplexity"] is not None:
        assert hum_res["gpt2_perplexity"] is not None
        assert ai_res["fast_detect_curvature"] is not None
    assert 0.0 <= hum_res["semantic_similarity"] <= 1.0
    assert ai_res["stealth_risk_percent"] > hum_res["stealth_risk_percent"] + 25.0


def test_groq_list_models_filters_orpheus_and_prioritizes_chat(monkeypatch):
    import httpx
    import services.llm_service as llm_service

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "data": [
                    {"id": "canopylabs/orpheus-v1-english", "active": True},
                    {"id": "whisper-large-v3", "active": True},
                    {"id": "playai-tts", "active": True},
                    {"id": "meta-llama/llama-guard-4-12b", "active": True},
                    {"id": "qwen/qwen3.8-27b", "active": True},
                    {"id": "openai/gpt-oss-20b", "active": True},
                    {"id": "openai/gpt-oss-120b", "active": True},
                ]
            }

    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResp())
    res = llm_service.list_provider_models("groq", passed_key="gsk_test_dummy")
    assert res["models"] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
    assert all("orpheus" not in m and "whisper" not in m and "guard" not in m for m in res["models"])


def test_groq_provider_skips_orpheus_and_recovers_from_model_terms_required(monkeypatch):
    import sys
    import types
    from services.providers.groq_provider import GroqProvider

    seen_models = []

    class _FakeMsg:
        content = "Clean Groq response."

    class _FakeChoice:
        message = _FakeMsg()

    class _FakeResp:
        choices = [_FakeChoice()]

    class _FakeCompletions:
        def create(self, **kw):
            m = kw["model"]
            seen_models.append(m)
            if m == "gated/custom-model":
                raise RuntimeError(
                    "Error code: 400 - {'error': {'message': 'requires terms acceptance', 'code': 'model_terms_required'}}"
                )
            return _FakeResp()

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeGroq:
        def __init__(self, **kw):
            self.chat = _FakeChat()

    fake_mod = types.ModuleType("groq")
    fake_mod.Groq = _FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_mod)

    prov = GroqProvider()
    out1 = prov.generate("Hello", model="canopylabs/orpheus-v1-english", api_key="gsk_test_dummy")
    assert out1 == "Clean Groq response."
    assert seen_models == ["openai/gpt-oss-120b"]

    seen_models.clear()
    out2 = prov.generate("Hello", model="gated/custom-model", api_key="gsk_test_dummy")
    assert out2 == "Clean Groq response."
    assert seen_models == ["gated/custom-model", "openai/gpt-oss-120b"]
