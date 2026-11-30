"""Tests for the upgraded Kiwix Anti-Anchoring Humanizer Engine."""
from __future__ import annotations

from services import kiwix_humanizer as kh
from services.humanize_service import HumanizationService
from services.kiwix.llm import ArticleAidLLMClient


def test_contractions_and_uk():
    out = kh.post_process("It's clear we don't recognize the color or organize the center.")
    assert "it is" in out.lower() and "do not" in out
    assert "recognise" in out and "organise" in out and "centre" in out and "colour" in out


def test_numbers_and_connectors():
    out = kh.post_process("Three weeks ago, twenty years back. But we stayed.")
    assert "3 weeks" in out and "20 years" in out
    assert "However, we stayed." in out


def test_markdown_and_dash():
    out = kh.post_process("## Heading\n\nA **bold** idea—really.")
    assert "#" not in out and "**" not in out and "—" not in out
    assert "–" in out


def test_scanner_catches_signatures_and_academic_cliches():
    s = kh.scan(
        "Far from being a fault, it's not magic but method—and a tapestry. "
        "Against this backdrop, we build a richly instrumented system, creating unprecedented avenues. Why?"
    )
    assert "far_from" in s
    assert "not_x_but_y" in s
    assert "em_dash" in s
    assert "stock_words" in s
    assert "academic_cliche" in s
    assert "participial_tail" in s
    assert "rhetorical_q" in s
    assert "contraction" in s


def test_ngram_overlap_distinguishes_lazy_paraphrase_from_true_rewrite():
    orig = (
        "Early investigations into AR security framed the problem largely around the protection of individual user data "
        "and the isolation of private content within a single device."
    )
    lazy = (
        "Early investigations into AR security framed the challenge largely around the protection of individual user data "
        "and the isolation of private material within a single device."
    )
    true_rewrite = (
        "Initial security research focused primarily on keeping personal material separate on standalone headsets."
    )
    lazy_bg, lazy_tg, _ = kh.ngram_overlap(orig, lazy)
    rew_bg, rew_tg, _ = kh.ngram_overlap(orig, true_rewrite)
    assert lazy_bg > 70.0 and lazy_tg > 60.0
    assert rew_bg < 20.0 and rew_tg < 10.0


def test_blind_reauthor_triggers_when_direct_rewrite_is_too_close():
    orig = (
        "Virtual and augmented reality technologies have transitioned from niche entertainment tools "
        "to integral components of medical, industrial, and collaborative workflows in recent years. "
        "Their promise relies heavily on placing digital imagery cleanly inside a user viewport."
    )
    lazy_out = (
        "Virtual and augmented reality technologies have evolved from niche entertainment tools "
        "to integral components of medical, industrial, and collaborative workflows in recent years. "
        "Their promise relies heavily on placing digital imagery cleanly inside a user viewport."
    )

    class LazyThenBlindClient:
        last_provider = "groq"
        last_model = "mock-model"

        def complete(self, system: str, user: str, temperature: float = 0.9) -> str:
            if system.startswith(kh.DISTILL_SPEC):
                return "1. XR moved beyond games into clinical, industrial, and team use.\n2. Digital elements merge directly into what the viewer sees."
            if system.startswith(kh.COMPOSE_SPEC):
                return (
                    "What began as entertainment hardware now supports hospitals, factories and shared workspaces. "
                    "These headsets overlay synthetic graphics directly onto the viewer’s field of vision."
                )
            return lazy_out

    log: list[str] = []
    out = kh.rewrite_section(LazyThenBlindClient(), orig, log, max_passes=2)
    bg, tg, _ = kh.ngram_overlap(orig, out)
    assert bg < 30.0
    assert "hospitals" in out
    assert any("blind-reauthored" in entry for entry in log)


def test_unicode_accented_citation_preserved():
    text = "Consumer apps expose broader surfaces (Mendoza‑Ramírez et al., 2023) in everyday use at the center."
    out = kh.run_kiwix_pipeline(text=text, verify_zerogpt=False, use_llm=False)
    assert "(Mendoza‑Ramírez et al., 2023)" in out["humanized"]
    assert "centre" in out["humanized"]


def test_parse_title_headings_and_sections():
    article = (
        "# The Quiet Power\n\n"
        "Intro paragraph.\n\n"
        "## The Myth of the Productive Fog\n\n"
        "Body paragraph."
    )
    title, sections = kh.parse(article)
    assert title == "The Quiet Power"
    assert len(sections) == 2
    assert sections[0].heading is None
    assert sections[0].body == "Intro paragraph."
    assert sections[1].heading == "The Myth of the Productive Fog"
    assert sections[1].body == "Body paragraph."


def test_detector_unavailable_reports_unverified(monkeypatch):
    def fake_fail(_text: str):
        return {
            "ok": False,
            "fake_percentage": None,
            "ai_percentage": None,
            "feedback": "Detector unreachable",
            "error": "HTTP 503",
            "flagged_sentences": [],
        }

    monkeypatch.setattr(kh, "check_zerogpt", fake_fail)
    out = kh.run_kiwix_pipeline(
        text="It's clear we organize three weeks of experiments at the center.",
        verify_zerogpt=True,
        use_llm=False,
    )
    assert out["success"] is True
    assert out["verified"] is False
    assert out["finalAiPercent"] is None
    assert out["zerogpt"]["ok"] is False
    assert "organise" in out["humanized"]
    assert "3 weeks" in out["humanized"]
    assert "centre" in out["humanized"]


def test_citation_stat_url_and_custom_keyword_protection():
    text = (
        "According to (Venkatesan et al., 2021), we organize center trials for three weeks at "
        "https://example.org/analyze with p < 0.05 and 18.4% improvement."
    )
    out = kh.run_kiwix_pipeline(
        text=text,
        custom_keywords=["organize"],
        verify_zerogpt=False,
        use_llm=False,
    )
    hum = out["humanized"]
    assert "(Venkatesan et al., 2021)" in hum
    assert "https://example.org/analyze" in hum
    assert "p < 0.05" in hum
    assert "18.4%" in hum
    assert "organize" in hum
    assert "centre" in hum
    assert "3 weeks" in hum
    assert out["preservedTokensCount"] >= 4


def test_html_paragraph_normalization_and_humanization_service_routing():
    html = "<p>We don't recognize the color center.</p><p>Three weeks later, we analyzed data.</p>"
    out = HumanizationService.humanize(
        text=html,
        provider="kiwix",
        model="kiwix-rules-only",
        verify_zerogpt=False,
    )
    assert out["success"] is True
    assert out["engine"] == "kiwix"
    hum = out["humanized"]
    assert "<p>" not in hum
    assert "\n\n" in hum
    assert "recognise" in hum and "colour" in hum and "centre" in hum
    assert "3 weeks" in hum and "analysed" in hum


def test_article_aid_llm_client_uses_groq_and_skips_offline(monkeypatch):
    captured = {}

    class FakeGroq:
        name = "groq"
        def is_configured(self, api_key=None): return True
        def generate(self, prompt, system=None, model=None, api_key=None, **kwargs):
            captured["prompt"] = prompt
            captured["system"] = system
            captured["model"] = model
            return "We revised the text."
        def get_default_model(self): return "openai/gpt-oss-120b"

    class FakeOffline:
        name = "offline"
        def is_configured(self, api_key=None): return True
        def generate(self, *a, **kw):
            raise AssertionError("offline provider must never be called")

    monkeypatch.setattr("services.providers.manager.provider_manager._providers", {
        "groq": FakeGroq(),
        "offline": FakeOffline(),
    })

    client = ArticleAidLLMClient(provider="groq", model="kiwix-distributional-alignment")
    out = client.complete(kh.STYLE_SPEC, "Short test text.")
    assert out == "We revised the text."
    assert captured["model"] == "openai/gpt-oss-120b"
    assert kh.STYLE_SPEC in captured["system"]
    assert captured["prompt"] == "Short test text."


def test_kiwix_v3_rejects_fabricated_citations_and_broken_grammar():
    from services.kiwix import engine_v3 as kv3

    orig = "Machine learning cuts review times by 34.2% (Smith et al., 2021)."
    assert kv3._has_fabricated_citations(orig, "ML cuts review times [1].") is True
    assert kv3._has_fabricated_citations(orig, "ML cuts review times (Doe, 2023).") is True
    assert kv3._has_fabricated_citations(orig, "ML cuts review times (Smith et al., 2021).") is False

    assert kv3._looks_ungrammatical("Tools fail across healthcare.", orig) is True
    assert kv3._looks_ungrammatical("Decision makers face {missing} here.", orig) is True
    assert kv3._looks_ungrammatical("These tools reduced reading delays by 34.2%.", orig) is False
    assert kv3._sanitize_grammar("worries concerns about risks  has elicited attention p < 0.001.") == (
        "Worries about risks have elicited attention (p < 0.001)."
    )


def test_kiwix_v3_pipeline_closed_loop_zerogpt_and_citation_protection(monkeypatch):
    import json
    from services.kiwix import engine_v3 as kv3

    src = (
        "Artificial intelligence has rapidly transformed modern healthcare delivery (Smith et al., 2021). "
        "Machine learning models cut diagnosis time by 34.2% (p < 0.001)."
    )

    class MockClient:
        last_provider = "groq"
        last_model = "openai/gpt-oss-120b"

        def is_available(self):
            return True

        def complete(self, system: str, user: str, temperature: float = 0.9) -> str:
            if "concise 6-12 word" in system:
                return json.dumps({
                    "paras": [[
                        "AI reshaped medical data review __AID_TOKEN_0__",
                        "ML algorithms shortened scan time by __AID_TOKEN_1__ __AID_TOKEN_2__",
                    ]]
                })
            if "TEMPLATES:" in user:
                return json.dumps({
                    "paragraphs": [[
                        {
                            "template": "H_ATTN_SG",
                            "slots": {
                                "singular_noun_phrase": "Artificial intelligence __AID_TOKEN_0__",
                                "domain": "medicine and clinical care",
                            },
                        },
                        {
                            "template": "H_PROMISE_PCT",
                            "slots": {
                                "plural_methods": "Machine learning methods",
                                "action": "scan reading",
                                "target": "radiology records",
                                "metric": "reading time",
                                "pct": "__AID_TOKEN_1__ __AID_TOKEN_2__",
                            },
                        },
                    ]],
                    "backup_paragraphs": [[
                        {
                            "template": "H_EXAMINED",
                            "slots": {
                                "stakeholders": "clinicians",
                                "topic": "automated clinical triage __AID_TOKEN_0__",
                                "setting": "medical practice",
                            },
                        },
                        {
                            "template": "H_MAY_HELP",
                            "slots": {
                                "actors": "physicians",
                                "object_np": "patient scans",
                                "finding_np": "issues faster by __AID_TOKEN_1__ __AID_TOKEN_2__",
                            },
                        },
                    ]],
                })
            return (
                "Computer tools analyzing medical files have drawn hospital interest __AID_TOKEN_0__. "
                "Statistical classifiers lowered reading delays by __AID_TOKEN_1__ __AID_TOKEN_2__."
            )

    monkeypatch.setattr(kh, "ArticleAidLLMClient", lambda **kw: MockClient())

    # Stub lightweight ONNX surrogate so unit test does not load heavy models
    class FakeEns:
        def evaluate_batch(self, texts, reference_text=None, include_gpt2=False):
            return [
                {"stealth_risk_percent": 18.0 + i * 5.0, "semantic_similarity": 0.85, "classifiers": {"fakespot": 12.0, "tmr": 22.0}}
                for i, _ in enumerate(texts)
            ]

        def evaluate_text(self, text, reference_text=None, include_gpt2=False, include_sentences=True):
            return {"stealth_risk_percent": 18.0, "semantic_similarity": 0.85, "classifiers": {"fakespot": 12.0, "tmr": 22.0}}

        def compute_similarities(self, ref, cands):
            return [0.85 for _ in cands]

    monkeypatch.setattr(kv3, "get_stealth_surrogate", lambda: FakeEns())
    monkeypatch.setattr("services.stealth_surrogate.get_stealth_surrogate", lambda: FakeEns())

    zg_scores = iter([
        {"ok": True, "fake_percentage": 62.5, "ai_percentage": 62.5, "feedback": "Mixed", "flagged_sentences": ["Fake flagged"]},
        {"ok": True, "fake_percentage": 0.0, "ai_percentage": 0.0, "feedback": "Human", "flagged_sentences": []},
    ])
    monkeypatch.setattr(kh, "check_zerogpt", lambda txt: next(zg_scores))

    res = kh.run_kiwix_pipeline(
        text=src,
        stealth_tier="stealth",
        verify_zerogpt=True,
        max_iterations=2,
        target_ai_percent=15.0,
    )
    assert res["success"] is True
    assert res["engine"] == "kiwix"
    assert res["verified"] is True
    assert res["finalAiPercent"] == 0.0
    assert res["totalIterations"] == 2
    assert "(Smith et al., 2021)" in res["humanized"]
    assert "34.2%" in res["humanized"]
    assert "p < 0.001" in res["humanized"]
    assert res["surrogateMetrics"] is not None
    assert res["detectorMetrics"] is not None
    assert isinstance(res.get("versions"), list) and len(res["versions"]) >= 1
    rec_idx = res["recommended_version_index"]
    assert res["versions"][rec_idx]["is_best_pick"] is True


def test_kiwix_v3_until_zero_and_multi_version_selection(monkeypatch):
    import json
    from services.kiwix import engine_v3 as kv3

    src = (
        "Hospital workflow software has shortened waiting queues (Miller et al., 2022). "
        "Automated alerting improved triage accuracy by 21.5% across clinics."
    )

    class LoopClient:
        last_provider = "groq"
        last_model = "test-model"

        def __init__(self):
            self.calls = 0

        def is_available(self):
            return True

        def complete(self, system: str, user: str, temperature: float = 0.9) -> str:
            self.calls += 1
            if "concise 6-12 word" in system:
                return json.dumps({
                    "paras": [[
                        "Clinical software cut patient delays __AID_TOKEN_0__",
                        "Alerts raised triage accuracy by __AID_TOKEN_1__ across units",
                    ]]
                })
            if "TEMPLATES:" in user:
                return json.dumps({
                    "paragraphs": [[
                        {
                            "template": "H_ATTN_SG",
                            "slots": {
                                "singular_noun_phrase": "Hospital software __AID_TOKEN_0__",
                                "domain": "outpatient clinic triage",
                            },
                        },
                        {
                            "template": "H_PROMISE_PCT",
                            "slots": {
                                "plural_methods": "Alert tools",
                                "action": "triage routing",
                                "target": "clinic arrivals",
                                "metric": "detection accuracy",
                                "pct": "__AID_TOKEN_1__",
                            },
                        },
                    ]],
                    "backup_paragraphs": [[
                        {
                            "template": "H_EXAMINED",
                            "slots": {
                                "stakeholders": "nurses",
                                "topic": "waiting queue software __AID_TOKEN_0__",
                                "setting": "hospital intake",
                            },
                        },
                        {
                            "template": "H_MAY_HELP",
                            "slots": {
                                "actors": "clinicians",
                                "object_np": "incoming cases",
                                "finding_np": "triage errors down __AID_TOKEN_1__",
                            },
                        },
                    ]],
                })
            # Produce distinct candidate text on every loop pass
            return (
                f"Pass {self.calls} software schedules reduced waiting queues __AID_TOKEN_0__. "
                f"Alert rules boosted clinic triage accuracy by __AID_TOKEN_1__ (variant {self.calls})."
            )

    monkeypatch.setattr(kh, "ArticleAidLLMClient", lambda **kw: LoopClient())

    class FakeEns:
        def evaluate_batch(self, texts, reference_text=None, include_gpt2=False):
            return [
                {"stealth_risk_percent": 20.0 + i * 3.0, "semantic_similarity": 0.85, "classifiers": {"fakespot": 15.0, "tmr": 25.0}}
                for i, _ in enumerate(texts)
            ]

        def evaluate_text(self, text, reference_text=None, include_gpt2=False, include_sentences=True):
            return {"stealth_risk_percent": 19.0, "semantic_similarity": 0.85, "classifiers": {"fakespot": 15.0, "tmr": 25.0}}

        def compute_similarities(self, ref, cands):
            return [0.85 for _ in cands]

    monkeypatch.setattr(kv3, "get_stealth_surrogate", lambda: FakeEns())
    monkeypatch.setattr("services.stealth_surrogate.get_stealth_surrogate", lambda: FakeEns())

    # 4 ZeroGPT evaluations: exceeds max_iterations=1 when until_zero=True and stops at 0.0%
    zg_seq = iter([
        {"ok": True, "fake_percentage": 55.0, "ai_percentage": 55.0, "feedback": "AI", "flagged_sentences": ["Clinical alert tools"]},
        {"ok": True, "fake_percentage": 30.0, "ai_percentage": 30.0, "feedback": "Mixed", "flagged_sentences": ["Pass software schedules"]},
        {"ok": True, "fake_percentage": 12.0, "ai_percentage": 12.0, "feedback": "Low", "flagged_sentences": ["Alert rules"]},
        {"ok": True, "fake_percentage": 0.0, "ai_percentage": 0.0, "feedback": "Human", "flagged_sentences": []},
    ])
    monkeypatch.setattr(kh, "check_zerogpt", lambda txt: next(zg_seq))

    res = kh.run_kiwix_pipeline(
        text=src,
        stealth_tier="stealth",
        verify_zerogpt=False,  # until_zero=True must force verify_zerogpt=True & target=0.0%
        max_iterations=1,
        target_ai_percent=25.0,
        until_zero=True,
    )
    assert res["success"] is True
    assert res["untilZero"] is True
    assert res["verified"] is True
    assert res["finalAiPercent"] == 0.0
    assert res["totalIterations"] >= 3
    assert len(res["versions"]) >= 2
    rec = res["versions"][res["recommended_version_index"]]
    assert rec["is_best_pick"] is True
    assert rec["ai_percent"] == 0.0
