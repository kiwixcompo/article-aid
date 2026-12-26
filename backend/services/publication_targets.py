"""
services/publication_targets.py — Publication target presets.

ResearchGate is a preprint repository, not a peer-reviewed journal. When the
user picks ResearchGate as the publication target, the project gets the exact
format profile that ResearchGate asks for on upload, so headings, drafting,
quality checks, export, and publishing all follow that target.
"""

from __future__ import annotations

import copy

RESEARCHGATE_NAME = "ResearchGate"
RESEARCHGATE_URL = "https://www.researchgate.net"

RESEARCHGATE_SECTIONS = [
    {"name": "Abstract", "word_limit": 300},
    {"name": "Introduction", "word_limit": 900},
    {"name": "Literature Review", "word_limit": 1200},
    {"name": "Methodology", "word_limit": 1100},
    {"name": "Results", "word_limit": 1200},
    {"name": "Discussion", "word_limit": 1200},
    {"name": "Conclusion", "word_limit": 500},
    {"name": "References", "word_limit": 0},
]

RESEARCHGATE_PROFILE = {
    "journal_name": RESEARCHGATE_NAME,
    "journal_url": RESEARCHGATE_URL,
    "target_type": "researchgate",
    "citation_style": "APA 7th",
    "abstract_type": "Unstructured (single paragraph, 300 words max)",
    "sections": RESEARCHGATE_SECTIONS,
    "word_limits": {
        "Abstract": 300,
        "Introduction": 900,
        "Literature Review": 1200,
        "Methodology": 1100,
        "Results": 1200,
        "Discussion": 1200,
        "Conclusion": 500,
        "References": 0,
        "default": 1200,
        "total": 9500,
    },
    "export_template": "researchgate",
    "keywords_required": "3 to 6 keywords",
    "notes": (
        "ResearchGate preprint format: upload one PDF with the title, author names "
        "and affiliations, a one-paragraph abstract (max 300 words), 3-6 keywords, "
        "the main text with its sections, figures and tables, and an APA 7th "
        "reference list. Add the DOI or Zenodo link when you publish."
    ),
}

_RESEARCHGATE_ALIASES = {
    "researchgate",
    "research gate",
    "researchgate preprint",
    "researchgate.net",
}


def is_researchgate(journal_name: str | None) -> bool:
    return (journal_name or "").strip().lower() in _RESEARCHGATE_ALIASES


def researchgate_profile() -> dict:
    """Return a fresh copy of the ResearchGate format profile."""
    return copy.deepcopy(RESEARCHGATE_PROFILE)


def apply_target_profile(journal_name: str | None, profile: dict | None) -> dict:
    """Fill ResearchGate format defaults when the target is ResearchGate."""
    current = dict(profile or {})
    if not is_researchgate(journal_name):
        return current
    base = researchgate_profile()
    for key, value in current.items():
        if value not in (None, "", [], {}):
            base[key] = value
    return base
