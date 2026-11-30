"""
services/trends_service.py — Live Google Trends integration + LLM trend-aware keyword & topic discovery.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import quote

import httpx

from services.llm_service import PROVIDER_REGISTRY

_HTTP_TIMEOUT = 10.0
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}


def _strip_json_fences(text: str) -> str:
    clean = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.MULTILINE)
    clean = re.sub(r"```\s*$", "", clean.strip(), flags=re.MULTILINE).strip()
    return clean


def fetch_google_trends_daily(geo: str = "US", limit: int = 20) -> list[dict[str, Any]]:
    """
    Fetch live daily trending searches from Google Trends public RSS feed.
    Returns a list of dicts: {title, traffic, pub_date, news_title, news_url, news_source, trends_url}.
    """
    geo_clean = (geo or "US").strip().upper()
    url = f"https://trends.google.com/trending/rss?geo={quote(geo_clean)}"

    try:
        resp = httpx.get(url, headers=_HEADERS, timeout=_HTTP_TIMEOUT, follow_redirects=True)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except Exception as exc:
        return [{"error": f"Failed to fetch Google Trends RSS ({geo_clean}): {exc}"}]

    ns = {"ht": "https://trends.google.com/trending/rss"}
    items: list[dict[str, Any]] = []

    for item in root.findall(".//item")[:limit]:
        title_el = item.find("title")
        title = title_el.text.strip() if title_el is not None and title_el.text else ""
        if not title:
            continue

        traffic_el = item.find("ht:approx_traffic", ns)
        traffic = traffic_el.text.strip() if traffic_el is not None and traffic_el.text else ""

        pub_el = item.find("pubDate")
        pub_date = pub_el.text.strip() if pub_el is not None and pub_el.text else ""

        news_item = item.find("ht:news_item", ns)
        news_title = ""
        news_url = ""
        news_source = ""
        if news_item is not None:
            nt = news_item.find("ht:news_item_title", ns)
            nu = news_item.find("ht:news_item_url", ns)
            nsrc = news_item.find("ht:news_item_source", ns)
            news_title = nt.text.strip() if nt is not None and nt.text else ""
            news_url = nu.text.strip() if nu is not None and nu.text else ""
            news_source = nsrc.text.strip() if nsrc is not None and nsrc.text else ""

        items.append(
            {
                "title": title,
                "traffic": traffic,
                "pub_date": pub_date,
                "news_title": news_title,
                "news_url": news_url,
                "news_source": news_source,
                "trends_url": f"https://trends.google.com/trends/explore?q={quote(title)}&geo={quote(geo_clean)}",
                "geo": geo_clean,
            }
        )

    return items


def fetch_google_trends_topics(query: str, hl: str = "en-US") -> list[dict[str, str]]:
    """
    Fetch Google Trends topic entities via Google Trends autocomplete endpoint.
    """
    q = (query or "").strip()
    if not q:
        return []
    url = f"https://trends.google.com/trends/api/autocomplete/{quote(q)}?hl={quote(hl)}"
    try:
        resp = httpx.get(url, headers=_HEADERS, timeout=_HTTP_TIMEOUT, follow_redirects=True)
        resp.raise_for_status()
        body = resp.text.lstrip()
        if body.startswith(")]}',"):
            body = body[5:].lstrip()
        data = json.loads(body)
        topics = data.get("default", {}).get("topics", [])
        return [
            {
                "title": t.get("title", ""),
                "type": t.get("type", ""),
                "mid": t.get("mid", ""),
            }
            for t in topics
            if t.get("title")
        ]
    except Exception:
        return []


def fetch_google_suggest_queries(query: str) -> list[str]:
    """
    Fetch live search autocomplete suggestions from Google Suggest.
    """
    q = (query or "").strip()
    if not q:
        return []
    url = f"https://suggestqueries.google.com/complete/search?client=firefox&q={quote(q)}"
    try:
        resp = httpx.get(url, headers=_HEADERS, timeout=_HTTP_TIMEOUT, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
            return [str(s).strip() for s in data[1] if str(s).strip()]
    except Exception:
        pass
    return []


def _get_provider(provider_name: str):
    cls = PROVIDER_REGISTRY.get(provider_name) or PROVIDER_REGISTRY.get("groq")
    return cls() if cls else None


def suggest_related_trending_keywords(
    seed_keyword: str,
    existing_keywords: list[str] | None = None,
    target_focus: str = "",
    geo: str = "US",
    provider_name: str = "groq",
    model_name: str = "llama3-8b-8192",
) -> dict[str, Any]:
    """
    Use live Google Trends + Google Suggest + LLM to generate related, trend-aligned
    research keywords anchored on the user's first inserted keyword.
    """
    seed = (seed_keyword or "").strip()
    if not seed:
        return {"seed_keyword": "", "trends_context": [], "keywords": []}

    existing_set = {k.strip().lower() for k in (existing_keywords or []) if k.strip()}
    existing_set.add(seed.lower())

    # Gather live trend signals
    trends_topics = fetch_google_trends_topics(seed)
    suggest_queries = fetch_google_suggest_queries(seed)
    daily_trends = fetch_google_trends_daily(geo=geo, limit=12)
    daily_titles = [
        t["title"] for t in daily_trends if isinstance(t, dict) and "error" not in t and t.get("title")
    ]

    trends_context = {
        "google_trends_entities": trends_topics[:6],
        "google_suggest_queries": suggest_queries[:8],
        "daily_trends_sample": daily_titles[:8],
    }

    entities_str = (
        ", ".join(f"{t['title']} ({t['type']})" for t in trends_topics[:6])
        if trends_topics
        else "None retrieved"
    )
    suggest_str = ", ".join(suggest_queries[:8]) if suggest_queries else "None retrieved"
    daily_str = ", ".join(daily_titles[:8]) if daily_titles else "None retrieved"
    focus_str = f"\nTarget domain / beneficiaries: {target_focus.strip()}" if target_focus.strip() else ""

    prompt = f"""You are an expert Academic Research Strategist and Trend Analyst.

The user inserted their first/primary seed keyword: "{seed}"{focus_str}
Already selected keywords (do not repeat these): {", ".join(sorted(existing_set))}

Live Google Trends & Search Signals:
- Google Trends Topic Entities for "{seed}": {entities_str}
- Live Google Search Queries for "{seed}": {suggest_str}
- Current Daily Google Trends ({geo}): {daily_str}

Task:
Generate 10 high-value, related academic & applied research keywords based on "{seed}" that follow current real-world and scholarly trends.
Include a mix of:
1. "Trending Now" — emerging technologies, recent shifts, or hot topics intersecting with "{seed}"
2. "Methodological" — modern methods, architectures, or evaluation frameworks used with "{seed}"
3. "Applied Domain" — practical real-world deployments, sectors, or beneficiary contexts
4. "Cross-Disciplinary" — high-impact adjacent concepts that strengthen novelty

Respond in strictly valid JSON as a list of 10 objects:
[
  {{
    "keyword": "concise keyword phrase (2-4 words)",
    "category": "Trending Now | Methodological | Applied Domain | Cross-Disciplinary",
    "trend_relevance": "1 short sentence explaining why this keyword is trending or valuable with {seed}"
  }}
]
Return valid JSON only, with no markdown fences or extra commentary.
"""

    suggestions: list[dict[str, str]] = []
    provider = _get_provider(provider_name)
    if provider is not None:
        try:
            raw = provider.generate(prompt=prompt, model=model_name, stream=False)
            parsed = json.loads(_strip_json_fences(raw))
            if isinstance(parsed, list):
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    kw = str(item.get("keyword", "")).strip()
                    if kw and kw.lower() not in existing_set:
                        suggestions.append(
                            {
                                "keyword": kw,
                                "category": str(item.get("category", "Trending Now")).strip(),
                                "trend_relevance": str(item.get("trend_relevance", "")).strip(),
                            }
                        )
        except Exception:
            pass

    # Fallback if LLM is unavailable or returned empty
    if not suggestions:
        seen_fb = set(existing_set)
        for q in suggest_queries:
            if q.lower() not in seen_fb:
                seen_fb.add(q.lower())
                suggestions.append(
                    {
                        "keyword": q,
                        "category": "Trending Now",
                        "trend_relevance": f"Live Google search query related to {seed}.",
                    }
                )
        for t in trends_topics:
            title = t.get("title", "").strip()
            if title and title.lower() not in seen_fb:
                seen_fb.add(title.lower())
                suggestions.append(
                    {
                        "keyword": title,
                        "category": "Cross-Disciplinary",
                        "trend_relevance": f"Google Trends topic entity ({t.get('type', 'Topic')}).",
                    }
                )

    return {
        "seed_keyword": seed,
        "geo": geo,
        "trends_context": trends_context,
        "keywords": suggestions[:12],
    }


def generate_trend_research_ideas(
    geo: str = "US",
    domain_filter: str = "",
    topic_type: str = "applied_solution",
    provider_name: str = "groq",
    model_name: str = "llama3-8b-8192",
    limit: int = 12,
) -> dict[str, Any]:
    """
    Fetch current Google Trends and use the LLM to synthesize researchable academic/applied
    article topic ideas grounded in those current trends.
    """
    daily_trends = fetch_google_trends_daily(geo=geo, limit=limit)
    valid_trends = [t for t in daily_trends if isinstance(t, dict) and "error" not in t]

    domain_clean = (domain_filter or "").strip()
    domain_suggest = fetch_google_suggest_queries(f"{domain_clean} trends 2026") if domain_clean else []
    domain_topics = fetch_google_trends_topics(domain_clean) if domain_clean else []

    trends_lines = []
    for t in valid_trends[:12]:
        extra = f" — News: {t['news_title']}" if t.get("news_title") else ""
        traffic = f" ({t['traffic']})" if t.get("traffic") else ""
        trends_lines.append(f"- {t['title']}{traffic}{extra}")

    trends_block = "\n".join(trends_lines) if trends_lines else "- No daily RSS trends available."
    domain_block = (
        f"\nUser's Research Domain Focus: {domain_clean}"
        f"\nDomain Search Trends: {', '.join(domain_suggest[:6]) or 'N/A'}"
        f"\nDomain Entities: {', '.join(t['title'] for t in domain_topics[:5]) or 'N/A'}"
        if domain_clean
        else ""
    )

    prompt = f"""You are a Senior Academic Research Director identifying timely, high-impact journal article topics from current real-world trends.

Current Google Trends ({geo}):
{trends_block}{domain_block}

Topic Style Preference: {topic_type}

Task:
Identify 5 timely, rigorous, publishable academic or applied-solution research topics inspired by these current trends (prioritizing {domain_clean or 'technology, health, society, policy, economics, or sustainability'} angles).
Even when a trend is general news/culture, extract the underlying technological, societal, economic, ethical, or methodological research question that scholars can study with peer-reviewed literature.

Respond in strictly valid JSON as a list of 5 objects:
[
  {{
    "title": "Formal scholarly article title",
    "trend_anchor": "Which current Google Trend or signal inspired this",
    "keywords": "3-5 comma-separated research keywords",
    "archetype": "Applied Solution | Empirical Study | Policy & Ethics | Comparative Analysis",
    "benefit_summary": "1-2 sentences on the practical/scholarly contribution"
  }}
]
Return valid JSON only, with no markdown fences or extra text.
"""

    ideas: list[dict[str, Any]] = []
    provider = _get_provider(provider_name)
    if provider is not None:
        try:
            raw = provider.generate(prompt=prompt, model=model_name, stream=False)
            parsed = json.loads(_strip_json_fences(raw))
            if isinstance(parsed, list):
                ideas = [item for item in parsed if isinstance(item, dict) and item.get("title")]
        except Exception:
            pass

    if not ideas and valid_trends:
        # Clean fallback
        for t in valid_trends[:4]:
            anchor = t["title"]
            ideas.append(
                {
                    "title": f"Public Discourse, Information Dynamics, and Societal Impact Surrounding '{anchor}': A Computational Content Analysis",
                    "trend_anchor": anchor,
                    "keywords": f"{anchor}, public discourse, computational social science, trend analysis",
                    "archetype": "Empirical Study",
                    "benefit_summary": f"Examines emerging public attention around {anchor} using reproducible open data.",
                }
            )

    return {
        "geo": geo,
        "domain_filter": domain_clean,
        "trends": valid_trends,
        "ideas": ideas,
    }
