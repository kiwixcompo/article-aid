import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services.providers.manager import provider_manager
from services.content_preserver import ContentPreserver
from services.quality_analyzer import WritingQualityAnalyzer
from services.humanize_prompts import HumanizationPromptManager
from services.humanize_service import HumanizationService

def run_tests():
    print("--- 1. Testing Provider Manager Status ---")
    statuses = provider_manager.list_providers_status()
    for s in statuses:
        print(f"Provider: {s['name']} | Configured: {s['configured']} | Free Tier: {s['free_tier']}")

    print("\n--- 2. Testing Content Preserver (Token Masking & Restoration) ---")
    sample_text = (
        "According to Smith et al. (2020), hypertension affected 42.5% of subjects (p < 0.01). "
        "Visit https://example.com/study or email research@lab.org for data [1, 2]. Code: `result = True`."
    )
    masked, token_map = ContentPreserver.protect(sample_text, custom_keywords=["hypertension"])
    print(f"Original Text: {sample_text}")
    print(f"Masked Text: {masked}")
    print(f"Tokens mapped: {len(token_map)}")

    restored, missing = ContentPreserver.restore(masked, token_map)
    assert restored == sample_text, f"Restoration mismatch! Got: {restored}"
    assert len(missing) == 0
    print("Content Preserver test PASSED! 100% token fidelity.")

    print("\n--- 3. Testing Writing Quality Analyzer ---")
    report = WritingQualityAnalyzer.analyze(sample_text)
    print(f"Overall Quality Score: {report['overall_score']}/100")
    print(f"Cadence score: {report['dimensions']['cadence_authenticity']['score']}")
    print(f"Burstiness: {report['dimensions']['burstiness']['score']}")
    print(f"Recommendations: {report['recommendations']}")
    assert "dimensions" in report
    print("Writing Quality Analyzer test PASSED!")

    print("\n--- 4. Testing End-to-End Humanization (via Groq Primary) ---")
    ai_text = (
        "Furthermore, it is pivotal to delve into the intricate tapestry of modern technology. "
        "Artificial intelligence plays a crucial role in revolutionizing the healthcare landscape (Johnson et al., 2022). "
        "Moreover, it is worth noting that patient outcomes improved by 18.4%."
    )
    res = HumanizationService.humanize(
        text=ai_text,
        mode="standard",
        tone="academic",
        style="balanced",
        provider="auto",
        verify_zerogpt=False,
    )
    print(f"Success: {res['success']}")
    print(f"Provider used: {res['provider']}")
    print(f"Model used: {res['model']}")
    print(f"Original Words: {res['wordCount']['original']}")
    print(f"Humanized Words: {res['wordCount']['rewritten']}")
    print(f"Humanized Output:\n{res['humanizedText']}")
    print(f"Preserved elements count: {res['preserved_elements_count']}")
    print(f"Quality Score: {res['qualityReview']['overall_score']}")
    assert res["success"] is True
    assert res["provider"] == "groq"
    assert "Johnson et al., 2022" in res["humanizedText"]
    print("End-to-End Humanization test PASSED!")

if __name__ == "__main__":
    run_tests()
