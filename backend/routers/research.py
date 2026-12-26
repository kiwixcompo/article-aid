"""
Router: /api/research
  POST /search          — search open academic sources
  POST /auto-research   — autonomous literature research on title & auto-save to project
  POST /verify-citations — verify inline citations against project reference ledger
  POST /summarize       — synthesize retrieved papers via LLM
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database import get_db
from models.project import Project
from models.reference import Reference
from services import research_service, citation_service, thesis_service, trends_service
from services.llm_service import PROVIDER_REGISTRY

router = APIRouter(prefix="/research", tags=["research"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class SearchRequest(BaseModel):
    query: str
    sources: list[str] = ["openalex", "semantic_scholar", "arxiv"]
    limit: int = 15
    year_from: Optional[int] = None
    year_to: Optional[int] = None


class AutoResearchRequest(BaseModel):
    project_id: int
    title: str = ""
    query: Optional[str] = None
    limit: int = 25
    page: Optional[int] = 1
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    fetch_all: bool = False


class DiscoverCountRequest(BaseModel):
    project_id: int
    title: str = ""
    query: Optional[str] = None
    year_from: Optional[int] = None
    year_to: Optional[int] = None


class VerifyCitationsRequest(BaseModel):
    project_id: int
    text: str


class SummarizeRequest(BaseModel):
    papers: list[dict[str, Any]]
    instruction: str | None = None
    provider: str = "groq"
    model: str = "llama3-8b-8192"


class SuggestTitlesRequest(BaseModel):
    keywords: str
    topic_type: str = "applied_solution"  # "applied_solution" | "empirical" | "methodological" | "comparative" | "all"
    target_focus: str = ""  # optional target area / beneficiary / deployment domain
    provider: str = "groq"
    model: str = "llama3-8b-8192"


class SuggestKeywordsRequest(BaseModel):
    seed_keyword: str
    existing_keywords: list[str] = []
    target_focus: str = ""
    geo: str = "US"
    provider: str = "groq"
    model: str = "llama3-8b-8192"


class TrendIdeasRequest(BaseModel):
    geo: str = "US"
    domain_filter: str = ""
    topic_type: str = "applied_solution"
    limit: int = 12
    provider: str = "groq"
    model: str = "llama3-8b-8192"


class GapTopicsRequest(BaseModel):
    keywords: str
    year_from: Optional[int] = None
    limit: int = 12
    topic_type: str = "gap_driven"
    target_focus: str = ""
    provider: str = "groq"
    model: str = "llama3-8b-8192"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/suggest-titles")
async def suggest_titles(req: SuggestTitlesRequest):
    """
    Generate researchable scholarly title ideas based on comma-separated keywords.
    Supports topic types (including applied, solution-building research with practical benefits)
    and focused domains/beneficiaries.
    """
    raw_kw = [k.strip() for k in req.keywords.split(",") if k.strip()]
    if not raw_kw:
        raise HTTPException(status_code=422, detail="At least one keyword is required.")

    titles = research_service.generate_title_ideas(
        keywords_str=req.keywords,
        topic_type=req.topic_type or "applied_solution",
        target_focus=req.target_focus or "",
        provider_name=req.provider,
        model_name=req.model,
    )

    return {
        "keywords": raw_kw,
        "topic_type": req.topic_type,
        "target_focus": req.target_focus,
        "count": len(titles),
        "suggestions": titles,
    }


@router.post("/gap-topics")
async def build_gap_topics(req: GapTopicsRequest):
    """
    1. Source recent peer-reviewed articles using the inserted keywords.
    2. Extract concrete research gaps & methodological limitations from their abstracts.
    3. Build FINER-compliant research topics directly around those extracted gaps.
    """
    raw_kw = [k.strip() for k in req.keywords.split(",") if k.strip()]
    if not raw_kw:
        raise HTTPException(status_code=422, detail="At least one keyword is required.")

    result = await run_in_threadpool(
        research_service.build_topics_from_literature_gaps,
        keywords_str=req.keywords,
        year_from=req.year_from,
        limit=req.limit,
        topic_type=req.topic_type or "gap_driven",
        target_focus=req.target_focus or "",
        provider_name=req.provider,
        model_name=req.model,
    )
    return result


@router.post("/suggest-keywords")
async def suggest_keywords(req: SuggestKeywordsRequest):
    """
    Use LLM + live Google Trends & Google Suggest signals to recommend related,
    trend-following research keywords anchored on the first keyword inserted.
    """
    seed = req.seed_keyword.strip()
    if not seed:
        raise HTTPException(status_code=422, detail="A seed keyword is required.")

    result = await run_in_threadpool(
        trends_service.suggest_related_trending_keywords,
        seed_keyword=seed,
        existing_keywords=req.existing_keywords,
        target_focus=req.target_focus or "",
        geo=req.geo or "US",
        provider_name=req.provider,
        model_name=req.model,
    )
    return result


@router.get("/trends")
async def get_google_trends(
    geo: str = Query(default="US"),
    domain: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=50),
):
    """
    Fetch live Google Trends daily trending searches (plus optional domain topic entities & queries).
    """
    daily = await run_in_threadpool(trends_service.fetch_google_trends_daily, geo=geo, limit=limit)
    domain_clean = domain.strip()
    domain_topics = []
    domain_queries = []
    if domain_clean:
        domain_topics = await run_in_threadpool(trends_service.fetch_google_trends_topics, domain_clean)
        domain_queries = await run_in_threadpool(
            trends_service.fetch_google_suggest_queries, f"{domain_clean} trends"
        )

    return {
        "geo": geo.upper(),
        "domain": domain_clean,
        "trends": [t for t in daily if isinstance(t, dict) and "error" not in t],
        "domain_topics": domain_topics,
        "domain_queries": domain_queries,
        "errors": [t["error"] for t in daily if isinstance(t, dict) and "error" in t],
    }


@router.post("/trends/ideas")
async def get_trend_research_ideas(req: TrendIdeasRequest):
    """
    Fetch current Google Trends and generate researchable scholarly/applied article ideas.
    """
    result = await run_in_threadpool(
        trends_service.generate_trend_research_ideas,
        geo=req.geo or "US",
        domain_filter=req.domain_filter or "",
        topic_type=req.topic_type or "applied_solution",
        provider_name=req.provider,
        model_name=req.model,
        limit=req.limit,
    )
    return result


@router.post("/discover-count")
async def discover_publication_count(req: DiscoverCountRequest, db: AsyncSession = Depends(get_db)):
    """
    Step 1 of literature sourcing: check and announce how many articles/publications
    match the query and optional year range before the author chooses to proceed.
    """
    project = await db.get(Project, req.project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {req.project_id} not found.")

    search_title = req.title.strip() or project.title
    if not search_title and not (req.query and req.query.strip()):
        raise HTTPException(status_code=422, detail="Title or search query is required.")

    existing_stmt = select(Reference).where(Reference.project_id == req.project_id)
    existing_refs = (await db.execute(existing_stmt)).scalars().all()

    discovery = await run_in_threadpool(
        research_service.discover_publication_counts,
        title=search_title,
        query=req.query,
        year_from=req.year_from,
        year_to=req.year_to,
    )

    counts = discovery["counts"]
    total = counts["total_found"]
    range_label = ""
    if req.year_from is not None and req.year_to is not None:
        range_label = f" within {req.year_from}–{req.year_to}"
    elif req.year_from is not None:
        range_label = f" from {req.year_from} onward"
    elif req.year_to is not None:
        range_label = f" up to {req.year_to}"

    announcement = (
        f"Found {total:,} publications matching \"{discovery['search_query']}\"{range_label} "
        f"(OpenAlex: {counts['openalex']:,}, Semantic Scholar: {counts['semantic_scholar']:,}, arXiv: {counts['arxiv']:,})."
    )
    if discovery.get("screened"):
        announcement += " Only works closely related to your research title were counted."

    return {
        "project_id": req.project_id,
        "title": search_title,
        "search_query": discovery["search_query"],
        "year_from": req.year_from,
        "year_to": req.year_to,
        "has_year_range": discovery["has_year_range"],
        "counts": counts,
        "already_saved_count": len(existing_refs),
        "announcement": announcement,
    }


@router.post("/auto-research")
async def auto_research(req: AutoResearchRequest, db: AsyncSession = Depends(get_db)):
    """
    Autonomous deep research on an article title or specific query:
    1. Fetches real peer-reviewed papers from OpenAlex + Semantic Scholar + arXiv.
    2. When `fetch_all=True` (year range specified), paginates until all verifiable papers
       in that range are collected or a continuation page is returned.
    3. Excludes existing project references and auto-formats citations (APA, MLA, Vancouver).
    4. Automatically saves new papers to the project's Reference ledger in SQLite.
    """
    # Fetch project
    project = await db.get(Project, req.project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {req.project_id} not found.")

    search_title = req.title.strip() or project.title
    if not search_title:
        raise HTTPException(status_code=422, detail="Title is required to perform research.")

    # Load existing project references to exclude already saved papers
    existing_stmt = select(Reference).where(Reference.project_id == req.project_id)
    existing_refs = (await db.execute(existing_stmt)).scalars().all()

    exclude_dois = {r.doi.lower().strip() for r in existing_refs if r.doi}
    exclude_titles = {
        re.sub(r"\W+", "", (r.raw_text or "").lower())
        for r in existing_refs
        if r.raw_text
    }

    req_page = req.page or 1
    if not req.query and not req.fetch_all and req.year_from is None and req.year_to is None and len(existing_refs) > 0 and req_page == 1:
        req_page = (len(existing_refs) // max(1, req.limit)) + 1

    # Run multi-source research with exclusions, pagination, and strict year range filter
    detailed = await run_in_threadpool(
        research_service.auto_research_topic_detailed,
        title=search_title,
        limit=req.limit,
        page=req_page,
        query=req.query,
        exclude_dois=exclude_dois,
        exclude_titles=exclude_titles,
        year_from=req.year_from,
        year_to=req.year_to,
        fetch_all=req.fetch_all,
    )
    papers = detailed["papers"]

    saved_references = []
    for p in papers:
        doi = p.get("doi")
        # Format citations
        formatted_apa = citation_service.format_apa(p)
        formatted_mla = citation_service.format_mla(p)
        formatted_vanc = citation_service.format_vancouver(p)

        meta_json = json.dumps(p)

        ref_obj = Reference(
            project_id=req.project_id,
            doi=doi,
            raw_text=p.get("title", ""),
            formatted_apa=formatted_apa,
            formatted_mla=formatted_mla,
            formatted_vancouver=formatted_vanc,
            metadata_json=meta_json,
        )
        db.add(ref_obj)

        saved_references.append({
            "title": p.get("title"),
            "authors": p.get("authors", []),
            "year": p.get("year"),
            "journal": p.get("journal"),
            "doi": doi,
            "url": p.get("url"),
            "abstract": p.get("abstract", ""),
            "formatted_apa": formatted_apa,
        })

    await db.commit()

    return {
        "project_id": req.project_id,
        "title": search_title,
        "query": req.query,
        "search_query": detailed["search_query"],
        "fetch_all": req.fetch_all,
        "sources_exhausted": detailed["sources_exhausted"],
        "next_page": detailed["next_page"],
        "pages_scanned": detailed["pages_scanned"],
        "new_count": len(saved_references),
        "total_references": len(existing_refs) + len(saved_references),
        "page": req_page,
        "papers": saved_references,
    }


@router.post("/verify-citations")
async def verify_citations(req: VerifyCitationsRequest, db: AsyncSession = Depends(get_db)):
    """
    Validates all inline citations in manuscript text against the project's reference ledger.
    Flags ungrounded citations and provides verification score.
    """
    res = await db.execute(select(Reference).where(Reference.project_id == req.project_id))
    refs = res.scalars().all()

    ref_list = []
    for r in refs:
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
    return report


@router.post("/search")
async def search_papers(req: SearchRequest):
    """
    Search requested open academic sources (openalex, semantic_scholar, arxiv).
    """
    source_map = {
        "semantic_scholar": research_service.search_semantic_scholar,
        "openalex": research_service.search_openalex,
        "arxiv": research_service.search_arxiv,
    }

    combined: list[dict] = []
    errors: list[str] = []

    for source in req.sources:
        fn = source_map.get(source)
        if fn is None:
            errors.append(f"Unknown source: '{source}'")
            continue
        try:
            results = fn(
                req.query,
                req.limit,
                year_from=req.year_from,
                year_to=req.year_to,
            )
            combined.extend(results)
        except Exception as exc:
            errors.append(f"{source}: {exc}")

    return {
        "query": req.query,
        "results": combined,
        "count": len(combined),
        "errors": errors,
    }


@router.post("/summarize")
async def summarize_papers(req: SummarizeRequest):
    """
    Synthesize literature findings across retrieved papers using LLM.
    """
    if not req.papers:
        raise HTTPException(status_code=422, detail="'papers' list must not be empty.")

    provider_cls = PROVIDER_REGISTRY.get(req.provider)
    if provider_cls is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown LLM provider '{req.provider}'. Available: {list(PROVIDER_REGISTRY.keys())}",
        )

    paper_lines: list[str] = []
    for i, paper in enumerate(req.papers, 1):
        title = paper.get("title", "N/A")
        authors = ", ".join(paper.get("authors", [])[:3])
        year = paper.get("year", "N/A")
        abstract = (paper.get("abstract") or "")[:400]
        url = paper.get("url") or ""
        paper_lines.append(
            f"{i}. **{title}** ({year}) — {authors} [Link: {url}]\n   Abstract: {abstract}"
        )

    papers_text = "\n\n".join(paper_lines)
    instruction = req.instruction or "Synthesize the core empirical findings, theoretical tensions, and methodological gaps across these works."

    prompt = (
        f"You are a distinguished academic researcher synthesizing the following literature:\n\n"
        f"{papers_text}\n\n"
        f"Assignment: {instruction}\n\n"
        "Produce an authoritative, publication-ready scholarly literature synthesis (3–4 paragraphs):"
    )

    provider = provider_cls()
    try:
        summary = provider.generate(prompt=prompt, model=req.model, stream=False)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {exc}")

    return {"summary": summary, "paper_count": len(req.papers)}


@router.post("/thesis-extract")
async def extract_articles_from_thesis_upload(
    file: UploadFile = File(...),
    focus_mode: str = Form("auto"),
    num_articles: int = Form(5),
    provider: str = Form("groq"),
    model: str = Form("openai/gpt-oss-120b"),
    api_key: Optional[str] = Form(None),
):
    """
    Upload an existing thesis (PDF, DOCX, TXT) and extract publishable article titles
    from either its objectives, its research gaps, or a smart full-thesis scan,
    alongside verified relevant references for each extracted title.
    """
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded thesis file is empty.")

    try:
        thesis_text = await run_in_threadpool(
            thesis_service.extract_thesis_text, raw_bytes, file.filename or "thesis.txt"
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse thesis file: {exc}")

    if not thesis_text.strip():
        raise HTTPException(status_code=422, detail="No readable text could be extracted from the uploaded thesis.")

    result = await thesis_service.extract_articles_from_thesis(
        thesis_text=thesis_text,
        focus_mode=focus_mode,
        num_articles=max(1, min(10, int(num_articles))),
        provider_name=provider,
        model_name=model,
        api_key=api_key,
    )
    return {
        "filename": file.filename,
        "extracted_chars": len(thesis_text),
        **result,
    }
