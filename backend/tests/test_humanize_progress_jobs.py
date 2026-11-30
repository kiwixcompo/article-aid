"""
Tests for real-time progress tracking & async job endpoints:
  1. emit_progress + progress_scope thread-local emission & unbound no-op safety
  2. POST /api/humanize/jobs + GET /api/humanize/jobs/{job_id} live state progression
  3. POST /api/humanize/clever-dual/jobs + GET /api/humanize/jobs/{job_id}
  4. Error propagation, 404 unknown job, and 422 empty text validation
"""
from __future__ import annotations

import time
from fastapi.testclient import TestClient

from main import app
import services.humanize_service as humanize_service
from services.humanize_progress import emit_progress, progress_scope


def test_emit_progress_noop_without_scope_and_captures_inside_scope():
    # Should never raise when no progress scope is active
    emit_progress(45, "Unbound stage", "Ignored safely", phase="draft", metrics={"protectedCount": 2})

    seen = []
    with progress_scope(lambda pct, stg, det, ph, m: seen.append((pct, stg, det, ph, m))):
        emit_progress(12, "Shielding citations", "Locked 3 tokens", phase="protect", metrics={"protectedCount": 3})
        emit_progress(78, "ZeroGPT Pass 1: 12.0% AI", "0 flagged sentences", phase="zerogpt", metrics={"zerogptPercent": 12.0})

    assert seen == [
        (12, "Shielding citations", "Locked 3 tokens", "protect", {"protectedCount": 3}),
        (78, "ZeroGPT Pass 1: 12.0% AI", "0 flagged sentences", "zerogpt", {"zerogptPercent": 12.0}),
    ]


def test_fastapi_humanize_job_streams_real_stages_and_completes(monkeypatch):
    def fake_humanize(**kw):
        emit_progress(10, "Scanning source baseline on CPU ONNX", "Source AI risk: 94.0%", phase="protect", metrics={"protectedCount": 4})
        time.sleep(0.05)
        emit_progress(35, "Distilling core propositions", "Extracting factual bullets", phase="distill")
        time.sleep(0.05)
        emit_progress(62, "Selected best local draft (human_frame_h1)", "ONNX risk 38.2% · Semantic similarity 86%", phase="surrogate", metrics={"surrogatePercent": 38.2, "similarity": 86})
        time.sleep(0.05)
        emit_progress(82, "ZeroGPT Pass 1: 0.0% AI", "0 flagged sentences · Target <= 15%", phase="zerogpt", metrics={"zerogptPercent": 0.0})
        return {
            "success": True,
            "engine": "kiwix",
            "provider": "kiwix",
            "model": "Kiwix v3 (groq: openai/gpt-oss-120b)",
            "original": kw["text"],
            "humanized": "Machine learning tools lower radiology wait times by 34.2% (Smith et al., 2021).",
            "rewritten": "Machine learning tools lower radiology wait times by 34.2% (Smith et al., 2021).",
            "originalText": kw["text"],
            "humanizedText": "Machine learning tools lower radiology wait times by 34.2% (Smith et al., 2021).",
            "wordCount": {"original": 12, "rewritten": 12},
            "processingTime": 0.16,
            "finalAiPercent": 0.0,
            "verified": True,
        }

    monkeypatch.setattr(humanize_service.HumanizationService, "humanize", classmethod(lambda cls, **kw: fake_humanize(**kw)))

    with TestClient(app) as client:
        start_res = client.post(
            "/api/humanize/jobs",
            json={
                "text": "Artificial intelligence rapidly transformed clinical imaging workflows by 34.2% (Smith et al., 2021).",
                "provider": "kiwix",
                "verify_zerogpt": True,
            },
        )
        assert start_res.status_code == 200
        job_id = start_res.json()["job_id"]
        assert start_res.json()["phase"] == "protect"

        final_snap = None
        for _ in range(80):
            poll = client.get(f"/api/humanize/jobs/{job_id}")
            assert poll.status_code == 200
            snap = poll.json()
            if snap["status"] == "completed":
                final_snap = snap
                break
            time.sleep(0.03)

        assert final_snap is not None
        assert final_snap["percent"] == 100
        assert final_snap["result"]["humanized"].startswith("Machine learning tools")
        assert final_snap["metrics"]["protectedCount"] == 4
        assert final_snap["metrics"]["surrogatePercent"] == 38.2
        assert final_snap["metrics"]["zerogptPercent"] == 0.0
        phases_seen = [h["phase"] for h in final_snap["history"]]
        for expected_phase in ("protect", "distill", "surrogate", "zerogpt", "finalize"):
            assert expected_phase in phases_seen


def test_fastapi_clever_dual_job_and_error_states(monkeypatch):
    def fake_dual(**kw):
        emit_progress(25, "Generating Version 1 & Version 2", "Synthesizing parallel styles...", phase="draft")
        emit_progress(75, "Scoring Version 1 & Version 2 on live ZeroGPT", "Comparing AI %...", phase="zerogpt")
        return {
            "success": True,
            "writing_style": kw.get("writing_style", "normal"),
            "recommended_index": 0,
            "versions": [{"id": 1, "label": "Version 1", "text": "Concise human version.", "ai_percent": 12.0, "is_best_pick": True}],
        }

    monkeypatch.setattr(
        humanize_service.HumanizationService,
        "humanize_dual_versions",
        classmethod(lambda cls, **kw: fake_dual(**kw)),
    )

    with TestClient(app) as client:
        res = client.post(
            "/api/humanize/clever-dual/jobs",
            json={"text": "Sample text to test Clever dual async job tracking cleanly.", "writing_style": "normal"},
        )
        assert res.status_code == 200
        jid = res.json()["job_id"]

        done_snap = None
        for _ in range(50):
            s = client.get(f"/api/humanize/jobs/{jid}").json()
            if s["status"] == "completed":
                done_snap = s
                break
            time.sleep(0.02)

        assert done_snap is not None
        assert done_snap["percent"] == 100
        assert done_snap["result"]["versions"][0]["ai_percent"] == 12.0

        # Error states: 422 on blank input & 404 on missing job
        assert client.post("/api/humanize/jobs", json={"text": "   "}).status_code == 422
        assert client.get("/api/humanize/jobs/nonexistent-job-id").status_code == 404

        # Exception propagation inside background worker marks job failed cleanly
        def boom(**kw):
            raise RuntimeError("Upstream provider exploded")

        monkeypatch.setattr(humanize_service.HumanizationService, "humanize", classmethod(lambda cls, **kw: boom(**kw)))
        fail_jid = client.post("/api/humanize/jobs", json={"text": "Some valid source text."}).json()["job_id"]
        fail_snap = None
        for _ in range(50):
            s = client.get(f"/api/humanize/jobs/{fail_jid}").json()
            if s["status"] == "failed":
                fail_snap = s
                break
            time.sleep(0.02)
        assert fail_snap is not None
        assert "Upstream provider exploded" in fail_snap["error"]


def test_job_cancellation_keeps_best_so_far_result(monkeypatch):
    from services.humanize_progress import is_job_cancelled

    def cancellable_humanize(**kw):
        best = "Initial draft"
        for i in range(15):
            if is_job_cancelled():
                break
            emit_progress(20 + i * 5, f"Pass {i + 1}", "Working...", phase="zerogpt")
            best = f"Best draft pass {i + 1}"
            time.sleep(0.04)
        return {
            "success": True,
            "engine": "kiwix",
            "original": kw["text"],
            "humanized": best,
            "rewritten": best,
            "originalText": kw["text"],
            "humanizedText": best,
            "wordCount": {"original": 4, "rewritten": 4},
        }

    monkeypatch.setattr(humanize_service.HumanizationService, "humanize", classmethod(lambda cls, **kw: cancellable_humanize(**kw)))

    with TestClient(app) as client:
        jid = client.post("/api/humanize/jobs", json={"text": "Some draft text here."}).json()["job_id"]
        time.sleep(0.08)
        cancel_res = client.post(f"/api/humanize/jobs/{jid}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["cancelled"] is True

        final_snap = None
        for _ in range(50):
            s = client.get(f"/api/humanize/jobs/{jid}").json()
            if s["status"] == "completed":
                final_snap = s
                break
            time.sleep(0.03)

        assert final_snap is not None
        assert final_snap["percent"] == 100
        assert final_snap["result"]["cancelled"] is True
        assert final_snap["result"]["humanized"].startswith("Best draft pass")


def test_humanize_job_forwards_until_zero_flag(monkeypatch):
    seen = {}

    def spy_humanize(**kw):
        seen.update(kw)
        return {
            "success": True,
            "engine": "kiwix",
            "original": kw["text"],
            "humanized": "Clean output.",
            "rewritten": "Clean output.",
            "originalText": kw["text"],
            "humanizedText": "Clean output.",
            "untilZero": kw.get("until_zero"),
            "versions": [{"id": "v1", "label": "Primary", "strategy": "kiwix", "text": "Clean output.", "ai_percent": 0.0, "verified": True, "is_best_pick": True}],
            "recommended_version_index": 0,
            "wordCount": {"original": 3, "rewritten": 2},
        }

    monkeypatch.setattr(humanize_service.HumanizationService, "humanize", classmethod(lambda cls, **kw: spy_humanize(**kw)))

    with TestClient(app) as client:
        jid = client.post(
            "/api/humanize/jobs",
            json={"text": "Sample academic prose.", "provider": "kiwix", "until_zero": True},
        ).json()["job_id"]
        final_snap = None
        for _ in range(40):
            s = client.get(f"/api/humanize/jobs/{jid}").json()
            if s["status"] == "completed":
                final_snap = s
                break
            time.sleep(0.03)

    assert final_snap is not None
    assert seen.get("until_zero") is True
    assert final_snap["result"]["untilZero"] is True
    assert len(final_snap["result"]["versions"]) == 1
