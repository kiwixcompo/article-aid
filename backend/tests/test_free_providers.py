"""Tests for NVIDIA NIM, Google AI Studio (Gemini + Gemma 3), and jialinyyzz Space providers."""
from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from main import app
from services.providers.base import AuthenticationError, QuotaExceededError
from services.providers.gemini_provider import GeminiProvider
from services.providers.nvidia_provider import NvidiaNimProvider, get_nvidia_model
from services.providers.jialinyyzz_provider import (
    JialinyyzzSpaceProvider,
    run_jialinyyzz_pipeline,
    _recover_missing_items,
)
from services.providers.manager import ProviderManager
from services.kiwix.llm import ArticleAidLLMClient
from services.humanize_service import HumanizationService
from services.llm_service import PROVIDER_REGISTRY


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None, text="", lines=None):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.text = text or json.dumps(self._json)
        self._lines = lines or []

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_lines(self):
        for line in self._lines:
            yield line

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_gemini_allows_gemma_model_and_falls_back_on_429(monkeypatch):
    # Ensure REST path is exercised predictably regardless of installed google.genai behavior
    monkeypatch.setattr("google.genai.Client", lambda **kw: (_ for _ in ()).throw(ImportError("skip sdk")))

    seen_calls = []

    class FakeHttpClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, **kw):
            seen_calls.append((url, json))
            if "gemini-2.5-flash:" in url:
                return _FakeResponse(status_code=429, text="quota exceeded")
            return _FakeResponse(
                status_code=200,
                json_data={"candidates": [{"content": {"parts": [{"text": "Rewritten via Gemma."}]}}]},
            )

    monkeypatch.setattr("services.providers.gemini_provider.httpx.Client", FakeHttpClient)

    prov = GeminiProvider()
    out = prov.generate(
        prompt="Draft prose here.",
        system="Rewrite cleanly.",
        model="gemini-2.5-flash",
        api_key="AIzaFakeTestKey123",
    )
    assert out == "Rewritten via Gemma."
    assert len(seen_calls) == 2
    assert "gemini-2.5-flash:" in seen_calls[0][0]
    assert "gemini-3.5-flash:" in seen_calls[1][0]
    # System prompt folded cleanly into user text so Gemma 3 IT never fails on developer_instruction
    sent_text = seen_calls[1][1]["contents"][0]["parts"][0]["text"]
    assert "Rewrite cleanly." in sent_text and "Draft prose here." in sent_text


def test_gemini_all_candidates_429_raises_quota_exceeded(monkeypatch):
    monkeypatch.setattr("google.genai.Client", lambda **kw: (_ for _ in ()).throw(ImportError("skip sdk")))

    class Always429Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            return _FakeResponse(status_code=429, text="rate limit")

    monkeypatch.setattr("services.providers.gemini_provider.httpx.Client", Always429Client)

    prov = GeminiProvider()
    with pytest.raises(QuotaExceededError):
        prov.generate(prompt="Test", model="gemma-3-27b-it", api_key="AIzaFakeTestKey123")


def test_nvidia_nim_unconfigured_and_foreign_model_guard(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    prov = NvidiaNimProvider()
    monkeypatch.setattr("services.providers.nvidia_provider.settings.nvidia_api_key", "")
    assert prov.is_configured() is False
    assert prov.is_free_tier() is True
    with pytest.raises(AuthenticationError):
        prov.generate("Hello world")

    # Groq or kiwix pseudo models should never be forwarded verbatim to NVIDIA NIM
    assert get_nvidia_model("openai/gpt-oss-120b") == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert get_nvidia_model("kiwix-distributional-alignment") == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert get_nvidia_model("google/gemma-3-12b-it") == "google/gemma-3-12b-it"
    assert "nvidia" in PROVIDER_REGISTRY


def test_nvidia_nim_chat_completion_and_404_fallback(monkeypatch):
    posted = []

    class FakeNimClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None, **kw):
            posted.append((url, headers, json))
            if json["model"] == "custom/unknown-model":
                return _FakeResponse(status_code=404, text="not found")
            return _FakeResponse(
                status_code=200,
                json_data={"choices": [{"message": {"content": "Natural NVIDIA rewrite."}}]},
            )

    monkeypatch.setattr("services.providers.nvidia_provider.httpx.Client", FakeNimClient)

    prov = NvidiaNimProvider()
    out = prov.generate(
        prompt="Original passage.",
        system="Be concise.",
        model="custom/unknown-model",
        api_key="nvapi-test-key",
    )
    assert out == "Natural NVIDIA rewrite."
    assert len(posted) == 2
    assert posted[0][2]["model"] == "custom/unknown-model"
    assert posted[1][2]["model"] == "meta/llama-3.3-70b-instruct"
    assert posted[1][1]["Authorization"] == "Bearer nvapi-test-key"
    assert posted[1][2]["messages"][0] == {"role": "system", "content": "Be concise."}


def test_jialinyyzz_extract_chunking_and_sse_parse(monkeypatch):
    prov = JialinyyzzSpaceProvider()
    wrapped = '### INPUT TEXT:\n"""Clean article prose."""\nFollow rules.'
    assert prov.extract_input_text(wrapped) == "Clean article prose."

    seen_auth = []
    seen_chunks = []

    class FakeSpaceClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None, **kw):
            seen_auth.append(headers.get("Authorization"))
            seen_chunks.append(json["data"][0])
            return _FakeResponse(status_code=200, json_data={"event_id": "evt123"})

        def stream(self, method, url, headers=None, **kw):
            lines = [
                "event: generating",
                "data: null",
                "event: complete",
                f'data: [{{"text": "Humanized: {seen_chunks[-1][:30]}", "copy_rate": 0.02, "missing_numbers": []}}]',
            ]
            return _FakeResponse(status_code=200, lines=lines)

    monkeypatch.setattr("services.providers.jialinyyzz_provider.httpx.Client", FakeSpaceClient)
    monkeypatch.setenv("HUGGINGFACE_API_KEY", "hf_testtoken123")

    # Build a >500-word two-paragraph input to trigger multi-chunk Space calls
    long_p1 = "Sentence about distributed research systems in practice. " * 28
    long_p2 = "Another paragraph explaining experimental results clearly. " * 28
    out, metas = prov.humanize_chunks(f"{long_p1.strip()}\n\n{long_p2.strip()}", max_chunk_words=300)

    assert len(seen_chunks) == 2
    assert seen_auth[0] == "Bearer hf_testtoken123"
    assert len(metas) == 2
    assert "Humanized:" in out


def test_jialinyyzz_zerogpu_quota_triggers_kiwix_failover(monkeypatch):
    class QuotaFailSpaceClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            return _FakeResponse(status_code=200, json_data={"event_id": "evt_quota"})

        def stream(self, method, url, **kw):
            return _FakeResponse(
                status_code=200,
                lines=[
                    "event: error",
                    'data: {"error": "You have exceeded your ZeroGPU runs limit.", "title": "ZeroGPU quota exceeded"}',
                ],
            )

    monkeypatch.setattr("services.providers.jialinyyzz_provider.httpx.Client", QuotaFailSpaceClient)
    monkeypatch.setattr("services.kiwix.llm.ArticleAidLLMClient.is_available", lambda self: True)
    monkeypatch.setattr(
        "services.kiwix_humanizer.run_kiwix_pipeline",
        lambda **kw: {
            "success": True,
            "engine": "kiwix",
            "provider": "kiwix",
            "model": "Kiwix (gemini: gemma-3-27b-it)",
            "original": kw["text"],
            "humanized": "Fallback rewritten cleanly.",
            "rewritten": "Fallback rewritten cleanly.",
            "originalText": kw["text"],
            "humanizedText": "Fallback rewritten cleanly.",
            "wordCount": {"original": 6, "rewritten": 3},
            "processingTime": 0.2,
            "qualityReview": {"overall_score": 85},
            "zerogpt": None,
        },
    )

    res = HumanizationService.humanize(
        text="AI prose sample that hits ZeroGPU limit (Smith et al., 2022).",
        provider="jialinyyzz",
        verify_zerogpt=False,
    )
    assert res["success"] is True
    assert res["fallbackUsed"] is True
    assert res["requestedProvider"] == "jialinyyzz"
    assert "ZeroGPU" in res["notice"]
    assert res["humanized"] == "Fallback rewritten cleanly."


def test_citation_recovery_for_jialinyyzz():
    orig = "XR headsets expand attack surfaces (Cayir et al., 2023). Early studies focused on isolation (Lebeck et al., 2018)."
    rewritten = "Wearable headsets widen exposure risks. Earlier work targeted device isolation (Lebeck et al., 2018)."
    updated, missing, recovered = _recover_missing_items(orig, rewritten, ["(Cayir et al., 2023)", "(Lebeck et al., 2018)"])
    assert "(Cayir et al., 2023)" in updated
    assert "(Lebeck et al., 2018)" in updated
    assert recovered == 1
    assert missing == []


def test_provider_manager_failover_and_kiwix_model_inference(monkeypatch):
    pm = ProviderManager()
    assert pm.get_provider("nvidia-nim").name == "nvidia"
    assert pm.get_provider("jialinyyzz-space").name == "jialinyyzz"

    class FailGroq:
        name = "groq"
        display_name = "Groq"
        def is_configured(self, api_key=None): return True
        def is_free_tier(self): return True
        def get_default_model(self): return "openai/gpt-oss-120b"
        def generate(self, **kw): raise QuotaExceededError("429", provider="groq")

    class OkNim:
        name = "nvidia"
        display_name = "NVIDIA NIM"
        def is_configured(self, api_key=None): return True
        def is_free_tier(self): return True
        def get_default_model(self): return "nvidia/nemotron-3.5-lightning-30b-a3b"
        def generate(self, prompt, **kw): return f"nim:{prompt}"

    monkeypatch.setattr(pm, "_providers", {**pm._providers, "groq": FailGroq(), "nvidia": OkNim()})
    out, used_p, used_m, _ = pm.generate("hello", provider="groq", exclude_offline=True)
    assert out == "nim:hello"
    assert used_p == "nvidia"
    assert used_m == "nvidia/nemotron-3.5-lightning-30b-a3b"

    # Kiwix model inference chooses gemini when gemma-3-27b-it is requested
    seen = {}

    class OkGemini:
        name = "gemini"
        def is_configured(self, api_key=None): return True
        def get_default_model(self): return "gemini-2.5-flash"
        def generate(self, prompt, system=None, model=None, **kw):
            seen["model"] = model
            seen["system"] = system
            return "Gemma Kiwix output."

    monkeypatch.setattr("services.providers.manager.provider_manager._providers", {
        "groq": FailGroq(),
        "gemini": OkGemini(),
        "nvidia": OkNim(),
    })
    client = ArticleAidLLMClient(provider="kiwix", model="gemma-3-27b-it")
    assert client.complete("Style spec", "Input paragraph.") == "Gemma Kiwix output."
    assert client.last_provider == "gemini"
    assert seen["model"] == "gemma-3-27b-it"


def test_humanize_service_zerogpt_loop_respects_llm_provider(monkeypatch):
    captured = {}

    def fake_loop(**kw):
        captured.update(kw)
        return {"success": True, "engine": "zerogpt_loop", "humanized": "Ok."}

    monkeypatch.setattr("services.humanize_service.run_zerogpt_loop_pipeline", fake_loop)
    HumanizationService.humanize(
        text="Test paragraph here.",
        provider="zerogpt_loop",
        llm_provider="gemini",
        model="gemma-3-27b-it",
        verify_zerogpt=False,
    )
    assert captured["provider"] == "gemini"
    assert captured["model"] == "gemma-3-27b-it"


def test_fastapi_provider_and_key_status_endpoints():
    client = TestClient(app)
    r_prov = client.get("/api/humanize/providers")
    assert r_prov.status_code == 200
    ids = {p["id"] for p in r_prov.json()["providers"]}
    assert {"groq", "gemini", "nvidia", "jialinyyzz", "kiwix"}.issubset(ids)

    r_keys = client.get("/api/llm/key-status")
    assert r_keys.status_code == 200
    keys = r_keys.json()
    assert "nvidia" in keys and "jialinyyzz" in keys and "cloudflare" in keys
    assert keys["jialinyyzz"] is True
