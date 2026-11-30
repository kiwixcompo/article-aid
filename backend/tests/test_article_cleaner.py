"""
Tests for Segment 3 — End-to-End Article Cleaner service and FastAPI endpoints:
  1. Formatting & figure/table normalization + missing citation recovery + bibliography rebuild
  2. Skips sections already at 0% AI and humanizes flagged sections toward 0% AI
  3. Preserves citations & percentages during grammar polish
  4. FastAPI /api/projects/{id}/clean/jobs + /api/humanize/jobs/{jid} + /api/projects/{id}/apply-cleaned
"""
from __future__ import annotations

import time
from fastapi.testclient import TestClient

from main import app
import services.article_cleaner_service as acs


def test_clean_article_repairs_refs_tables_figures_and_reduces_ai(monkeypatch):
    def fake_zerogpt(txt):
        if "clinical datasets" in txt.lower() and "machine learning algorithms consistently" not in txt.lower():
            return {
                "ok": True,
                "fake_percentage": 85.0,
                "ai_percentage": 85.0,
                "flagged_sentences": [
                    "Artificial intelligence rapidly transformed modern clinical datasets across radiology units (Smith et al., 2021)."
                ],
            }
        return {"ok": True, "fake_percentage": 0.0, "ai_percentage": 0.0, "flagged_sentences": []}

    def fake_kiwix(**kw):
        return {
            "success": True,
            "humanized": (
                "Hospital teams now review patient scans faster using automated software (Smith et al., 2021), "
                "cutting reading delays by 34.2% (p < 0.001).\n\n"
                "| Modality | Gain |\n| --- | --- |\n| X-ray | 34.2% |\n\n"
                "Figure 1. Diagnostic turnaround across radiology wards."
            ),
            "zerogpt": {"ok": True, "fake_percentage": 0.0, "flagged_sentences": []},
            "iterationLog": [{"iteration": 0, "ai_percent": 0.0}],
        }

    monkeypatch.setattr(acs, "check_zerogpt", fake_zerogpt)
    monkeypatch.setattr(
        acs,
        "run_multi_detector_audit",
        lambda txt, undetectable_api_key=None: {
            "zerogpt": {"ok": True, "fake_percentage": 0.0, "flagged_sentences": []},
            "undetectable": {"ok": False, "configured": False, "detectors": []},
            "undetectable_configured": False,
        },
    )
    monkeypatch.setattr(acs, "run_kiwix_pipeline", fake_kiwix)

    sections = [
        {
            "id": 1,
            "name": "Introduction",
            "content": (
                "<p>Artificial intelligence rapidly transformed modern clinical datasets across radiology units (Smith et al., 2021). "
                "It cut reading lag by 34.2% (p &lt; 0.001) across the the ward.</p>"
                "| Modality | Gain | | X-ray | 34.2% | Figure 1. Diagnostic turnaround across radiology wards."
            ),
        },
        {
            "id": 2,
            "name": "Methods",
            "content": (
                "Machine learning algorithms consistently assist clinicians in comparing baseline cohorts across multi-site registries "
                "using straightforward statistical checks and documented clinical endpoints over twelve months."
            ),
        },
        {
            "id": 3,
            "name": "References",
            "content": "",
        },
    ]

    res = acs.ArticleCleanerService.clean_article(
        project_id=1,
        project_title="Clinical AI Study",
        sections=sections,
        references=[],
        engine="kiwix",
    )

    assert res["success"] is True
    assert res["reference_audit"]["recovered_count"] >= 1
    assert res["formatting_audit"]["tables_repaired"] >= 1
    assert res["formatting_audit"]["figures_repaired"] >= 1
    assert res["finalAiPercent"] == 0.0
    assert res["publish_ready"] is True

    intro = next(s for s in res["cleaned_sections"] if s["name"] == "Introduction")
    assert "(Smith et al., 2021)" in intro["cleaned_text"]
    assert "34.2%" in intro["cleaned_text"]
    assert "the the" not in intro["cleaned_text"]
    refs_sec = next(s for s in res["cleaned_sections"] if s["name"] == "References")
    assert "Smith et al." in refs_sec["cleaned_text"]


def test_fastapi_article_cleaner_job_and_apply(monkeypatch):
    monkeypatch.setattr(
        acs.ArticleCleanerService,
        "clean_article",
        classmethod(
            lambda cls, **kw: {
                "success": True,
                "project_id": kw["project_id"],
                "project_title": kw["project_title"],
                "cleaned_sections": [
                    {
                        "id": s["id"],
                        "name": s["name"],
                        "original_text": s["content"],
                        "cleaned_text": "Cleaned final prose preserving (Doe, 2020).",
                        "changed": True,
                    }
                    for s in kw["sections"]
                ],
                "reference_audit": {
                    "matched_count": 1,
                    "recovered_count": 1,
                    "newly_added_references": [
                        {
                            "marker": "Doe, 2020",
                            "raw_text": "Doe, 2020",
                            "authors": ["Doe"],
                            "year": "2020",
                            "url": "https://scholar.google.com/scholar?q=Doe+2020",
                            "formatted_apa": "Doe (2020). Recovered Citation.",
                        }
                    ],
                },
                "finalAiPercent": 0.0,
                "publish_ready": True,
            }
        ),
    )

    with TestClient(app) as client:
        created = client.post(
            "/api/projects",
            json={"title": "Cleaner Test Paper", "sections": [{"name": "Abstract", "word_limit": 250}]},
        )
        assert created.status_code == 201
        pid = created.json()["id"]

        secs = client.get(f"/api/projects/{pid}/sections").json()
        sid = secs[0]["id"]
        client.patch(f"/api/projects/{pid}/sections/{sid}", json={"content": "<p>AI text with (Doe, 2020).</p>"})

        job_res = client.post(f"/api/projects/{pid}/clean/jobs", json={"engine": "kiwix", "stealth_tier": "stealth"})
        assert job_res.status_code == 200
        jid = job_res.json()["job_id"]

        snap = None
        for _ in range(50):
            r = client.get(f"/api/humanize/jobs/{jid}").json()
            if r["status"] == "completed":
                snap = r
                break
            time.sleep(0.02)

        assert snap is not None
        assert snap["result"]["finalAiPercent"] == 0.0

        applied = client.post(
            f"/api/projects/{pid}/apply-cleaned",
            json={
                "sections": [{"id": sid, "content": "<p>Cleaned final prose preserving (Doe, 2020).</p>"}],
                "newly_added_references": snap["result"]["reference_audit"]["newly_added_references"],
            },
        )
        assert applied.status_code == 200
        assert applied.json()["updated_sections"] == 1
        assert applied.json()["added_references"] == 1

        # Clean up test project
        client.delete(f"/api/projects/{pid}")
