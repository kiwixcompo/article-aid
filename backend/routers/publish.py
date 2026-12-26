"""
Router: /api/publish — Free automated article posting to Google Scholar & ResearchGate.

Google Scholar has no upload API: it indexes papers automatically from recognized
open repositories (Zenodo) and from any public HTTPS landing page embedding
Highwire Press (citation_*) meta tags. ResearchGate has no public upload API:
the zero-retyping path is depositing on Zenodo first (paste the minted DOI into
ResearchGate's "Add research" dialog) and/or importing BibTeX/RIS files.

  POST /publish                 — Zenodo deposit (anonymous sandbox / token-based production)
  POST /publish/scholar-bundle  — Google-Scholar HTML+PDF ZIP bundle (GitHub/Cloudflare Pages)
  POST /publish/bibtex          — BibTeX file for ResearchGate & reference managers
  POST /publish/ris             — RIS file for ResearchGate / Zotero / Mendeley / EndNote
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.project import Project
from models.section import Section
from models.reference import Reference
from services import publish_service

router = APIRouter(prefix="/publish", tags=["publish"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class PublishRequest(BaseModel):
    project_id: int
    api_token: Optional[str] = None
    sandbox: bool = True
    publish_now: bool = False
    template: str = "apa"
    publication_type: str = "article"
    license_id: str = "cc-by-4.0"
    keywords: Optional[List[str]] = None
    abstract_override: Optional[str] = None
    title_override: Optional[str] = None
    authors_override: Optional[List[Dict[str, Any]]] = None
    publication_date: Optional[str] = None
    journal_title: Optional[str] = None
    notes: Optional[str] = None
    base_url: str = ""


class ScholarBundleRequest(BaseModel):
    project_id: int
    template: str = "apa"
    base_url: str = ""
    doi: str = ""
    publication_date: str = ""
    keywords: Optional[List[str]] = None
    abstract_override: Optional[str] = None
    journal_title: Optional[str] = None


class CitationFileRequest(BaseModel):
    project_id: int
    doi: str = ""
    url: str = ""
    publication_date: str = ""
    journal_title: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _fetch_project_data(project_id: int, db: AsyncSession):
    """Load project + sections + references as plain dicts (mirrors export router)."""
    project_obj = await db.get(Project, project_id)
    if project_obj is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    sec_res = await db.execute(
        select(Section).where(Section.project_id == project_id).order_by(Section.order_index)
    )
    section_objs = sec_res.scalars().all()

    ref_res = await db.execute(select(Reference).where(Reference.project_id == project_id))
    reference_objs = ref_res.scalars().all()

    profile_data = {}
    if project_obj.journal_profile_json:
        try:
            profile_data = json.loads(project_obj.journal_profile_json)
        except Exception:
            profile_data = {}

    authors_list = profile_data.get("authors") or []
    if not authors_list and (profile_data.get("author_name") or profile_data.get("department")):
        authors_list = [{
            "name": profile_data.get("author_name", "Primary Investigator"),
            "department": profile_data.get("department") or profile_data.get("author_affiliation", ""),
            "institution": profile_data.get("institution", ""),
            "email": profile_data.get("email", ""),
            "is_corresponding": True,
        }]

    project_dict = {
        "id": project_obj.id,
        "title": project_obj.title,
        "journal_name": project_obj.journal_name,
        "journal_profile_json": profile_data,
        "authors": authors_list,
    }
    sections_list = [
        {"id": s.id, "name": s.name, "content": s.content or "", "order_index": s.order_index}
        for s in section_objs
    ]
    references_list = [
        {
            "doi": r.doi,
            "raw_text": r.raw_text,
            "formatted_apa": r.formatted_apa,
            "formatted_mla": r.formatted_mla,
            "formatted_vancouver": r.formatted_vancouver,
        }
        for r in reference_objs
    ]
    return project_dict, sections_list, references_list


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("", status_code=status.HTTP_201_CREATED)
@router.post("/", status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def publish_article(req: PublishRequest, db: AsyncSession = Depends(get_db)):
    """
    Deposit the manuscript to Zenodo. Sandbox deposits are anonymous and free;
    production deposits use a free personal access token. Zenodo records are
    crawled automatically by Google Scholar.
    """
    project, sections, references = await _fetch_project_data(req.project_id, db)

    try:
        deposit = await run_in_threadpool(
            publish_service.publish_to_zenodo,
            api_token=req.api_token or "",
            project=project,
            sections=sections,
            references=references,
            sandbox=req.sandbox,
            publish_now=req.publish_now,
            template=req.template,
            publication_type=req.publication_type,
            license_id=req.license_id,
            keywords=req.keywords,
            abstract_override=req.abstract_override,
            title_override=req.title_override,
            authors_override=req.authors_override,
            publication_date=req.publication_date,
            journal_title=req.journal_title,
            notes=req.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Zenodo deposit failed: {exc}")

    return {
        "status": "success",
        "zenodo": deposit,
        "google_scholar": (
            "Zenodo records are crawled automatically by Google Scholar (usually within days). "
            "For a personal landing page, also grab /publish/scholar-bundle and host it free on "
            "GitHub Pages or Cloudflare Pages."
        ),
        "researchgate": (
            "Paste the DOI into ResearchGate's 'Add research' dialog to auto-import metadata, "
            "then attach the manuscript PDF. Use /publish/bibtex and /publish/ris for zero-retyping "
            "import into reference managers."
        ),
    }


@router.post("/scholar-bundle")
async def download_scholar_bundle(req: ScholarBundleRequest, db: AsyncSession = Depends(get_db)):
    """Return a downloadable ZIP: index.html (citation_* tags) + PDF + sitemap + robots.txt."""
    project, sections, references = await _fetch_project_data(req.project_id, db)
    try:
        bundle = await run_in_threadpool(
            publish_service.build_scholar_bundle,
            project=project,
            sections=sections,
            references=references,
            template=req.template,
            base_url=req.base_url,
            doi=req.doi,
            publication_date=req.publication_date,
            keywords=req.keywords,
            abstract_override=req.abstract_override,
            journal_title=req.journal_title,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Scholar bundle generation failed: {exc}")

    return Response(
        content=bundle["zip_bytes"],
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{bundle["zip_filename"]}"'},
    )


@router.post("/bibtex")
async def export_bibtex(req: CitationFileRequest, db: AsyncSession = Depends(get_db)):
    """Return a BibTeX (.bib) file for ResearchGate and reference managers."""
    project, sections, _ = await _fetch_project_data(req.project_id, db)
    journal = (req.journal_title or project.get("journal_name") or "").strip()
    abstract = publish_service.extract_abstract(sections, project.get("title", ""), journal)
    try:
        bib = publish_service.generate_bibtex(
            project=project,
            abstract=abstract,
            doi=req.doi,
            url=req.url,
            publication_date=req.publication_date,
            journal_title=journal,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"BibTeX generation failed: {exc}")
    filename = f"{publish_service.slugify_filename(project.get('title', 'manuscript'))}.bib"
    return Response(content=bib.encode("utf-8"), media_type="application/x-bibtex",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/ris")
async def export_ris(req: CitationFileRequest, db: AsyncSession = Depends(get_db)):
    """Return an RIS (.ris) file for ResearchGate, Zotero, Mendeley, and EndNote."""
    project, sections, _ = await _fetch_project_data(req.project_id, db)
    journal = (req.journal_title or project.get("journal_name") or "").strip()
    abstract = publish_service.extract_abstract(sections, project.get("title", ""), journal)
    try:
        ris = publish_service.generate_ris(
            project=project,
            abstract=abstract,
            doi=req.doi,
            url=req.url,
            publication_date=req.publication_date,
            journal_title=journal,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"RIS generation failed: {exc}")
    filename = f"{publish_service.slugify_filename(project.get('title', 'manuscript'))}.ris"
    return Response(content=ris.encode("utf-8"), media_type="application/x-research-info-systems",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
