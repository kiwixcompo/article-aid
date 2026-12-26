"""
services/research_service.py — Deep academic paper discovery and reference verification.

Queries open scholarly APIs:
  - OpenAlex (https://api.openalex.org) — 250M+ scholarly works, full metadata + OA links
  - Semantic Scholar (https://api.semanticscholar.org) — citation counts, TLDRs, landing pages
  - arXiv (http://export.arxiv.org) — STEM / CS / AI preprints & direct PDF access
"""

from __future__ import annotations

import math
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
    limit: int = 25,
    start: int = 0,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Search arXiv Atom feed for STEM/CS papers.
    Supports pagination via `start` and strict year range filtering (`year_from`, `year_to`).
    """
    clean_query = re.sub(r"[^\w\s]", " ", query).strip()
    terms = [w for w in clean_query.split() if len(w) > 1][:6]
    search_expr = " AND ".join(f"all:{t}" for t in terms) if terms else f"all:{clean_query}"
    if year_from is not None or year_to is not None:
        yf = year_from if year_from is not None else 1991
        yt = year_to if year_to is not None else 2100
        search_expr = f"({search_expr}) AND submittedDate:[{yf}01010000 TO {yt}12312359]"
    url = "https://export.arxiv.org/api/query"
    params = {
        "search_query": search_expr,
        "max_results": limit,
        "start": max(0, start),
        "sortBy": "relevance",
    }
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as client:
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

_ACADEMIC_STOPWORDS = {
    "with", "from", "that", "this", "using", "based", "study", "studies", "analysis",
    "review", "approach", "approaches", "system", "systems", "framework", "frameworks",
    "toward", "towards", "impact", "effect", "effects", "design", "novel", "improving",
    "enhancing", "evaluating", "evaluation", "assessment", "role", "among", "between",
    "through", "within", "across", "during", "evidence", "empirical", "practical",
    "method", "methods", "methodology", "model", "models", "application", "applications",
    "driven", "enabled", "powered", "assisted", "aided", "research", "paper", "papers",
    "article", "articles", "approach", "approaches",
}

# Small words that carry no topic meaning in a title.
_FILLER_WORDS = {
    "the", "and", "for", "are", "was", "were", "has", "have", "had", "its", "their",
    "our", "you", "all", "can", "may", "could", "might", "will", "would", "should",
    "but", "not", "how", "what", "when", "where", "which", "who", "why", "does",
    "did", "do", "into", "onto", "over", "under", "about", "after", "before", "more",
    "most", "some", "such", "than", "then", "these", "those", "also", "only", "very",
    "upon", "among", "via", "per", "use", "used", "uses", "one", "two", "three",
    "new", "high", "low", "based", "toward", "towards",
}

# Short acronyms that must be kept even though they are only 2-3 characters long.
_SHORT_ACRONYMS = {
    "ai", "ml", "dl", "nlp", "llm", "llms", "iot", "ehr", "emr", "gis", "uav",
    "vr", "ar", "5g", "6g",
}

_SYNONYM_GROUPS = [
    {"ai", "artificial intelligence", "intelligent"},
    {"ml", "machine learning"},
    {"dl", "deep learning", "neural"},
    {"llm", "llms", "large language model", "large language models", "generative"},
    {"nlp", "natural language processing", "text mining"},
    {"telemedicine", "telehealth", "mhealth", "mobile health", "ehealth"},
    {"ehr", "electronic health record", "electronic health records", "emr"},
    {"iot", "internet of things", "sensor network"},
    {"privacy", "private", "confidentiality", "anonymization", "differential privacy"},
    {"rural", "underserved", "remote", "low-resource", "resource-constrained"},
    {"clinic", "clinics", "clinical", "hospital", "healthcare", "medical", "primary care"},
    {"diagnos", "diagnosis", "diagnostic", "diagnostics", "screening", "detection"},
    {"federated", "decentralized", "distributed learning"},
    {"cybersecurity", "security", "intrusion", "vulnerability"},
    {"climate", "environmental", "sustainability", "sustainable", "carbon"},
    {"education", "pedagogy", "teaching", "academic", "student", "students"},
]


def _stem_token(word: str) -> str:
    """Lightweight suffix stripper for academic English terms (min length 4)."""
    w = re.sub(r"[^a-z0-9]", "", word.lower())
    if len(w) <= 4:
        return w
    for suffix in (
        "izations", "ization", "ations", "ation", "ities", "ity", "ments", "ment",
        "iness", "ness", "ings", "ing", "ally", "ical", "ics", "ies", "ied", "ers",
        "ed", "es", "s",
    ):
        if w.endswith(suffix) and len(w) - len(suffix) >= 4:
            return w[: -len(suffix)]
    return w


def _meaningful_topic_words(topic_text: str) -> list[str]:
    """Keep the words that name the topic. Drop filler, stopwords and 1-letter noise."""
    lower = (topic_text or "").lower()
    raw_words = re.findall(r"[a-z0-9]+", lower)
    meaningful = [
        w for w in raw_words
        if w not in _ACADEMIC_STOPWORDS
        and w not in _FILLER_WORDS
        and (len(w) >= 3 or w in _SHORT_ACRONYMS)
    ]
    if not meaningful:
        meaningful = [w for w in raw_words if len(w) >= 2]
    if not meaningful:
        meaningful = raw_words
    return meaningful


def _term_parts(term: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (term or "").lower()) if t]


def _norm_phrase(text: str) -> str:
    return " ".join(_term_parts(text))


def _synonym_term_hits(word: str, stem: str, term: str, topic_norm: str) -> bool:
    """
    A synonym matches when it is the word itself, or when the whole synonym phrase
    appears in the topic. A single word of a multi-word phrase (e.g. "learning" or
    "health") must not pull in the whole synonym group.
    """
    parts = _term_parts(term)
    if not parts:
        return False
    if len(parts) == 1:
        return parts[0] == word or _stem_token(parts[0]) == stem
    return word in parts and " ".join(parts) in topic_norm


def _expand_topic_terms(topic_text: str) -> tuple[set[str], set[str], list[str]]:
    """
    Extract core tokens, stemmed tokens, and synonym/acronym expansions from a title/query.
    Returns (core_stems, expanded_terms, raw_phrases).
    """
    topic_norm = _norm_phrase(topic_text)
    meaningful = _meaningful_topic_words(topic_text)
    meaningful_set = set(meaningful)

    core_stems = {
        _stem_token(w) for w in meaningful
        if len(_stem_token(w)) >= 3 or w in _SHORT_ACRONYMS
    }
    expanded_terms: set[str] = set(meaningful) | set(core_stems)

    for group in _SYNONYM_GROUPS:
        group_hit = False
        for term in group:
            if _synonym_term_hits("", "", term, topic_norm) or (
                len(_term_parts(term)) == 1
                and (term in meaningful_set or _stem_token(term) in core_stems)
            ):
                group_hit = True
                break
        if group_hit:
            for term in group:
                expanded_terms.add(term)
                if " " not in term:
                    expanded_terms.add(_stem_token(term))

    return core_stems, expanded_terms, meaningful


def _build_topic_concepts(topic_text: str) -> list[dict[str, Any]]:
    """
    Turn a title or query into the core concepts the research is about.
    Each concept holds its stems, synonym stems, and synonym phrases.
    Concepts that share a synonym (e.g. "AI" and "Artificial Intelligence") are merged.
    """
    topic_norm = _norm_phrase(topic_text)
    words = _meaningful_topic_words(topic_text)
    concepts: list[dict[str, Any]] = []
    for word in words:
        stem = _stem_token(word)
        if len(stem) < 2:
            continue
        if len(stem) < 3 and word not in _SHORT_ACRONYMS:
            continue
        stems = {stem}
        phrases: set[str] = set()
        for group in _SYNONYM_GROUPS:
            if not any(
                _synonym_term_hits(word, stem, term, topic_norm) for term in group
            ):
                continue
            for term in group:
                if " " in term or "-" in term:
                    phrases.add(_norm_phrase(term))
                else:
                    stems.add(_stem_token(term))
        merged = False
        for concept in concepts:
            if concept["stems"] & stems:
                concept["stems"] |= stems
                concept["phrases"] |= phrases
                merged = True
                break
        if not merged:
            concepts.append({"core": word, "stems": stems, "phrases": phrases})
    return concepts


def _concept_hit(
    concept: dict[str, Any],
    text_lower: str,
    words: set[str],
    stems: set[str],
) -> bool:
    """Check one concept against a text. Accepts word variants and synonym phrases."""
    for phrase in concept["phrases"]:
        if phrase and phrase in text_lower:
            return True
    for stem in concept["stems"]:
        if stem in stems or stem in words:
            return True
        if len(stem) < 4:
            continue
        # Variant forms: diabetes/diabetic, detect/detection, farmer/farmers.
        for other in stems:
            if len(other) >= 4 and (other.startswith(stem) or stem.startswith(other)):
                return True
    return False


def _topic_match_details(paper: dict[str, Any], topic_text: str) -> tuple[int, int, int]:
    """
    Score a paper against the core concepts of the research topic.
    Returns (score, matched_concepts, total_concepts). Title hits weigh more.
    """
    concepts = _build_topic_concepts(topic_text)
    if not concepts:
        return 1, 1, 1

    title_lower = _norm_phrase(paper.get("title") or "")
    abstract_lower = _norm_phrase(paper.get("abstract") or "")
    title_words = set(re.findall(r"[a-z0-9]{2,}", title_lower))
    abs_words = set(re.findall(r"[a-z0-9]{2,}", abstract_lower))
    title_stems = {_stem_token(w) for w in title_words}
    abs_stems = {_stem_token(w) for w in abs_words}

    score = 0
    matched = 0
    for concept in concepts:
        title_hit = _concept_hit(concept, title_lower, title_words, title_stems)
        abstract_hit = _concept_hit(concept, abstract_lower, abs_words, abs_stems)
        if title_hit:
            score += 3
            matched += 1
            if abstract_hit:
                score += 1
        elif abstract_hit:
            score += 1
            matched += 1
    return score, matched, len(concepts)


def _is_topic_match(matched: int, total: int) -> bool:
    """
    A paper must cover at least half of the core research concepts, and at least two
    when the topic has two or more concepts. One shared word is not enough.
    """
    if total <= 0:
        return False
    if total == 1:
        return matched >= 1
    required = max(2, math.ceil(total * 0.5))
    return matched >= required


def _topic_relevance_score(paper: dict[str, Any], topic_text: str) -> int:
    """
    Measure weighted lexical + stem + synonym overlap between a paper's title/abstract
    and the target topic so relevant papers with variant phrasing are never missed.
    """
    score, _, _ = _topic_match_details(paper, topic_text)
    return score


def _extract_title_query_terms(title: str, page: int = 1) -> str:
    """Build a crisp, domain-dense search query from an article title without filler noise."""
    words = _meaningful_topic_words(title)
    selected: list[str] = []
    seen_stems: set[str] = set()
    for word in words:
        stem = _stem_token(word)
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        selected.append(word)
        if len(selected) >= 8:
            break
    if selected:
        return " ".join(selected)
    clean_title = re.sub(r"[:\-\–\—\(\)\[\]\?\"']", " ", title).strip()
    return clean_title


def discover_publication_counts(
    title: str,
    query: Optional[str] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> dict[str, Any]:
    """
    Count how many articles/publications exist across OpenAlex, Semantic Scholar, and arXiv
    for the given title/query and optional year range, before retrieving them.
    """
    from concurrent.futures import ThreadPoolExecutor

    if query and query.strip():
        search_query = query.strip()
    else:
        search_query = _extract_title_query_terms(title)

    topic_basis = search_query if (query and query.strip()) else title

    # Raw database totals count every weak keyword hit (often thousands of unrelated
    # papers). Instead, screen the top results from each source and count only the
    # publications that pass the relevance check for this research.
    oa_scan, s2_scan, ax_scan = 100, 100, 50

    def _count_relevant(fetch) -> int:
        try:
            papers = fetch()
        except Exception:
            return 0
        relevant = 0
        for paper in papers or []:
            if not isinstance(paper, dict) or "error" in paper or not paper.get("title"):
                continue
            _, matched, total = _topic_match_details(paper, topic_basis)
            if _is_topic_match(matched, total):
                relevant += 1
        return relevant

    def _count_openalex() -> int:
        return _count_relevant(
            lambda: search_openalex(
                search_query, limit=oa_scan, page=1, year_from=year_from, year_to=year_to
            )
        )

    def _count_semantic_scholar() -> int:
        return _count_relevant(
            lambda: search_semantic_scholar(
                search_query, limit=s2_scan, offset=0, year_from=year_from, year_to=year_to
            )
        )

    def _count_arxiv() -> int:
        return _count_relevant(
            lambda: search_arxiv(
                search_query, limit=ax_scan, start=0, year_from=year_from, year_to=year_to
            )
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_oa = pool.submit(_count_openalex)
        f_s2 = pool.submit(_count_semantic_scholar)
        f_ax = pool.submit(_count_arxiv)
        oa_count = f_oa.result()
        s2_count = f_s2.result()
        ax_count = f_ax.result()

    total_found = oa_count + s2_count + ax_count
    has_year_range = year_from is not None or year_to is not None

    return {
        "search_query": search_query,
        "year_from": year_from,
        "year_to": year_to,
        "has_year_range": has_year_range,
        "screened": True,
        "scanned": {"openalex": oa_scan, "semantic_scholar": s2_scan, "arxiv": ax_scan},
        "counts": {
            "openalex": oa_count,
            "semantic_scholar": s2_count,
            "arxiv": ax_count,
            "total_found": total_found,
        },
    }


def auto_research_topic_detailed(
    title: str,
    limit: int = 25,
    page: int = 1,
    query: Optional[str] = None,
    exclude_dois: Optional[set[str]] = None,
    exclude_titles: Optional[set[str]] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    fetch_all: bool = False,
    max_pages: int = 12,
) -> dict[str, Any]:
    """
    Autonomous research engine for literature discovery with full pagination metadata:
    1. Formulates domain search queries from the title or custom user query.
    2. Queries OpenAlex, Semantic Scholar, and arXiv using strict year range filters.
    3. When `fetch_all=True` (for a specified year range), iterates through pages using large
       page sizes until all verifiable matching publications are collected or `max_pages` per call
       is reached, returning `sources_exhausted` and `next_page` for seamless continuation.
    4. Deduplicates against saved references and returns verified period-filtered papers.
    """
    seen_dois = set(exclude_dois or set())
    seen_titles = set(exclude_titles or set())

    if query and query.strip():
        search_query = query.strip()
        topic_basis = search_query
    else:
        search_query = _extract_title_query_terms(title, page=page)
        topic_basis = title

    unique_new_papers: list[dict[str, Any]] = []

    current_page = max(1, page)
    pages_scanned = 0

    if fetch_all:
        page_size = 100
        arxiv_page_size = 50
        effective_limit = max(limit, 500)
        max_attempts = max(1, max_pages)
    else:
        effective_limit = max(15, limit)
        page_size = min(100, max(25, effective_limit))
        arxiv_page_size = min(50, max(15, effective_limit))
        max_attempts = max(5, (effective_limit // 20) + 2)

    oa_done = False
    s2_done = False
    ax_done = False
    stale_pages = 0

    while len(unique_new_papers) < effective_limit and pages_scanned < max_attempts:
        if oa_done and s2_done and ax_done:
            break

        pages_scanned += 1
        collected: list[dict[str, Any]] = []

        if not oa_done:
            alex_results = search_openalex(
                search_query, limit=page_size, page=current_page, year_from=year_from, year_to=year_to
            )
            valid_oa = [p for p in alex_results if "error" not in p and p.get("title")]
            if not valid_oa or len(valid_oa) < page_size:
                oa_done = True
            collected.extend(valid_oa)

        if not s2_done:
            s2_offset = (current_page - 1) * page_size
            # Semantic Scholar search endpoint caps offset + limit around 1000
            if s2_offset >= 1000:
                s2_done = True
            else:
                s2_results = search_semantic_scholar(
                    search_query, limit=page_size, offset=s2_offset, year_from=year_from, year_to=year_to
                )
                valid_s2 = [p for p in s2_results if "error" not in p and p.get("title")]
                if not valid_s2 or len(valid_s2) < page_size:
                    s2_done = True
                collected.extend(valid_s2)

        if not ax_done:
            arxiv_offset = (current_page - 1) * arxiv_page_size
            arxiv_results = search_arxiv(
                search_query, limit=arxiv_page_size, start=arxiv_offset, year_from=year_from, year_to=year_to
            )
            valid_ax = [p for p in arxiv_results if "error" not in p and p.get("title")]
            if not valid_ax or len(valid_ax) < arxiv_page_size:
                ax_done = True
            collected.extend(valid_ax)

        if not collected:
            oa_done = s2_done = ax_done = True
            break

        added_this_page = 0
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

            rel_score, matched_concepts, total_concepts = _topic_match_details(paper, topic_basis)
            if not _is_topic_match(matched_concepts, total_concepts):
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
            added_this_page += 1
            if not fetch_all and len(unique_new_papers) >= effective_limit:
                break

        current_page += 1

        # Stop when pages keep adding nothing relevant (or the APIs repeat themselves)
        if added_this_page == 0:
            stale_pages += 1
        else:
            stale_pages = 0
        if (fetch_all and stale_pages >= 3) or (not fetch_all and stale_pages >= 2 and pages_scanned >= 2):
            oa_done = s2_done = ax_done = True
            break

    unique_new_papers.sort(
        key=lambda x: (x.get("relevance_overlap", 0), x.get("citation_count", 0), x.get("year") or 0),
        reverse=True,
    )
    final_papers = unique_new_papers if fetch_all else unique_new_papers[:effective_limit]
    sources_exhausted = oa_done and s2_done and ax_done

    return {
        "search_query": search_query,
        "papers": final_papers,
        "sources_exhausted": sources_exhausted,
        "next_page": current_page,
        "pages_scanned": pages_scanned,
    }


def auto_research_topic(
    title: str,
    limit: int = 25,
    page: int = 1,
    query: Optional[str] = None,
    exclude_dois: Optional[set[str]] = None,
    exclude_titles: Optional[set[str]] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Backwards-compatible wrapper returning the discovered paper list."""
    return auto_research_topic_detailed(
        title=title,
        limit=limit,
        page=page,
        query=query,
        exclude_dois=exclude_dois,
        exclude_titles=exclude_titles,
        year_from=year_from,
        year_to=year_to,
        fetch_all=False,
    )["papers"]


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
    "system_development": {
        "label": "Developing Systems & Technology Solutions",
        "guidance": (
            "Focus on developing concrete software, hardware, or platform systems that solve a specific problem "
            "for a target community or domain. Include system architecture, implementation details, and evaluation "
            "of the system's real-world impact and usability."
        ),
        "archetypes": [
            "System Design & Architecture",
            "Software Tool Deployment",
            "Open-Source Framework",
            "Field Deployment & Validation",
            "User-Centric System Implementation"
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

    if topic_type == "system_development":
        return [
            {
                "title": f"Development of an AI-Driven {kw_head} System{focus_str}: Architecture, Implementation, and Impact Assessment",
                "archetype": "System Development",
                "benefit_summary": f"Designs, builds, and evaluates an applied {kw_head} system that solves {kw_tail} problems for target beneficiaries{focus_str}.",
                "is_applied_solution": True,
            },
            {
                "title": f"A {kw_head} System for {kw_tail} in {focus_str}: Design, Deployment, and Real-World Validation",
                "archetype": "System Development",
                "benefit_summary": f"Develops a concrete {kw_head} system targeting {kw_tail} needs{focus_str}, with deployment and validation.",
                "is_applied_solution": True,
            },
            {
                "title": f"Engineering a Practical {kw_head} Platform{focus_str}: Implementation, Performance Evaluation, and Community Benefit",
                "archetype": "System Development",
                "benefit_summary": f"Builds a practical {kw_head} platform that addresses {kw_tail} needs{focus_str} and demonstrates measurable community benefit.",
                "is_applied_solution": True,
            },
            {
                "title": f"Building a Scalable {kw_head} Solution{focus_str}: System Architecture, Deployment, and Impact Analysis",
                "archetype": "System Development",
                "benefit_summary": f"Designs a scalable {kw_head} solution with system architecture, deployment, and measurable impact{focus_str}.",
                "is_applied_solution": True,
            },
            {
                "title": f"Designing and Validating an Applied {kw_head} System{focus_str}: Implementation, User Evaluation, and Operational Impact",
                "archetype": "System Development",
                "benefit_summary": f"Creates an applied {kw_head} system with implementation, user evaluation, and operational impact metrics{focus_str}.",
                "is_applied_solution": True,
            },
        ]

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


def _compute_lexical_anchor(ref: dict[str, Any], topic_title: str) -> dict[str, Any]:
    """
    Compute recall-safe multi-field lexical/stem/synonym overlap between a reference and the project title.
    Returns {lexical_score, title_hits, abstract_hits, journal_hits, matched_terms, has_abstract}.
    """
    core_stems, expanded_terms, _ = _expand_topic_terms(topic_title)
    ref_title = (ref.get("title") or ref.get("raw_text") or "").lower()
    ref_abstract = (ref.get("abstract") or "").lower()
    ref_journal = (ref.get("journal") or "").lower()

    title_stems = {_stem_token(w) for w in re.findall(r"[a-z0-9]{2,}", ref_title)}
    abs_stems = {_stem_token(w) for w in re.findall(r"[a-z0-9]{2,}", ref_abstract)}
    jrn_stems = {_stem_token(w) for w in re.findall(r"[a-z0-9]{2,}", ref_journal)}

    matched_terms: list[str] = []
    title_hits = 0
    abstract_hits = 0
    journal_hits = 0

    # Evaluate direct meaningful terms + synonym groups cleanly
    matched_stems: set[str] = set()
    for term in sorted(expanded_terms):
        if " " in term:
            if term in ref_title:
                title_hits += 1
                matched_terms.append(term)
            elif term in ref_abstract:
                abstract_hits += 1
                matched_terms.append(term)
            elif term in ref_journal:
                journal_hits += 1
                matched_terms.append(term)
        else:
            st = _stem_token(term)
            if st in matched_stems:
                continue
            if st in title_stems or term in title_stems:
                title_hits += 1
                matched_stems.add(st)
                matched_terms.append(term)
            elif st in abs_stems or term in abs_stems:
                abstract_hits += 1
                matched_stems.add(st)
                matched_terms.append(term)
            elif st in jrn_stems or term in jrn_stems:
                journal_hits += 1
                matched_stems.add(st)
                matched_terms.append(term)

    denom = max(1, min(len(core_stems), 6))
    weighted = (title_hits * 2.5) + (abstract_hits * 1.2) + (journal_hits * 0.8)
    raw_pct = int(min(100, round((weighted / (denom * 2.0)) * 100)))

    return {
        "lexical_score": raw_pct,
        "title_hits": title_hits,
        "abstract_hits": abstract_hits,
        "journal_hits": journal_hits,
        "matched_terms": matched_terms[:6],
        "has_abstract": len(ref_abstract.strip()) > 30,
    }


def analyze_references_relevance(
    project_title: str,
    references: list[dict[str, Any]],
    strictness: str = "recall_first",
    provider_name: str = "groq",
    model_name: str = "openai/gpt-oss-120b",
    progress_callback: Any = None,
) -> dict[str, Any]:
    """
    Two-stage hybrid AI + lexical relevance cleaner for sourced references:
    1. Evaluates semantic, methodological, theoretical, dataset, and domain relevance
       against `project_title` in LLM batches so synonyms/foundational papers are NEVER missed.
    2. Applies recall-safe guardrails (protecting already-cited references, sparse-abstract
       partial matches, and high-citation foundational works) and falls back cleanly to
       stem+synonym scoring if the LLM is unavailable.
    3. Classifies each reference into 'relevant', 'supporting', or 'irrelevant' with
       clear explanations and a recommended action ('keep', 'review', or 'remove').
    """
    import json
    from services.llm_service import PROVIDER_REGISTRY

    def _emit(event: dict[str, Any]) -> None:
        if progress_callback is None:
            return
        try:
            progress_callback(event)
        except Exception:
            pass

    clean_title = (project_title or "").strip()
    if not references:
        return {
            "project_title": clean_title,
            "strictness": strictness,
            "total_count": 0,
            "summary": {
                "relevant_count": 0,
                "supporting_count": 0,
                "irrelevant_count": 0,
                "cited_protected_count": 0,
                "recommended_remove_count": 0,
            },
            "results": [],
        }

    # Pre-compute lexical/stem/synonym anchors for every reference
    anchors: dict[int, dict[str, Any]] = {}
    for ref in references:
        anchors[ref["id"]] = _compute_lexical_anchor(ref, clean_title)

    _emit({
        "type": "stage",
        "key": "anchors",
        "label": "Mapping concept anchors",
        "detail": f"Matched title words, stems, and synonyms across {len(references)} reference(s).",
    })

    # Batch LLM semantic evaluation (15 refs per batch)
    llm_evaluations: dict[int, dict[str, Any]] = {}
    provider_cls = PROVIDER_REGISTRY.get(provider_name) or PROVIDER_REGISTRY.get("groq")
    provider = None
    if provider_cls is not None:
        try:
            provider = provider_cls()
        except Exception:
            provider = None

    batch_size = 20
    total_batches = (len(references) + batch_size - 1) // batch_size
    if provider is not None and clean_title:
        _emit({
            "type": "stage",
            "key": "llm",
            "label": "AI semantic review",
            "detail": f"Reviewing {len(references)} reference(s) with {provider_name} ({model_name}) in {total_batches} parallel batch(es).",
        })
    else:
        _emit({
            "type": "stage",
            "key": "llm",
            "label": "AI semantic review",
            "detail": "AI provider or article title is not available. Using deterministic keyword scoring instead.",
        })

    def _parse_score(value: Any) -> int:
        if isinstance(value, (int, float)):
            return max(0, min(100, int(value)))
        m = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
        return max(0, min(100, int(float(m.group(0))))) if m else 50

    def _parse_items(raw: Any) -> list[dict[str, Any]]:
        if not isinstance(raw, str) or not raw.strip():
            return []
        text = raw.strip()
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"```\s*$", "", text, flags=re.MULTILINE).strip()
        candidates: list[str] = []
        start, end = text.find("["), text.rfind("]")
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
        for cand in candidates:
            try:
                parsed = json.loads(cand)
            except Exception:
                continue
            if isinstance(parsed, dict):
                for key in ("results", "evaluations", "references", "items"):
                    if isinstance(parsed.get(key), list):
                        parsed = parsed[key]
                        break
            if isinstance(parsed, list):
                items = [it for it in parsed if isinstance(it, dict) and it.get("id") is not None]
                if items:
                    return items
        # Last resort: recover individual JSON objects from noisy prose
        recovered = []
        for obj_text in re.findall(r"\{[^{}]*\}", text):
            try:
                obj = json.loads(obj_text)
            except Exception:
                continue
            if isinstance(obj, dict) and obj.get("id") is not None:
                recovered.append(obj)
        return recovered

    def _build_prompt(batch: list[dict[str, Any]], compact: bool = False) -> str:
        abs_limit = 180 if compact else 300
        ref_lines = []
        for r in batch:
            abs_snippet = re.sub(r"\s+", " ", (r.get("abstract") or "").strip())
            if len(abs_snippet) > abs_limit:
                abs_snippet = abs_snippet[:abs_limit] + "..."
            title = (r.get("title") or r.get("raw_text") or "Untitled") or "Untitled"
            title = re.sub(r"\s+", " ", title)[:160]
            journal = (r.get("journal") or "N/A")[:60]
            ref_lines.append(
                f"ID={r['id']} | Title: {title} | Year: {r.get('year') or 'n.d.'} | "
                f"Journal: {journal} | Citations: {r.get('citation_count', 0)}\n"
                f"Abstract: {abs_snippet or 'N/A (no abstract metadata stored)'}"
            )
        refs_block = "\n\n".join(ref_lines)
        rule = (
            "Return a JSON array only. One object for every ID with keys: "
            "\"id\" (integer), \"relevance_score\" (0-100), "
            "\"verdict\" (relevant|supporting|irrelevant), "
            "\"reason\" (one short sentence), \"matched_concepts\" (1-3 short tags, or [] if irrelevant)."
        )
        if compact:
            rule += " Score every ID. Be fast and concise."
        return (
            f"Target article title: \"{clean_title}\"\n\n"
            "You are a strict but recall-first academic peer reviewer. Mark a reference relevant (70-100) "
            "if it covers the exact topic, synonyms, acronyms, core methods, datasets, benchmarks, theory, "
            "or domain context needed by the title. Mark it supporting (45-69) if the link is plausible but "
            "indirect, or if the abstract is missing and the title fits the domain. Mark it irrelevant (0-44) "
            "only if it clearly belongs to an unrelated field, is a homonym collision, or has no credible link.\n\n"
            f"References:\n{refs_block}\n\n{rule}"
        )

    def _evaluate_batch(
        batch_no: int, batch: list[dict[str, Any]], compact: bool = False
    ) -> dict[int, dict[str, Any]]:
        batch_ids = {int(r["id"]) for r in batch}
        if not compact:
            preview_titles = ", ".join(
                f"\"{((r.get('title') or r.get('raw_text') or 'Untitled') or 'Untitled')[:55]}\""
                for r in batch[:3]
            )
            _emit({
                "type": "thinking",
                "text": (
                    f"Batch {batch_no}/{total_batches}: sending {len(batch)} reference(s) to the AI to score "
                    f"relevance to the title. Checking synonyms, methods, datasets, and domain fit. "
                    f"Includes: {preview_titles}{' ...' if len(batch) > 3 else ''}"
                ),
            })
        scored: dict[int, dict[str, Any]] = {}
        try:
            batch_provider = provider
            try:
                if provider_cls is not None:
                    batch_provider = provider_cls()
            except Exception:
                batch_provider = provider
            raw = batch_provider.generate(
                prompt=_build_prompt(batch, compact=compact),
                model=model_name,
                stream=False,
                temperature=0.0,
                max_tokens=min(4096, 300 + 100 * len(batch)),
                system="You score academic references for relevance to a title. Output valid JSON only.",
            )
            for item in _parse_items(raw):
                try:
                    rid = int(item.get("id"))
                except (ValueError, TypeError):
                    continue
                if rid not in batch_ids:
                    continue
                clean_item = dict(item)
                clean_item["relevance_score"] = _parse_score(item.get("relevance_score"))
                scored[rid] = clean_item
            if compact:
                _emit({
                    "type": "thinking",
                    "text": f"Recovery pass: AI scored {len(scored)} missing reference(s).",
                })
            elif scored:
                highlights = "; ".join(
                    f"ID {rid} -> {str(it.get('verdict') or 'unknown')} ({it.get('relevance_score', '?')}%)"
                    for rid, it in list(scored.items())[:4]
                )
                _emit({
                    "type": "thinking",
                    "text": (
                        f"Batch {batch_no}/{total_batches}: AI returned {len(scored)} score(s). "
                        f"{highlights}{' ...' if len(scored) > 4 else ''}"
                    ),
                })
            else:
                _emit({
                    "type": "thinking",
                    "text": f"Batch {batch_no}/{total_batches}: AI response had no usable scores. Falling back to keyword scoring for these references.",
                })
        except Exception as exc:
            if not compact:
                _emit({
                    "type": "thinking",
                    "text": (
                        f"Batch {batch_no}/{total_batches}: AI review failed ({type(exc).__name__}). "
                        "Using deterministic keyword scoring for these references."
                    ),
                })
        return scored

    if provider is not None and clean_title:
        from concurrent.futures import ThreadPoolExecutor

        batches = [
            (i // batch_size + 1, references[i : i + batch_size])
            for i in range(0, len(references), batch_size)
        ]
        batch_succeeded = 0
        if len(batches) <= 1:
            for batch_no, batch in batches:
                scored = _evaluate_batch(batch_no, batch)
                if scored:
                    batch_succeeded += 1
                    llm_evaluations.update(scored)
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(batches)), thread_name_prefix="ref-cleaner") as pool:
                for scored in pool.map(
                    lambda pair: _evaluate_batch(pair[0], pair[1]), batches
                ):
                    if scored:
                        batch_succeeded += 1
                        llm_evaluations.update(scored)

        # One compact recovery pass for references the AI did not score
        if batch_succeeded:
            missing = [r for r in references if r["id"] not in llm_evaluations]
            if missing:
                _emit({
                    "type": "thinking",
                    "text": f"Recovery pass: asking the AI to score {len(missing)} reference(s) missing from the first pass.",
                })
                retry_batches = [
                    missing[i : i + batch_size]
                    for i in range(0, len(missing), batch_size)
                ]
                if len(retry_batches) == 1:
                    llm_evaluations.update(_evaluate_batch(1, retry_batches[0], compact=True))
                else:
                    with ThreadPoolExecutor(max_workers=min(3, len(retry_batches)), thread_name_prefix="ref-cleaner-retry") as pool:
                        for scored in pool.map(
                            lambda b: _evaluate_batch(1, b, compact=True), retry_batches
                        ):
                            llm_evaluations.update(scored)

    # Reconcile LLM + Lexical Anchors + Recall-Safe Guardrails
    _emit({
        "type": "stage",
        "key": "guardrails",
        "label": "Applying recall-safe decisions",
        "detail": "Checking cited references, sparse abstracts, and high-citation foundational papers before any removal.",
    })

    results: list[dict[str, Any]] = []
    decision_notes_emitted = 0
    relevant_count = 0
    supporting_count = 0
    irrelevant_count = 0
    cited_protected_count = 0
    recommended_remove_count = 0

    for ref in references:
        rid = ref["id"]
        anchor = anchors[rid]
        llm_item = llm_evaluations.get(rid)
        is_cited = bool(ref.get("is_cited_in_manuscript"))
        cit_count = int(ref.get("citation_count") or 0)

        if llm_item:
            try:
                score = max(0, min(100, int(llm_item.get("relevance_score", 50))))
            except (ValueError, TypeError):
                score = 50
            verdict = str(llm_item.get("verdict", "")).lower().strip()
            reason = str(llm_item.get("reason", "")).strip()
            matched_concepts = [
                str(c).strip() for c in (llm_item.get("matched_concepts") or []) if str(c).strip()
            ]
            evaluation_source = "llm_hybrid"

            # Recall-safe guardrails so important references are never lost
            if not anchor["has_abstract"] and (anchor["title_hits"] >= 1 or anchor["journal_hits"] >= 1) and score < 50:
                score = 54
                verdict = "supporting"
                reason = (
                    f"{reason} (Kept as Supporting: limited abstract metadata, shares title/venue terms: "
                    f"{', '.join(anchor['matched_terms'][:3])})"
                ).strip()
            elif (
                strictness == "recall_first"
                and cit_count >= 100
                and (anchor["title_hits"] + anchor["abstract_hits"]) >= 1
                and 30 <= score < 48
            ):
                score = 52
                verdict = "supporting"
                reason = f"{reason} (Protected as Supporting: high-citation work with domain concept overlap)"
            elif anchor["title_hits"] >= 3 and score < 50:
                score = max(score, 58)
                verdict = "supporting"
                reason = f"{reason} (Elevated by strong multi-term title match)"
        else:
            # Deterministic lexical/stem/synonym fallback
            score = anchor["lexical_score"]
            # If no abstract, be generous on partial title match so important refs aren't purged
            if not anchor["has_abstract"] and anchor["title_hits"] >= 1:
                score = max(score, 55)
            # Small boost for seminal papers with at least 1 hit
            if cit_count >= 100 and (anchor["title_hits"] + anchor["abstract_hits"]) >= 1:
                score = max(score, 55)

            matched_concepts = anchor["matched_terms"]
            evaluation_source = "lexical_semantic_fallback"
            if score >= 70:
                verdict = "relevant"
                reason = f"Strong title/abstract concept overlap ({', '.join(matched_concepts[:3]) or 'core domain terms'})."
            elif score >= 45:
                verdict = "supporting"
                reason = (
                    f"Partial or supporting domain overlap ({', '.join(matched_concepts[:3]) or 'adjacent terminology'})."
                    if matched_concepts
                    else "Limited abstract metadata; retained for manual review."
                )
            else:
                verdict = "irrelevant"
                reason = "Minimal lexical or conceptual overlap with the target article title."

        # Keep the verdict consistent with the final guarded score
        if score >= 70:
            verdict = "relevant"
        elif score >= 45:
            verdict = "supporting"
        else:
            verdict = "irrelevant"

        # Determine recommended_action based on strictness and citation protection
        if is_cited:
            recommended_action = "keep"
            cited_protected_count += 1
            if verdict == "irrelevant":
                reason = f"{reason} [Protected: already cited in manuscript draft]"
        elif strictness == "strict":
            if score >= 68:
                recommended_action = "keep"
            else:
                recommended_action = "remove"
                recommended_remove_count += 1
        elif strictness == "balanced":
            if score >= 65:
                recommended_action = "keep"
            elif score >= 48:
                recommended_action = "review"
            else:
                recommended_action = "remove"
                recommended_remove_count += 1
        else:  # recall_first (default: never miss important supporting papers)
            if score >= 45 or verdict in ("relevant", "supporting"):
                recommended_action = "keep"
            else:
                recommended_action = "remove"
                recommended_remove_count += 1

        if decision_notes_emitted < 30:
            ref_title = (ref.get("title") or ref.get("raw_text") or "Untitled Reference") or "Untitled Reference"
            short_title = ref_title[:70] + ("..." if len(ref_title) > 70 else "")
            if is_cited and verdict == "irrelevant":
                _emit({
                    "type": "thinking",
                    "text": f"Guardrail: \"{short_title}\" looks off-topic, but it stays because the manuscript already cites it.",
                })
                decision_notes_emitted += 1
            elif recommended_action == "remove":
                _emit({
                    "type": "thinking",
                    "text": f"Decision: \"{short_title}\" -> {score}% {verdict} -> remove. {reason}",
                })
                decision_notes_emitted += 1

        if verdict == "relevant":
            relevant_count += 1
        elif verdict == "supporting":
            supporting_count += 1
        else:
            irrelevant_count += 1

        results.append(
            {
                "id": rid,
                "title": ref.get("title") or ref.get("raw_text") or "Untitled Reference",
                "authors": ref.get("authors") or [],
                "year": ref.get("year"),
                "journal": ref.get("journal") or "",
                "doi": ref.get("doi"),
                "url": ref.get("url") or "",
                "formatted_apa": ref.get("formatted_apa") or "",
                "citation_count": cit_count,
                "relevance_score": score,
                "verdict": verdict,
                "reason": reason,
                "matched_concepts": matched_concepts or anchor["matched_terms"],
                "is_cited_in_manuscript": is_cited,
                "recommended_action": recommended_action,
                "evaluation_source": evaluation_source,
            }
        )

    # Sort highest relevance first so most valuable references appear at the top
    results.sort(key=lambda item: (item["relevance_score"], 1 if item["is_cited_in_manuscript"] else 0), reverse=True)

    _emit({
        "type": "stage",
        "key": "summary",
        "label": "Building final report",
        "detail": (
            f"{relevant_count} relevant, {supporting_count} supporting, {irrelevant_count} irrelevant. "
            f"{recommended_remove_count} marked for removal."
        ),
    })

    return {
        "project_title": clean_title,
        "strictness": strictness,
        "total_count": len(results),
        "summary": {
            "relevant_count": relevant_count,
            "supporting_count": supporting_count,
            "irrelevant_count": irrelevant_count,
            "cited_protected_count": cited_protected_count,
            "recommended_remove_count": recommended_remove_count,
        },
        "results": results,
    }


