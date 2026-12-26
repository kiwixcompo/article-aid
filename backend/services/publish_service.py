"""
Publish Service — Free automated academic publishing & indexing support:
  1. Zenodo REST API (Sandbox & Production): auto-uploads manuscript PDF + metadata,
     supports Draft or Publish (mints free permanent DataCite DOI, auto-indexed by Google Scholar).
  2. Google Scholar HTML + PDF Bundle: generates a static repository-grade HTML landing page
     with Highwire Press (citation_*), Dublin Core, and JSON-LD ScholarlyArticle metadata,
     bundled with the PDF, sitemap.xml, robots.txt, BibTeX, and RIS files.
  3. ResearchGate Assisted Handoff: produces standardized BibTeX (.bib) and RIS (.ris) files
     for zero-retyping ResearchGate & reference-manager import.
"""

from __future__ import annotations

import datetime as dt
import html
import io
import json
import re
import zipfile
from typing import Any, Dict, List, Optional

import bs4
import httpx

from services import export_service

ZENODO_PROD_API = "https://zenodo.org/api"
ZENODO_SANDBOX_API = "https://sandbox.zenodo.org/api"

VALID_PUBLICATION_TYPES = {
    "article",
    "preprint",
    "conferencepaper",
    "workingpaper",
    "report",
    "thesis",
    "book",
    "section",
    "other",
}


def slugify_filename(text: str, max_len: int = 50, fallback: str = "manuscript") -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", (text or "").strip()).strip("_")
    return (cleaned[:max_len].strip("_")) or fallback


def html_to_plain_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = bs4.BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    text = export_service._clean_token_artifacts(text)
    return re.sub(r"\s+", " ", text).strip()


def extract_abstract(sections: List[Dict[str, Any]], project_title: str = "", journal_name: str = "") -> str:
    """Extract clean plain-text abstract from sections, or fall back to first non-empty section."""
    for sec in sections:
        if "abstract" in (sec.get("name") or "").lower():
            plain = html_to_plain_text(sec.get("content") or "")
            if plain:
                return plain

    for sec in sections:
        plain = html_to_plain_text(sec.get("content") or "")
        if plain:
            return plain[:1500]

    fallback = f"Academic manuscript titled '{project_title}'." if project_title else "Academic manuscript."
    if journal_name:
        fallback += f" Prepared for {journal_name}."
    return fallback


def normalize_authors(authors: List[Dict[str, Any]], fallback_name: str = "Primary Author") -> List[Dict[str, str]]:
    """Normalize author dicts into clean {name, affiliation, department, institution, email, orcid} dicts."""
    normalized: List[Dict[str, str]] = []
    for a in authors or []:
        name = (a.get("name") or "").strip()
        if not name:
            continue
        dept = (a.get("department") or "").strip()
        inst = (a.get("institution") or "").strip()
        affil = (a.get("affiliation") or ", ".join(filter(None, [dept, inst]))).strip()
        normalized.append({
            "name": name,
            "department": dept,
            "institution": inst,
            "affiliation": affil,
            "email": (a.get("email") or "").strip(),
            "orcid": (a.get("orcid") or "").strip(),
        })
    if not normalized:
        normalized.append({
            "name": fallback_name,
            "department": "",
            "institution": "",
            "affiliation": "",
            "email": "",
            "orcid": "",
        })
    return normalized


def _zenodo_base_url(sandbox: bool) -> str:
    return ZENODO_SANDBOX_API if sandbox else ZENODO_PROD_API


def _parse_zenodo_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        msg = data.get("message") or resp.text
        errs = data.get("errors")
        if isinstance(errs, list) and errs:
            details = "; ".join(
                f"{e.get('field', 'field')}: {', '.join(e.get('messages', []))}"
                if isinstance(e, dict) else str(e)
                for e in errs
            )
            return f"{msg} ({details})"
        return str(msg)
    except Exception:
        return resp.text[:400] or f"HTTP {resp.status_code}"


def verify_zenodo_token(api_token: str, sandbox: bool = True) -> Dict[str, Any]:
    """Verify connectivity and permissions for a Zenodo Personal Access Token."""
    token = (api_token or "").strip()
    if not token:
        return {
            "valid": False,
            "sandbox": sandbox,
            "message": "No Zenodo API token provided.",
        }

    base_url = _zenodo_base_url(sandbox)
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(f"{base_url}/deposit/depositions", params={"size": 1}, headers=headers)
        if resp.status_code == 200:
            return {
                "valid": True,
                "sandbox": sandbox,
                "environment": "Sandbox (sandbox.zenodo.org)" if sandbox else "Production (zenodo.org)",
                "message": "Zenodo token verified successfully.",
            }
        if resp.status_code in (401, 403):
            return {
                "valid": False,
                "sandbox": sandbox,
                "message": "Zenodo rejected the token (401/403). Ensure the token belongs to the selected environment (Sandbox vs Live) and has deposit:write + deposit:actions scopes.",
            }
        return {
            "valid": False,
            "sandbox": sandbox,
            "message": f"Zenodo returned HTTP {resp.status_code}: {_parse_zenodo_error(resp)}",
        }
    except httpx.HTTPError as exc:
        return {
            "valid": False,
            "sandbox": sandbox,
            "message": f"Network error reaching Zenodo: {exc}",
        }


def publish_to_zenodo(
    *,
    api_token: str,
    project: Dict[str, Any],
    sections: List[Dict[str, Any]],
    references: List[Dict[str, Any]],
    sandbox: bool = True,
    publish_now: bool = False,
    template: str = "apa",
    publication_type: str = "article",
    license_id: str = "cc-by-4.0",
    keywords: Optional[List[str]] = None,
    abstract_override: Optional[str] = None,
    title_override: Optional[str] = None,
    authors_override: Optional[List[Dict[str, Any]]] = None,
    publication_date: Optional[str] = None,
    journal_title: Optional[str] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a Zenodo deposition, upload the compiled manuscript PDF, attach academic metadata,
    and optionally publish it to mint a free DataCite DOI (automatically indexed by Google Scholar).
    """
    token = (api_token or "").strip()
    if not token and not sandbox:
        raise ValueError(
            "A free Zenodo personal access token is required for production deposits. "
            "Create one at zenodo.org → Settings → Applications, or set sandbox=true to test anonymously."
        )

    title = (title_override or project.get("title") or "Untitled Manuscript").strip()
    effective_journal = (journal_title if journal_title is not None else project.get("journal_name") or "").strip()
    abstract_text = (abstract_override or "").strip() or extract_abstract(sections, title, effective_journal)
    if len(abstract_text) < 3:
        abstract_text = f"Academic manuscript: {title}."

    raw_authors = authors_override if authors_override else (project.get("authors") or [])
    authors = normalize_authors(raw_authors)

    creators = []
    for a in authors:
        c: Dict[str, str] = {"name": a["name"]}
        if a["affiliation"]:
            c["affiliation"] = a["affiliation"]
        if a["orcid"] and re.match(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$", a["orcid"]):
            c["orcid"] = a["orcid"]
        creators.append(c)

    pub_type = publication_type.lower().strip() if publication_type else "article"
    if pub_type not in VALID_PUBLICATION_TYPES:
        pub_type = "article"

    pub_date = (publication_date or "").strip() or dt.date.today().isoformat()
    clean_keywords = [k.strip() for k in (keywords or []) if k and k.strip()]

    # Generate PDF bytes
    pdf_project = dict(project)
    pdf_project["title"] = title
    pdf_project["authors"] = authors
    pdf_project["journal_name"] = effective_journal
    pdf_bytes = export_service.export_article_pdf(
        project=pdf_project,
        sections=sections,
        references=references,
        template=template,
    )
    pdf_filename = f"{slugify_filename(title)}.pdf"

    metadata: Dict[str, Any] = {
        "title": title,
        "upload_type": "publication",
        "publication_type": pub_type,
        "description": html.escape(abstract_text),
        "creators": creators,
        "access_right": "open",
        "license": (license_id or "cc-by-4.0").strip(),
        "publication_date": pub_date,
    }
    if clean_keywords:
        metadata["keywords"] = clean_keywords
    if effective_journal and pub_type == "article":
        metadata["journal_title"] = effective_journal
    if notes and notes.strip():
        metadata["notes"] = notes.strip()

    base_url = _zenodo_base_url(sandbox)
    auth_headers = {"Authorization": f"Bearer {token}"} if token else {}

    with httpx.Client(timeout=60.0) as client:
        # 1. Create empty deposition
        create_resp = client.post(
            f"{base_url}/deposit/depositions",
            json={},
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        if create_resp.status_code not in (200, 201):
            raise RuntimeError(
                f"Failed to create Zenodo deposition ({create_resp.status_code}): {_parse_zenodo_error(create_resp)}"
            )
        dep = create_resp.json()
        dep_id = dep["id"]

        # 2. Upload manuscript PDF (bucket API preferred, multipart fallback)
        bucket_url = (dep.get("links") or {}).get("bucket")
        if bucket_url:
            upload_resp = client.put(
                f"{bucket_url}/{pdf_filename}",
                content=pdf_bytes,
                headers={**auth_headers, "Content-Type": "application/octet-stream"},
            )
        else:
            upload_resp = client.post(
                f"{base_url}/deposit/depositions/{dep_id}/files",
                files={"file": (pdf_filename, pdf_bytes, "application/pdf")},
                headers=auth_headers,
            )

        if upload_resp.status_code not in (200, 201):
            raise RuntimeError(
                f"Failed to upload PDF to Zenodo ({upload_resp.status_code}): {_parse_zenodo_error(upload_resp)}"
            )

        # 3. Update metadata
        meta_resp = client.put(
            f"{base_url}/deposit/depositions/{dep_id}",
            json={"metadata": metadata},
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        if meta_resp.status_code not in (200, 201):
            raise RuntimeError(
                f"Failed to set Zenodo metadata ({meta_resp.status_code}): {_parse_zenodo_error(meta_resp)}"
            )
        dep = meta_resp.json()

        # 4. Optionally publish (mints permanent DOI)
        if publish_now:
            pub_resp = client.post(
                f"{base_url}/deposit/depositions/{dep_id}/actions/publish",
                headers=auth_headers,
            )
            if pub_resp.status_code not in (200, 202):
                raise RuntimeError(
                    f"Uploaded as draft #{dep_id}, but publishing failed ({pub_resp.status_code}): {_parse_zenodo_error(pub_resp)}"
                )
            dep = pub_resp.json()

    links = dep.get("links") or {}
    dep_meta = dep.get("metadata") or {}
    prereserved_doi = (dep_meta.get("prereserve_doi") or {}).get("doi") or ""
    minted_doi = dep.get("doi") or prereserved_doi
    doi_url = dep.get("doi_url") or (f"https://doi.org/{minted_doi}" if minted_doi else "")
    record_url = (
        links.get("record_html")
        or links.get("html")
        or (f"https://{'sandbox.' if sandbox else ''}zenodo.org/records/{dep_id}" if publish_now else f"https://{'sandbox.' if sandbox else ''}zenodo.org/deposit/{dep_id}")
    )

    return {
        "deposition_id": dep_id,
        "state": dep.get("state") or ("done" if publish_now else "unsubmitted"),
        "published": bool(publish_now),
        "sandbox": sandbox,
        "doi": minted_doi,
        "doi_url": doi_url,
        "record_url": record_url,
        "pdf_filename": pdf_filename,
        "pdf_size_bytes": len(pdf_bytes),
        "title": title,
        "publication_date": pub_date,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def generate_bibtex(
    *,
    project: Dict[str, Any],
    abstract: str = "",
    keywords: Optional[List[str]] = None,
    doi: str = "",
    url: str = "",
    publication_date: str = "",
    journal_title: str = "",
) -> str:
    """Generate a clean BibTeX entry for ResearchGate, LaTeX, and citation managers."""
    title = (project.get("title") or "Untitled Manuscript").strip()
    authors = normalize_authors(project.get("authors") or [])
    year = (publication_date or dt.date.today().isoformat())[:4]
    first_author_surname = re.sub(r"[^A-Za-z0-9]", "", authors[0]["name"].split(",")[0].split()[-1]) or "Author"
    first_title_word = re.sub(r"[^A-Za-z0-9]", "", (title.split()[0] if title.split() else "Paper")) or "Paper"
    cite_key = f"{first_author_surname}{year}{first_title_word}".lower()

    author_field = " and ".join(a["name"] for a in authors)
    journal = (journal_title or project.get("journal_name") or "").strip()
    entry_type = "article" if journal else "misc"

    lines = [f"@{entry_type}{{{cite_key},"]
    lines.append(f"  title = {{{title}}},")
    lines.append(f"  author = {{{author_field}}},")
    lines.append(f"  year = {{{year}}},")
    if journal:
        lines.append(f"  journal = {{{journal}}},")
    if doi and doi.strip():
        lines.append(f"  doi = {{{doi.strip()}}},")
    if url and url.strip():
        lines.append(f"  url = {{{url.strip()}}},")
    if keywords:
        kw_str = ", ".join(k.strip() for k in keywords if k.strip())
        if kw_str:
            lines.append(f"  keywords = {{{kw_str}}},")
    if abstract and abstract.strip():
        clean_abs = re.sub(r"\s+", " ", abstract.strip())
        lines.append(f"  abstract = {{{clean_abs}}},")
    lines.append("}")
    return "\n".join(lines)


def generate_ris(
    *,
    project: Dict[str, Any],
    abstract: str = "",
    keywords: Optional[List[str]] = None,
    doi: str = "",
    url: str = "",
    publication_date: str = "",
    journal_title: str = "",
) -> str:
    """Generate a standard RIS (.ris) file compatible with ResearchGate, Zotero, Mendeley, and EndNote."""
    title = (project.get("title") or "Untitled Manuscript").strip()
    authors = normalize_authors(project.get("authors") or [])
    pub_date = (publication_date or dt.date.today().isoformat()).strip()
    year = pub_date[:4]
    journal = (journal_title or project.get("journal_name") or "").strip()

    lines = ["TY  - JOUR" if journal else "TY  - GEN"]
    lines.append(f"TI  - {title}")
    for a in authors:
        lines.append(f"AU  - {a['name']}")
    lines.append(f"PY  - {year}")
    lines.append(f"DA  - {pub_date.replace('-', '/')}")
    if journal:
        lines.append(f"JO  - {journal}")
    if doi and doi.strip():
        lines.append(f"DO  - {doi.strip()}")
    if url and url.strip():
        lines.append(f"UR  - {url.strip()}")
    for k in keywords or []:
        if k and k.strip():
            lines.append(f"KW  - {k.strip()}")
    if abstract and abstract.strip():
        clean_abstract = re.sub(r"\s+", " ", abstract.strip())
        lines.append(f"AB  - {clean_abstract}")
    lines.append("ER  - ")
    return "\n".join(lines)


def build_scholar_meta_tags(
    *,
    project: Dict[str, Any],
    sections: List[Dict[str, Any]],
    pdf_filename: str,
    base_url: str = "",
    doi: str = "",
    publication_date: str = "",
    keywords: Optional[List[str]] = None,
    abstract_override: Optional[str] = None,
    journal_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Build Google Scholar Highwire Press (citation_*) and Dublin Core metadata tags."""
    title = (project.get("title") or "Untitled Manuscript").strip()
    authors = normalize_authors(project.get("authors") or [])
    pub_date = (publication_date or dt.date.today().isoformat()).strip()
    scholar_date = pub_date.replace("-", "/")
    effective_journal = (journal_title if journal_title is not None else project.get("journal_name") or "").strip()
    abstract_text = (abstract_override or "").strip() or extract_abstract(sections, title, effective_journal)
    clean_base = (base_url or "").strip().rstrip("/")
    pdf_url = f"{clean_base}/{pdf_filename}" if clean_base else pdf_filename
    html_url = f"{clean_base}/index.html" if clean_base else "index.html"
    clean_keywords = [k.strip() for k in (keywords or []) if k and k.strip()]

    tags: List[Dict[str, str]] = [
        {"name": "citation_title", "content": title},
    ]
    for a in authors:
        tags.append({"name": "citation_author", "content": a["name"]})
        if a["affiliation"]:
            tags.append({"name": "citation_author_institution", "content": a["affiliation"]})

    tags.append({"name": "citation_publication_date", "content": scholar_date})
    tags.append({"name": "citation_online_date", "content": scholar_date})
    tags.append({"name": "citation_pdf_url", "content": pdf_url})
    tags.append({"name": "citation_abstract", "content": abstract_text})
    tags.append({"name": "citation_language", "content": "en"})

    if effective_journal:
        tags.append({"name": "citation_journal_title", "content": effective_journal})
    if clean_keywords:
        tags.append({"name": "citation_keywords", "content": "; ".join(clean_keywords)})
    if doi and doi.strip():
        tags.append({"name": "citation_doi", "content": doi.strip()})

    # Dublin Core fallback tags
    tags.append({"name": "DC.title", "content": title})
    for a in authors:
        tags.append({"name": "DC.creator", "content": a["name"]})
    tags.append({"name": "DC.date", "content": pub_date})
    tags.append({"name": "DC.description", "content": abstract_text})
    if doi and doi.strip():
        tags.append({"name": "DC.identifier", "content": f"doi:{doi.strip()}"})

    return {
        "title": title,
        "authors": authors,
        "abstract": abstract_text,
        "publication_date": pub_date,
        "scholar_date": scholar_date,
        "journal_title": effective_journal,
        "keywords": clean_keywords,
        "doi": doi.strip() if doi else "",
        "pdf_filename": pdf_filename,
        "pdf_url": pdf_url,
        "html_url": html_url,
        "base_url": clean_base,
        "meta_tags": tags,
    }


def build_scholar_html(
    *,
    project: Dict[str, Any],
    sections: List[Dict[str, Any]],
    references: List[Dict[str, Any]],
    pdf_filename: str,
    base_url: str = "",
    doi: str = "",
    publication_date: str = "",
    keywords: Optional[List[str]] = None,
    abstract_override: Optional[str] = None,
    journal_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Render a standalone, Google-Scholar-compliant HTML landing page for the paper."""
    meta_info = build_scholar_meta_tags(
        project=project,
        sections=sections,
        pdf_filename=pdf_filename,
        base_url=base_url,
        doi=doi,
        publication_date=publication_date,
        keywords=keywords,
        abstract_override=abstract_override,
        journal_title=journal_title,
    )

    meta_lines = []
    for t in meta_info["meta_tags"]:
        meta_lines.append(
            f'  <meta name="{html.escape(t["name"], quote=True)}" content="{html.escape(t["content"], quote=True)}" />'
        )
    if meta_info["base_url"]:
        meta_lines.append(f'  <link rel="canonical" href="{html.escape(meta_info["html_url"], quote=True)}" />')

    json_ld = {
        "@context": "https://schema.org",
        "@type": "ScholarlyArticle",
        "headline": meta_info["title"],
        "datePublished": meta_info["publication_date"],
        "description": meta_info["abstract"],
        "author": [
            {
                "@type": "Person",
                "name": a["name"],
                **({"affiliation": {"@type": "Organization", "name": a["affiliation"]}} if a["affiliation"] else {}),
            }
            for a in meta_info["authors"]
        ],
    }
    if meta_info["doi"]:
        json_ld["identifier"] = f"https://doi.org/{meta_info['doi']}"
        json_ld["sameAs"] = f"https://doi.org/{meta_info['doi']}"
    if meta_info["keywords"]:
        json_ld["keywords"] = ", ".join(meta_info["keywords"])

    authors_html = ", ".join(
        f'<span><strong>{html.escape(a["name"])}</strong>'
        + (f' <small>({html.escape(a["affiliation"])})</small>' if a["affiliation"] else "")
        + "</span>"
        for a in meta_info["authors"]
    )

    sections_html_parts = []
    for sec in sections:
        sec_name = (sec.get("name") or "Section").strip()
        if sec_name.lower() == "abstract":
            continue
        if sec_name.lower() == "references" and references and not (sec.get("content") or "").strip():
            continue
        raw_content = export_service._clean_token_artifacts(sec.get("content") or "")
        sections_html_parts.append(
            f'<section class="paper-section"><h2>{html.escape(sec_name)}</h2><div>{raw_content or "<p><em>No content drafted.</em></p>"}</div></section>'
        )

    refs_html = ""
    if references:
        ref_items = []
        for idx, ref in enumerate(references, 1):
            r_text = (
                ref.get("formatted_apa")
                or ref.get("formatted_mla")
                or ref.get("formatted_vancouver")
                or ref.get("raw_text")
                or ref.get("doi")
                or ""
            ).strip()
            r_text = export_service._clean_token_artifacts(r_text)
            if r_text:
                ref_items.append(f"<li>[{idx}] {html.escape(r_text)}</li>")
        if ref_items:
            refs_html = f'<section class="paper-section"><h2>References</h2><ol class="refs">{"".join(ref_items)}</ol></section>'

    kw_badges = "".join(
        f'<span class="kw">{html.escape(k)}</span>' for k in meta_info["keywords"]
    )
    doi_badge = (
        f'<p class="meta-line"><strong>DOI:</strong> <a href="https://doi.org/{html.escape(meta_info["doi"], quote=True)}">{html.escape(meta_info["doi"])}</a></p>'
        if meta_info["doi"] else ""
    )
    journal_badge = (
        f'<p class="meta-line"><strong>Publication / Target Venue:</strong> {html.escape(meta_info["journal_title"])}</p>'
        if meta_info["journal_title"] else ""
    )

    page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(meta_info["title"])}</title>
{chr(10).join(meta_lines)}
  <script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False)}</script>
  <style>
    body {{ font-family: Georgia, "Times New Roman", serif; line-height: 1.7; color: #1c1b18; background: #faf8f4; margin: 0; padding: 2rem 1rem; }}
    .container {{ max-width: 820px; margin: 0 auto; background: #ffffff; border: 1px solid #e6e2d8; border-radius: 10px; padding: 2.5rem; box-shadow: 0 2px 10px rgba(0,0,0,0.04); }}
    h1 {{ font-size: 1.9rem; line-height: 1.25; margin: 0 0 0.75rem; color: #111827; }}
    .authors {{ font-family: system-ui, sans-serif; font-size: 0.95rem; color: #374151; margin-bottom: 1rem; }}
    .meta-line {{ font-family: system-ui, sans-serif; font-size: 0.85rem; color: #4b5563; margin: 0.25rem 0; }}
    .actions {{ margin: 1.5rem 0; display: flex; flex-wrap: wrap; gap: 0.75rem; font-family: system-ui, sans-serif; }}
    .btn-primary {{ display: inline-block; background: #7a1f2b; color: #fff; text-decoration: none; padding: 0.65rem 1.2rem; border-radius: 6px; font-weight: 600; font-size: 0.9rem; }}
    .btn-secondary {{ display: inline-block; background: #f3f0ea; color: #1c1b18; border: 1px solid #d8d3c8; text-decoration: none; padding: 0.65rem 1rem; border-radius: 6px; font-weight: 600; font-size: 0.85rem; }}
    .abstract {{ background: #faf8f4; border-left: 4px solid #7a1f2b; padding: 1rem 1.25rem; margin: 1.5rem 0; }}
    .abstract h2 {{ margin-top: 0; font-size: 1rem; text-transform: uppercase; letter-spacing: 0.06em; font-family: system-ui, sans-serif; color: #7a1f2b; }}
    .keywords {{ display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.75rem; font-family: system-ui, sans-serif; }}
    .kw {{ font-size: 0.78rem; background: #efeae0; color: #3f3d36; padding: 0.2rem 0.6rem; border-radius: 999px; }}
    .paper-section {{ margin-top: 1.75rem; }}
    .paper-section h2 {{ font-size: 1.25rem; border-bottom: 1px solid #e6e2d8; padding-bottom: 0.3rem; }}
    .refs {{ padding-left: 1.2rem; font-size: 0.92rem; list-style: none; }}
    .refs li {{ margin-bottom: 0.5rem; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; font-size: 0.9rem; }}
    th, td {{ border: 1px solid #d8d3c8; padding: 0.45rem 0.65rem; text-align: left; }}
    th {{ background: #f3f0ea; }}
  </style>
</head>
<body>
  <main class="container">
    <header>
      <h1>{html.escape(meta_info["title"])}</h1>
      <div class="authors">{authors_html}</div>
      <p class="meta-line"><strong>Publication Date:</strong> {html.escape(meta_info["publication_date"])}</p>
      {journal_badge}
      {doi_badge}
      {f'<div class="keywords">{kw_badges}</div>' if kw_badges else ''}
      <div class="actions">
        <a class="btn-primary" href="{html.escape(pdf_filename, quote=True)}">Download Full-Text PDF</a>
        <a class="btn-secondary" href="citation.bib">Download BibTeX (.bib)</a>
        <a class="btn-secondary" href="citation.ris">Download RIS (.ris)</a>
      </div>
    </header>

    <section class="abstract">
      <h2>Abstract</h2>
      <p>{html.escape(meta_info["abstract"])}</p>
    </section>

    {"".join(sections_html_parts)}
    {refs_html}
  </main>
</body>
</html>
"""
    return {
        "html": page_html,
        **meta_info,
    }


def build_scholar_bundle(
    *,
    project: Dict[str, Any],
    sections: List[Dict[str, Any]],
    references: List[Dict[str, Any]],
    template: str = "apa",
    base_url: str = "",
    doi: str = "",
    publication_date: str = "",
    keywords: Optional[List[str]] = None,
    abstract_override: Optional[str] = None,
    journal_title: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a downloadable .zip bundle containing:
      - index.html (with Google Scholar Highwire Press citation_* tags)
      - <slug>.pdf (compiled publication PDF)
      - citation.bib (BibTeX)
      - citation.ris (RIS for ResearchGate / Zotero / Mendeley)
      - sitemap.xml & robots.txt
      - DEPLOY_GOOGLE_SCHOLAR.txt
    """
    title = (project.get("title") or "Untitled Manuscript").strip()
    slug = slugify_filename(title)
    pdf_filename = f"{slug}.pdf"

    authors = normalize_authors(project.get("authors") or [])
    pdf_project = dict(project)
    pdf_project["authors"] = authors

    pdf_bytes = export_service.export_article_pdf(
        project=pdf_project,
        sections=sections,
        references=references,
        template=template,
    )

    rendered = build_scholar_html(
        project=pdf_project,
        sections=sections,
        references=references,
        pdf_filename=pdf_filename,
        base_url=base_url,
        doi=doi,
        publication_date=publication_date,
        keywords=keywords,
        abstract_override=abstract_override,
        journal_title=journal_title,
    )

    bibtex_str = generate_bibtex(
        project=pdf_project,
        abstract=rendered["abstract"],
        keywords=rendered["keywords"],
        doi=rendered["doi"],
        url=rendered["html_url"] if rendered["base_url"] else "",
        publication_date=rendered["publication_date"],
        journal_title=rendered["journal_title"],
    )

    ris_str = generate_ris(
        project=pdf_project,
        abstract=rendered["abstract"],
        keywords=rendered["keywords"],
        doi=rendered["doi"],
        url=rendered["html_url"] if rendered["base_url"] else "",
        publication_date=rendered["publication_date"],
        journal_title=rendered["journal_title"],
    )

    clean_base = rendered["base_url"] or "https://YOUR_DOMAIN_OR_GITHUB_PAGES_URL"
    sitemap_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{html.escape(clean_base)}/index.html</loc>
    <lastmod>{html.escape(rendered["publication_date"])}</lastmod>
  </url>
  <url>
    <loc>{html.escape(clean_base)}/{html.escape(pdf_filename)}</loc>
    <lastmod>{html.escape(rendered["publication_date"])}</lastmod>
  </url>
</urlset>
"""

    robots_txt = f"""User-agent: Googlebot-Scholar
Allow: /

User-agent: Googlebot
Allow: /

User-agent: *
Allow: /

Sitemap: {clean_base}/sitemap.xml
"""

    readme_txt = f"""GOOGLE SCHOLAR SELF-HOSTING & RESEARCHGATE DEPLOYMENT GUIDE
==================================================================

Paper Title: {rendered["title"]}
PDF File:    {pdf_filename}
Landing HTML: index.html

1. HOW TO HOST FOR FREE (CLOUDFLARE PAGES OR GITHUB PAGES)
   - Upload all files inside this ZIP folder to a GitHub repository (e.g., /docs or root)
     with GitHub Pages enabled, OR drag-and-drop this folder into Cloudflare Pages.
   - Make sure the <meta name="citation_pdf_url" content="..."> in index.html points
     to the full public HTTPS URL of {pdf_filename} (set Base URL in ArticleAid before
     exporting so it is pre-filled automatically).

2. GOOGLE SCHOLAR INDEXING TIPS
   - Google Scholar automatically crawls recognized repositories like Zenodo (recommended!).
   - For self-hosted personal/institutional sites, keep both index.html and {pdf_filename}
     publicly accessible without login walls or CAPTCHAs, and optionally request indexing
     via Google Scholar's Inclusion Support form if using a custom domain.

3. RESEARCHGATE UPLOAD (ZERO RETYPING)
   - If you published to Zenodo first, paste the minted DOI into ResearchGate's
     "Add research" dialog to auto-import metadata, then attach {pdf_filename}.
   - Otherwise, upload {pdf_filename} directly on ResearchGate and use citation.bib /
     citation.ris to import exact bibliographic fields into reference managers.
"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", rendered["html"].encode("utf-8"))
        zf.writestr(pdf_filename, pdf_bytes)
        zf.writestr("citation.bib", bibtex_str.encode("utf-8"))
        zf.writestr("citation.ris", ris_str.encode("utf-8"))
        zf.writestr("sitemap.xml", sitemap_xml.encode("utf-8"))
        zf.writestr("robots.txt", robots_txt.encode("utf-8"))
        zf.writestr("DEPLOY_GOOGLE_SCHOLAR.txt", readme_txt.encode("utf-8"))

    return {
        "zip_bytes": buf.getvalue(),
        "zip_filename": f"{slug}_Scholar_Bundle.zip",
        "pdf_filename": pdf_filename,
        "meta_tags": rendered["meta_tags"],
    }
