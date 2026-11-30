"""
services/providers/jialinyyzz_provider.py — HuggingFace ZeroGPU Space Adapter
for `jialinyyzz/humanizer` (12B Gemma 4 fine-tune).

Calls the public Gradio v5 `/gradio_api/call/humanize` SSE endpoint in chunks
under the Space's ~700-word ceiling, optionally attaching HUGGINGFACE_API_KEY
as a Bearer token to unlock higher ZeroGPU daily quota while gracefully handling
anonymous quota exhaustion (`QuotaExceededError`).
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Optional, Dict, Any, List, Tuple
import httpx

from config import get_settings
from services.content_preserver import ContentPreserver
from services.providers.base import (
    BaseProvider,
    AuthenticationError,
    QuotaExceededError,
    TransientError,
    resolve_env_variable,
)
from services.quality_analyzer import WritingQualityAnalyzer
from services.zerogpt_service import check_zerogpt

logger = logging.getLogger(__name__)
settings = get_settings()

DEFAULT_SPACE_URL = "https://jialinyyzz-humanizer.hf.space"
MAX_CHUNK_WORDS = 450


def get_space_url() -> str:
    env_url = resolve_env_variable("JIALINYYZZ_SPACE_URL")
    if env_url:
        return env_url.rstrip("/")
    return getattr(settings, "jialinyyzz_space_url", DEFAULT_SPACE_URL).rstrip("/") or DEFAULT_SPACE_URL


def resolve_optional_hf_token(explicit_key: Optional[str] = None) -> Tuple[str, bool]:
    """
    Returns (token, is_explicit). If explicit_key was supplied by caller, we mark it
    explicit so 401 surfaces cleanly instead of silently ignoring a bad custom key.
    """
    if explicit_key and explicit_key.strip():
        return explicit_key.strip(), True
    ambient = resolve_env_variable("HUGGINGFACE_API_KEY") or getattr(settings, "huggingface_api_key", "").strip()
    if ambient and ambient.startswith("hf_"):
        return ambient, False
    return "", False


class JialinyyzzSpaceProvider(BaseProvider):
    """Adapter calling the hosted `jialinyyzz/humanizer` ZeroGPU Space over HTTP SSE."""

    DEFAULT_MODEL = "jialinyyzz/humanizer"

    @property
    def name(self) -> str:
        return "jialinyyzz"

    @property
    def display_name(self) -> str:
        return "Humanizer 12B · HF ZeroGPU Space (Free)"

    def is_configured(self, custom_key: Optional[str] = None) -> bool:
        return True

    def is_free_tier(self) -> bool:
        return True

    def get_default_model(self) -> str:
        return self.DEFAULT_MODEL

    @staticmethod
    def extract_input_text(prompt: str) -> str:
        """Strip LLM wrapper templates because jialinyyzz/humanizer is completion-only, not chat."""
        for pat in (
            r'### INPUT TEXT:\s*"""([\s\S]*?)"""',
            r'Input Passage:\s*"""([\s\S]*?)"""',
            r'TEXT TO REWRITE:\s*"""([\s\S]*?)"""',
        ):
            m = re.search(pat, prompt)
            if m and m.group(1).strip():
                return m.group(1).strip()
        return (prompt or "").strip()

    def _call_chunk_once(
        self,
        chunk_text: str,
        space_url: str,
        hf_token: str = "",
        timeout_s: float = 70.0,
    ) -> Tuple[str, Dict[str, Any]]:
        call_url = f"{space_url}/gradio_api/call/humanize"
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if hf_token:
            headers["Authorization"] = f"Bearer {hf_token}"

        t0 = time.time()
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            resp = client.post(call_url, json={"data": [chunk_text]}, headers=headers)
            if resp.status_code in (401, 403):
                raise AuthenticationError(
                    f"HuggingFace token unauthorized for jialinyyzz Space (HTTP {resp.status_code}).",
                    provider="jialinyyzz",
                )
            if resp.status_code == 429:
                raise QuotaExceededError(
                    "jialinyyzz Space rate limit reached (HTTP 429).",
                    provider="jialinyyzz",
                )
            if resp.status_code >= 500:
                raise TransientError(
                    f"jialinyyzz Space server error (HTTP {resp.status_code}).",
                    provider="jialinyyzz",
                    status_code=resp.status_code,
                )
            resp.raise_for_status()
            payload = resp.json()
            event_id = payload.get("event_id")
            if not event_id:
                raise TransientError(
                    f"jialinyyzz Space did not return a Gradio event_id: {str(payload)[:180]}",
                    provider="jialinyyzz",
                )

            stream_url = f"{call_url}/{event_id}"
            stream_headers = {"Authorization": f"Bearer {hf_token}"} if hf_token else {}
            last_event = None
            last_data = None
            with client.stream("GET", stream_url, headers=stream_headers, timeout=timeout_s) as sse:
                if sse.status_code in (401, 403):
                    raise AuthenticationError(
                        f"HuggingFace stream unauthorized (HTTP {sse.status_code}).",
                        provider="jialinyyzz",
                    )
                if sse.status_code == 429:
                    raise QuotaExceededError("jialinyyzz ZeroGPU stream quota exceeded.", provider="jialinyyzz")
                if sse.status_code >= 500:
                    raise TransientError(
                        f"jialinyyzz stream failed (HTTP {sse.status_code}).",
                        provider="jialinyyzz",
                        status_code=sse.status_code,
                    )
                sse.raise_for_status()

                for line in sse.iter_lines():
                    if time.time() - t0 > timeout_s:
                        raise TransientError("jialinyyzz ZeroGPU Space timed out.", provider="jialinyyzz")
                    if line.startswith("event:"):
                        last_event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        last_data = line.split(":", 1)[1].strip()
                        if last_event == "complete":
                            parsed = json.loads(last_data)
                            if isinstance(parsed, list) and parsed:
                                first = parsed[0]
                                if isinstance(first, dict) and "text" in first:
                                    meta = {k: v for k, v in first.items() if k != "text"}
                                    return str(first["text"] or "").strip(), meta
                                if isinstance(first, str):
                                    return first.strip(), {}
                            raise TransientError(
                                f"Unexpected jialinyyzz response payload: {str(parsed)[:160]}",
                                provider="jialinyyzz",
                            )
                        elif last_event == "error":
                            msg = last_data
                            try:
                                err_obj = json.loads(last_data)
                                if isinstance(err_obj, dict):
                                    msg = str(err_obj.get("error") or err_obj.get("title") or last_data)
                            except Exception:
                                pass
                            low = msg.lower()
                            if "zerogpu" in low or "quota" in low or "limit" in low or "exceeded" in low:
                                raise QuotaExceededError(
                                    f"jialinyyzz ZeroGPU quota exceeded: {msg[:200]}",
                                    provider="jialinyyzz",
                                )
                            raise TransientError(f"jialinyyzz Space error: {msg[:200]}", provider="jialinyyzz")

            raise TransientError(
                f"jialinyyzz SSE stream ended unexpectedly (last_event={last_event}).",
                provider="jialinyyzz",
            )

    def humanize_chunks(
        self,
        text: str,
        api_key: Optional[str] = None,
        max_chunk_words: int = MAX_CHUNK_WORDS,
        timeout_s: float = 70.0,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Humanize text safely chunked below Space ~700-word limit."""
        clean = (text or "").strip()
        if not clean:
            return "", []

        space_url = get_space_url()
        hf_token, is_explicit = resolve_optional_hf_token(api_key)
        chunks = ContentPreserver.chunk_document(clean, max_words=max_chunk_words)
        out_chunks: List[str] = []
        meta_list: List[Dict[str, Any]] = []

        for chunk in chunks:
            if len(chunk.split()) < 4:
                out_chunks.append(chunk)
                continue
            try:
                rewritten, meta = self._call_chunk_once(
                    chunk, space_url=space_url, hf_token=hf_token, timeout_s=timeout_s
                )
            except (AuthenticationError, QuotaExceededError):
                if is_explicit or not hf_token:
                    raise
                # Ambient HUGGINGFACE_API_KEY failed or exhausted token quota; retry once anonymously.
                hf_token = ""
                rewritten, meta = self._call_chunk_once(
                    chunk, space_url=space_url, hf_token="", timeout_s=timeout_s
                )
            out_chunks.append(rewritten or chunk)
            if meta:
                meta_list.append(meta)

        return "\n\n".join(out_chunks).strip(), meta_list

    def generate(
        self,
        prompt: str,
        model: Optional[str] = None,
        stream: bool = False,
        api_key: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        clean_text = self.extract_input_text(prompt)
        if not clean_text:
            return ""
        rewritten, _ = self.humanize_chunks(clean_text, api_key=api_key)
        return rewritten


def _recover_missing_items(original: str, rewritten: str, required_items: List[str]) -> Tuple[str, List[str], int]:
    """
    Verify protected citations/stats/keywords against the Space rewrite and
    conservatively re-attach dropped parenthetical/bracketed citations by relative position.
    """
    if not required_items:
        return rewritten, [], 0

    missing: List[str] = []
    cit_re = re.compile(r"^\([^\)]+\d{4}[^\)]*\)$|^\[\d+(?:[\-,\s]*\d+)*\]$")
    updated = rewritten
    recovered = 0
    orig_len = max(1, len(original))

    for item in required_items:
        present = (item in updated) or (item.lower() in updated.lower() and not cit_re.match(item))
        if present:
            continue

        if cit_re.match(item):
            # Reinsert dropped citation cleanly before nearest matching sentence period.
            pos_ratio = max(0.0, min(1.0, original.find(item) / orig_len))
            sent_ends = [m.start() for m in re.finditer(r"[.!?](?=\s|$)", updated)]
            if sent_ends:
                target_char = pos_ratio * len(updated)
                best_pos = min(sent_ends, key=lambda idx: abs(idx - target_char))
                updated = f"{updated[:best_pos]} {item}{updated[best_pos:]}"
                recovered += 1
                continue

        missing.append(item)

    return updated, missing, recovered


def run_jialinyyzz_pipeline(
    text: str,
    tone: str = "academic",
    intensity: str = "balanced",
    custom_keywords: Optional[List[str]] = None,
    verify_zerogpt: bool = True,
    api_key: Optional[str] = None,
    author_sample: Optional[str] = None,
    section_type: Optional[str] = None,
    instructions: Optional[str] = None,
    max_iterations: int = 3,
    target_ai_percent: float = 15.0,
) -> Dict[str, Any]:
    """
    Humanize text via the `jialinyyzz/humanizer` HF ZeroGPU Space with natural-prose
    chunking, citation/stat preservation verification, optional live ZeroGPT scoring,
    and automatic fallback to configured free cloud LLMs if ZeroGPU quota is hit.
    """
    start_ts = time.time()
    raw_input = (text or "").strip()
    if not raw_input:
        return {
            "success": False,
            "error": "Input text cannot be empty.",
            "original": "",
            "humanized": "",
            "originalText": "",
            "humanizedText": "",
        }

    # Build protected inventory WITHOUT substituting __AID_TOKEN_x__ into the input,
    # since jialinyyzz/humanizer is a completion model trained on natural prose.
    _, token_map = ContentPreserver.protect(raw_input, custom_keywords=custom_keywords)
    required_items = list(dict.fromkeys(token_map.values()))
    hf_token, _ = resolve_optional_hf_token(api_key)

    provider = JialinyyzzSpaceProvider()
    try:
        rewritten, chunk_meta = provider.humanize_chunks(raw_input, api_key=api_key)
    except (QuotaExceededError, TransientError) as space_err:
        logger.warning("jialinyyzz HF Space unavailable (%s); attempting cloud LLM failover.", space_err)
        from services.kiwix_humanizer import run_kiwix_pipeline
        from services.kiwix.llm import ArticleAidLLMClient

        fallback_client = ArticleAidLLMClient(provider="auto")
        if fallback_client.is_available():
            fb_res = run_kiwix_pipeline(
                text=raw_input,
                tone=tone,
                intensity=intensity,
                custom_keywords=custom_keywords,
                verify_zerogpt=verify_zerogpt,
                author_sample=author_sample,
                section_type=section_type,
                instructions=instructions,
                provider="auto",
                max_iterations=max_iterations,
                target_ai_percent=target_ai_percent,
            )
            fb_res["requestedProvider"] = "jialinyyzz"
            fb_res["fallbackUsed"] = True
            fb_res["fallbackReason"] = str(space_err)
            fb_res["notice"] = (
                f"jialinyyzz HF ZeroGPU Space was unavailable ({space_err}); "
                f"completed automatically via Kiwix ({fb_res.get('model', 'cloud LLM')})."
            )
            return fb_res
        raise space_err

    final_text, missing_items, recovered_cits = _recover_missing_items(raw_input, rewritten, required_items)

    zg_report: Optional[Dict[str, Any]] = None
    verified = False
    final_ai_percent: Optional[float] = None
    if verify_zerogpt:
        try:
            zg_report = check_zerogpt(final_text)
        except Exception as exc:
            zg_report = {
                "ok": False,
                "fake_percentage": None,
                "ai_percentage": None,
                "feedback": "Detector unavailable",
                "error": str(exc),
                "flagged_sentences": [],
            }
        if zg_report and zg_report.get("ok") is True and zg_report.get("fake_percentage") is not None:
            verified = True
            final_ai_percent = float(zg_report["fake_percentage"])
        if zg_report is not None:
            zg_report["checked_at"] = int(time.time())

    quality_review = WritingQualityAnalyzer.analyze(final_text, original_text=raw_input)
    elapsed = round(time.time() - start_ts, 2)

    return {
        "success": True,
        "engine": "jialinyyzz",
        "provider": "jialinyyzz",
        "model": JialinyyzzSpaceProvider.DEFAULT_MODEL,
        "tone": tone,
        "style": intensity,
        "original": raw_input,
        "humanized": final_text,
        "rewritten": final_text,
        "originalText": raw_input,
        "humanizedText": final_text,
        "wordCount": {
            "original": len(raw_input.split()),
            "rewritten": len(final_text.split()),
        },
        "processingTime": elapsed,
        "qualityReview": quality_review,
        "zerogpt": zg_report,
        "finalAiPercent": final_ai_percent,
        "verified": verified,
        "preservedTokensCount": len(required_items),
        "missingTokens": missing_items,
        "recoveredCitationsCount": recovered_cits,
        "hfAuthenticatedQuota": bool(hf_token),
        "spaceTelemetry": chunk_meta,
        "fallbackUsed": False,
    }
