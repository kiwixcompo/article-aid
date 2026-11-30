"""
Router: /api/export
  POST /docx     — export project as Word document
  POST /pdf      — export project as PDF (requires weasyprint)
  POST /markdown — export project as Markdown file
"""

from __future__ import annotations

import io
import json
import re
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.project import Project
from models.section import Section
from models.reference import Reference
from services import export_service

from sqlalchemy import select

router = APIRouter(prefix="/export", tags=["export"])


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

class ExportRequest(BaseModel):
    project_id: int
    template: str = "apa"  # "apa" | "ieee" | "nature" | "elsevier" | "acm"
    section_ids: Optional[List[int]] = None
    include_references: bool = True


@router.get("/templates")
async def list_journal_templates():
    """Returns available publication journal templates and typography styles."""
    return {"templates": list(export_service.JOURNAL_TEMPLATES.values())}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_export_filename(project_title: str, sections: list, ext: str) -> str:
    safe_title = re.sub(r"[^\w\-]", "_", (project_title or "manuscript")[:35].strip()).strip("_")
    if len(sections) == 1:
        sec_name = re.sub(r"[^\w\-]", "_", sections[0].get("name", "Section").strip()).strip("_")
        return f"{safe_title}_{sec_name}.{ext}"
    elif len(sections) > 1 and len(sections) < 8:
        return f"{safe_title}_{len(sections)}_Sections.{ext}"
    return f"{safe_title}.{ext}"


async def _fetch_project_data(
    project_id: int,
    db: AsyncSession,
    section_ids: Optional[List[int]] = None,
    include_references: bool = True,
):
    """Retrieve project, ordered sections, and references from the DB."""
    # Project
    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project_obj = proj_result.scalar_one_or_none()
    if project_obj is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found.")

    # Sections ordered by order_index
    sec_query = select(Section).where(Section.project_id == project_id)
    if section_ids:
        sec_query = sec_query.where(Section.id.in_(section_ids))
    sec_query = sec_query.order_by(Section.order_index)
    sec_result = await db.execute(sec_query)
    section_objs = sec_result.scalars().all()

    # References
    if include_references:
        ref_result = await db.execute(
            select(Reference).where(Reference.project_id == project_id)
        )
        reference_objs = ref_result.scalars().all()
    else:
        reference_objs = []

    # Serialise to plain dicts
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
        "author_name": authors_list[0]["name"] if authors_list else "",
        "author_department": authors_list[0].get("department", "") if authors_list else "",
        "author_institution": authors_list[0].get("institution", "") if authors_list else "",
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

@router.post("/docx")
async def export_docx(req: ExportRequest, db: AsyncSession = Depends(get_db)):
    """Return a Word (.docx) file download for the given project."""
    project, sections, references = await _fetch_project_data(
        req.project_id, db, req.section_ids, req.include_references
    )
    try:
        docx_bytes = export_service.export_docx(
            project=project,
            sections=sections,
            references=references,
            template=req.template,
        )
    except ImportError as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"DOCX generation failed: {exc}")

    filename = _make_export_filename(project["title"], sections, "docx")
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/pdf")
async def export_pdf(req: ExportRequest, db: AsyncSession = Depends(get_db)):
    """
    Return a PDF download for the given project.
    Renders the article as HTML internally, then converts via weasyprint.
    Returns 501 if weasyprint is not available.
    """
    project, sections, references = await _fetch_project_data(
        req.project_id, db, req.section_ids, req.include_references
    )

    # Build a simple HTML representation
    md_text = export_service.export_markdown(project, sections, references)
    html_lines: list[str] = [
        "<!DOCTYPE html><html><head>",
        "<meta charset='utf-8'>",
        "<style>body{font-family:\"Times New Roman\",serif;font-size:12pt;margin:2cm;}"
        "h1{font-size:18pt;}h2{font-size:14pt;}</style>",
        "</head><body>",
    ]
    for line in md_text.splitlines():
        if line.startswith("# "):
            html_lines.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            html_lines.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("- "):
            html_lines.append(f"<li>{line[2:]}</li>")
        elif line.strip():
            html_lines.append(f"<p>{line}</p>")
    html_lines.append("</body></html>")
    html_content = "\n".join(html_lines)

    try:
        pdf_bytes = export_service.export_pdf(html_content)
    except ImportError as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {exc}")

    filename = _make_export_filename(project["title"], sections, "pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/markdown")
async def export_markdown(req: ExportRequest, db: AsyncSession = Depends(get_db)):
    """Return a Markdown (.md) file download for the given project."""
    project, sections, references = await _fetch_project_data(
        req.project_id, db, req.section_ids, req.include_references
    )
    try:
        md_text = export_service.export_markdown(project, sections, references)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Markdown generation failed: {exc}")

    filename = _make_export_filename(project["title"], sections, "md")
    return Response(
        content=md_text.encode("utf-8"),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class ResourcesExportRequest(BaseModel):
    project_id: int


def _resolve_pdf_url_from_meta(ref: dict) -> Optional[str]:
    """Extract or derive a direct PDF URL from reference metadata, arXiv, or OpenAlex."""
    import httpx

    for key in ("pdf_url", "open_access_pdf", "oa_pdf"):
        val = (ref.get(key) or "").strip()
        if val.startswith("http"):
            return val

    url = (ref.get("url") or "").strip()
    if url.lower().endswith(".pdf"):
        return url
    if "arxiv.org/abs/" in url:
        return url.replace("arxiv.org/abs/", "arxiv.org/pdf/") + ".pdf"

    doi = (ref.get("doi") or "").strip()
    if doi:
        clean_doi = doi.replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(f"https://api.openalex.org/works/https://doi.org/{clean_doi}")
                if r.status_code == 200:
                    data = r.json()
                    oa_pdf = (data.get("primary_location") or {}).get("pdf_url") or (data.get("open_access") or {}).get("oa_url")
                    if oa_pdf and str(oa_pdf).startswith("http"):
                        return str(oa_pdf)
        except Exception:
            pass
    return url if url.startswith("http") else None


@router.post("/resources-zip")
async def export_reference_resources_zip(req: ResourcesExportRequest, db: AsyncSession = Depends(get_db)):
    """
    Download all available reference PDFs for the finalized article into a
    `<Project>_Resources/` folder packaged as a downloadable .zip archive.
    """
    import zipfile
    import httpx
    from fastapi.concurrency import run_in_threadpool

    project, _, references = await _fetch_project_data(
        req.project_id, db, section_ids=None, include_references=True
    )
    if not references:
        raise HTTPException(status_code=422, detail="No references found for this article.")

    safe_title = re.sub(r"[^\w\-]", "_", (project["title"] or "Article")[:40].strip()).strip("_") or "Article"
    folder_name = f"{safe_title}_Resources"

    def _build_zip() -> bytes:
        buf = io.BytesIO()
        manifest_lines = [
            f"Resources Folder for: {project['title']}",
            f"Total References: {len(references)}",
            "=" * 60,
            "",
        ]
        downloaded_count = 0

        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            with httpx.Client(timeout=20.0, follow_redirects=True, headers={"User-Agent": "ArticleAid/1.0"}) as client:
                for idx, ref in enumerate(references, 1):
                    ref_title = (ref.get("title") or ref.get("raw_text") or f"Reference_{idx}").strip()
                    safe_ref = re.sub(r"[^\w\-]", "_", ref_title[:55]).strip("_") or f"Reference_{idx}"
                    pdf_url = _resolve_pdf_url_from_meta(ref)
                    saved_pdf = False

                    if pdf_url:
                        try:
                            resp = client.get(pdf_url)
                            ctype = (resp.headers.get("content-type") or "").lower()
                            if resp.status_code == 200 and (resp.content[:4] == b"%PDF" or "application/pdf" in ctype):
                                zf.writestr(f"{folder_name}/{idx:02d}_{safe_ref}.pdf", resp.content)
                                saved_pdf = True
                                downloaded_count += 1
                        except Exception:
                            saved_pdf = False

                    status = "DOWNLOADED (PDF)" if saved_pdf else f"NOT OPEN-ACCESS PDF (Link: {pdf_url or ref.get('doi') or 'N/A'})"
                    manifest_lines.append(f"[{idx}] {ref_title}\n    Status: {status}\n")

            manifest_lines.insert(2, f"PDFs Downloaded: {downloaded_count} / {len(references)}")
            zf.writestr(f"{folder_name}/README_Resources.txt", "\n".join(manifest_lines))

        return buf.getvalue()

    zip_bytes = await run_in_threadpool(_build_zip)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{folder_name}.zip"'},
    )
