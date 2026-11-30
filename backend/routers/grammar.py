"""routers/grammar.py — Grammar & tone checking endpoints.

Register in main.py:
    from routers import grammar
    app.include_router(grammar.router, prefix="/api")   # same prefix as the humanize router
"""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from services.usage_manager import UsageManager
from services.grammar.checker import grammar_checker
from services.grammar.tones import get_tone, list_tones

router = APIRouter(prefix="/grammar", tags=["grammar"])

MAX_CHARS = 25_000


class GrammarCheckRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    tone: str = "neutral"
    mode: Literal["fast", "full"] = "fast"
    language: str = Field("en-US", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    keywords: Optional[List[str]] = Field(None, max_length=50)
    use_languagetool: bool = True
    provider: str = "groq"
    model: Optional[str] = None
    api_key: Optional[str] = None


class GrammarApplyRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    issues: List[Dict[str, Any]] = Field(..., max_length=500)


@router.get("/tones")
async def tones():
    return {"tones": list_tones(), "default": "neutral"}


@router.post("/check")
async def check_grammar(req: GrammarCheckRequest, db: AsyncSession = Depends(get_db)):
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="Text cannot be empty.")
    try:
        get_tone(req.tone)
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc).strip("'\""))

    est_words = len(req.text.split())
    if req.mode == "full":                      # only AI checks consume the daily free-tier budget
        allowed, msg = await UsageManager.check_daily_limit(db, expected_words=est_words)
        if not allowed:
            raise HTTPException(status_code=429, detail=msg)

    try:
        result = await run_in_threadpool(
            grammar_checker.check, req.text, req.tone, req.mode, req.provider, req.model,
            req.api_key, req.keywords, req.language, req.use_languagetool)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Grammar check failed: {exc}")

    if req.mode == "full" and not result.get("cached"):
        try:
            await UsageManager.record_usage(
                db=db, provider=req.provider, model=req.model or "default", mode="grammar_full",
                tone=req.tone, words_in=est_words, words_out=est_words,
                duration_ms=int(result.get("processingTime", 0) * 1000), status="success")
        except Exception:
            pass                                # usage accounting must never break a check
    return result


@router.post("/apply")
async def apply_fixes(req: GrammarApplyRequest):
    """Stateless: applies the given issues to `text`; skips any whose text has since changed."""
    return await run_in_threadpool(grammar_checker.apply, req.text, req.issues)
