"""
Router: /api/quality
  POST /check    — run full compliance check on a project
  POST /keywords — extract keywords from free text
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from starlette.concurrency import run_in_threadpool

from database import get_db
from models.project import Project
from models.section import Section
from services import quality_service

router = APIRouter(prefix="/quality", tags=["quality"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class QualityCheckRequest(BaseModel):
    project_id: int


class KeywordsRequest(BaseModel):
    text: str
    top_n: int = 10


class GrammarCheckRequest(BaseModel):
    text: str
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"
    api_key: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/check")
async def quality_check(req: QualityCheckRequest, db: AsyncSession = Depends(get_db)):
    """
    Run all quality checks for the given project and return a compliance report.

    Returns:
      - word_counts: per-section word count vs. journal limit
      - compliance: {passed, issues}
      - keywords: top keywords from the full article text
    """
    # Fetch project
    proj_result = await db.execute(select(Project).where(Project.id == req.project_id))
    project_obj = proj_result.scalar_one_or_none()
    if project_obj is None:
        raise HTTPException(status_code=404, detail=f"Project {req.project_id} not found.")

    # Fetch sections
    sec_result = await db.execute(
        select(Section)
        .where(Section.project_id == req.project_id)
        .order_by(Section.order_index)
    )
    section_objs = sec_result.scalars().all()

    sections = [
        {"name": s.name, "content": s.content or "", "word_limit": s.word_limit}
        for s in section_objs
    ]

    journal_profile: dict = {}
    if project_obj.journal_profile_json:
        try:
            journal_profile = json.loads(project_obj.journal_profile_json)
        except (json.JSONDecodeError, TypeError):
            journal_profile = {}

    project_dict = {
        "id": project_obj.id,
        "title": project_obj.title,
        "journal_name": project_obj.journal_name,
    }

    # Run checks
    word_counts = quality_service.check_word_counts(sections, journal_profile)
    compliance = quality_service.check_compliance(project_dict, sections, journal_profile)

    full_text = " ".join(s.get("content", "") for s in sections)
    keywords = quality_service.extract_keywords(full_text, top_n=10)

    return {
        "project_id": req.project_id,
        "word_counts": word_counts,
        "compliance": compliance,
        "keywords": keywords,
    }


@router.post("/keywords")
async def extract_keywords(req: KeywordsRequest):
    """Extract and return the top keywords from the submitted text."""
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="'text' must not be empty.")
    keywords = quality_service.extract_keywords(req.text, top_n=req.top_n)
    return {"keywords": keywords, "count": len(keywords)}


@router.post("/grammar-check")
async def check_grammar(req: GrammarCheckRequest):
    """
    Check text for grammatical errors, typos, spelling, and clarity issues.
    Returns itemized corrections with explanations and full corrected text.
    """
    if not req.text.strip():
        raise HTTPException(status_code=422, detail="'text' must not be empty.")

    try:
        from services import grammar_service
        report = await run_in_threadpool(
            grammar_service.check_and_correct_grammar,
            text=req.text,
            provider_name=req.provider,
            model_name=req.model,
            api_key=req.api_key,
        )
        return report
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Grammar check failed: {exc}")
