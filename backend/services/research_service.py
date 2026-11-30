"""
services/research_service.py — Deep academic paper discovery and reference verification.

Queries open scholarly APIs:
  - OpenAlex (https://api.openalex.org) — 250M+ scholarly works, full metadata + OA links
  - Semantic Scholar (https://api.semanticscholar.org) — citation counts, TLDRs, landing pages
  - arXiv (http://export.arxiv.org) — STEM / CS / AI preprints & direct PDF access
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Optional
import httpx


# ---------------------------------------------------------------------------
# OpenAlex Search
# ---------------------------------------------------------------------------

def search_openalex(
    query: str,
    limit: int = 15,
    page: int = 1,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Search OpenAlex for works matching `query`.
    Extracts title, authors, year, journal, DOI, abstract, and direct access URL.
    Supports pagination via `page` and strict year range filtering (`year_from`, `year_to`).
    """
    url = "https://api.openalex.org/works"
    params: dict[str, Any] = {
        "search": query,
        "per-page": limit,
        "page": max(1, page),
        "mailto": "articleaid-research@example.com",
    }
    if year_from is not None or year_to is not None:
        yf = year_from if year_from is not None else 1900
        yt = year_to if year_to is not None else 2100
        params["filter"] = f"publication_year:{yf}-{yt}"
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return [{"error": str(exc), "source": "openalex"}]

    results: list[dict[str, Any]] = []
    for work in data.get("results", []):
        pub_year = work.get("publication_year")
        if year_from is not None and (pub_year is None or int(pub_year) < year_from):
            continue
        if year_to is not None and (pub_year is None or int(pub_year) > year_to):
            continue
        authors = [
            a.get("author", {}).get("display_name", "")
            for a in work.get("authorships", [])
            if a.get("author", {}).get("display_name")
        ]

        abstract = _reconstruct_abstract(work.get("abstract_inverted_index") or {})

        doi_url: str = work.get("doi") or ""
        doi = doi_url.replace("https://doi.org/", "").replace("http://doi.org/", "") if doi_url else None

        primary_loc = work.get("primary_location") or {}
        source_obj = primary_loc.get("source") or {}
        journal = source_obj.get("display_name") or ""

        # Direct access link: Open Access URL -> Landing Page URL -> DOI URL
        oa_url = (work.get("open_access") or {}).get("oa_url") or ""
        landing_url = primary_loc.get("landing_page_url") or primary_loc.get("pdf_url") or ""
        direct_url = oa_url or landing_url or doi_url or ""

        title = (work.get("display_name") or "").strip()
        if not title:
            continue

        results.append(
            {
                "title": title,
                "authors": authors,
                "year": pub_year,
                "journal": journal,
                "abstract": abstract,
                "doi": doi,
                "url": direct_url,
                "citation_count": work.get("cited_by_count", 0),
                "source": "openalex",
            }
        )
    return results


def _reconstruct_abstract(inverted_index: dict) -> str:
    """Reconstruct human-readable abstract from OpenAlex inverted index."""
    if not inverted_index:
        return ""
    try:
        max_pos = max(pos for positions in inverted_index.values() for pos in positions)
        words: list[str] = [""] * (max_pos + 1)
        for word, positions in inverted_index.items():
            for pos in positions:
                words[pos] = word
        return " ".join(words)
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Semantic Scholar Search
# ---------------------------------------------------------------------------

def search_semantic_scholar(
    query: str,
    limit: int = 15,
    offset: int = 0,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Search Semantic Scholar for papers matching `query`.
    Supports pagination via `offset` and strict year range filtering (`year_from`, `year_to`).
    """
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params: dict[str, Any] = {
        "query": query,
        "fields": "title,authors,year,abstract,externalIds,url,openAccessPdf,venue,citationCount",
        "limit": limit,
        "offset": max(0, offset),
    }
    if year_from is not None or year_to is not None:
        yf = str(year_from) if year_from is not None else ""
        yt = str(year_to) if year_to is not None else ""
        params["year"] = f"{yf}-{yt}"
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return [{"error": str(exc), "source": "semantic_scholar"}]

    results: list[dict[str, Any]] = []
    for paper in data.get("data", []):
        title = (paper.get("title") or "").strip()
        if not title:
            continue
        p_year = paper.get("year")
        if year_from is not None and (p_year is None or int(p_year) < year_from):
            continue
        if year_to is not None and (p_year is None or int(p_year) > year_to):
            continue
        authors = [a.get("name", "") for a in paper.get("authors", []) if a.get("name")]
        external_ids = paper.get("externalIds") or {}
        doi = external_ids.get("DOI")

        oa_pdf = (paper.get("openAccessPdf") or {}).get("url") or ""
        s2_url = paper.get("url") or ""
        doi_url = f"https://doi.org/{doi}" if doi else ""
        direct_url = oa_pdf or doi_url or s2_url

        results.append(
            {
                "title": title,
                "authors": authors,
                "year": p_year,
                "journal": paper.get("venue") or "",
                "abstract": paper.get("abstract") or "",
                "doi": doi,
                "url": direct_url,
                "citation_count": paper.get("citationCount", 0),
                "source": "semantic_scholar",
            }
        )
    return results


# ---------------------------------------------------------------------------
# arXiv Search
# ---------------------------------------------------------------------------

_ARXIV_NS = "http://www.w3.org/2005/Atom"


def search_arxiv(
    query: str,
    limit: int = 10,
    start: int = 0,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Search arXiv Atom feed for STEM/CS papers.
    Supports pagination via `start` and strict year range filtering (`year_from`, `year_to`).
    """
    clean_query = re.sub(r"[^\w\s]", " ", query).strip()
    search_expr = f"all:{clean_query}"
    if year_from is not None or year_to is not None:
        yf = year_from if year_from is not None else 1991
        yt = year_to if year_to is not None else 2100
        search_expr = f"({search_expr}) AND submittedDate:[{yf}01010000 TO {yt}12312359]"
    url = "http://export.arxiv.org/api/query"
    params = {
        "search_query": search_expr,
        "max_results": limit,
        "start": max(0, start),
        "sortBy": "relevance",
    }
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            xml_text = resp.text
    except Exception as exc:
        return [{"error": str(exc), "source": "arxiv"}]

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [{"error": f"XML parse error: {exc}", "source": "arxiv"}]

    results: list[dict[str, Any]] = []
    for entry in root.findall(f"{{{_ARXIV_NS}}}entry"):
        title_el = entry.find(f"{{{_ARXIV_NS}}}title")
        summary_el = entry.find(f"{{{_ARXIV_NS}}}summary")
        published_el = entry.find(f"{{{_ARXIV_NS}}}published")
        id_el = entry.find(f"{{{_ARXIV_NS}}}id")

        title = (title_el.text or "").strip().replace("\n", " ") if title_el is not None else ""
        if not title:
            continue
        abstract = (summary_el.text or "").strip().replace("\n", " ") if summary_el is not None else ""
        year: int | None = None
        if published_el is not None and published_el.text:
            try:
                year = int(published_el.text[:4])
            except ValueError:
                pass
        if year_from is not None and (year is None or year < year_from):
            continue
        if year_to is not None and (year is None or year > year_to):
            continue

        direct_url = (id_el.text or "").strip() if id_el is not None else ""
        arxiv_id = direct_url.split("/abs/")[-1] if "/abs/" in direct_url else ""

        authors = [
            (a.find(f"{{{_ARXIV_NS}}}name").text or "").strip()
            for a in entry.findall(f"{{{_ARXIV_NS}}}author")
            if a.find(f"{{{_ARXIV_NS}}}name") is not None
        ]

        results.append(
            {
                "title": title,
                "authors": authors,
                "year": year,
                "journal": f"arXiv preprint arXiv:{arxiv_id}" if arxiv_id else "arXiv",
                "abstract": abstract,
                "doi": f"10.48550/arXiv.{arxiv_id}" if arxiv_id else None,
                "url": direct_url,
                "citation_count": 0,
                "source": "arxiv",
            }
        )
    return results


# ---------------------------------------------------------------------------
# Autonomous Deep Research on Article Title & Discovery
# ---------------------------------------------------------------------------

def _topic_relevance_score(paper: dict[str, Any], topic_text: str) -> int:
    """Measure keyword overlap between a paper's title/abstract and the target topic."""
    stop = {"with", "from", "that", "this", "using", "based", "study", "analysis", "review", "approach", "system", "framework"}
    q_words = {w for w in re.findall(r"[a-z]{4,}", (topic_text or "").lower()) if w not in stop}
    if not q_words:
        return 1
    p_text = f"{paper.get('title', '')} {paper.get('abstract', '')}".lower()
    p_words = set(re.findall(r"[a-z]{4,}", p_text))
    return len(q_words & p_words)


def auto_research_topic(
    title: str,
    limit: int = 15,
    page: int = 1,
    query: Optional[str] = None,
    exclude_dois: Optional[set[str]] = None,
    exclude_titles: Optional[set[str]] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Autonomous research engine for literature discovery:
    1. Formulates domain search queries from the title or custom user query.
    2. Queries OpenAlex, Semantic Scholar, and arXiv using strict year range filters.
    3. Verifies each paper has a real DOI or verifiable source URL + topical relevance.
    4. Deduplicates against saved references and returns verified period-filtered papers.
    """
    seen_dois = set(exclude_dois or set())
    seen_titles = set(exclude_titles or set())

    if query and query.strip():
        search_query = query.strip()
    else:
        clean_title = re.sub(r"[:\-\–\—\(\)\[\]\?]", " ", title).strip()
        words = [w for w in clean_title.split() if len(w) > 3]

        if page <= 1:
            search_query = " ".join(words[:6]) if len(words) >= 3 else clean_title
        elif page == 2:
            search_query = " ".join(words[2:8]) if len(words) > 4 else f"{clean_title} empirical"
        else:
            search_query = " ".join(words[-5:]) if len(words) > 4 else f"{clean_title} review"

    unique_new_papers: list[dict[str, Any]] = []
    topic_basis = f"{title} {query or ''}".strip()

    current_page = max(1, page)
    attempts = 0

    while len(unique_new_papers) < limit and attempts < 3:
        attempts += 1
        collected: list[dict[str, Any]] = []

        alex_results = search_openalex(
            search_query, limit=limit, page=current_page, year_from=year_from, year_to=year_to
        )
        for p in alex_results:
            if "error" not in p and p.get("title"):
                collected.append(p)

        s2_offset = (current_page - 1) * limit
        s2_results = search_semantic_scholar(
            search_query, limit=limit, offset=s2_offset, year_from=year_from, year_to=year_to
        )
        for p in s2_results:
            if "error" not in p and p.get("title"):
                collected.append(p)

        if len(collected) < limit:
            arxiv_offset = (current_page - 1) * limit
            arxiv_results = search_arxiv(
                search_query, limit=8, start=arxiv_offset, year_from=year_from, year_to=year_to
            )
            for p in arxiv_results:
                if "error" not in p and p.get("title"):
                    collected.append(p)

        for paper in collected:
            p_year = paper.get("year")
            if year_from is not None and (p_year is None or int(p_year) < year_from):
                continue
            if year_to is not None and (p_year is None or int(p_year) > year_to):
                continue

            # Require verifiable metadata: at least one author and a DOI or direct scholarly URL
            doi = (paper.get("doi") or "").lower().strip()
            direct_url = (paper.get("url") or "").strip()
            if not (paper.get("authors") and (doi or direct_url.startswith("http"))):
                continue

            rel_score = _topic_relevance_score(paper, topic_basis)
            if rel_score == 0:
                continue

            norm_title = re.sub(r"\W+", "", (paper.get("title") or "").lower())
            if doi and doi in seen_dois:
                continue
            if norm_title in seen_titles:
                continue

            if doi:
                seen_dois.add(doi)
            seen_titles.add(norm_title)

            if not direct_url and doi:
                paper["url"] = f"https://doi.org/{doi}"
            paper["relevance_overlap"] = rel_score

            unique_new_papers.append(paper)
            if len(unique_new_papers) >= limit:
                break

        current_page += 1

    unique_new_papers.sort(
        key=lambda x: (x.get("relevance_overlap", 0), x.get("citation_count", 0), x.get("year") or 0),
        reverse=True,
    )
    return unique_new_papers[:limit]


# ---------------------------------------------------------------------------
# Keyword-Driven Researchable Title Generator
# ---------------------------------------------------------------------------

TOPIC_TYPE_CONFIGS = {
    "applied_solution": {
        "label": "Applied & Practical Solutions (Real-World Impact)",
        "guidance": (
            "Focus specifically on APPLIED, ACTIONABLE, AND SOLUTION-ORIENTED research that builds, "
            "deploys, or validates practical tools, interventions, software architectures, clinical/field protocols, "
            "or systems that solve tangible problems and directly benefit end-users, practitioners, communities, or industries in the target domain."
        ),
        "archetypes": [
            "Applied System Architecture / Practical Tool Deployment",
            "Field Intervention / Real-World Solution Validation",
            "Cost-Effective / Scalable Community Solution",
            "Practitioner Protocol / Clinical or Industrial Workflow Implementation",
            "Open-Source Framework / Public Benefit Technology"
        ],
    },
    "empirical": {
        "label": "Empirical & Experimental Study",
        "guidance": (
            "Focus on controlled quantitative, qualitative, or mixed-methods empirical investigations, "
            "measuring observable effects, efficacy benchmarks, and hypothesis testing in field or laboratory settings."
        ),
        "archetypes": [
            "Controlled Empirical Evaluation",
            "Longitudinal Field Experiment",
            "Quantitative Performance Benchmark",
            "Observational Multi-Cohort Analysis",
            "User-Centric Experimental Trial"
        ],
    },
    "methodological": {
        "label": "Methodological & Algorithmic Innovation",
        "guidance": (
            "Focus on technical innovation, novel algorithms, mathematical formulations, optimization techniques, "
            "and new methodological paradigms."
        ),
        "archetypes": [
            "Algorithmic Innovation",
            "Optimization Paradigm",
            "Hybrid Computational Framework",
            "Formal Mathematical Model",
            "Adaptive Pipeline Design"
        ],
    },
    "comparative": {
        "label": "Comparative Benchmark & Systematic Review",
        "guidance": (
            "Focus on rigorous comparative benchmarking, systematic cross-examination of existing approaches, "
            "meta-analyses, or evidence synthesis."
        ),
        "archetypes": [
            "Comprehensive Benchmark",
            "Systematic Comparative Analysis",
            "Multi-Dataset Evaluation",
            "State-of-the-Art Cross-Examination",
            "Empirical Meta-Synthesis"
        ],
    },
    "all": {
        "label": "Diverse Scholarly Blend",
        "guidance": (
            "Provide a balanced mix of methodological innovation, empirical investigation, applied real-world solutions, "
            "comparative benchmarks, and theoretical frameworks."
        ),
        "archetypes": [
            "Applied Real-World Solution & Deployment",
            "Empirical Field Investigation",
            "Methodological / Algorithmic Innovation",
            "Comparative Benchmark Evaluation",
            "Theoretical Synthesis & Framework"
        ],
    },
}


def generate_title_ideas(
    keywords_str: str,
    topic_type: str = "all",
    target_focus: str = "",
    provider_name: str = "groq",
    model_name: str = "llama3-8b-8192",
) -> list[dict[str, Any]]:
    """
    Generate publication-ready academic article titles based on comma-separated keywords.
    Supports topic type filtering (e.g. applied practical solutions that directly benefit users).
    """
    import json
    from services.llm_service import PROVIDER_REGISTRY

    # 1. Parse keywords
    raw_keywords = [k.strip() for k in keywords_str.split(",") if k.strip()]
    if not raw_keywords:
        return []

    topic_cfg = TOPIC_TYPE_CONFIGS.get(topic_type, TOPIC_TYPE_CONFIGS["all"])
    focus_clause = f"\nTarget Focus Area / Beneficiaries: {target_focus.strip()}" if target_focus and target_focus.strip() else ""

    # 2. Build sample scholarly literature background
    domain_query = " ".join(raw_keywords[:3])
    if target_focus and target_focus.strip():
        domain_query += f" {target_focus.strip()}"

    recent_papers = search_openalex(domain_query, limit=5)
    context_papers = []
    for p in recent_papers:
        if "error" not in p and p.get("title"):
            context_papers.append(f"- \"{p.get('title')}\" ({p.get('year')}) in {p.get('journal', 'Peer-Reviewed Literature')}")

    context_str = "\n".join(context_papers) if context_papers else "- High-impact peer-reviewed empirical studies."

    archetypes_formatted = "\n".join([f"{i+1}. {a}" for i, a in enumerate(topic_cfg["archetypes"])])

    prompt = f"""You are a distinguished Senior Academic Scholar, Principal Investigator, and Journal Editor-in-Chief with over 30 years of publishing experience.

The user provides the following research keywords:
{", ".join(raw_keywords)}{focus_clause}

Selected Topic Category / Objective:
{topic_cfg["label"]}
Directive: {topic_cfg["guidance"]}

Recent scholarly literature themes in this domain:
{context_str}

Generate 5 distinct, rigorous, highly-publishable academic journal article titles tailored to this topic category.
Archetypes to cover:
{archetypes_formatted}

Strict requirements:
- Tone: Mature, scholarly, precise. Avoid clickbait, hype, or generic AI buzzwords ("Unveiling", "Delving", "A Deep Dive", "Revolutionizing").
- The titles must be concrete, realistic, and explicitly researchable using open scholarly databases (OpenAlex, Semantic Scholar, arXiv).
- If the category is Applied & Practical Solutions, each title MUST clearly describe a tangible system, framework, tool, intervention, or methodology designed to solve actual operational challenges and deliver measurable benefits to people or institutions in the focused area.
- Provide:
  - "title": Full formal academic article title.
  - "archetype": The specific archetype/style.
  - "benefit_summary": 1-2 sentences clearly articulating who benefits from this solution/study, what problem it solves in practice, and its academic contribution.
  - "is_applied_solution": Boolean indicating whether it directly produces an applied, usable real-world solution.

Respond in strictly valid JSON format with a list of 5 objects:
[
  {{
    "title": "Exact Full Academic Article Title",
    "archetype": "Applied System Architecture | Empirical Evaluation | etc.",
    "benefit_summary": "Practical benefit, target users/communities, and scholarly gap resolved.",
    "is_applied_solution": true
  }}
]
Do not include any conversational preamble or markdown code block fences outside the JSON. Return valid JSON only.
"""

    provider_cls = PROVIDER_REGISTRY.get(provider_name)
    if not provider_cls:
        provider_cls = PROVIDER_REGISTRY.get("groq")

    try:
        provider = provider_cls()
        response_text = provider.generate(prompt=prompt, model=model_name, stream=False)
        clean_json = re.sub(r"^```(?:json)?\s*", "", response_text.strip(), flags=re.MULTILINE)
        clean_json = re.sub(r"```\s*$", "", clean_json.strip(), flags=re.MULTILINE).strip()
        data = json.loads(clean_json)
        if isinstance(data, list):
            # Normalize fields
            for item in data:
                if "research_angle" not in item and "benefit_summary" in item:
                    item["research_angle"] = item["benefit_summary"]
                if "benefit_summary" not in item and "research_angle" in item:
                    item["benefit_summary"] = item["research_angle"]
                if "is_applied_solution" not in item:
                    item["is_applied_solution"] = (topic_type == "applied_solution")
            return data
    except Exception:
        pass

    # High quality fallback title generators if LLM is unavailable
    kw_head = raw_keywords[0].title()
    kw_tail = raw_keywords[1].title() if len(raw_keywords) > 1 else "Contemporary Paradigms"
    focus_str = f" in {target_focus.strip().title()}" if target_focus and target_focus.strip() else ""

    if topic_type == "applied_solution":
        return [
            {
                "title": f"Design and Field Deployment of an Open-Access {kw_head} Solution{focus_str}: Enhancing Operational Efficacy and Community Accessibility",
                "archetype": "Applied Practical Solution",
                "benefit_summary": f"Builds and deploys an accessible, cost-effective {kw_head} platform that directly assists practitioners and end-users{focus_str}.",
                "is_applied_solution": True,
            },
            {
                "title": f"A Practical {kw_head} Tool for Real-Time Decision Support{focus_str}: Architecture, Implementation, and User Evaluation",
                "archetype": "Software/Tool Implementation",
                "benefit_summary": f"Delivers an interactive software solution integrating {kw_head} to streamline workflows for practitioners on the ground.",
                "is_applied_solution": True,
            },
            {
                "title": f"Translating {kw_head} Innovations into Scalable Public Solutions: A Multi-Site Field Trial and Usability Assessment",
                "archetype": "Field Solution Trial",
                "benefit_summary": f"Translates theoretical {kw_head} principles into an adaptable intervention that reduces costs and improves outcomes for target beneficiaries.",
                "is_applied_solution": True,
            },
            {
                "title": f"An Applied Intervention Framework Combining {kw_head} and {kw_tail}{focus_str}: Implementation Guidelines and Impact Metrics",
                "archetype": "Applied Protocol & Framework",
                "benefit_summary": f"Establishes a practical, step-by-step protocol enabling organizations to implement {kw_head} to solve immediate operational bottlenecks.",
                "is_applied_solution": True,
            },
            {
                "title": f"Low-Resource Deployment of {kw_head} Technologies{focus_str}: Engineering a Robust and Sustainable Community Solution",
                "archetype": "Sustainable Community Technology",
                "benefit_summary": f"Provides a lightweight, open architecture ensuring underserved populations and resource-constrained institutions can leverage {kw_head}.",
                "is_applied_solution": True,
            },
        ]

    return [
        {
            "title": f"Empirical Evaluation of {kw_head} in {kw_tail}{focus_str}: Methodological Rigor and Performance Benchmarks",
            "archetype": "Empirical Investigation",
            "benefit_summary": f"Quantitative investigation into {kw_head} mechanisms across standardized empirical benchmarks.",
            "is_applied_solution": False,
        },
        {
            "title": f"A Robust Applied Framework for {kw_head} Integrating {kw_tail}{focus_str}: Architectural Design and Practical Validation",
            "archetype": "Applied System Framework",
            "benefit_summary": f"Proposes and validates a novel hybrid architecture solving core practical limitations in {kw_head} for end-users.",
            "is_applied_solution": True,
        },
        {
            "title": f"Comparative Performance Analysis of {kw_head} Approaches{focus_str}: A Systematic Multidisciplinary Assessment",
            "archetype": "Comparative Benchmark",
            "benefit_summary": f"Systematically assesses existing paradigms to resolve empirical inconsistencies and recommend best practices.",
            "is_applied_solution": False,
        },
        {
            "title": f"Operationalizing {kw_head} in Real-World Settings{focus_str}: Engineering Practical Solutions and Overcoming Deployment Barriers",
            "archetype": "Applied Case Deployment",
            "benefit_summary": f"Delivers practical implementation guidelines and field solutions that practitioners can directly adopt.",
            "is_applied_solution": True,
        },
        {
            "title": f"Theoretical Foundations and Applied Horizons in {kw_head} Research{focus_str}: Bridging Theory and Practical Impact",
            "archetype": "Translational Synthesis",
            "benefit_summary": f"Synthesizes theoretical foundations while charting a concrete roadmap for translating research into community solutions.",
            "is_applied_solution": False,
        },
    ]
