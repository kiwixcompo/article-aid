"""
services/thesis_service.py — Extract publishable article titles and relevant references from an uploaded thesis.

Supports PDF, DOCX, and TXT/MD thesis uploads.
Focus modes:
  - "objectives": extracts from thesis Objectives / Aims / Research Questions
  - "gaps": extracts from thesis Research Gaps / Limitations / Future Work
  - "auto": smartly scans the entire thesis for objectives, gaps, novel methods, and key findings
"""

from __future__ import annotations

import io
import json
import re
from typing import Any, Dict, List, Optional

from services.llm_service import PROVIDER_REGISTRY
from services.research_service import auto_research_topic


def extract_thesis_text(file_bytes: bytes, filename: str) -> str:
    """Extract plain text from an uploaded PDF, DOCX, or TXT/MD thesis."""
    low = (filename or "").lower()
    if low.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(file_bytes))
        pages = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(txt.strip())
        return "\n\n".join(pages)

    if low.endswith(".docx"):
        import docx

        doc = docx.Document(io.BytesIO(file_bytes))
        paras = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        return "\n\n".join(paras)

    # Plain text / markdown fallback
    return file_bytes.decode("utf-8", errors="replace").strip()


def _extract_focused_excerpt(full_text: str, focus_mode: str, max_chars: int = 18000) -> str:
    """
    Locate the most relevant sections of the thesis based on focus_mode
    ('objectives', 'gaps', or 'auto'), falling back to smart multi-part sampling.
    """
    clean = re.sub(r"\n{3,}", "\n\n", (full_text or "").strip())
    if len(clean) <= max_chars:
        return clean

    mode = (focus_mode or "auto").lower().strip()
    if mode == "objectives":
        pattern = r"(?:^|\n)\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:objectives?|aims?\s+and\s+objectives?|research\s+objectives?|specific\s+aims?|research\s+questions?|purpose\s+of\s+the\s+study)\b"
    elif mode == "gaps":
        pattern = r"(?:^|\n)\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:research\s+gaps?|statement\s+of\s+the\s+problem|problem\s+statement|limitations?|future\s+work|recommendations?|scope\s+and\s+limitations?)\b"
    else:
        pattern = None

    chunks: List[str] = []
    if pattern:
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            start = max(0, m.start() - 200)
            end = min(len(clean), m.end() + 3500)
            chunks.append(clean[start:end])
            if sum(len(c) for c in chunks) >= max_chars:
                break

    if chunks:
        return "\n\n---\n\n".join(chunks)[:max_chars]

    # Smart full-thesis sampling: beginning (abstract/intro/objectives), middle (methods/results), end (discussion/conclusion/future work)
    third = max_chars // 3
    mid_start = max(0, len(clean) // 2 - third // 2)
    return (
        clean[:third]
        + "\n\n--- [MIDDLE SECTION] ---\n\n"
        + clean[mid_start : mid_start + third]
        + "\n\n--- [CONCLUSION / FUTURE WORK] ---\n\n"
        + clean[-third:]
    )


def _fallback_titles_from_text(excerpt: str, focus_mode: str, count: int) -> List[Dict[str, str]]:
    """Deterministic fallback if no LLM key is configured or LLM fails."""
    words = [w for w in re.findall(r"\b[A-Za-z]{4,}\b", excerpt) if w.lower() not in {"this", "that", "with", "from", "were", "have", "which", "their", "study", "thesis", "research"}]
    top_terms = list(dict.fromkeys(words[:12]))
    topic_phrase = " ".join(top_terms[:4]).title() if top_terms else "Empirical Systems Analysis"
    mode_label = "Objective" if focus_mode == "objectives" else ("Gap" if focus_mode == "gaps" else "Finding")
    return [
        {
            "title": f"{topic_phrase}: A {mode_label}-Driven Investigation",
            "rationale": f"Derived from thesis {focus_mode} analysis.",
            "focus_source": focus_mode,
        }
        for _ in range(min(3, count))
    ]


async def extract_articles_from_thesis(
    *,
    thesis_text: str,
    focus_mode: str = "auto",
    num_articles: int = 5,
    provider_name: str = "groq",
    model_name: str = "openai/gpt-oss-120b",
    api_key: Optional[str] = None,
    refs_per_article: int = 5,
) -> Dict[str, Any]:
    """
    Analyze thesis text (by objectives, gaps, or smart full-thesis scan),
    generate publishable article titles, and fetch relevant verified references for each title.
    """
    mode = (focus_mode or "auto").lower().strip()
    if mode not in ("objectives", "gaps", "auto"):
        mode = "auto"

    excerpt = _extract_focused_excerpt(thesis_text, mode)
    if mode == "objectives":
        focus_instruction = (
            "Focus specifically on the thesis OBJECTIVES, AIMS, and RESEARCH QUESTIONS. "
            "Turn each distinct objective into a standalone, publishable peer-reviewed journal article title."
        )
    elif mode == "gaps":
        focus_instruction = (
            "Focus specifically on the RESEARCH GAPS, LIMITATIONS, and FUTURE WORK identified in the thesis. "
            "Turn each distinct gap into a standalone, publishable peer-reviewed journal article title."
        )
    else:
        focus_instruction = (
            "Smartly analyze the ENTIRE thesis (abstract, objectives, gaps, methodology, results, and future work) "
            "and identify the strongest standalone, publishable peer-reviewed journal article titles."
        )

    prompt = f"""You are an experienced academic editor helping a researcher extract standalone journal articles from an existing thesis.

TASK:
{focus_instruction}

Generate {num_articles} distinct, concrete, non-overlapping academic article titles based ONLY on the thesis excerpt below.
For each title, provide:
- "title": A clear, descriptive noun-phrase academic article title (no hype or clickbait).
- "rationale": 1-2 sentences explaining which specific objective, gap, or finding in the thesis this article addresses.
- "focus_source": One of "objective", "gap", or "finding".

Respond with STRICT VALID JSON array only (no markdown fences, no commentary):
[
  {{
    "title": "...",
    "rationale": "...",
    "focus_source": "objective"
  }}
]

THESIS EXCERPT:
\"\"\"
{excerpt}
\"\"\"
"""

    articles: List[Dict[str, Any]] = []
    provider_cls = PROVIDER_REGISTRY.get((provider_name or "groq").lower().strip()) or PROVIDER_REGISTRY.get("groq")
    try:
        provider = provider_cls()
        raw_out = provider.generate(
            prompt=prompt,
            model=model_name or "",
            stream=False,
            api_key=api_key,
            temperature=0.5,
        )
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_out or "").strip(), flags=re.MULTILINE)
        match = re.search(r"\[[\s\S]*\]", cleaned)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, list):
                articles = [
                    {
                        "title": str(item.get("title", "")).strip(),
                        "rationale": str(item.get("rationale", "")).strip(),
                        "focus_source": str(item.get("focus_source", mode)).strip(),
                    }
                    for item in parsed
                    if isinstance(item, dict) and item.get("title")
                ][:num_articles]
    except Exception:
        articles = []

    if not articles:
        articles = _fallback_titles_from_text(excerpt, mode, num_articles)

    # Fetch relevant verified references for each extracted article title
    for art in articles:
        try:
            refs = auto_research_topic(title=art["title"], limit=refs_per_article)
            art["references"] = refs
        except Exception:
            art["references"] = []

    return {
        "focus_mode": mode,
        "extracted_count": len(articles),
        "articles": articles,
    }
