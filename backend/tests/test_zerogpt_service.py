"""Tests for services/zerogpt_service.py — the ok:False contract."""
import httpx
import pytest

from services import zerogpt_service as zs

TEXT = "This is a reasonably long test sentence about clinical outcomes in adults."


class FakeResponse:
    def __init__(self, status=200, payload=None, json_error=False):
        self.status_code = status
        self._payload = payload
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("bad json")
        return self._payload


def install_client(monkeypatch, response=None, raises=None):
    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None):
            if raises:
                raise raises
            return response

    monkeypatch.setattr(zs.httpx, "Client", FakeClient)


def assert_unverified(r):
    assert r["ok"] is False
    assert r["fake_percentage"] is None
    assert r["ai_percentage"] is None
    assert r["flagged_sentences"] == []
    assert "error" in r


def test_success_returns_real_score(monkeypatch):
    payload = {"data": {"fakePercentage": 42.5, "feedback": "Mixed", "aiWords": 10,
                        "textWords": 25, "h": ["Flagged one.", "", 5, "Flagged two."]}}
    install_client(monkeypatch, FakeResponse(200, payload))
    r = zs.check_zerogpt(TEXT)
    assert r["ok"] is True
    assert r["fake_percentage"] == 42.5
    assert r["ai_percentage"] == 42.5
    assert r["flagged_sentences"] == ["Flagged one.", "Flagged two."]  # junk filtered
    assert r["ai_words"] == 10


def test_genuine_zero_is_ok_true(monkeypatch):
    install_client(monkeypatch, FakeResponse(200, {"data": {"fakePercentage": 0}}))
    r = zs.check_zerogpt(TEXT)
    assert r["ok"] is True
    assert r["fake_percentage"] == 0.0


@pytest.mark.parametrize("status", [400, 403, 429, 500, 503])
def test_non_200_is_unverified_not_zero(monkeypatch, status):
    install_client(monkeypatch, FakeResponse(status, {"data": {"fakePercentage": 0}}))
    r = zs.check_zerogpt(TEXT)
    assert_unverified(r)
    assert str(status) in r["error"]


def test_network_error_is_unverified(monkeypatch):
    install_client(monkeypatch, raises=httpx.ConnectError("boom"))
    assert_unverified(zs.check_zerogpt(TEXT))


def test_timeout_is_unverified(monkeypatch):
    install_client(monkeypatch, raises=httpx.ReadTimeout("slow"))
    assert_unverified(zs.check_zerogpt(TEXT))


def test_malformed_json_is_unverified(monkeypatch):
    install_client(monkeypatch, FakeResponse(200, json_error=True))
    assert_unverified(zs.check_zerogpt(TEXT))


@pytest.mark.parametrize("payload", [{}, {"data": None}, {"data": {}}, {"data": {"other": 1}}])
def test_unexpected_shape_is_unverified(monkeypatch, payload):
    install_client(monkeypatch, FakeResponse(200, payload))
    assert_unverified(zs.check_zerogpt(TEXT))


def test_empty_text_short_circuits_without_network(monkeypatch):
    install_client(monkeypatch, raises=AssertionError("must not call network"))
    r = zs.check_zerogpt("   \n  ")
    assert r["ok"] is True
    assert r["fake_percentage"] == 0.0


def test_api_key_header_used_when_env_set(monkeypatch):
    monkeypatch.setenv("ZEROGPT_API_KEY", "secret")
    h = zs._headers()
    assert h["ApiKey"] == "secret"
    assert "Origin" not in h and "Referer" not in h


def test_browser_headers_used_without_key(monkeypatch):
    monkeypatch.delenv("ZEROGPT_API_KEY", raising=False)
    h = zs._headers()
    assert "ApiKey" not in h
    assert h["Origin"] == "https://www.zerogpt.com"


def test_sanitize_is_detector_view_only():
    s = zs.sanitize_text_for_detector("It\u2019s \u201cquoted\u201d\u00a0text\u2011here.\nNext line")
    assert s == "It's \"quoted\" text-here.\n\nNext line"
