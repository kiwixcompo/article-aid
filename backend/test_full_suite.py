"""
Comprehensive verification test suite for the Multi-Provider Humanization Engine.
"""
import sys
import os
import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services.providers.manager import provider_manager
from services.providers.gemini_provider import GeminiProvider
from services.providers.cloudflare_provider import CloudflareProvider
from services.providers.base import AuthenticationError, QuotaExceededError
from services.content_preserver import ContentPreserver
from services.quality_analyzer import WritingQualityAnalyzer
from services.humanize_service import HumanizationService

BASE_URL = "http://127.0.0.1:8000"

def test_1_groq_primary():
    print("\n[TEST 1] Groq Primary Provider Check...")
    groq = provider_manager.get_provider("groq")
    assert groq is not None
    assert groq.is_configured() is True
    assert groq.is_free_tier() is True
    assert groq.get_default_model() == "openai/gpt-oss-120b"
    print("  -> Groq is active, configured with existing key, and set as primary.")

def test_2_gemini_unconfigured_safety():
    print("\n[TEST 2] Gemini Unconfigured State Safety Check...")
    gemini = provider_manager.get_provider("gemini")
    assert gemini is not None
    assert gemini.is_configured() is False
    try:
        gemini.generate("Test prompt")
        assert False, "Should have raised AuthenticationError"
    except AuthenticationError as e:
        print(f"  -> Correctly rejected without key: {e}")

def test_3_cloudflare_unconfigured_safety():
    print("\n[TEST 3] Cloudflare Unconfigured State Safety Check...")
    cf = provider_manager.get_provider("cloudflare")
    assert cf is not None
    assert cf.is_configured() is False
    try:
        cf.generate("Test prompt")
        assert False, "Should have raised AuthenticationError"
    except AuthenticationError as e:
        print(f"  -> Correctly rejected without credentials: {e}")

def test_4_content_preserver_fidelity():
    print("\n[TEST 4] Content Preserver Token Fidelity Check...")
    test_cases = [
        "Visit https://arxiv.org/abs/2103.00020 or email author@mit.edu for details.",
        "As demonstrated by (Kwon et al., 2021) and Smith and Jones (2019), efficiency was 98.4% (p < 0.001) [1, 2-4].",
        "Cost was $45,000 USD (or €42,000) for N = 500 patients.",
        "Run `import numpy as np` inside ```python\nprint(1)\n``` code block.",
        "Crucial gene expression for FOXP2 and BRCA1.",
    ]
    full_sample = "\n\n".join(test_cases)
    masked, token_map = ContentPreserver.protect(full_sample, custom_keywords=["FOXP2", "BRCA1"])
    restored, missing = ContentPreserver.restore(masked, token_map)
    assert restored == full_sample
    assert len(missing) == 0
    print(f"  -> Successfully protected and restored {len(token_map)} tokens with 100% fidelity.")

def test_5_quality_analyzer_dimensions():
    print("\n[TEST 5] Writing Quality Review (10 Dimensions)...")
    sample = (
        "We tested the new algorithm across 40 trials. Errors dropped significantly. "
        "However, more testing is needed before clinical deployment."
    )
    report = WritingQualityAnalyzer.analyze(sample)
    dims = report["dimensions"]
    assert len(dims) == 10
    assert "burstiness" in dims
    assert "vocabulary_richness" in dims
    assert "cliche_density" in dims
    assert "transition_diversity" in dims
    assert "passive_voice" in dims
    assert "readability" in dims
    assert "structural_asymmetry" in dims
    assert "conciseness" in dims
    assert "cadence_authenticity" in dims
    assert "meaning_preservation" in dims
    assert "disclaimer" in report
    print(f"  -> 10 dimensions evaluated. Overall Score: {report['overall_score']}/100")
    print(f"  -> Disclaimer verified: '{report['disclaimer'][:60]}...'")

def test_6_http_endpoints():
    print("\n[TEST 6] Live FastAPI HTTP Endpoints...")
    # Providers endpoint
    res_prov = httpx.get(f"{BASE_URL}/api/humanize/providers")
    assert res_prov.status_code == 200
    p_data = res_prov.json()
    assert any(p["id"] == "groq" and p["configured"] is True for p in p_data["providers"])
    print("  -> GET /api/humanize/providers: OK")

    # Usage endpoint
    res_usage = httpx.get(f"{BASE_URL}/api/humanize/usage")
    assert res_usage.status_code == 200
    u_data = res_usage.json()
    assert u_data["free_only_mode"] is True
    assert u_data["words_remaining"] > 0
    print(f"  -> GET /api/humanize/usage: OK (Words Remaining: {u_data['words_remaining']})")

    # Profiles endpoint
    res_prof = httpx.get(f"{BASE_URL}/api/humanize/profiles")
    assert res_prof.status_code == 200
    assert len(res_prof.json()["modes"]) >= 5
    assert len(res_prof.json()["tones"]) >= 10
    assert len(res_prof.json()["styles"]) >= 9
    print("  -> GET /api/humanize/profiles: OK")

    # Analyze quality endpoint
    res_qa = httpx.post(
        f"{BASE_URL}/api/humanize/analyze-quality",
        json={"text": "This is a clean, direct sentence. It tests readability."}
    )
    assert res_qa.status_code == 200
    assert res_qa.json()["overall_score"] > 0
    print("  -> POST /api/humanize/analyze-quality: OK")

    # Humanize process endpoint
    res_proc = httpx.post(
        f"{BASE_URL}/api/humanize/process",
        json={
            "text": "Furthermore, it is pivotal to delve into modern medicine (Smith et al., 2021). Results showed a 15.3% improvement.",
            "provider": "auto",
            "mode": "academic",
            "tone": "academic",
            "style": "balanced",
        }
    )
    assert res_proc.status_code == 200
    proc_data = res_proc.json()
    assert proc_data["success"] is True
    assert proc_data["provider"] == "groq"
    assert "Smith et al., 2021" in proc_data["humanizedText"]
    assert "qualityReview" in proc_data
    print("  -> POST /api/humanize/process: OK (Returned humanized text with citations intact)")

def run_all():
    print("=== STARTING MULTI-PROVIDER HUMANIZATION ENGINE VERIFICATION ===")
    test_1_groq_primary()
    test_2_gemini_unconfigured_safety()
    test_3_cloudflare_unconfigured_safety()
    test_4_content_preserver_fidelity()
    test_5_quality_analyzer_dimensions()
    test_6_http_endpoints()
    print("\n=== ALL VERIFICATION TESTS PASSED SUCCESSFULLY! ===")

if __name__ == "__main__":
    run_all()
