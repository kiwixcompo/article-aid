"""
routers/humanize.py — Endpoints for AI humanization, quality review, tone rewriting,
and provider management.

Blocking work (LLM calls, detector HTTP calls, sleeps) runs in a threadpool so it
never stalls the event loop.
"""
from typing import Optional, List

from fastapi import APIRouter, HTTPException, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from services.humanize_service import (
    HumanizationService,
    rewrite_text_tone,
    PROFILES,
)
from services.humanize_prompts import HUMANIZATION_MODES, TONE_PROFILES, STYLE_PROFILES
from services.quality_analyzer import WritingQualityAnalyzer
from services.usage_manager import UsageManager
from services.providers.manager import provider_manager
from services.zerogpt_service import check_zerogpt
from services.undetectable_detector_service import (
    check_undetectable_ai,
    get_undetectable_key,
    run_multi_detector_audit,
)
from services.structural_humanizer import AcademicStructuralEngine
from services.zerogpt_loop_humanizer import run_zerogpt_loop_pipeline
from services.stealth_humanizer import (
    STEALTH_TIERS,
    READABILITY_PROFILES,
    PURPOSE_PROFILES,
)
from services.stealth_surrogate import get_stealth_surrogate
from services.table_utils import restore_and_repair_tables_and_figures
from services.humanize_progress import (
    cancel_humanize_job,
    claim_usage_recording,
    get_humanize_job,
    start_humanize_job,
)

router = APIRouter(prefix="/humanize", tags=["humanize"])

MAX_CHARS = 30_000  # each loop pass can trigger many LLM calls; cap the input


# ---------------------------------------------------------------------------
# Request Models
# ---------------------------------------------------------------------------
class HumanizeProcessRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    provider: str = "kiwix"
    llm_provider: Optional[str] = None
    model: Optional[str] = None
    mode: str = "standard"
    tone: str = "academic"
    style: str = "balanced"
    length: str = "maintain"
    target_word_count: Optional[int] = Field(None, ge=1, le=20000)
    language: Optional[str] = None
    custom_keywords: Optional[List[str]] = None
    instructions: Optional[str] = Field(None, max_length=2000)
    author_sample: Optional[str] = Field(None, max_length=MAX_CHARS)
    section_type: Optional[str] = None
    verify_zerogpt: bool = False
    profile: Optional[str] = None
    api_key: Optional[str] = None
    max_iterations: Optional[int] = Field(None, ge=0, le=15)
    target_ai_percent: Optional[float] = Field(None, ge=0.0, le=100.0)
    stealth_tier: Optional[str] = None
    readability: Optional[str] = None
    purpose: Optional[str] = None
    candidates_per_pass: Optional[int] = Field(None, ge=1, le=5)
    until_zero: bool = False


class StructuralPassRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    custom_keywords: Optional[List[str]] = None
    author_sample: Optional[str] = None
    section_type: Optional[str] = None


class QualityAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    original_text: Optional[str] = Field(None, max_length=MAX_CHARS)


class SurrogateAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    original_text: Optional[str] = Field(None, max_length=MAX_CHARS)
    include_gpt2: bool = True
    include_sentences: bool = True


class RewriteToneRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    tone_key: str = "simple_english"
    custom_tone_desc: Optional[str] = None
    custom_keywords: Optional[List[str]] = None
    provider: str = "kiwix"
    model: str = "kiwix-distributional-alignment"
    api_key: Optional[str] = None


class ZeroGPTLoopRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    provider: str = "auto"
    model: Optional[str] = None
    tone: str = "academic"
    custom_keywords: Optional[List[str]] = None
    instructions: Optional[str] = Field(None, max_length=2000)
    max_iterations: Optional[int] = Field(None, ge=0, le=15)
    target_ai_percent: Optional[float] = Field(None, ge=0.0, le=100.0)
    stealth_tier: Optional[str] = None
    readability: Optional[str] = None
    purpose: Optional[str] = None
    candidates_per_pass: Optional[int] = Field(None, ge=1, le=5)
    until_zero: bool = False
    verify: bool = True
    api_key: Optional[str] = None
    section_type: Optional[str] = None
    until_zero: bool = False


class ZeroGPTCheckRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)


class UndetectableCheckRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    api_key: Optional[str] = None


class RepairTablesFiguresRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    original_text: Optional[str] = Field(None, max_length=MAX_CHARS)


class CleverDualRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    writing_style: str = "normal"
    provider: str = "auto"
    model: Optional[str] = None
    api_key: Optional[str] = None
    custom_keywords: Optional[List[str]] = None
    section_type: Optional[str] = None


# ---------------------------------------------------------------------------
# Meta Endpoints
# ---------------------------------------------------------------------------
@router.get("/providers")
async def get_providers_status():
    statuses = await run_in_threadpool(provider_manager.list_providers_status)
    return {
        "providers": statuses,
        "active_default": "auto",
        "primary": "groq",
        "detectors": {
            "zerogpt": True,
            "undetectable": bool(get_undetectable_key()),
        },
    }


@router.get("/usage")
async def get_usage_metrics(db: AsyncSession = Depends(get_db)):
    return await UsageManager.get_daily_usage(db)


@router.get("/profiles")
async def get_humanize_profiles():
    return {
        "modes": [{"key": k, "name": v["name"], "description": v["description"], "intensity": v["intensity"]}
                  for k, v in HUMANIZATION_MODES.items()],
        "tones": [{"key": k, "name": v["name"], "description": v["description"]}
                  for k, v in TONE_PROFILES.items()],
        "styles": [{"key": k, "name": v["name"], "description": v["description"]}
                   for k, v in STYLE_PROFILES.items()],
        "legacy_profiles": [{"key": k, "name": v["name"], "description": v["description"]}
                            for k, v in PROFILES.items()],
        "stealth_tiers": [{"key": k, "name": v["name"], "description": v["description"]}
                          for k, v in STEALTH_TIERS.items()],
        "readabilities": [{"key": k, "name": v["label"]} for k, v in READABILITY_PROFILES.items()],
        "purposes": [{"key": k, "name": k.title()} for k in PURPOSE_PROFILES.keys()],
    }


# ---------------------------------------------------------------------------
# Core Operations
# ---------------------------------------------------------------------------
async def _record(db: AsyncSession, result: dict, req_provider: str, req_model: Optional[str],
                  mode: str, tone: str, est_words: int):
    if result.get("success"):
        await UsageManager.record_usage(
            db=db,
            provider=result.get("provider", req_provider),
            model=result.get("model", req_model or "default"),
            mode=mode,
            tone=tone,
            words_in=result.get("wordCount", {}).get("original", est_words),
            words_out=result.get("wordCount", {}).get("rewritten", 0),
            duration_ms=int(result.get("processingTime", 0) * 1000),
            status="success",
        )


@router.post("/process")
async def process_humanization(req: HumanizeProcessRequest, db: AsyncSession = Depends(get_db)):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")

    est_words = len(req.text.split())
    allowed, limit_msg = await UsageManager.check_daily_limit(db, expected_words=est_words)
    if not allowed:
        raise HTTPException(status_code=429, detail=limit_msg)

    try:
        result = await run_in_threadpool(
            HumanizationService.humanize,
            text=req.text, mode=req.mode, tone=req.tone, style=req.style,
            length_preference=req.length, target_word_count=req.target_word_count,
            language=req.language, custom_keywords=req.custom_keywords,
            provider=req.provider, llm_provider=req.llm_provider, model=req.model, api_key=req.api_key,
            instructions=req.instructions, verify_zerogpt=req.verify_zerogpt,
            profile=req.profile, author_sample=req.author_sample,
            section_type=req.section_type,
            max_iterations=req.max_iterations, target_ai_percent=req.target_ai_percent,
            stealth_tier=req.stealth_tier, readability=req.readability,
            purpose=req.purpose, candidates_per_pass=req.candidates_per_pass,
            until_zero=req.until_zero,
        )
        await _record(db, result, req.provider, req.model, req.mode, req.tone, est_words)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Humanization failed: {exc}")


@router.post("/zerogpt-loop")
async def process_zerogpt_loop(req: ZeroGPTLoopRequest, db: AsyncSession = Depends(get_db)):
    """Iterative LLM rewrite with live detector feedback. Keeps only the best-scoring candidate."""
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")

    est_words = len(req.text.split())
    allowed, limit_msg = await UsageManager.check_daily_limit(db, expected_words=est_words)
    if not allowed:
        raise HTTPException(status_code=429, detail=limit_msg)

    try:
        result = await run_in_threadpool(
            run_zerogpt_loop_pipeline,
            text=req.text, tone=req.tone, provider=req.provider, model=req.model,
            api_key=req.api_key, custom_keywords=req.custom_keywords,
            custom_instructions=req.instructions, max_iterations=req.max_iterations,
            target_ai_percent=req.target_ai_percent, section_type=req.section_type,
            verify=req.verify, until_zero=req.until_zero,
        )
        await _record(db, result, req.provider, req.model, "zerogpt_loop", req.tone, est_words)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ZeroGPT Loop humanization failed: {exc}")


@router.post("/structural-pass")
async def process_structural_pass(req: StructuralPassRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    try:
        result = await run_in_threadpool(
            AcademicStructuralEngine.run_structural_pass,
            text=req.text, custom_keywords=req.custom_keywords,
        )
        return {
            "success": True,
            "engine": "academic_structural",
            "original": req.text,
            "rewritten": result["text"],
            "humanized": result["text"],
            "originalText": req.text,
            "humanizedText": result["text"],
            "breakdown": result.get("breakdown", {}),
            "detectorMetrics": result.get("detectorMetrics", {}),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Structural pass failed: {exc}")


@router.post("/analyze-quality")
async def analyze_writing_quality(req: QualityAnalyzeRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    return await run_in_threadpool(WritingQualityAnalyzer.analyze, req.text, original_text=req.original_text)


@router.post("/surrogate-analyze")
async def analyze_with_local_surrogates(req: SurrogateAnalyzeRequest):
    """Run local CPU ONNX multi-detector surrogate ensemble + Fast-DetectGPT + MiniLM check."""
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    try:
        return await run_in_threadpool(
            get_stealth_surrogate().evaluate_text,
            req.text,
            reference_text=req.original_text,
            include_gpt2=req.include_gpt2,
            include_sentences=req.include_sentences,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Surrogate analysis failed: {exc}")


@router.post("/rewrite")
async def rewrite_tone(req: RewriteToneRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    try:
        return await run_in_threadpool(
            rewrite_text_tone,
            text=req.text, tone_key=req.tone_key,
            custom_tone_desc=req.custom_tone_desc or "",
            custom_keywords=req.custom_keywords,
            provider_name=req.provider, model_name=req.model, api_key=req.api_key,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tone rewriting failed: {exc}")


@router.post("/zerogpt-check")
async def zerogpt_check(req: ZeroGPTCheckRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    # Returns ok=False with null scores when the detector is unavailable.
    return await run_in_threadpool(check_zerogpt, req.text)


@router.post("/undetectable-check")
async def undetectable_check(req: UndetectableCheckRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    return await run_in_threadpool(check_undetectable_ai, req.text, api_key=req.api_key)


@router.post("/detect")
async def multi_detector_check(req: UndetectableCheckRequest):
    """Run live free ZeroGPT and, when configured, Undetectable AI multi-detector breakdown."""
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    return await run_in_threadpool(run_multi_detector_audit, req.text, undetectable_api_key=req.api_key)


@router.post("/repair-tables-figures")
async def repair_tables_and_figures_endpoint(req: RepairTablesFiguresRequest):
    """Restore and normalize scattered Markdown tables and figure captions after humanization."""
    repaired = restore_and_repair_tables_and_figures(req.original_text or req.text, req.text)
    return {"repaired": repaired}


@router.post("/clever-dual")
async def humanize_clever_dual(req: CleverDualRequest):
    """Generate 2 ZeroGPT-scored humanized versions (Normal or Clear & Structured) and recommend the best pick."""
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    try:
        return await run_in_threadpool(
            HumanizationService.humanize_dual_versions,
            text=req.text,
            writing_style=req.writing_style,
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            custom_keywords=req.custom_keywords,
            section_type=req.section_type,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Dual humanization failed: {exc}")


# ---------------------------------------------------------------------------
# Async Progress-Tracked Jobs (live stage polling for engaging UI progress)
# ---------------------------------------------------------------------------
@router.post("/jobs")
async def create_humanize_job(req: HumanizeProcessRequest, db: AsyncSession = Depends(get_db)):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")

    est_words = len(req.text.split())
    allowed, limit_msg = await UsageManager.check_daily_limit(db, expected_words=est_words)
    if not allowed:
        raise HTTPException(status_code=429, detail=limit_msg)

    job = start_humanize_job(
        HumanizationService.humanize,
        kwargs={
            "text": req.text,
            "mode": req.mode,
            "tone": req.tone,
            "style": req.style,
            "length_preference": req.length,
            "target_word_count": req.target_word_count,
            "language": req.language,
            "custom_keywords": req.custom_keywords,
            "provider": req.provider,
            "llm_provider": req.llm_provider,
            "model": req.model,
            "api_key": req.api_key,
            "instructions": req.instructions,
            "verify_zerogpt": req.verify_zerogpt,
            "profile": req.profile,
            "author_sample": req.author_sample,
            "section_type": req.section_type,
            "max_iterations": req.max_iterations,
            "target_ai_percent": req.target_ai_percent,
            "stealth_tier": req.stealth_tier,
            "readability": req.readability,
            "purpose": req.purpose,
            "candidates_per_pass": req.candidates_per_pass,
            "until_zero": req.until_zero,
        },
        initial_stage="Shielding citations, tables & stats",
        initial_detail=f"Initializing {(req.provider or 'kiwix').upper()} pipeline ({est_words} words)...",
        initial_phase="protect",
        usage_meta={
            "req_provider": req.provider,
            "req_model": req.model,
            "mode": req.mode,
            "tone": req.tone,
            "est_words": est_words,
        },
    )
    return job


@router.post("/clever-dual/jobs")
async def create_clever_dual_job(req: CleverDualRequest):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")

    est_words = len(req.text.split())
    return start_humanize_job(
        HumanizationService.humanize_dual_versions,
        kwargs={
            "text": req.text,
            "writing_style": req.writing_style,
            "provider": req.provider,
            "model": req.model,
            "api_key": req.api_key,
            "custom_keywords": req.custom_keywords,
            "section_type": req.section_type,
        },
        initial_stage="Preparing dual-version branches",
        initial_detail=f"Analyzing {est_words} words ({req.writing_style} style)...",
        initial_phase="protect",
    )


@router.get("/jobs/{job_id}")
async def get_humanize_job_status(job_id: str, db: AsyncSession = Depends(get_db)):
    snap = get_humanize_job(job_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="Humanization job not found or expired.")

    if snap["status"] == "completed":
        claim = claim_usage_recording(job_id)
        if claim and isinstance(claim.get("result"), dict):
            try:
                await _record(
                    db,
                    claim["result"],
                    claim["req_provider"],
                    claim["req_model"],
                    claim["mode"],
                    claim["tone"],
                    claim["est_words"],
                )
            except Exception:
                pass
    return snap


@router.post("/jobs/{job_id}/cancel")
async def cancel_humanize_job_endpoint(job_id: str):
    snap = cancel_humanize_job(job_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="Humanization job not found or expired.")
    return snap
