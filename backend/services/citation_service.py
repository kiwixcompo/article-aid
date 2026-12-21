"""
services/citation_service.py — CrossRef lookup, verified citation formatting, and inline reference validation.

Guarantees:
  - Formatted citations always embed direct verified URLs/DOIs for direct article access.
  - Inline citation verification: compares markers (Author-Year or [N]) in article text against project reference ledger.
"""

from __future__ import annotations

import re
from typing import Any, Optional
import httpx

CROSSREF_BASE = "https://api.crossref.org/works"
MAILTO = "articleaid@example.com"


# ---------------------------------------------------------------------------
# CrossRef DOI Lookup
# ---------------------------------------------------------------------------

async def lookup_doi(doi: str) -> dict:
    """
    Fetch metadata from CrossRef for the given DOI.
    Returns structured dict with author list, title, year, journal,
    volume, pages, doi, url, and formatted citations.
    """
    clean_doi = doi.strip().replace("https://doi.org/", "").replace("http://dx.doi.org/", "")
    url = f"{CROSSREF_BASE}/{clean_doi}"

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, params={"mailto": MAILTO})
        resp.raise_for_status()
        data = resp.json()

    work = data.get("message", {})
    meta = _parse_work(work, clean_doi)
    meta["formatted_apa"] = format_apa(meta)
    meta["formatted_mla"] = format_mla(meta)
    meta["formatted_vancouver"] = format_vancouver(meta)
    meta["formatted_ieee"] = format_ieee(meta)
    meta["formatted_harvard"] = format_harvard(meta)
    return meta


def _parse_work(work: dict, doi: str) -> dict:
    authors = []
    for author in work.get("author", []):
        given = author.get("given", "")
        family = author.get("family", "")
        name = f"{family}, {given}".strip(", ")
        if name:
            authors.append(name)

    titles = work.get("title", [""])
    title = titles[0] if titles else ""

    year = None
    for date_field in ("published-print", "published-online", "issued"):
        dp = work.get(date_field, {}).get("date-parts", [[]])
        if dp and dp[0]:
            year = dp[0][0]
            break

    container_titles = work.get("container-title", [])
    journal = container_titles[0] if container_titles else ""

    volume = work.get("volume", "")
    issue = work.get("issue", "")
    pages = work.get("page", "")
    publisher = work.get("publisher", "")
    direct_url = f"https://doi.org/{doi}" if doi else ""

    return {
        "doi": doi,
        "url": direct_url,
        "authors": authors,
        "title": title,
        "year": year,
        "journal": journal,
        "volume": volume,
        "issue": issue,
        "pages": pages,
        "publisher": publisher,
    }


# ---------------------------------------------------------------------------
# Citation Formatters with Direct Access URLs
# ---------------------------------------------------------------------------

def format_apa(meta: dict) -> str:
    """APA 7th edition with direct access URL/DOI."""
    authors = meta.get("authors", [])
    year = meta.get("year") or "n.d."
    title = meta.get("title", "")
    journal = meta.get("journal", "")
    volume = meta.get("volume", "")
    issue = meta.get("issue", "")
    pages = meta.get("pages", "")
    doi = meta.get("doi", "")
    url = meta.get("url") or (f"https://doi.org/{doi}" if doi else "")

    if len(authors) == 1:
        author_str = authors[0]
    elif len(authors) == 2:
        author_str = " & ".join(authors)
    elif authors:
        author_str = ", ".join(authors[:-1]) + f", & {authors[-1]}"
    else:
        author_str = "Anonymous"

    vol_issue = f"{volume}({issue})" if volume and issue else volume or issue
    location = ", ".join(filter(None, [vol_issue, pages]))

    parts = [
        f"{author_str} ({year}).",
        f"{title}.",
        f"*{journal}*{', ' + location if location else ''}." if journal else "",
        f"[Direct Access: {url}]" if url else "",
    ]
    return " ".join(filter(None, parts))


def format_mla(meta: dict) -> str:
    """MLA 9th edition with direct access URL/DOI."""
    authors = meta.get("authors", [])
    year = meta.get("year") or "n.d."
    title = meta.get("title", "")
    journal = meta.get("journal", "")
    volume = meta.get("volume", "")
    issue = meta.get("issue", "")
    pages = meta.get("pages", "")
    doi = meta.get("doi", "")
    url = meta.get("url") or (f"https://doi.org/{doi}" if doi else "")

    if authors:
        author_str = authors[0]
        if len(authors) == 2:
            author_str += f", and {authors[1]}"
        elif len(authors) > 2:
            author_str += ", et al."
    else:
        author_str = "Anonymous"

    parts = [
        f"{author_str}.",
        f'"{title}."',
        f"*{journal}*," if journal else "",
        f"vol. {volume}," if volume else "",
        f"no. {issue}," if issue else "",
        f"{year},",
        f"pp. {pages}." if pages else "",
        f"Direct Access: {url}" if url else "",
    ]
    return " ".join(filter(None, parts))


def format_vancouver(meta: dict) -> str:
    """Vancouver style with direct access link."""
    authors = meta.get("authors", [])
    year = meta.get("year") or "n.d."
    title = meta.get("title", "")
    journal = meta.get("journal", "")
    volume = meta.get("volume", "")
    issue = meta.get("issue", "")
    pages = meta.get("pages", "")
    doi = meta.get("doi", "")
    url = meta.get("url") or (f"https://doi.org/{doi}" if doi else "")

    formatted_authors = []
    for a in authors[:6]:
        parts = a.split(", ", 1)
        family = parts[0]
        given = parts[1] if len(parts) > 1 else ""
        initials = "".join(w[0].upper() for w in given.split() if w)
        formatted_authors.append(f"{family} {initials}".strip())
    if len(authors) > 6:
        formatted_authors.append("et al")
    author_str = ", ".join(formatted_authors) if formatted_authors else "Anonymous"

    loc = f"{volume}"
    if issue:
        loc += f"({issue})"
    if pages:
        loc += f":{pages}"

    result = f"{author_str}. {title}. {journal}. {year};{loc}."
    if url:
        result += f" Direct link: {url}"
    return result.strip()


def format_ieee(meta: dict) -> str:
    """IEEE style: [N] J. K. Author, "Title," Journal, vol. x, no. x, pp. x-x, year. [Online]. Available: URL"""
    authors = meta.get("authors", [])
    year = meta.get("year") or "n.d."
    title = meta.get("title", "")
    journal = meta.get("journal", "")
    volume = meta.get("volume", "")
    issue = meta.get("issue", "")
    pages = meta.get("pages", "")
    url = meta.get("url") or (f"https://doi.org/{meta.get('doi')}" if meta.get("doi") else "")

    author_names = []
    for a in authors[:3]:
        parts = a.split(", ", 1)
        if len(parts) == 2:
            author_names.append(f"{parts[1]} {parts[0]}")
        else:
            author_names.append(a)
    if len(authors) > 3:
        author_names.append("et al.")
    author_str = ", ".join(author_names) if author_names else "Anon."

    vol_str = f", vol. {volume}" if volume else ""
    no_str = f", no. {issue}" if issue else ""
    pp_str = f", pp. {pages}" if pages else ""
    online_str = f" [Online]. Available: {url}" if url else ""

    return f'{author_str}, "{title}," *{journal}*{vol_str}{no_str}{pp_str}, {year}.{online_str}'


def format_harvard(meta: dict) -> str:
    """Harvard style."""
    authors = meta.get("authors", [])
    year = meta.get("year") or "n.d."
    title = meta.get("title", "")
    journal = meta.get("journal", "")
    volume = meta.get("volume", "")
    issue = meta.get("issue", "")
    pages = meta.get("pages", "")
    url = meta.get("url") or (f"https://doi.org/{meta.get('doi')}" if meta.get("doi") else "")

    if len(authors) == 1:
        auth = authors[0]
    elif len(authors) == 2:
        auth = f"{authors[0]} and {authors[1]}"
    elif authors:
        auth = f"{authors[0]} et al."
    else:
        auth = "Anon."

    loc = f"{volume}({issue})" if volume and issue else volume or issue
    pp = f", pp.{pages}" if pages else ""
    link_str = f", available at: {url}" if url else ""

    return f"{auth} ({year}) '{title}', *{journal}*, {loc}{pp}{link_str}."


# ---------------------------------------------------------------------------
# Inline Citation Verification & Validation
# ---------------------------------------------------------------------------

def verify_inline_citations(text: str, references: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Examines article text and cross-references all cited sources against
    the project's reference ledger.

    Returns:
      - cited_markers: list of detected citation strings in text
      - matched_references: list of references confirmed to be cited
      - ungrounded_citations: citations present in text but missing from reference list
      - uncited_references: references in database not yet cited in text
      - citation_density: count of citations per 1,000 words
      - is_grounded: True if 100% of inline citations match real references
    """
    if not text:
        return {
            "total_inline_citations": 0,
            "matched_count": 0,
            "matched_reference_ids": [],
            "ungrounded_citations": [],
            "uncited_references": [r.get("doi") or r.get("raw_text") for r in references],
            "is_grounded": True,
            "score": 100,
        }

    # Extract author-year citations: (Smith, 2020), (Doe & Brown, 2019), (Taylor et al., 2022)
    author_year_pattern = re.compile(
        r"\(([A-Z][a-zA-Z\s\.\-]+(?:et al\.|& [A-Z][a-zA-Z\-]+)?,\s*\d{4}[a-z]?)\)"
    )
    # Extract bracket numeric citations: [1], [2, 3], [4-6]
    bracket_pattern = re.compile(r"\[(\d+(?:[,\-\s]+\d+)*)\]")

    found_author_years = author_year_pattern.findall(text)
    found_bracket_nums: list[int] = []
    for match in bracket_pattern.findall(text):
        for num_part in re.split(r"[,;\s]+", match):
            if "-" in num_part:
                sub_parts = num_part.split("-")
                try:
                    start_n, end_n = int(sub_parts[0]), int(sub_parts[1])
                    found_bracket_nums.extend(range(start_n, end_n + 1))
                except ValueError:
                    pass
            else:
                try:
                    found_bracket_nums.append(int(num_part.strip()))
                except ValueError:
                    pass

    total_inline = len(found_author_years) + len(found_bracket_nums)

    matched_refs = []
    uncited_refs = []
    ungrounded_markers = []

    # Check author-years
    for marker in found_author_years:
        matched = False
        parts = marker.split(",")
        last_name = parts[0].replace("et al.", "").strip().split()[-1].lower() if parts else ""
        year_str = parts[1].strip() if len(parts) > 1 else ""

        for ref in references:
            author_names = " ".join(ref.get("authors", [])).lower()
            ref_text = (
                f"{ref.get('raw_text', '')} {ref.get('formatted_apa', '')} {ref.get('title', '')} {author_names}"
            ).lower()
            if last_name and last_name in ref_text:
                ref_year = str(ref.get("year") or "")
                if not year_str or year_str in ref_text or (ref_year and ref_year in year_str):
                    matched = True
                    if ref not in matched_refs:
                        matched_refs.append(ref)
                    break
        if not matched:
            ungrounded_markers.append(marker)

    # Check numeric citations
    for num in set(found_bracket_nums):
        idx = num - 1
        if 0 <= idx < len(references):
            ref = references[idx]
            if ref not in matched_refs:
                matched_refs.append(ref)
        else:
            ungrounded_markers.append(f"[{num}]")

    # Find uncited references in the project's library
    for ref in references:
        if ref not in matched_refs:
            uncited_refs.append(ref.get("doi") or ref.get("formatted_apa") or str(ref.get("id")))

    score = 100
    if ungrounded_markers:
        score = max(0, 100 - (len(ungrounded_markers) * 20))

    return {
        "total_inline_citations": total_inline,
        "matched_count": len(matched_refs),
        "matched_reference_ids": [r.get("id") for r in matched_refs if r.get("id") is not None],
        "ungrounded_citations": ungrounded_markers,
        "uncited_count": len(uncited_refs),
        "uncited_references": uncited_refs,
        "is_grounded": len(ungrounded_markers) == 0,
        "score": score,
    }
