"""
Tests for Undetectable AI optional multi-detector integration + unified ZeroGPT/Undetectable audit:
  1. Missing UNDETECTABLE_API_KEY returns ok=False, configured=False cleanly
  2. Valid /detect + /query round-trip returns normalized multi-detector breakdown without fabricating fields
  3. run_multi_detector_audit keeps ZeroGPT active everywhere and runs Undetectable AI only when key configured
  4. FastAPI /api/humanize/detect, /api/humanize/undetectable-check, and /api/humanize/providers
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from main import app
import services.undetectable_detector_service as ud


def test_missing_undetectable_key_returns_unconfigured(monkeypatch):
    monkeypatch.delenv("UNDETECTABLE_API_KEY", raising=False)
    monkeypatch.setattr(ud, "get_undetectable_key", lambda override_key=None: override_key or "")

    res = ud.check_undetectable_ai("Sample academic sentence for AI check.")
    assert res["ok"] is False
    assert res["configured"] is False
    assert res["detectors"] == []


def test_undetectable_detect_and_query_roundtrip(monkeypatch):
    calls = []

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None):
            calls.append((url, json))
            if url.endswith("/detect"):
                assert json["key"] == "ud-test-key"
                return FakeResp(200, {"id": "doc-123", "status": "pending", "model": "xlm_ud_detector"})
            return FakeResp(
                200,
                {
                    "id": "doc-123",
                    "status": "done",
                    "model": "xlm_ud_detector",
                    "result": 90,
                    "result_details": {
                        "human": 88,
                        "scoreZeroGPT": 10,
                        "scoreGptZero": 14,
                        "scoreCopyLeaks": 8,
                        "scoreWriter": 5,
                        "scoreCrossPlag": 12,
                        "scoreSapling": 6,
                        "scoreContentAtScale": 11,
                        "scoreOpenAI": 9,
                    },
                },
            )

    monkeypatch.setattr(ud.httpx, "Client", FakeClient)
    monkeypatch.setattr(ud.time, "sleep", lambda _s: None)

    out = ud.check_undetectable_ai("Human written medical study paragraph.", api_key="ud-test-key")
    assert out["ok"] is True
    assert out["configured"] is True
    assert out["human_percent"] == 88.0
    assert out["ai_percent"] == 12.0
    names = {d["name"] for d in out["detectors"]}
    assert {"ZeroGPT", "GPTZero", "CopyLeaks", "Writer", "CrossPlag", "Sapling"}.issubset(names)


def test_multi_detector_audit_and_endpoints(monkeypatch):
    monkeypatch.setattr(ud, "check_zerogpt", lambda txt: {"ok": True, "fake_percentage": 0.0, "flagged_sentences": []})
    monkeypatch.setattr(ud, "get_undetectable_key", lambda override_key=None: "")

    with TestClient(app) as client:
        prov = client.get("/api/humanize/providers").json()
        assert prov["detectors"]["zerogpt"] is True
        assert prov["detectors"]["undetectable"] is False

        det = client.post("/api/humanize/detect", json={"text": "Clean empirical prose text."}).json()
        assert det["zerogpt"]["fake_percentage"] == 0.0
        assert det["undetectable"]["configured"] is False
        assert det["undetectable"]["ok"] is False

    # Now simulate UNDETECTABLE_API_KEY configured
    monkeypatch.setattr(ud, "get_undetectable_key", lambda override_key=None: override_key or "ud-live-key")
    monkeypatch.setattr(
        ud,
        "check_undetectable_ai",
        lambda txt, api_key=None, timeout=16.0: {
            "ok": True,
            "configured": True,
            "human_percent": 94.0,
            "ai_percent": 6.0,
            "detectors": [{"key": "scoreZeroGPT", "name": "ZeroGPT", "score": 0.0, "verdict": "Human"}],
        },
    )
    with TestClient(app) as client:
        det2 = client.post("/api/humanize/detect", json={"text": "Clean prose.", "api_key": "ud-live-key"}).json()
        assert det2["undetectable_configured"] is True
        assert det2["undetectable"]["human_percent"] == 94.0
