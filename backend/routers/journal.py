"""
routers/journal.py — Journal lookup endpoint.
"""
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from models.project import Project
from models.section import Section
from models.reference import Reference
from services.journal_service import lookup_journal, recommend_journals, assess_acceptance_fit

router = APIRouter(prefix="/journal", tags=["journal"])


class JournalLookupRequest(BaseModel):
    url: Optional[str] = None
    name: Optional[str] = None


@router.post("/lookup")
async def journal_lookup(payload: JournalLookupRequest):
    if not payload.url and not payload.name:
        raise HTTPException(
            status_code=400, detail="Provide at least one of 'url' or 'name'."
        )
    result = await lookup_journal(url=payload.url, name=payload.name)
    return result


class JournalRecommendRequest(BaseModel):
    title: str
    project_id: Optional[int] = None


class JournalFitRequest(BaseModel):
    project_id: int
    journal: dict


@router.post("/recommend")
async def journal_recommend(payload: JournalRecommendRequest, db: AsyncSession = Depends(get_db)):
    if not payload.title.strip():
        raise HTTPException(status_code=422, detail="Article title is required.")
    return await recommend_journals(title=payload.title.strip())


@router.post("/assess-fit")
async def journal_assess_fit(payload: JournalFitRequest, db: AsyncSession = Depends(get_db)):
    proj = await db.get(Project, payload.project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    secs = (await db.execute(select(Section).where(Section.project_id == payload.project_id))).scalars().all()
    refs = (await db.execute(select(Reference).where(Reference.project_id == payload.project_id))).scalars().all()
    return assess_acceptance_fit(
        project_title=proj.title,
        sections=[{"name": s.name, "content": s.content or ""} for s in secs],
        references_count=len(refs),
        journal=payload.journal,
    )
