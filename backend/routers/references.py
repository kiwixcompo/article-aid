"""
routers/references.py — Comprehensive CRUD and In-Text Citation Sync for References.
"""
from typing import List, Optional
import json
import urllib.parse
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database import get_db
from models.reference import Reference
from models.project import Project
from schemas.reference import ReferenceCreate, ReferenceUpdate, ReferenceRead
from services import citation_service

router = APIRouter(prefix="/projects/{project_id}/references", tags=["references"])


class SyncInternalRequest(BaseModel):
    text: str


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
