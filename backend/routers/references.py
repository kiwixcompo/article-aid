"""
routers/references.py — Comprehensive CRUD and In-Text Citation Sync for References.
"""
from typing import List, Optional
import asyncio
import json
import urllib.parse
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database import get_db
from models.reference import Reference
from models.project import Project
from models.section import Section
from schemas.reference import ReferenceCreate, ReferenceUpdate, ReferenceRead
from services import citation_service, research_service

router = APIRouter(prefix="/projects/{project_id}/references", tags=["references"])


class SyncInternalRequest(BaseModel):
    text: str


class AnalyzeRelevanceRequest(BaseModel):
    title_override: Optional[str] = None
    strictness: str = "recall_first"  # "recall_first" | "balanced" | "strict"
    provider: str = "groq"
    model: str = "openai/gpt-oss-120b"


class CleanBatchRequest(BaseModel):
    remove_ids: List[int]


async def _get_project_or_404(project_id: int, db: AsyncSession) -> Project:
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _build_where_to_find_url(doi: Optional[str], url: Optional[str], title: Optional[str]) -> str:
    if url and url.strip():
        return url.strip()
    if doi and doi.strip():
        clean_doi = doi.strip().replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
        return f"https://doi.org/{clean_doi}"
    if title and title.strip():
        return f"https://scholar.google.com/scholar?q={urllib.parse.quote_plus(title.strip())}"
    return ""


@router.post("", response_model=ReferenceRead, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=ReferenceRead, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_reference(
    project_id: int, payload: ReferenceCreate, db: AsyncSession = Depends(get_db)
):
    await _get_project_or_404(project_id, db)

    doi = payload.doi.strip() if payload.doi else None
    title = (payload.title or payload.raw_text or "").strip()
    authors_raw = payload.authors
    if isinstance(authors_raw, str):
        authors = [a.strip() for a in authors_raw.split(",") if a.strip()]
    elif isinstance(authors_raw, list):
        authors = [str(a).strip() for a in authors_raw if str(a).strip()]
    else:
        authors = []

    year = payload.year
    journal = (payload.journal or "").strip()
    url = _build_where_to_find_url(doi, payload.url, title)

    # 1. Attempt CrossRef lookup if DOI is provided
    if doi and not payload.formatted_apa:
        try:
            crossref_meta = await citation_service.lookup_doi(doi)
            if crossref_meta:
                meta_json = json.dumps(crossref_meta)
                ref = Reference(
                    project_id=project_id,
                    doi=crossref_meta.get("doi") or doi,
                    raw_text=crossref_meta.get("title") or title or doi,
                    formatted_apa=crossref_meta.get("formatted_apa"),
                    formatted_mla=crossref_meta.get("formatted_mla"),
                    formatted_vancouver=crossref_meta.get("formatted_vancouver"),
                    metadata_json=meta_json,
                )
                db.add(ref)
                await db.commit()
                await db.refresh(ref)
                return ref
        except Exception:
            # Fall back to manual processing
            pass

    # 2. Build structured metadata
    meta = {
        "title": title or doi or "Untitled Reference",
        "authors": authors,
        "year": year,
        "journal": journal,
        "doi": doi,
        "url": url,
    }

    formatted_apa = payload.formatted_apa or citation_service.format_apa(meta)
    formatted_mla = payload.formatted_mla or citation_service.format_mla(meta)
    formatted_vanc = payload.formatted_vancouver or citation_service.format_vancouver(meta)

    # Ensure URL is explicitly in formatted APA if not present
    if url and url not in formatted_apa:
        formatted_apa = f"{formatted_apa.rstrip('.')} [Direct Access: {url}]"

    meta_json = payload.metadata_json or json.dumps(meta)

    ref = Reference(
        project_id=project_id,
        doi=doi,
        raw_text=title or payload.raw_text or formatted_apa,
        formatted_apa=formatted_apa,
        formatted_mla=formatted_mla,
        formatted_vancouver=formatted_vanc,
        metadata_json=meta_json,
    )
    db.add(ref)
    await db.commit()
    await db.refresh(ref)
    return ref


@router.get("", response_model=List[ReferenceRead])
@router.get("/", response_model=List[ReferenceRead], include_in_schema=False)
async def list_references(project_id: int, db: AsyncSession = Depends(get_db)):
    await _get_project_or_404(project_id, db)
    result = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    return result.scalars().all()


@router.get("/{reference_id}", response_model=ReferenceRead)
async def get_reference(
    project_id: int, reference_id: int, db: AsyncSession = Depends(get_db)
):
    await _get_project_or_404(project_id, db)
    ref = await db.get(Reference, reference_id)
    if not ref or ref.project_id != project_id:
        raise HTTPException(status_code=404, detail="Reference not found")
    return ref


@router.put("/{reference_id}", response_model=ReferenceRead)
async def update_reference(
    project_id: int,
    reference_id: int,
    payload: ReferenceUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _get_project_or_404(project_id, db)
    ref = await db.get(Reference, reference_id)
    if not ref or ref.project_id != project_id:
        raise HTTPException(status_code=404, detail="Reference not found")

    # Existing metadata
    existing_meta = {}
    if ref.metadata_json:
        try:
            existing_meta = json.loads(ref.metadata_json)
        except Exception:
            pass

    # Extract update fields
    if payload.doi is not None:
        ref.doi = payload.doi.strip() if payload.doi else None
    if payload.raw_text is not None:
        ref.raw_text = payload.raw_text

    # Update structured fields in meta
    if payload.title is not None:
        existing_meta["title"] = payload.title
        ref.raw_text = payload.title
    if payload.authors is not None:
        if isinstance(payload.authors, str):
            existing_meta["authors"] = [a.strip() for a in payload.authors.split(",") if a.strip()]
        else:
            existing_meta["authors"] = payload.authors
    if payload.year is not None:
        existing_meta["year"] = payload.year
    if payload.journal is not None:
        existing_meta["journal"] = payload.journal
    if payload.url is not None:
        existing_meta["url"] = payload.url

    # Ensure URL / where to find it
    doi = ref.doi or existing_meta.get("doi")
    url = _build_where_to_find_url(doi, existing_meta.get("url"), existing_meta.get("title"))
    existing_meta["url"] = url
    existing_meta["doi"] = doi

    # Reformat citations
    ref.formatted_apa = payload.formatted_apa or citation_service.format_apa(existing_meta)
    if url and url not in ref.formatted_apa:
        ref.formatted_apa = f"{ref.formatted_apa.rstrip('.')} [Direct Access: {url}]"

    ref.formatted_mla = payload.formatted_mla or citation_service.format_mla(existing_meta)
    ref.formatted_vancouver = payload.formatted_vancouver or citation_service.format_vancouver(existing_meta)
    ref.metadata_json = json.dumps(existing_meta)

    await db.commit()
    await db.refresh(ref)
    return ref


@router.delete("/{reference_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reference(
    project_id: int, reference_id: int, db: AsyncSession = Depends(get_db)
):
    await _get_project_or_404(project_id, db)
    ref = await db.get(Reference, reference_id)
    if not ref or ref.project_id != project_id:
        raise HTTPException(status_code=404, detail="Reference not found")
    await db.delete(ref)
    await db.commit()


@router.post("/sync-internal")
async def sync_internal_references(
    project_id: int, req: SyncInternalRequest, db: AsyncSession = Depends(get_db)
):
    """
    Scans in-text content for internal citations (e.g. '(Smith et al., 2021)' or '[1]'),
    checks against existing project references, and registers any missing citations
    into the reference ledger with a verified 'where to find it' source URL.
    """
    await _get_project_or_404(project_id, db)

    # Fetch existing
    result = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    existing_refs = result.scalars().all()

    ref_list = []
    for r in existing_refs:
        meta = {}
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except Exception:
                pass
        ref_list.append({
            "id": r.id,
            "doi": r.doi,
            "raw_text": r.raw_text,
            "formatted_apa": r.formatted_apa,
            "authors": meta.get("authors", []),
            "year": meta.get("year"),
            "url": meta.get("url") or (f"https://doi.org/{r.doi}" if r.doi else ""),
        })

    report = citation_service.verify_inline_citations(req.text, ref_list)
    ungrounded = report.get("ungrounded_citations", [])

    added_refs = []
    for marker in ungrounded:
        clean_marker = marker.strip("()[] ")
        # Parse author and year if comma-separated
        parts = clean_marker.rsplit(",", 1)
        if len(parts) == 2:
            author_part = parts[0].strip()
            year_part = parts[1].strip()
        else:
            author_part = clean_marker
            year_part = "n.d."

        search_query = f"{author_part} {year_part}".strip()
        where_url = f"https://scholar.google.com/scholar?q={urllib.parse.quote_plus(search_query)}"

        meta = {
            "title": f"In-Text Citation: {clean_marker}",
            "authors": [author_part],
            "year": year_part,
            "journal": "Identified in Manuscript Section",
            "doi": None,
            "url": where_url,
        }

        formatted = f"{author_part} ({year_part}). [Internal In-Text Citation]. Direct Source: {where_url}"

        new_ref = Reference(
            project_id=project_id,
            doi=None,
            raw_text=clean_marker,
            formatted_apa=formatted,
            formatted_mla=formatted,
            formatted_vancouver=formatted,
            metadata_json=json.dumps(meta),
        )
        db.add(new_ref)
        added_refs.append({
            "marker": clean_marker,
            "formatted_apa": formatted,
            "url": where_url,
        })

    if added_refs:
        await db.commit()

    # Re-fetch all references
    updated_result = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    all_refs = updated_result.scalars().all()

    return {
        "status": "success",
        "synced_count": len(added_refs),
        "newly_added": added_refs,
        "total_references": len(all_refs),
    }


@router.post("/analyze-relevance")
async def analyze_references_relevance_endpoint(
    project_id: int,
    req: AnalyzeRelevanceRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Audit all sourced references in the project against the article title using
    hybrid LLM semantic evaluation + recall-safe stem/synonym guardrails.
    Protects references already cited in manuscript sections so important sources
    are never accidentally eliminated.
    """
    project = await _get_project_or_404(project_id, db)
    target_title = (req.title_override or "").strip() or project.title

    # Fetch project references
    refs_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    refs = refs_res.scalars().all()

    # Fetch project sections to detect references already cited in manuscript draft
    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id)
    )
    sections = sec_res.scalars().all()
    full_draft_text = "\n\n".join((s.content or "") for s in sections if s.content)

    structured_refs = []
    for r in refs:
        meta = {}
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except Exception:
                meta = {}
        structured_refs.append(
            {
                "id": r.id,
                "doi": r.doi,
                "raw_text": r.raw_text,
                "title": meta.get("title") or r.raw_text or "",
                "authors": meta.get("authors", []),
                "year": meta.get("year"),
                "journal": meta.get("journal", ""),
                "abstract": meta.get("abstract", ""),
                "url": meta.get("url") or (f"https://doi.org/{r.doi}" if r.doi else ""),
                "citation_count": meta.get("citation_count", 0),
                "formatted_apa": r.formatted_apa or "",
                "is_cited_in_manuscript": False,
            }
        )

    if full_draft_text.strip() and structured_refs:
        citation_report = citation_service.verify_inline_citations(full_draft_text, structured_refs)
        cited_ids = set(citation_report.get("matched_reference_ids") or [])
        for sr in structured_refs:
            if sr["id"] in cited_ids:
                sr["is_cited_in_manuscript"] = True

    analysis = await run_in_threadpool(
        research_service.analyze_references_relevance,
        project_title=target_title,
        references=structured_refs,
        strictness=req.strictness or "recall_first",
        provider_name=req.provider,
        model_name=req.model,
    )
    return analysis


@router.post("/analyze-relevance-stream")
async def analyze_references_relevance_stream(
    project_id: int,
    req: AnalyzeRelevanceRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Same audit as /analyze-relevance, but streams progress events (stages and
    decision notes) while the analysis runs, then the final report as a result event.
    """
    project = await _get_project_or_404(project_id, db)
    target_title = (req.title_override or "").strip() or project.title

    refs_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    refs = refs_res.scalars().all()

    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id)
    )
    sections = sec_res.scalars().all()
    full_draft_text = "\n\n".join((s.content or "") for s in sections if s.content)

    structured_refs = []
    for r in refs:
        meta = {}
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except Exception:
                meta = {}
        structured_refs.append(
            {
                "id": r.id,
                "doi": r.doi,
                "raw_text": r.raw_text,
                "title": meta.get("title") or r.raw_text or "",
                "authors": meta.get("authors", []),
                "year": meta.get("year"),
                "journal": meta.get("journal", ""),
                "abstract": meta.get("abstract", ""),
                "url": meta.get("url") or (f"https://doi.org/{r.doi}" if r.doi else ""),
                "citation_count": meta.get("citation_count", 0),
                "formatted_apa": r.formatted_apa or "",
                "is_cited_in_manuscript": False,
            }
        )

    loop = asyncio.get_running_loop()
    progress_q: asyncio.Queue = asyncio.Queue()

    def _push(event: dict) -> None:
        try:
            loop.call_soon_threadsafe(progress_q.put_nowait, event)
        except Exception:
            pass

    def _run_audit() -> None:
        try:
            _push({
                "type": "stage",
                "key": "collect",
                "label": "Scanning references and draft citations",
                "detail": f"Loaded {len(structured_refs)} reference(s) for the title \"{target_title}\".",
            })
            if full_draft_text.strip() and structured_refs:
                citation_report = citation_service.verify_inline_citations(
                    full_draft_text, structured_refs
                )
                cited_ids = set(citation_report.get("matched_reference_ids") or [])
                protected = 0
                for sr in structured_refs:
                    if sr["id"] in cited_ids:
                        sr["is_cited_in_manuscript"] = True
                        protected += 1
                _push({
                    "type": "thinking",
                    "text": f"Draft check: {protected} reference(s) are already cited in the manuscript and will be protected from removal.",
                })
            else:
                _push({
                    "type": "thinking",
                    "text": "Draft check: no in-text citations found. All references are scored on relevance only.",
                })

            analysis = research_service.analyze_references_relevance(
                project_title=target_title,
                references=structured_refs,
                strictness=req.strictness or "recall_first",
                provider_name=req.provider,
                model_name=req.model,
                progress_callback=_push,
            )
            _push({"type": "result", "data": analysis})
        except Exception as exc:
            _push({"type": "error", "detail": f"Relevance analysis failed: {exc}"})
        finally:
            _push({"type": "done"})

    async def _stream():
        audit_task = loop.run_in_executor(None, _run_audit)
        try:
            while True:
                event = await progress_q.get()
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") == "done":
                    break
        finally:
            await audit_task

    return StreamingResponse(_stream(), media_type="text/event-stream")


@router.post("/clean-batch")
async def clean_references_batch(
    project_id: int,
    req: CleanBatchRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Eliminate selected irrelevant references from the project's ledger in one atomic batch.
    """
    await _get_project_or_404(project_id, db)

    if not req.remove_ids:
        remaining_res = await db.execute(
            select(Reference).where(Reference.project_id == project_id)
        )
        return {
            "deleted_count": 0,
            "deleted_ids": [],
            "remaining_count": len(remaining_res.scalars().all()),
        }

    target_ids = set(req.remove_ids)
    refs_res = await db.execute(
        select(Reference).where(Reference.project_id == project_id)
    )
    all_refs = refs_res.scalars().all()

    deleted_ids = []
    remaining_count = 0
    for r in all_refs:
        if r.id in target_ids:
            await db.delete(r)
            deleted_ids.append(r.id)
        else:
            remaining_count += 1

    await db.commit()
    return {
        "deleted_count": len(deleted_ids),
        "deleted_ids": deleted_ids,
        "remaining_count": remaining_count,
    }
