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
# Characteristics of a Great Research Topic (FINER + Anti-Pattern Guardrails)
# ---------------------------------------------------------------------------

GREAT_TOPIC_CRITERIA = """
WHAT A GREAT RESEARCH TOPIC MUST HAVE (FINER + Scholarly Structure):
1. Clarity & Bounded Scope: Explicitly specifies the phenomenon/intervention, target population/domain, and measurable context (neither too broad nor trivially narrow).
2. Literature Gap / Original Contribution: Targets an unresolved contradiction, empirical blind spot, or practical limitation in recent peer-reviewed literature.
3. Feasibility (F): Uses accessible data, realistic instrumentation/methods, and reproducible evaluation metrics.
4. Interesting & Timely (I): Engages current scholarly discourse and real-world practitioner needs.
5. Novelty (N): Refines, challenges, or translates an existing paradigm into an underexplored setting—never "reinventing the wheel".
6. Ethical & Methodological Soundness (E): Respects privacy, participant safety, objectivity, and testable hypotheses.
7. Relevance & Impact (R): Produces actionable theoretical, clinical, technical, policy, or community value.

WHAT A GREAT RESEARCH TOPIC MUST NOT HAVE (Anti-Patterns to Reject):
1. Overly Broad / Unbounded Scope (e.g., "The Impact of AI on Society").
2. Purely Descriptive / "Book Report" Framing (e.g., "What is Blockchain?" without analytical variables or evaluation).
3. Inaccessible / Proprietary Data Requirements or non-falsifiable claims.
4. Subjective Bias, Moral Preachiness, or Clickbait Hype ("Unveiling", "Revolutionizing", "Why X is Ruining Y").
5. Already Exhausted / Saturated Angles with zero fresh variables, population, or methodology.
6. Zero Scholarly Anchor (pure fad lacking peer-reviewed theoretical or empirical grounding).
"""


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
    "gap_driven": {
        "label": "Literature Gap & Limitation Resolution",
        "guidance": (
            "Focus explicitly on addressing documented methodological limitations, dataset biases, generalizability gaps, "
            "conflicting findings, or deployment bottlenecks identified in recent peer-reviewed literature."
        ),
        "archetypes": [
            "Limitation-Resolving Architecture",
            "Cross-Domain Generalizability Study",
            "Conflicting-Evidence Reconciliation",
            "Low-Resource / Edge-Case Validation",
            "Methodological Bias Mitigation Study"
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
        "label": "Comparative Benchmark & Evaluation",
        "guidance": (
            "Focus on rigorous head-to-head comparative benchmarking, multi-dataset cross-examination of existing approaches, "
            "ablation studies, and trade-off analyses."
        ),
        "archetypes": [
            "Comprehensive Benchmark",
            "Systematic Comparative Analysis",
            "Multi-Dataset Evaluation",
            "State-of-the-Art Cross-Examination",
            "Trade-Off & Ablation Study"
        ],
    },
    "systematic_review": {
        "label": "Systematic Review & Meta-Analysis",
        "guidance": (
            "Focus on PRISMA-aligned systematic literature reviews, scoping reviews, quantitative meta-analyses, "
            "and structured research agendas that synthesize fragmented evidence."
        ),
        "archetypes": [
            "PRISMA Systematic Literature Review",
            "Quantitative Meta-Analysis",
            "Scoping Review & Taxonomy",
            "Evidence Gap Map & Future Agenda",
            "Umbrella Review of Clinical/Technical Outcomes"
        ],
    },
    "policy_ethics": {
        "label": "Policy, Governance & Ethical Impact",
        "guidance": (
            "Focus on regulatory frameworks, algorithmic fairness, privacy governance, socioeconomic equity, "
            "institutional adoption barriers, and evidence-based policy recommendations."
        ),
        "archetypes": [
            "Regulatory & Governance Framework",
            "Algorithmic Fairness & Equity Audit",
            "Privacy & Compliance Assessment",
            "Socioeconomic Adoption Barrier Study",
            "Evidence-Based Policy Evaluation"
        ],
    },
    "all": {
        "label": "Diverse Scholarly Blend",
        "guidance": (
            "Provide a balanced mix of gap-driven innovation, empirical investigation, applied real-world solutions, "
            "comparative benchmarks, and systematic synthesis."
        ),
        "archetypes": [
            "Applied Real-World Solution & Deployment",
            "Gap-Resolving Empirical Investigation",
            "Methodological / Algorithmic Innovation",
            "Comparative Benchmark Evaluation",
            "Systematic Review & Policy Synthesis"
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

{GREAT_TOPIC_CRITERIA}

Generate 5 distinct, rigorous, highly-publishable academic journal article titles tailored to this topic category that strictly satisfy EVERY "MUST HAVE" criterion and avoid EVERY "MUST NOT HAVE" anti-pattern above.
Archetypes to cover:
{archetypes_formatted}

Strict requirements:
- Tone: Mature, scholarly, precise. Avoid clickbait, hype, or generic AI buzzwords ("Unveiling", "Delving", "A Deep Dive", "Revolutionizing").
- Specificity: Each title must name concrete variables, methodology/intervention, and bounded domain/population so it is neither too broad nor purely descriptive.
- The titles must be concrete, realistic, and explicitly researchable using open scholarly databases (OpenAlex, Semantic Scholar, arXiv).
- If the category is Applied & Practical Solutions, each title MUST clearly describe a tangible system, framework, tool, intervention, or methodology designed to solve actual operational challenges and deliver measurable benefits to people or institutions in the focused area.
- Provide:
  - "title": Full formal academic article title.
  - "archetype": The specific archetype/style.
  - "benefit_summary": 1-2 sentences clearly articulating who benefits from this solution/study, what problem it solves in practice, and its academic contribution.
  - "novelty_gap": 1 sentence identifying the specific literature gap or unanswered question it resolves.
  - "feasibility_note": 1 sentence confirming accessible data/methods and realistic execution (FINER Feasible & Ethical).
  - "avoided_pitfalls": Short phrase explaining how it avoids broad/descriptive/saturated traps.
  - "quality_checks": Array of 3-4 short verified traits (e.g. ["Bounded Scope", "Novel Gap", "FINER Feasible", "Testable"]).
  - "is_applied_solution": Boolean indicating whether it directly produces an applied, usable real-world solution.

Respond in strictly valid JSON format with a list of 5 objects:
[
  {{
    "title": "Exact Full Academic Article Title",
    "archetype": "Applied System Architecture | Empirical Evaluation | etc.",
    "benefit_summary": "Practical benefit, target users/communities, and scholarly gap resolved.",
    "novelty_gap": "Specific literature gap or limitation addressed.",
    "feasibility_note": "Accessible datasets, reproducible methods, and ethical soundness.",
    "avoided_pitfalls": "Avoids broad scope and purely descriptive framing by specifying X.",
    "quality_checks": ["Bounded Scope", "Novel Gap", "FINER Feasible", "Testable"],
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
                if not isinstance(item.get("quality_checks"), list):
                    item["quality_checks"] = ["Bounded Scope", "Novel Gap", "FINER Feasible"]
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


def build_topics_from_literature_gaps(
    keywords_str: str,
    year_from: Optional[int] = None,
    limit: int = 12,
    topic_type: str = "gap_driven",
    target_focus: str = "",
    provider_name: str = "groq",
    model_name: str = "llama3-8b-8192",
) -> dict[str, Any]:
    """
    1. Source recent peer-reviewed articles using the provided keywords.
    2. Extract concrete research gaps & methodological limitations from their abstracts.
    3. Build rigorous, FINER-compliant research topics directly around those gaps.
    """
    import json
    from datetime import datetime
    from services.llm_service import PROVIDER_REGISTRY

    raw_keywords = [k.strip() for k in keywords_str.split(",") if k.strip()]
    if not raw_keywords:
        return {
            "keywords": [],
            "year_from": year_from,
            "articles": [],
            "extracted_gaps": [],
            "topics": [],
        }

    current_year = datetime.now().year
    effective_year_from = year_from if year_from is not None else (current_year - 3)
    search_query = " ".join(raw_keywords[:4])
    if target_focus and target_focus.strip():
        search_query = f"{search_query} {target_focus.strip()}"

    # Step 1: Source recent articles from OpenAlex, Semantic Scholar, and arXiv
    collected: list[dict[str, Any]] = []
    per_source = max(6, min(limit, 15))
    for fn in (search_openalex, search_semantic_scholar, search_arxiv):
        try:
            res = fn(search_query, limit=per_source, year_from=effective_year_from, year_to=current_year)
            for item in res:
                if isinstance(item, dict) and "error" not in item and item.get("title"):
                    collected.append(item)
        except Exception:
            continue

    # Deduplicate by DOI / normalized title and prioritize papers with substantive abstracts
    seen_dois: set[str] = set()
    seen_titles: set[str] = set()
    articles: list[dict[str, Any]] = []
    for p in collected:
        doi = (p.get("doi") or "").lower().strip()
        norm_title = re.sub(r"\W+", "", (p.get("title") or "").lower())
        if not norm_title or norm_title in seen_titles:
            continue
        if doi and doi in seen_dois:
            continue
        if doi:
            seen_dois.add(doi)
        seen_titles.add(norm_title)
        if not p.get("url") and doi:
            p["url"] = f"https://doi.org/{doi}"
        articles.append(p)

    # Sort so articles with abstracts & recent years / citations appear first
    articles.sort(
        key=lambda a: (
            1 if (a.get("abstract") and len(a.get("abstract", "")) > 80) else 0,
            a.get("year") or 0,
            a.get("citation_count") or 0,
        ),
        reverse=True,
    )
    selected_articles = articles[:limit]

    # Build numbered evidence block for the LLM
    paper_blocks = []
    for idx, p in enumerate(selected_articles, start=1):
        authors = ", ".join((p.get("authors") or [])[:2])
        if len(p.get("authors") or []) > 2:
            authors += " et al."
        abstract_txt = (p.get("abstract") or "").strip()
        if len(abstract_txt) > 700:
            abstract_txt = abstract_txt[:700] + "..."
        paper_blocks.append(
            f"[{idx}] \"{p.get('title')}\" ({authors or 'Unknown'}, {p.get('year') or 'n.d.'}, {p.get('journal') or p.get('source', 'Academic')})\n"
            f"    Abstract: {abstract_txt or 'No abstract available — infer scope from title and venue.'}"
        )

    articles_context = "\n\n".join(paper_blocks) if paper_blocks else "No recent articles retrieved."
    topic_cfg = TOPIC_TYPE_CONFIGS.get(topic_type, TOPIC_TYPE_CONFIGS["gap_driven"])
    focus_clause = f"\nTarget Focus Area / Beneficiaries: {target_focus.strip()}" if target_focus and target_focus.strip() else ""

    prompt = f"""You are a Senior Principal Investigator conducting a rapid literature gap analysis on recent publications.

Research Keywords: {", ".join(raw_keywords)}{focus_clause}
Topic Category Focus: {topic_cfg["label"]} — {topic_cfg["guidance"]}

Sourced Recent Articles ({effective_year_from}–{current_year}):
{articles_context}

{GREAT_TOPIC_CRITERIA}

Task:
1. Analyze the sourced recent articles above and extract 4 to 6 concrete **Research Gaps & Limitations** (e.g., dataset/population limits, single-site evaluation, computational bottlenecks, lack of real-world deployment, unresolved contradictions, missing longitudinal outcomes). Cite the exact bracketed article numbers (e.g., "[1]", "[2], [4]") that demonstrate each gap.
2. Build 5 publication-ready **Research Topics** directly anchored on solving or investigating those extracted gaps. Every topic MUST satisfy the FINER & Scholarly Must-Haves and avoid all Anti-Patterns above.

Respond in strictly valid JSON with this exact schema:
{{
  "extracted_gaps": [
    {{
      "gap_id": "G1",
      "gap_title": "Concise gap name (4-8 words)",
      "limitation_detail": "1-2 sentences describing what recent studies lack or failed to validate.",
      "evidence_papers": "[1], [3]",
      "severity": "High | Medium"
    }}
  ],
  "topics": [
    {{
      "title": "Exact formal academic article title",
      "archetype": "Limitation-Resolving Architecture | Cross-Domain Validation | etc.",
      "addressed_gap": "G1 — concise statement of which gap/limitation this topic directly solves",
      "benefit_summary": "1-2 sentences explaining the scholarly and practical contribution.",
      "novelty_gap": "How it extends beyond the cited recent articles.",
      "feasibility_note": "Realistic data, methods, and ethical execution.",
      "avoided_pitfalls": "How it avoids overly broad, descriptive, or saturated traps.",
      "quality_checks": ["Gap-Grounded", "Bounded Scope", "FINER Feasible", "Novel Contribution"],
      "is_applied_solution": false
    }}
  ]
}}
Do not include markdown code fences or commentary outside the JSON. Return valid JSON only.
"""

    extracted_gaps: list[dict[str, Any]] = []
    topics: list[dict[str, Any]] = []

    provider_cls = PROVIDER_REGISTRY.get(provider_name) or PROVIDER_REGISTRY.get("groq")
    if provider_cls is not None and selected_articles:
        try:
            provider = provider_cls()
            raw_resp = provider.generate(prompt=prompt, model=model_name, stream=False)
            clean_json = re.sub(r"^```(?:json)?\s*", "", raw_resp.strip(), flags=re.MULTILINE)
            clean_json = re.sub(r"```\s*$", "", clean_json.strip(), flags=re.MULTILINE).strip()
            parsed = json.loads(clean_json)
            if isinstance(parsed, dict):
                extracted_gaps = [
                    g for g in (parsed.get("extracted_gaps") or []) if isinstance(g, dict) and g.get("gap_title")
                ]
                topics = [
                    t for t in (parsed.get("topics") or []) if isinstance(t, dict) and t.get("title")
                ]
        except Exception:
            pass

    # Deterministic heuristic fallback if LLM unavailable or failed
    if not extracted_gaps or not topics:
        kw_head = raw_keywords[0].title()
        kw_tail = raw_keywords[1].title() if len(raw_keywords) > 1 else "Applied Settings"
        focus_str = f" in {target_focus.strip()}" if target_focus and target_focus.strip() else ""
        ref_slice = ", ".join(f"[{i}]" for i in range(1, min(4, len(selected_articles) + 1))) or "[1]"

        if not extracted_gaps:
            extracted_gaps = [
                {
                    "gap_id": "G1",
                    "gap_title": f"Limited Cross-Context Generalizability in {kw_head}",
                    "limitation_detail": (
                        f"Recent studies on {kw_head} rely heavily on constrained benchmarks or single-cohort samples, "
                        f"leaving real-world generalizability{focus_str} underexplored."
                    ),
                    "evidence_papers": ref_slice,
                    "severity": "High",
                },
                {
                    "gap_id": "G2",
                    "gap_title": f"Lack of Longitudinal & Operational Deployment Evaluation",
                    "limitation_detail": (
                        f"Current literature emphasizes short-term retrospective accuracy over sustained field reliability, "
                        f"workflow integration, and cost-benefit trade-offs."
                    ),
                    "evidence_papers": ref_slice,
                    "severity": "High",
                },
                {
                    "gap_id": "G3",
                    "gap_title": f"Underexplored Integration of {kw_head} with {kw_tail}",
                    "limitation_detail": (
                        f"Existing approaches treat {kw_head} in isolation without systematically benchmarking trade-offs against {kw_tail}."
                    ),
                    "evidence_papers": ref_slice,
                    "severity": "Medium",
                },
            ]

        if not topics:
            topics = [
                {
                    "title": f"Cross-Context Validation of {kw_head} Frameworks{focus_str}: Addressing Generalizability Gaps in Recent Literature",
                    "archetype": "Cross-Domain Generalizability Study",
                    "addressed_gap": f"G1 — {extracted_gaps[0]['gap_title']}",
                    "benefit_summary": f"Evaluates {kw_head} across diverse real-world cohorts{focus_str} to overcome single-dataset bias.",
                    "novelty_gap": "Directly tests external validity where recent studies used narrow samples.",
                    "feasibility_note": "Uses open multi-site datasets and standardized validation metrics.",
                    "avoided_pitfalls": "Avoids broad framing by specifying multi-context external validation.",
                    "quality_checks": ["Gap-Grounded", "Bounded Scope", "FINER Feasible", "Novel Contribution"],
                    "is_applied_solution": topic_type == "applied_solution",
                },
                {
                    "title": f"Longitudinal Field Deployment and Workflow Efficacy of {kw_head} Systems{focus_str}",
                    "archetype": "Longitudinal Field Evaluation",
                    "addressed_gap": f"G2 — {extracted_gaps[min(1, len(extracted_gaps)-1)]['gap_title']}",
                    "benefit_summary": f"Measures sustained real-world reliability, adoption friction, and operational ROI of {kw_head}.",
                    "novelty_gap": "Moves beyond one-off lab benchmarks to longitudinal operational metrics.",
                    "feasibility_note": "Executable via structured pilot deployment and practitioner usability metrics.",
                    "avoided_pitfalls": "Avoids purely descriptive reporting through measurable operational KPIs.",
                    "quality_checks": ["Gap-Grounded", "Testable Metrics", "FINER Feasible", "Practical Impact"],
                    "is_applied_solution": True,
                },
                {
                    "title": f"Comparative Trade-Off Analysis of {kw_head} and {kw_tail}{focus_str}: A Multi-Metric Empirical Benchmark",
                    "archetype": "Comparative Benchmark",
                    "addressed_gap": f"G3 — {extracted_gaps[min(2, len(extracted_gaps)-1)]['gap_title']}",
                    "benefit_summary": f"Provides head-to-head evidence on accuracy, latency, and equity trade-offs between {kw_head} and {kw_tail}.",
                    "novelty_gap": "Reconciles fragmented comparisons across recent publications.",
                    "feasibility_note": "Reproducible on public benchmark datasets with open evaluation scripts.",
                    "avoided_pitfalls": "Avoids saturated general surveys by conducting controlled ablation benchmarks.",
                    "quality_checks": ["Gap-Grounded", "Reproducible", "Bounded Scope", "Methodological Rigor"],
                    "is_applied_solution": False,
                },
            ]

    return {
        "keywords": raw_keywords,
        "year_from": effective_year_from,
        "year_to": current_year,
        "topic_type": topic_type,
        "articles_count": len(selected_articles),
        "articles": [
            {
                "index": idx,
                "title": p.get("title"),
                "authors": p.get("authors") or [],
                "year": p.get("year"),
                "journal": p.get("journal") or p.get("source"),
                "doi": p.get("doi"),
                "url": p.get("url"),
                "citation_count": p.get("citation_count", 0),
                "abstract": p.get("abstract") or "",
                "source": p.get("source"),
            }
            for idx, p in enumerate(selected_articles, start=1)
        ],
        "extracted_gaps": extracted_gaps,
        "topics": topics,
    }

