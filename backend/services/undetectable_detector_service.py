"""
services/undetectable_detector_service.py — Optional Undetectable AI Detector client
(https://ai-detect.undetectable.ai) + unified ZeroGPT / multi-detector audit helper.

Design rules:
  - Never fabricates or extrapolates missing detector scores.
  - When UNDETECTABLE_API_KEY is not configured, returns ok=False, configured=False
    cleanly so free ZeroGPT remains active everywhere without breaking UI flows.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import time
from typing import Any, Dict, List, Optional

import httpx

from config import get_settings
from services.zerogpt_service import check_zerogpt

UNDETECTABLE_DETECT_URL = "https://ai-detect.undetectable.ai/detect"
UNDETECTABLE_QUERY_URL = "https://ai-detect.undetectable.ai/query"

# Mapping from ai-detect.undetectable.ai `result_details` fields to display labels
_DETECTOR_FIELD_MAP = (
    ("scoreZeroGPT", "ZeroGPT"),
    ("scoreGptZero", "GPTZero"),
    ("scoreCopyLeaks", "CopyLeaks"),
    ("scoreWriter", "Writer"),
    ("scoreCrossPlag", "CrossPlag"),
    ("scoreSapling", "Sapling"),
    ("scoreContentAtScale", "ContentAtScale"),
    ("scoreOpenAI", "OpenAI Classifier"),
)


def get_undetectable_key(override_key: Optional[str] = None) -> str:
    if override_key and str(override_key).strip():
        return str(override_key).strip()
    env_k = os.getenv("UNDETECTABLE_API_KEY", "").strip()
    if env_k:
        return env_k
    try:
        return (get_settings().undetectable_api_key or "").strip()
    except Exception:
        return ""


def _extract_breakdown(payload: Dict[str, Any]) -> Dict[str, Any]:
    details = payload.get("result_details") if isinstance(payload.get("result_details"), dict) else {}
    human_score = details.get("human")
    raw_result = payload.get("result")

    # Normalize overall AI likelihood honestly from returned numbers only
    ai_pct: Optional[float] = None
    human_pct: Optional[float] = None
    if isinstance(human_score, (int, float)):
        human_pct = round(max(0.0, min(100.0, float(human_score))), 1)
        ai_pct = round(max(0.0, min(100.0, 100.0 - human_pct)), 1)
    elif isinstance(raw_result, (int, float)):
        ai_pct = round(max(0.0, min(100.0, float(raw_result))), 1)
        human_pct = round(100.0 - ai_pct, 1)

    detectors: List[Dict[str, Any]] = []
    for key_name, display_name in _DETECTOR_FIELD_MAP:
        val = details.get(key_name)
        if isinstance(val, (int, float)):
            # Undetectable API `score*` fields represent human% or AI% depending on field scale (0..100).
            # Expose raw numeric value transparently and label >=50 threshold cleanly.
            num = round(float(val), 1)
            detectors.append({
                "key": key_name,
                "name": display_name,
                "score": num,
                "verdict": "Human" if num < 50 else "AI Flagged",
            })

    return {
        "human_percent": human_pct,
        "ai_percent": ai_pct,
        "label": payload.get("label"),
        "categories": payload.get("result_categories") if isinstance(payload.get("result_categories"), dict) else None,
        "detectors": detectors,
        "raw_details": details,
    }


def check_undetectable_ai(
    text: str,
    api_key: Optional[str] = None,
    timeout: float = 16.0,
) -> Dict[str, Any]:
    """
    Submit text to Undetectable AI's /detect endpoint and poll /query until done.
    Returns ok=False, configured=False cleanly when no API key is configured.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "ok": False,
            "configured": bool(get_undetectable_key(api_key)),
            "error": "Empty text",
            "ai_percent": None,
            "human_percent": None,
            "detectors": [],
        }

    key = get_undetectable_key(api_key)
    if not key:
        return {
            "ok": False,
            "configured": False,
            "error": "UNDETECTABLE_API_KEY not configured",
            "ai_percent": None,
            "human_percent": None,
            "detectors": [],
        }

    try:
        with httpx.Client(timeout=min(12.0, timeout)) as client:
            submit_resp = client.post(
                UNDETECTABLE_DETECT_URL,
                json={
                    "text": cleaned,
                    "key": key,
                    "model": "xlm_ud_detector",
                    "document_type": "Document",
                },
            )
            if submit_resp.status_code != 200:
                return {
                    "ok": False,
                    "configured": True,
                    "error": f"Undetectable API returned HTTP {submit_resp.status_code}",
                    "ai_percent": None,
                    "human_percent": None,
                    "detectors": [],
                }
            data = submit_resp.json()
            doc_id = data.get("id")
            status = (data.get("status") or "").lower()

            if status in ("done", "completed") and (data.get("result_details") or data.get("result") is not None):
                parsed = _extract_breakdown(data)
                return {"ok": True, "configured": True, "id": doc_id, "checked_at": int(time.time()), **parsed}

            if not doc_id:
                return {
                    "ok": False,
                    "configured": True,
                    "error": "Undetectable API response missing document id",
                    "ai_percent": None,
                    "human_percent": None,
                    "detectors": [],
                }

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                time.sleep(0.9)
                q_resp = client.post(UNDETECTABLE_QUERY_URL, json={"id": doc_id})
                if q_resp.status_code != 200:
                    continue
                q_data = q_resp.json()
                q_status = (q_data.get("status") or "").lower()
                if q_status in ("done", "completed") or (
                    isinstance(q_data.get("result_details"), dict) and len(q_data["result_details"]) > 0
                ):
                    parsed = _extract_breakdown(q_data)
                    return {
                        "ok": True,
                        "configured": True,
                        "id": doc_id,
                        "checked_at": int(time.time()),
                        **parsed,
                    }
                if q_status in ("failed", "error"):
                    return {
                        "ok": False,
                        "configured": True,
                        "id": doc_id,
                        "error": f"Detection job failed ({q_status})",
                        "ai_percent": None,
                        "human_percent": None,
                        "detectors": [],
                    }

            return {
                "ok": False,
                "configured": True,
                "id": doc_id,
                "error": "Undetectable AI query timed out",
                "ai_percent": None,
                "human_percent": None,
                "detectors": [],
            }
    except Exception as exc:
        return {
            "ok": False,
            "configured": True,
            "error": str(exc),
            "ai_percent": None,
            "human_percent": None,
            "detectors": [],
        }


def run_multi_detector_audit(
    text: str,
    undetectable_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Always executes free live ZeroGPT detection, and runs Undetectable AI
    multi-detector audit in parallel whenever UNDETECTABLE_API_KEY is available.
    """
    cleaned = (text or "").strip()
    ud_key = get_undetectable_key(undetectable_api_key)

    if not ud_key:
        zg = check_zerogpt(cleaned)
        return {
            "zerogpt": zg,
            "undetectable": {
                "ok": False,
                "configured": False,
                "error": "UNDETECTABLE_API_KEY not configured",
                "ai_percent": None,
                "human_percent": None,
                "detectors": [],
            },
            "undetectable_configured": False,
        }

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_zg = pool.submit(check_zerogpt, cleaned)
        f_ud = pool.submit(check_undetectable_ai, cleaned, ud_key)
        zg_res = f_zg.result()
        ud_res = f_ud.result()

    return {
        "zerogpt": zg_res,
        "undetectable": ud_res,
        "undetectable_configured": True,
    }
