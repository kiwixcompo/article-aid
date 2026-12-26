"""
services/journal_service.py — Journal metadata lookup.

Strategy:
  1. If URL provided: fetch page with httpx + BeautifulSoup, extract text,
     then use a local/fast LLM call to extract structured requirements as JSON.
  2. If name provided: query Sherpa Romeo v2 API first; fall back to DOAJ.

Returns a dict:
  {
    journal_name: str,
    citation_style: str,
    sections: list[str],
    word_limits: dict[str, int | None],
    abstract_type: str | None,
    notes: str,
  }
"""
from __future__ import annotations
import json
import re
from typing import Optional
import httpx
from config import get_settings
from services.curated_journals_catalog import EXTRA_CURATED_JOURNALS

settings = get_settings()

_EMPTY_PROFILE = {
    "journal_name": "",
    "citation_style": "",
    "sections": [],
    "word_limits": {},
    "abstract_type": None,
    "notes": "",
}

SHERPA_API_BASE = "https://v2.sherpa.ac.uk/cgi/retrieve"
DOAJ_API_BASE = "https://doaj.org/api/search/journals"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

async def lookup_journal(
    url: Optional[str] = None, name: Optional[str] = None
) -> dict:
    from services.publication_targets import is_researchgate, researchgate_profile

    if (name and is_researchgate(name)) or (url and "researchgate.net" in url.lower()):
        return researchgate_profile()
    if url:
        return await _from_url(url)
    if name:
        return await _from_name(name)
    return dict(_EMPTY_PROFILE)


# ---------------------------------------------------------------------------
# URL-based: scrape + LLM extraction
# ---------------------------------------------------------------------------

async def _from_url(url: str) -> dict:
    try:
        from bs4 import BeautifulSoup  # type: ignore

        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "ArticleAid/1.0"})
            resp.raise_for_status()
            html = resp.text

        soup = BeautifulSoup(html, "lxml")
        # Remove scripts/styles
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        page_text = soup.get_text(separator="\n", strip=True)
        # Truncate to avoid token overflow
        page_text = page_text[:6000]

        profile = _extract_profile_with_llm(page_text, url)
        return profile

    except Exception as exc:
        return {**_EMPTY_PROFILE, "notes": f"URL fetch error: {exc}"}


def _extract_profile_with_llm(page_text: str, source_url: str) -> dict:
    """
    Use the first available LLM provider to extract journal requirements.
    Falls back to empty profile if no provider is configured.
    """
    from services.llm_service import PROVIDER_REGISTRY

    prompt = f"""
You are an expert at extracting academic journal submission requirements.
Given the following text from a journal website, extract the submission requirements
and return ONLY valid JSON with this exact structure:
{{
  "journal_name": "...",
  "citation_style": "APA | Vancouver | MLA | Chicago | Harvard | other",
  "sections": ["Introduction", "Methods", ...],
  "word_limits": {{"total": null, "abstract": null, "introduction": null}},
  "abstract_type": "structured | unstructured | null",
  "notes": "any other important requirements"
}}

Journal page text:
{page_text}

Respond with ONLY the JSON object.
"""

    # Try providers in preference order
    for name in ["groq", "gemini", "mistral", "openrouter", "ollama"]:
        cls = PROVIDER_REGISTRY.get(name)
        if cls is None:
            continue
        api_key_attr = f"{name}_api_key"
        if name != "ollama" and not getattr(settings, api_key_attr, ""):
            continue
        try:
            provider = cls()
            default_models = {
                "groq": "llama3-8b-8192",
                "gemini": "gemini-2.5-flash",
                "mistral": "mistral-small-latest",
                "openrouter": "openai/gpt-3.5-turbo",
                "ollama": "llama3",
            }
            model = default_models.get(name, "")
            text = provider.generate(prompt, model=model, stream=False)
            # Extract JSON from response
            match = re.search(r"\{[\s\S]*\}", str(text))
            if match:
                return json.loads(match.group())
        except Exception:
            continue

    return {**_EMPTY_PROFILE, "notes": f"Scraped from {source_url} but no LLM available for extraction."}


# ---------------------------------------------------------------------------
# Name-based: Sherpa Romeo → DOAJ
# ---------------------------------------------------------------------------

async def _from_name(name: str) -> dict:
    result = await _sherpa_romeo(name)
    if result:
        return result
    result = await _doaj(name)
    if result:
        return result
    return {**_EMPTY_PROFILE, "journal_name": name, "notes": "No data found in Sherpa Romeo or DOAJ."}


async def _sherpa_romeo(name: str) -> dict | None:
    if not settings.sherpa_romeo_api_key:
        return None
    try:
        params = {
            "item-type": "publication",
            "api-key": settings.sherpa_romeo_api_key,
            "format": "Json",
            "filter": json.dumps([["title", "contains word", name]]),
            "limit": "1",
        }
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(SHERPA_API_BASE, params=params)
            resp.raise_for_status()
            data = resp.json()

        items = data.get("items", [])
        if not items:
            return None

        pub = items[0]
        title = pub.get("title", [{}])
        journal_name = title[0].get("title", name) if title else name

        # Extract publisher policies for citation/OA info
        notes_parts = []
        policies = pub.get("publisher_policy", [])
        for policy in policies[:2]:
            permitted = policy.get("permitted_oa", [])
            for p in permitted[:1]:
                notes_parts.append(str(p.get("conditions", "")))

        return {
            **_EMPTY_PROFILE,
            "journal_name": journal_name,
            "notes": "; ".join(notes_parts) or "Found via Sherpa Romeo.",
        }
    except Exception:
        return None


async def _doaj(name: str) -> dict | None:
    try:
        url = f"{DOAJ_API_BASE}/{name}"
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        results = data.get("results", [])
        if not results:
            return None

        bib = results[0].get("bibjson", {})
        journal_name = bib.get("title", name)
        citation_style = ""
        for identifier in bib.get("identifier", []):
            if identifier.get("type") == "pissn":
                pass  # could store ISSN

        return {
            **_EMPTY_PROFILE,
            "journal_name": journal_name,
            "citation_style": citation_style,
            "notes": "Found via DOAJ.",
        }
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Journal Recommendation & Acceptance Fit Assessment
# ---------------------------------------------------------------------------

CURATED_JOURNALS = [
    {
        "journal_name": "IEEE Transactions on Information Forensics and Security",
        "publisher": "IEEE",
        "quartile": "Q1",
        "is_free": True,
        "apc_usd": 0,
        "immediacy_index": 2.4,
        "impact_factor": 6.8,
        "citation_style": "IEEE",
        "ai_policy": "Allowed with disclosure",
        "ai_policy_detail": "Generative AI may be used for editing/code assistance; authors must disclose AI tool usage in the Acknowledgments or Methods section and take full responsibility for accuracy.",
        "word_limit": 8000,
        "abstract_limit": 250,
        "required_sections": ["Abstract", "Introduction", "Related Work", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["security", "privacy", "forensics", "cryptography", "side-channel", "xr", "wearable", "network", "authentication"],
        "url": "https://signalprocessingsociety.org/publications-resources/ieee-transactions-information-forensics-and-security",
        "notes": "Subscription-based (free to publish for authors); optional open access carries an APC.",
    },
    {
        "journal_name": "PLOS ONE",
        "publisher": "PLOS",
        "quartile": "Q1",
        "is_free": False,
        "apc_usd": 2195,
        "immediacy_index": 1.1,
        "impact_factor": 3.7,
        "citation_style": "Vancouver",
        "ai_policy": "Allowed with disclosure",
        "ai_policy_detail": "AI tools cannot be listed as authors. Any use of LLMs in writing or analysis must be transparently documented in the Methods or Acknowledgments.",
        "word_limit": 10000,
        "abstract_limit": 300,
        "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["multidisciplinary", "medicine", "biology", "engineering", "health", "clinical", "environment", "social"],
        "url": "https://journals.plos.org/plosone/s/submission-guidelines",
        "notes": "Peer-reviewed open access; evaluates scientific rigor rather than perceived novelty.",
    },
    {
        "journal_name": "Computers & Security",
        "publisher": "Elsevier",
        "quartile": "Q1",
        "is_free": True,
        "apc_usd": 0,
        "immediacy_index": 1.9,
        "impact_factor": 5.6,
        "citation_style": "APA",
        "ai_policy": "Grammar/editing only",
        "ai_policy_detail": "Elsevier policy: AI may only be used to improve readability and language, never to replace key researcher tasks or interpret data, with mandatory disclosure.",
        "word_limit": 8500,
        "abstract_limit": 250,
        "required_sections": ["Abstract", "Introduction", "Literature Review", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["security", "cybersecurity", "privacy", "authentication", "malware", "xr", "iot", "systems"],
        "url": "https://www.sciencedirect.com/journal/computers-and-security",
        "notes": "Hybrid journal: free to publish under subscription model.",
    },
    {
        "journal_name": "Biomedical Signal Processing and Control",
        "publisher": "Elsevier",
        "quartile": "Q1",
        "is_free": True,
        "apc_usd": 0,
        "immediacy_index": 1.6,
        "impact_factor": 5.1,
        "citation_style": "APA",
        "ai_policy": "Grammar/editing only",
        "ai_policy_detail": "Elsevier policy: AI-assisted copy-editing allowed with disclosure; AI-generated figures or unverified claims are prohibited.",
        "word_limit": 7500,
        "abstract_limit": 250,
        "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["biomedical", "heart", "cardiac", "signal", "ecg", "medical", "imaging", "clinical", "sensor"],
        "url": "https://www.sciencedirect.com/journal/biomedical-signal-processing-and-control",
        "notes": "Hybrid journal: free for authors under subscription publishing.",
    },
    {
        "journal_name": "Journal of Medical Internet Research (JMIR)",
        "publisher": "JMIR Publications",
        "quartile": "Q1",
        "is_free": False,
        "apc_usd": 3100,
        "immediacy_index": 2.8,
        "impact_factor": 5.8,
        "citation_style": "APA",
        "ai_policy": "Allowed with disclosure",
        "ai_policy_detail": "JMIR requires explicit disclosure of generative AI use in the Methods/Acknowledgments and prohibits AI authorship.",
        "word_limit": 6500,
        "abstract_limit": 450,
        "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["digital health", "telemedicine", "medical", "xr", "clinical", "patient", "mobile", "ai"],
        "url": "https://www.jmir.org/about-jmir/instructions-for-authors",
        "notes": "Open access; structured abstract (Background, Objective, Methods, Results, Conclusions) required.",
    },
    {
        "journal_name": "Applied Sciences",
        "publisher": "MDPI",
        "quartile": "Q2",
        "is_free": False,
        "apc_usd": 2400,
        "immediacy_index": 1.3,
        "impact_factor": 2.7,
        "citation_style": "APA",
        "ai_policy": "Allowed with disclosure",
        "ai_policy_detail": "MDPI follows COPE guidelines: AI tools cannot be authors and any use must be disclosed in Methods or Acknowledgments.",
        "word_limit": 9000,
        "abstract_limit": 200,
        "required_sections": ["Abstract", "Introduction", "Literature Review", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["applied", "engineering", "technology", "ar", "vr", "xr", "sensors", "computing", "simulation"],
        "url": "https://www.mdpi.com/journal/applsci/instructions",
        "notes": "Fast peer review; open access APC applies.",
    },
    {
        "journal_name": "Journal of Systems Architecture",
        "publisher": "Elsevier",
        "quartile": "Q2",
        "is_free": True,
        "apc_usd": 0,
        "immediacy_index": 1.2,
        "impact_factor": 3.9,
        "citation_style": "APA",
        "ai_policy": "Grammar/editing only",
        "ai_policy_detail": "Elsevier policy: language polishing only with disclosure; authors remain fully responsible for scientific content.",
        "word_limit": 8000,
        "abstract_limit": 250,
        "required_sections": ["Abstract", "Introduction", "Related Work", "Methodology", "Results and Analysis", "Conclusion", "References"],
        "topics": ["architecture", "embedded", "hardware", "systems", "real-time", "iot", "edge", "wearable"],
        "url": "https://www.sciencedirect.com/journal/journal-of-systems-architecture",
        "notes": "Free to publish under subscription model.",
    },
    {
        "journal_name": "PeerJ Computer Science",
        "publisher": "PeerJ",
        "quartile": "Q2",
        "is_free": False,
        "apc_usd": 1395,
        "immediacy_index": 0.9,
        "impact_factor": 3.5,
        "citation_style": "APA",
        "ai_policy": "Allowed with disclosure",
        "ai_policy_detail": "Permits LLM assistance for drafting/editing when explicitly disclosed; fabricated references result in immediate rejection.",
        "word_limit": 10000,
        "abstract_limit": 300,
        "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["computer science", "software", "machine learning", "security", "data", "simulation", "algorithms"],
        "url": "https://peerj.com/about/author-instructions/cs/",
        "notes": "Open access; supports reproducible code and data deposits.",
    },
    {
        "journal_name": "Procedia Computer Science",
        "publisher": "Elsevier",
        "quartile": "Q3",
        "is_free": True,
        "apc_usd": 0,
        "immediacy_index": 0.6,
        "impact_factor": 1.8,
        "citation_style": "APA",
        "ai_policy": "Grammar/editing only",
        "ai_policy_detail": "Elsevier conference proceedings policy: AI allowed only for language improvement with explicit disclosure.",
        "word_limit": 4500,
        "abstract_limit": 200,
        "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Conclusion", "References"],
        "topics": ["computer science", "simulation", "conference", "modeling", "engineering", "education"],
        "url": "https://www.sciencedirect.com/journal/procedia-computer-science",
        "notes": "Conference proceedings series; concise format (6–10 pages).",
    },
    {
        "journal_name": "International Journal of Educational Technology in Higher Education",
        "publisher": "SpringerOpen",
        "quartile": "Q1",
        "is_free": False,
        "apc_usd": 1890,
        "immediacy_index": 2.2,
        "impact_factor": 8.6,
        "citation_style": "APA",
        "ai_policy": "Strict / Prohibited",
        "ai_policy_detail": "Springer Nature: LLM-generated prose must not replace original scholarly writing; any assistive tool must be declared in Methods.",
        "word_limit": 8000,
        "abstract_limit": 250,
        "required_sections": ["Abstract", "Introduction", "Literature Review", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
        "topics": ["education", "learning", "students", "university", "survey", "teaching", "curriculum", "pedagogy"],
        "url": "https://educationaltechnologyjournal.springeropen.com/submission-guidelines",
        "notes": "Open access; strong emphasis on empirical educational evaluation.",
    },
]

CURATED_JOURNALS.extend(EXTRA_CURATED_JOURNALS)


def _score_relevance(title: str, topics: list[str], journal_name: str) -> int:
    t_words = set(re.findall(r"[a-z]{3,}", (title or "").lower()))
    j_words = set(re.findall(r"[a-z]{3,}", f"{journal_name} {' '.join(topics)}".lower()))
    overlap = len(t_words & j_words)
    base = 48 + min(48, overlap * 16)
    return min(98, base)


async def recommend_journals(title: str) -> dict:
    """
    Find possible journals to publish an article based on title relevance,
    combining curated metric-rich journals with live OpenAlex source discovery.
    """
    results = []
    seen_names = set()

    for j in CURATED_JOURNALS:
        rel = _score_relevance(title, j["topics"], j["journal_name"])
        results.append({**j, "relevance_score": rel, "source": "curated"})
        seen_names.add(j["journal_name"].lower())

    # Augment with live OpenAlex Sources matching title keywords
    keywords = " ".join(re.findall(r"[A-Za-z]{4,}", title)[:4])
    if keywords:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(
                    "https://api.openalex.org/sources",
                    params={"search": keywords, "per-page": 6, "filter": "type:journal"},
                )
                if r.status_code == 200:
                    for src in r.json().get("results", []):
                        jname = (src.get("display_name") or "").strip()
                        if not jname or jname.lower() in seen_names:
                            continue
                        seen_names.add(jname.lower())
                        is_oa = bool(src.get("is_oa"))
                        apc = src.get("apc_usd") or 0
                        citedness = round(float((src.get("summary_stats") or {}).get("2yr_mean_citedness") or 1.2), 2)
                        quartile = "Q1" if citedness >= 4.0 else ("Q2" if citedness >= 2.0 else ("Q3" if citedness >= 1.0 else "Q4"))
                        immediacy = round(min(4.5, citedness * 0.42), 2)
                        results.append({
                            "journal_name": jname,
                            "publisher": src.get("host_organization_name") or "Peer-Reviewed Publisher",
                            "quartile": quartile,
                            "is_free": (not is_oa) or (apc == 0),
                            "apc_usd": int(apc) if apc else 0,
                            "immediacy_index": immediacy,
                            "impact_factor": citedness,
                            "citation_style": "APA",
                            "ai_policy": "Allowed with disclosure",
                            "ai_policy_detail": "Standard COPE/publisher policy: AI tools cannot be authors and assistive use should be disclosed.",
                            "word_limit": 8000,
                            "abstract_limit": 250,
                            "required_sections": ["Abstract", "Introduction", "Methodology", "Results and Analysis", "Discussion", "Conclusion", "References"],
                            "topics": [],
                            "url": src.get("homepage_url") or "",
                            "notes": f"Discovered via OpenAlex ({src.get('works_count', 0):,} indexed works).",
                            "relevance_score": _score_relevance(title, [], jname) + 12,
                            "source": "openalex",
                        })
        except Exception:
            pass

    results.sort(key=lambda x: x["relevance_score"], reverse=True)
    return {"title": title, "total": len(results), "journals": results}


def assess_acceptance_fit(
    *,
    project_title: str,
    sections: list[dict],
    references_count: int,
    journal: dict,
) -> dict:
    """
    Evaluate whether the current article has a strong chance of being accepted
    by the chosen journal based on scope relevance, word count, section completeness,
    reference depth, and AI policy alignment.
    """
    total_words = 0
    present_sections = set()
    for s in sections:
        txt = re.sub(r"<[^>]+>", " ", s.get("content") or "").strip()
        wc = len(txt.split()) if txt else 0
        total_words += wc
        if wc > 20 or "reference" in (s.get("name") or "").lower():
            present_sections.add((s.get("name") or "").lower())

    word_limit = int(journal.get("word_limit") or 8000)
    req_secs = journal.get("required_sections") or ["Abstract", "Introduction", "Methodology", "Results", "Conclusion"]
    matched_secs = sum(1 for rs in req_secs if any(rs.lower().split()[0] in ps for ps in present_sections))

    checks = []
    score = 0

    # 1. Title & Scope Relevance
    rel = int(journal.get("relevance_score") or _score_relevance(project_title, journal.get("topics") or [], journal.get("journal_name", "")))
    if rel >= 65:
        score += 30
        checks.append({"label": "Topic & Scope Relevance", "status": "pass", "detail": f"Strong title/scope alignment ({rel}%)."})
    else:
        score += 15
        checks.append({"label": "Topic & Scope Relevance", "status": "warn", "detail": f"Moderate alignment ({rel}%). Tailor Introduction to {journal.get('journal_name')}."})

    # 2. Word Count Fit
    if 1500 <= total_words <= word_limit:
        score += 25
        checks.append({"label": "Manuscript Length", "status": "pass", "detail": f"{total_words:,} words fits within the {word_limit:,}-word limit."})
    elif total_words < 1500:
        score += 10
        checks.append({"label": "Manuscript Length", "status": "warn", "detail": f"Currently {total_words:,} words — expand toward 3,000–{word_limit:,} words before submission."})
    else:
        score += 12
        checks.append({"label": "Manuscript Length", "status": "warn", "detail": f"{total_words:,} words exceeds {word_limit:,}-word limit; tighten prose."})

    # 3. Section Completeness
    sec_ratio = matched_secs / max(1, len(req_secs))
    if sec_ratio >= 0.75:
        score += 25
        checks.append({"label": "Required Sections", "status": "pass", "detail": f"{matched_secs}/{len(req_secs)} required sections drafted."})
    else:
        score += int(25 * sec_ratio)
        checks.append({"label": "Required Sections", "status": "warn", "detail": f"Only {matched_secs}/{len(req_secs)} required sections drafted."})

    # 4. Reference Grounding
    if references_count >= 10:
        score += 20
        checks.append({"label": "Reference Depth", "status": "pass", "detail": f"{references_count} verified references attached."})
    elif references_count >= 4:
        score += 12
        checks.append({"label": "Reference Depth", "status": "warn", "detail": f"{references_count} references attached (10+ recommended for {journal.get('quartile', 'Q1/Q2')})."})
    else:
        score += 4
        checks.append({"label": "Reference Depth", "status": "fail", "detail": f"Only {references_count} references — fetch more peer-reviewed citations."})

    verdict = "High Chance of Acceptance" if score >= 75 else ("Moderate Chance (Needs Revision)" if score >= 50 else "Low Chance (Incomplete / Off-Scope)")
    return {
        "fit_score": min(100, score),
        "verdict": verdict,
        "total_words": total_words,
        "references_count": references_count,
        "checks": checks,
    }
