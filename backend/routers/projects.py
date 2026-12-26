"""
routers/projects.py — CRUD endpoints for Projects.
"""
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database import get_db
from models.project import Project
from models.section import Section
from models.reference import Reference
from schemas.project import ProjectCreate, ProjectUpdate, ProjectRead
from services.plain_summary_service import PlainSummaryService
from services.article_cleaner_service import ArticleCleanerService
from services.humanize_progress import start_humanize_job
from services.publication_targets import (
    RESEARCHGATE_URL,
    apply_target_profile,
    is_researchgate,
)

DEFAULT_SECTIONS = [
    {"name": "Abstract", "word_limit": 250},
    {"name": "Introduction", "word_limit": 800},
    {"name": "Literature Review", "word_limit": 1200},
    {"name": "Methodology", "word_limit": 1000},
    {"name": "Results and Analysis", "word_limit": 1200},
    {"name": "Discussion", "word_limit": 1200},
    {"name": "Conclusion", "word_limit": 500},
    {"name": "References", "word_limit": 0},
]

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=ProjectRead, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_project(payload: ProjectCreate, db: AsyncSession = Depends(get_db)):
    profile = {}
    if payload.journal_profile_json:
        try:
            profile = json.loads(payload.journal_profile_json)
        except Exception:
            profile = {}

    if is_researchgate(payload.journal_name):
        profile = apply_target_profile(payload.journal_name, profile)

    if (payload.author_name or payload.author_affiliation) and not profile.get("authors"):
        profile["authors"] = [{
            "name": payload.author_name or "Primary Author",
            "department": payload.author_affiliation or "",
            "institution": payload.author_institution or "",
            "email": payload.author_email or "",
            "is_corresponding": True,
        }]
        profile["author_name"] = payload.author_name or "Primary Author"
        profile["department"] = payload.author_affiliation or ""

    journal_url = payload.journal_url
    if is_researchgate(payload.journal_name) and not journal_url:
        journal_url = RESEARCHGATE_URL

    project_dict = {
        "title": payload.title,
        "journal_name": payload.journal_name,
        "journal_url": journal_url,
        "journal_profile_json": json.dumps(profile) if profile else payload.journal_profile_json,
    }
    project = Project(**project_dict)
    db.add(project)
    await db.commit()
    await db.refresh(project)

    # Initialize manuscript sections
    sections_list = payload.sections or DEFAULT_SECTIONS
    for idx, s in enumerate(sections_list):
        if isinstance(s, dict):
            sec_name = s.get("name", f"Section {idx+1}")
            sec_limit = s.get("word_limit")
            sec_notes = s.get("notes")
        elif isinstance(s, str):
            sec_name = s
            sec_limit = None
            sec_notes = None
        else:
            sec_name = getattr(s, "name", f"Section {idx+1}")
            sec_limit = getattr(s, "word_limit", None)
            sec_notes = getattr(s, "notes", None)

        sec = Section(
            project_id=project.id,
            name=sec_name,
            order_index=idx,
            content="",
            word_limit=sec_limit,
            notes=sec_notes,
        )
        db.add(sec)

    await db.commit()
    return project


@router.get("", response_model=List[ProjectRead])
@router.get("/", response_model=List[ProjectRead], include_in_schema=False)
async def list_projects(skip: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: int, db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.put("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: int, payload: ProjectUpdate, db: AsyncSession = Depends(get_db)
):
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(project, field, value)
    if is_researchgate(project.journal_name):
        parsed_profile = {}
        if project.journal_profile_json:
            try:
                parsed_profile = json.loads(project.journal_profile_json)
            except Exception:
                parsed_profile = {}
        project.journal_profile_json = json.dumps(
            apply_target_profile(project.journal_name, parsed_profile)
        )
        if not project.journal_url:
            project.journal_url = RESEARCHGATE_URL
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: int, db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    await db.delete(project)
    await db.commit()


class PlainSummaryRequest(BaseModel):
    provider: str = "groq"
    model: Optional[str] = None
    api_key: Optional[str] = None


@router.get("/{project_id}/plain-summary")
async def get_plain_english_summary(project_id: int, db: AsyncSession = Depends(get_db)):
    """
    Returns the cached 10th-grade Plain English Explainer for the manuscript.
    If none exists, synthesizes one immediately.
    """
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    profile_data = {}
    if project.journal_profile_json:
        try:
            profile_data = json.loads(project.journal_profile_json)
        except Exception:
            profile_data = {}

    if "plain_english_summary" in profile_data:
        return {"summary": profile_data["plain_english_summary"]}

    # Synthesize on demand
    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
    )
    sections = [
        {"name": s.name, "content": s.content or ""}
        for s in sec_res.scalars().all()
    ]

    ref_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    references = [
        {"formatted_apa": r.formatted_apa, "raw_text": r.raw_text, "doi": r.doi}
        for r in ref_res.scalars().all()
    ]

    summary = await PlainSummaryService.generate_summary(
        project_title=project.title,
        target_journal=project.journal_name or "",
        sections=sections,
        references=references,
    )

    profile_data["plain_english_summary"] = summary
    project.journal_profile_json = json.dumps(profile_data)
    await db.commit()

    return {"summary": summary}


@router.post("/{project_id}/plain-summary")
async def generate_plain_english_summary(
    project_id: int,
    req: PlainSummaryRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Regenerates the 10th-grade Plain English Explainer with optional LLM steering.
    """
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
    )
    sections = [
        {"name": s.name, "content": s.content or ""}
        for s in sec_res.scalars().all()
    ]

    ref_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    references = [
        {"formatted_apa": r.formatted_apa, "raw_text": r.raw_text, "doi": r.doi}
        for r in ref_res.scalars().all()
    ]

    summary = await PlainSummaryService.generate_summary(
        project_title=project.title,
        target_journal=project.journal_name or "",
        sections=sections,
        references=references,
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
    )

    profile_data = {}
    if project.journal_profile_json:
        try:
            profile_data = json.loads(project.journal_profile_json)
        except Exception:
            profile_data = {}

    profile_data["plain_english_summary"] = summary
    project.journal_profile_json = json.dumps(profile_data)
    await db.commit()

    return {"summary": summary}


class CleanArticleRequest(BaseModel):
    engine: str = "kiwix"
    llm_provider: Optional[str] = "auto"
    stealth_tier: str = "stealth"
    custom_keywords: Optional[List[str]] = None
    max_iterations_per_section: int = Field(10, ge=0, le=15)
    target_ai_percent: float = Field(0.0, ge=0.0, le=100.0)
    undetectable_api_key: Optional[str] = None
    until_zero: bool = False


class CleanedSectionApplyItem(BaseModel):
    id: int
    content: str


class ApplyCleanedArticleRequest(BaseModel):
    sections: List[CleanedSectionApplyItem] = []
    newly_added_references: List[dict] = []


@router.post("/{project_id}/clean/jobs")
async def start_clean_article_job(
    project_id: int,
    req: CleanArticleRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Launch an async, progress-tracked full Article Cleaner job across all project
    sections and references (checks/repairs references, formatting/tables/figures,
    reiterates ZeroGPT-flagged sections toward 0% AI, and polishes grammar).
    """
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
    )
    sections = [
        {"id": s.id, "name": s.name, "content": s.content or ""}
        for s in sec_res.scalars().all()
    ]

    ref_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    references = []
    for r in ref_res.scalars().all():
        meta = {}
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except Exception:
                meta = {}
        references.append({
            "id": r.id,
            "doi": r.doi,
            "raw_text": r.raw_text,
            "formatted_apa": r.formatted_apa,
            "authors": meta.get("authors", []),
            "year": meta.get("year"),
            "title": meta.get("title", ""),
            "url": meta.get("url") or (f"https://doi.org/{r.doi}" if r.doi else ""),
        })

    return start_humanize_job(
        ArticleCleanerService.clean_article,
        kwargs={
            "project_id": project_id,
            "project_title": project.title,
            "sections": sections,
            "references": references,
            "engine": req.engine,
            "llm_provider": req.llm_provider,
            "stealth_tier": req.stealth_tier,
            "custom_keywords": req.custom_keywords,
            "max_iterations_per_section": req.max_iterations_per_section,
            "target_ai_percent": req.target_ai_percent,
            "undetectable_api_key": req.undetectable_api_key,
            "until_zero": req.until_zero,
        },
        initial_stage="Starting full Article Cleaner audit",
        initial_detail=f"Inspecting {len(sections)} sections & {len(references)} references...",
        initial_phase="protect",
    )


@router.post("/{project_id}/apply-cleaned")
async def apply_cleaned_article(
    project_id: int,
    req: ApplyCleanedArticleRequest,
    db: AsyncSession = Depends(get_db),
):
    """Persist cleaned section contents and recovered reference entries to the project."""
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    updated_sections = 0
    for item in req.sections:
        sec = await db.get(Section, item.id)
        if sec and sec.project_id == project_id:
            sec.content = item.content
            updated_sections += 1

    added_refs = 0
    for ref_in in req.newly_added_references:
        marker = str(ref_in.get("raw_text") or ref_in.get("marker") or "").strip()
        if not marker:
            continue
        meta = {
            "title": f"In-Text Citation: {marker}",
            "authors": ref_in.get("authors") or [marker],
            "year": ref_in.get("year") or "n.d.",
            "journal": "Recovered by Article Cleaner",
            "doi": None,
            "url": ref_in.get("url") or "",
        }
        formatted = ref_in.get("formatted_apa") or f"{marker}. Direct Source: {meta['url']}"
        db.add(Reference(
            project_id=project_id,
            doi=None,
            raw_text=marker,
            formatted_apa=formatted,
            formatted_mla=formatted,
            formatted_vancouver=formatted,
            metadata_json=json.dumps(meta),
        ))
        added_refs += 1

    await db.commit()
    return {"status": "applied", "updated_sections": updated_sections, "added_references": added_refs}
