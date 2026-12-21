"""
Router: /api/drafting
  POST /outline                           — generate a full scholarly article outline
  POST /section                           — draft a section using Pre-2016 Scholar style + ZeroGPT verification guard
  POST /revise                            — expand, shorten, or alter a section using Pre-2016 Scholar style + ZeroGPT guard
  POST /section/{section_id}/verify-background — run background ZeroGPT check & Pre-AI surgical refinement on saved text
  GET  /section/{section_id}/check-status — poll background human-verification status for a section
"""

from __future__ import annotations

import json
import re
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from models.project import Project
from models.section import Section
from models.reference import Reference
from services import drafting_service
from services.llm_service import PROVIDER_REGISTRY
from services.pre_ai_guard import (
    ensure_human_written,
    enforce_clean_human_onset,
    get_background_status,
    set_background_status,
    run_background_verification_task,
    content_hash,
    _clean_generated_prose,
)
from services.table_utils import repair_markdown_tables, restore_and_repair_tables

router = APIRouter(prefix="/drafting", tags=["drafting"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class OutlineRequest(BaseModel):
    project_id: int
    topic: str = ""
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"
    api_key: Optional[str] = None


class SectionDraftRequest(BaseModel):
    project_id: int
    section_id: int
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"
    tone: str = "academic (Pre-2016 Scholar)"
    stream: bool = False
    api_key: Optional[str] = None
    word_limit: Optional[int] = None
    article_title: Optional[str] = None
    focus_directives: Optional[str] = None
    remove_directives: Optional[str] = None
    replace_directives: Optional[str] = None
    verify_human: bool = True
    verify_in_background: bool = False
    target_ai_percent: float = Field(0.0, ge=0.0, le=100.0)


class SectionReviseRequest(BaseModel):
    project_id: int
    section_id: int
    action: str = "alter"  # "expand" | "shorten" | "alter"
    current_text: str = Field(..., min_length=1)
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"
    api_key: Optional[str] = None
    word_limit: Optional[int] = None
    article_title: Optional[str] = None
    user_notes: Optional[str] = None
    focus_directives: Optional[str] = None
    remove_directives: Optional[str] = None
    replace_directives: Optional[str] = None
    verify_human: bool = True
    verify_in_background: bool = False
    target_ai_percent: float = Field(0.0, ge=0.0, le=100.0)


class SectionVerifyBackgroundRequest(BaseModel):
    text: Optional[str] = None
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"
    api_key: Optional[str] = None
    target_ai_percent: float = Field(0.0, ge=0.0, le=100.0)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_project_and_profile(project_id: int, db: AsyncSession):
    """Return (project ORM obj, journal_profile dict)."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")
    journal_profile: dict = {}
    if project.journal_profile_json:
        try:
            journal_profile = json.loads(project.journal_profile_json)
        except (json.JSONDecodeError, TypeError):
            pass
    return project, journal_profile


async def _get_project_references(project_id: int, db: AsyncSession) -> list[dict]:
    """Retrieve all verified references associated with this project."""
    res = await db.execute(select(Reference).where(Reference.project_id == project_id))
    refs = res.scalars().all()
    results = []
    for r in refs:
        meta = {}
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except Exception:
                pass
        results.append({
            "id": r.id,
            "doi": r.doi,
            "raw_text": r.raw_text,
            "formatted_apa": r.formatted_apa,
            "title": meta.get("title") or r.raw_text,
            "authors": meta.get("authors") or [],
            "year": meta.get("year"),
            "journal": meta.get("journal"),
            "url": meta.get("url") or (f"https://doi.org/{r.doi}" if r.doi else ""),
            "abstract": meta.get("abstract", ""),
        })
    return results


def _get_provider(provider_name: str):
    """Return an instantiated LLM provider or raise 400."""
    cls = PROVIDER_REGISTRY.get(provider_name)
    if cls is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown provider '{provider_name}'. Available: {list(PROVIDER_REGISTRY.keys())}",
        )
    return cls()


async def _apply_or_queue_human_guard(
    *,
    section_id: int,
    section_name: str,
    raw_content: str,
    verify_human: bool,
    verify_in_background: bool,
    provider_name: str,
    model: str,
    api_key: Optional[str],
    target_ai_percent: float,
    background_tasks: BackgroundTasks,
) -> tuple[str, dict]:
    """Clean prose, enforce clean human onset cadence, and run or queue ZeroGPT verification."""
    is_refs = drafting_service.is_references_section(section_name)
    onset_meta = {"onset_sanitized": False, "onset_rewritten": False}
    if is_refs:
        content = raw_content
    else:
        content, onset_meta = await run_in_threadpool(
            enforce_clean_human_onset,
            text=raw_content,
            section_name=section_name,
            provider_name=provider_name,
            model=model,
            api_key=api_key,
            allow_llm_rewrite=bool(verify_human and not verify_in_background),
        )
    guard_meta = {
        "zerogpt": None,
        "ai_percent": None,
        "verified": False,
        "refined": bool(onset_meta.get("onset_sanitized") or onset_meta.get("onset_rewritten")),
        "refinement_log": [],
        "fallback_used": False,
        "background_verification": "skipped",
        "onset_sanitized": bool(onset_meta.get("onset_sanitized")),
        "onset_rewritten": bool(onset_meta.get("onset_rewritten")),
    }

    if verify_human and not is_refs and content.strip():
        if verify_in_background:
            set_background_status(section_id, {
                "status": "queued",
                "source_hash": content_hash(content),
                "refined": False,
                "zerogpt": None,
                "error": None,
            })
            background_tasks.add_task(
                run_background_verification_task,
                section_id,
                content,
                section_name,
                provider_name,
                model,
                api_key,
                target_ai_percent,
            )
            guard_meta["background_verification"] = "queued"
        else:
            guard_res = await run_in_threadpool(
                ensure_human_written,
                text=content,
                section_name=section_name,
                provider_name=provider_name,
                model=model,
                api_key=api_key,
                target_ai_percent=target_ai_percent,
            )
            content = guard_res["text"] or content
            set_background_status(section_id, {
                "status": "done",
                "source_hash": content_hash(content),
                "refined": guard_res["refined"],
                "content": content,
                "zerogpt": guard_res["zerogpt"],
                "ai_percent": guard_res["ai_percent"],
                "verified": guard_res["verified"],
                "refinement_log": guard_res["refinement_log"],
                "fallback_used": guard_res["fallback_used"],
                "error": None,
            })
            guard_meta.update({
                "zerogpt": guard_res["zerogpt"],
                "ai_percent": guard_res["ai_percent"],
                "verified": guard_res["verified"],
                "refined": guard_res["refined"],
                "refinement_log": guard_res["refinement_log"],
                "fallback_used": guard_res["fallback_used"],
                "background_verification": "completed",
            })

    return content, guard_meta


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/style-guide")
async def get_science_tech_style_guide():
    """Return the section-by-section Science & Technology writing excellence guide."""
    return drafting_service.get_style_guide_payload()


@router.post("/outline")
async def generate_outline(req: OutlineRequest, db: AsyncSession = Depends(get_db)):
    """
    Generate a full numbered article outline for the project.
    Grounded in discovered literature and formatted per journal specifications.
    """
    project, journal_profile = await _get_project_and_profile(req.project_id, db)
    references = await _get_project_references(req.project_id, db)
    provider = _get_provider(req.provider)

    topic_desc = req.topic.strip() or project.title
    prompt = drafting_service.build_outline_prompt(
        title=project.title,
        topic=topic_desc,
        journal_profile=journal_profile,
        references=references,
    )
    cit_style = journal_profile.get("citation_style", "APA")
    field = drafting_service._infer_field(journal_profile, project.title)
    paper_type = drafting_service._infer_paper_type(project.title, "Outline", topic_desc, "")
    voice = drafting_service._infer_voice_profile(journal_profile.get("journal_name", ""), field, paper_type, "")
    system_directive = drafting_service.get_universal_system_directive(
        section_name="",
        citation_style=cit_style,
        voice_profile=voice,
        field=field,
    )

    try:
        try:
            outline_text = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
                system=system_directive,
            )
        except TypeError:
            outline_text = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
            )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except ConnectionError as ce:
        raise HTTPException(status_code=502, detail=str(ce))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {exc}")

    return {
        "project_id": req.project_id,
        "outline": outline_text,
        "provider": req.provider,
        "model": req.model,
    }


@router.post("/section")
async def draft_section(
    req: SectionDraftRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Draft a specific section using the Pre-2016 Scholar Persona and automatic
    ZeroGPT verification/refinement guard at the point of writing.
    """
    project, journal_profile = await _get_project_and_profile(req.project_id, db)
    references = await _get_project_references(req.project_id, db)

    # Fetch target section
    sec_result = await db.execute(
        select(Section).where(
            Section.id == req.section_id,
            Section.project_id == req.project_id,
        )
    )
    section = sec_result.scalar_one_or_none()
    if section is None:
        raise HTTPException(
            status_code=404,
            detail=f"Section {req.section_id} not found in project {req.project_id}.",
        )

    # Fetch prior sections
    prev_result = await db.execute(
        select(Section)
        .where(
            Section.project_id == req.project_id,
            Section.order_index < section.order_index,
        )
        .order_by(Section.order_index)
    )
    prev_sections = [
        {"name": s.name, "content": s.content or ""}
        for s in prev_result.scalars().all()
    ]

    # Inject or update per-section word limit
    target_limit = req.word_limit or section.word_limit
    if target_limit:
        section.word_limit = target_limit
        profile_copy = dict(journal_profile)
        wl = dict(profile_copy.get("word_limits", {}))
        wl[section.name] = target_limit
        profile_copy["word_limits"] = wl
        journal_profile = profile_copy

    article_title_val = req.article_title or (project.title if project else "")
    prompt = drafting_service.build_section_prompt(
        section_name=section.name,
        journal_profile=journal_profile,
        previous_sections=prev_sections,
        references=references,
        user_notes=section.notes or "",
        tone=req.tone,
        article_title=article_title_val,
        focus_directives=req.focus_directives or "",
        remove_directives=req.remove_directives or "",
        replace_directives=req.replace_directives or "",
    )
    cit_style = journal_profile.get("citation_style", "APA")
    field = drafting_service._infer_field(journal_profile, article_title_val)
    paper_type = drafting_service._infer_paper_type(
        article_title_val, section.name, section.notes or "", req.focus_directives or ""
    )
    voice = drafting_service._infer_voice_profile(
        journal_profile.get("journal_name", ""), field, paper_type, req.tone
    )
    system_directive = drafting_service.get_universal_system_directive(
        section_name=section.name,
        citation_style=cit_style,
        voice_profile=voice,
        field=field,
    )

    provider = _get_provider(req.provider)

    if req.stream:
        try:
            try:
                generator = provider.generate(
                    prompt=prompt,
                    model=req.model,
                    stream=True,
                    api_key=req.api_key,
                    system=system_directive,
                )
            except TypeError:
                generator = provider.generate(
                    prompt=prompt,
                    model=req.model,
                    stream=True,
                    api_key=req.api_key,
                )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=str(ve))
        except ConnectionError as ce:
            raise HTTPException(status_code=502, detail=str(ce))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"LLM streaming failed: {exc}")

        def _stream_chunks():
            for chunk in generator:
                yield f"data: {chunk}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_stream_chunks(), media_type="text/event-stream")

    # Non-streaming
    try:
        try:
            raw_content = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
                temperature=0.8,
                system=system_directive,
            )
        except TypeError:
            raw_content = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
            )
        content, guard_meta = await _apply_or_queue_human_guard(
            section_id=section.id,
            section_name=section.name,
            raw_content=raw_content,
            verify_human=req.verify_human,
            verify_in_background=req.verify_in_background,
            provider_name=req.provider,
            model=req.model,
            api_key=req.api_key,
            target_ai_percent=req.target_ai_percent,
            background_tasks=background_tasks,
        )

        # Update section content directly in DB
        section.content = content
        await db.commit()
        await db.refresh(section)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except ConnectionError as ce:
        raise HTTPException(status_code=502, detail=str(ce))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {exc}")

    return {
        "project_id": req.project_id,
        "section_id": req.section_id,
        "section_name": section.name,
        "content": content,
        "word_count": len(content.split()),
        "target_word_limit": target_limit,
        "provider": req.provider,
        "model": req.model,
        **guard_meta,
    }


@router.post("/revise")
async def revise_section(
    req: SectionReviseRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Expand, shorten, or apply author directives using Pre-2016 Scholar style
    plus automatic ZeroGPT verification & surgical human refinement.
    """
    project, journal_profile = await _get_project_and_profile(req.project_id, db)
    references = await _get_project_references(req.project_id, db)

    sec_result = await db.execute(
        select(Section).where(
            Section.id == req.section_id,
            Section.project_id == req.project_id,
        )
    )
    section = sec_result.scalar_one_or_none()
    if section is None:
        raise HTTPException(
            status_code=404,
            detail=f"Section {req.section_id} not found in project {req.project_id}.",
        )

    target_limit = req.word_limit or section.word_limit or 800
    article_title_val = req.article_title or (project.title if project else "")
    prompt = drafting_service.build_revision_prompt(
        action=req.action,
        current_text=req.current_text,
        section_name=section.name,
        journal_profile=journal_profile,
        references=references,
        article_title=article_title_val,
        target_limit=target_limit,
        user_notes=req.user_notes or section.notes or "",
        focus_directives=req.focus_directives or "",
        remove_directives=req.remove_directives or "",
        replace_directives=req.replace_directives or "",
    )
    cit_style = journal_profile.get("citation_style", "APA")
    field = drafting_service._infer_field(journal_profile, article_title_val)
    paper_type = drafting_service._infer_paper_type(
        article_title_val, section.name, req.user_notes or section.notes or "", req.focus_directives or ""
    )
    voice = drafting_service._infer_voice_profile(journal_profile.get("journal_name", ""), field, paper_type, "")
    system_directive = drafting_service.get_universal_system_directive(
        section_name=section.name,
        citation_style=cit_style,
        voice_profile=voice,
        field=field,
    )

    provider = _get_provider(req.provider)
    try:
        try:
            raw_content = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
                temperature=0.8,
                system=system_directive,
            )
        except TypeError:
            raw_content = await run_in_threadpool(
                provider.generate,
                prompt=prompt,
                model=req.model,
                stream=False,
                api_key=req.api_key,
            )
        content, guard_meta = await _apply_or_queue_human_guard(
            section_id=section.id,
            section_name=section.name,
            raw_content=restore_and_repair_tables(req.current_text, raw_content),
            verify_human=req.verify_human,
            verify_in_background=req.verify_in_background,
            provider_name=req.provider,
            model=req.model,
            api_key=req.api_key,
            target_ai_percent=req.target_ai_percent,
            background_tasks=background_tasks,
        )

        section.content = content
        await db.commit()
        await db.refresh(section)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except ConnectionError as ce:
        raise HTTPException(status_code=502, detail=str(ce))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM revision failed: {exc}")

    return {
        "project_id": req.project_id,
        "section_id": req.section_id,
        "section_name": section.name,
        "action": req.action,
        "content": content,
        "word_count": len(content.split()),
        "target_word_limit": target_limit,
        "provider": req.provider,
        "model": req.model,
        **guard_meta,
    }


@router.post("/section/{section_id}/verify-background")
async def verify_section_background(
    section_id: int,
    req: SectionVerifyBackgroundRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Trigger background ZeroGPT verification & Pre-2016 refinement for any section."""
    section = await db.get(Section, section_id)
    if section is None:
        raise HTTPException(status_code=404, detail=f"Section {section_id} not found.")
    raw_text = req.text or section.content or ""
    if not raw_text.strip():
        raise HTTPException(status_code=422, detail="Section text is empty.")
    if drafting_service.is_references_section(section.name):
        return {"section_id": section_id, "status": "skipped"}

    plain_text = raw_text
    if "<" in plain_text and ">" in plain_text:
        plain_text = re.sub(r"<br\s*/?>", "\n", plain_text, flags=re.IGNORECASE)
        plain_text = re.sub(r"</p>\s*<p[^>]*>", "\n\n", plain_text, flags=re.IGNORECASE)
        plain_text = re.sub(r"<[^>]+>", "", plain_text)
    cleaned = _clean_generated_prose(plain_text)
    set_background_status(section_id, {
        "status": "queued",
        "source_hash": content_hash(cleaned),
        "refined": False,
        "zerogpt": None,
        "error": None,
    })
    background_tasks.add_task(
        run_background_verification_task,
        section_id,
        cleaned,
        section.name,
        req.provider,
        req.model,
        req.api_key,
        req.target_ai_percent,
    )
    return {"section_id": section_id, "status": "queued"}


@router.get("/section/{section_id}/check-status")
async def get_section_check_status(section_id: int):
    """Return current background ZeroGPT check & refinement status for a section."""
    return get_background_status(section_id)
