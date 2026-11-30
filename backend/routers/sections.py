"""
routers/sections.py — CRUD endpoints for Sections under a project.
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database import get_db
from models.section import Section
from models.project import Project
from schemas.section import SectionCreate, SectionUpdate, SectionRead

router = APIRouter(prefix="/projects/{project_id}/sections", tags=["sections"])


async def _get_project_or_404(project_id: int, db: AsyncSession) -> Project:
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("", response_model=SectionRead, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=SectionRead, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_section(
    project_id: int, payload: SectionCreate, db: AsyncSession = Depends(get_db)
):
    await _get_project_or_404(project_id, db)
    section = Section(**payload.model_dump(), project_id=project_id)
    db.add(section)
    await db.commit()
    await db.refresh(section)
    return section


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


@router.get("", response_model=List[SectionRead])
@router.get("/", response_model=List[SectionRead], include_in_schema=False)
async def list_sections(project_id: int, db: AsyncSession = Depends(get_db)):
    await _get_project_or_404(project_id, db)
    result = await db.execute(
        select(Section)
        .where(Section.project_id == project_id)
        .order_by(Section.order_index)
    )
    sections = result.scalars().all()

    # Auto-heal: If project has 0 sections, initialize the standard academic sections
    if not sections:
        for idx, s in enumerate(DEFAULT_SECTIONS):
            sec = Section(
                project_id=project_id,
                name=s["name"],
                order_index=idx,
                content="",
                word_limit=s["word_limit"],
            )
            db.add(sec)
        await db.commit()
        refreshed = await db.execute(
            select(Section)
            .where(Section.project_id == project_id)
            .order_by(Section.order_index)
        )
        sections = refreshed.scalars().all()

    return sections


class SyncJournalSectionsRequest(BaseModel):
    sections: List[str]
    default_word_limit: int = 800


@router.post("/sync-journal", response_model=List[SectionRead])
async def sync_journal_sections(
    project_id: int,
    payload: SyncJournalSectionsRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Replace/initialize empty project sections with the selected journal's
    accepted section headings so content creation begins with the journal's exact structure.
    """
    await _get_project_or_404(project_id, db)
    cleaned_headings = [h.strip() for h in (payload.sections or []) if h and h.strip()]
    if not cleaned_headings:
        raise HTTPException(status_code=422, detail="At least one journal section heading is required.")

    existing = (
        await db.execute(
            select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
        )
    ).scalars().all()

    # Keep any existing section that already has drafted content, or replace empty boilerplate sections
    has_content = any((s.content or "").strip() for s in existing)
    if not has_content:
        for s in existing:
            await db.delete(s)
        await db.flush()
        for idx, heading in enumerate(cleaned_headings):
            low = heading.lower()
            wl = 250 if "abstract" in low else (0 if "reference" in low else payload.default_word_limit)
            db.add(
                Section(
                    project_id=project_id,
                    name=heading,
                    order_index=idx,
                    content="",
                    word_limit=wl,
                )
            )
    else:
        existing_names = {s.name.lower().strip() for s in existing}
        next_idx = max((s.order_index for s in existing), default=-1) + 1
        for heading in cleaned_headings:
            if heading.lower().strip() not in existing_names:
                low = heading.lower()
                wl = 250 if "abstract" in low else (0 if "reference" in low else payload.default_word_limit)
                db.add(
                    Section(
                        project_id=project_id,
                        name=heading,
                        order_index=next_idx,
                        content="",
                        word_limit=wl,
                    )
                )
                next_idx += 1

    await db.commit()
    refreshed = (
        await db.execute(
            select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
        )
    ).scalars().all()
    return refreshed


@router.get("/{section_id}", response_model=SectionRead)
async def get_section(project_id: int, section_id: int, db: AsyncSession = Depends(get_db)):
    await _get_project_or_404(project_id, db)
    section = await db.get(Section, section_id)
    if not section or section.project_id != project_id:
        raise HTTPException(status_code=404, detail="Section not found")
    return section


@router.put("/{section_id}", response_model=SectionRead)
async def update_section(
    project_id: int,
    section_id: int,
    payload: SectionUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _get_project_or_404(project_id, db)
    section = await db.get(Section, section_id)
    if not section or section.project_id != project_id:
        raise HTTPException(status_code=404, detail="Section not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(section, field, value)
    await db.commit()
    await db.refresh(section)
    return section


@router.delete("/{section_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_section(
    project_id: int, section_id: int, db: AsyncSession = Depends(get_db)
):
    await _get_project_or_404(project_id, db)
    section = await db.get(Section, section_id)
    if not section or section.project_id != project_id:
        raise HTTPException(status_code=404, detail="Section not found")
    await db.delete(section)
    await db.commit()
