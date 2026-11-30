"""
Quality Service — word-count checks, keyword extraction, and compliance auditing.

Dependencies:
  - scikit-learn + numpy  (optional; used for TF-IDF keyword extraction)
  Falls back to simple frequency counting if sklearn is not available.
"""

from __future__ import annotations

import re
import string
from collections import Counter

# ---------------------------------------------------------------------------
# Stopwords (minimal built-in list; extended if nltk is available)
# ---------------------------------------------------------------------------

_STOPWORDS: set[str] = {
    "a", "an", "the", "and", "or", "but", "if", "in", "on", "at", "to",
    "for", "of", "with", "by", "from", "is", "was", "are", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "could", "should", "may", "might", "shall", "can", "not",
    "no", "nor", "so", "yet", "both", "either", "neither", "than", "then",
    "that", "this", "these", "those", "it", "its", "as", "up", "out",
    "also", "into", "through", "during", "before", "after", "above",
    "below", "between", "each", "few", "more", "most", "other", "some",
    "such", "only", "own", "same", "than", "too", "very", "just", "about",
    "which", "who", "whom", "how", "when", "where", "why", "what", "all",
    "any", "our", "their", "there", "they", "we", "he", "she", "you",
    "i", "me", "him", "her", "us", "them", "my", "your", "his", "however",
    "thus", "while", "although", "therefore", "whereas", "hence", "study",
    "results", "based", "data", "using", "used", "use",
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> list[str]:
    """Lowercase and tokenize text, stripping punctuation."""
    text = text.lower()
    text = re.sub(r"[" + re.escape(string.punctuation) + r"]+", " ", text)
    return [t for t in text.split() if len(t) > 2 and t not in _STOPWORDS]


def _count_words(text: str) -> int:
    """Count whitespace-delimited words in text."""
    return len(text.split())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_word_counts(
    sections: list[dict],
    journal_profile: dict,
) -> list[dict]:
    """
    Check word counts for each section against journal limits.

    Parameters
    ----------
    sections : list[dict]
        Each dict must have at least 'name' and 'content' keys.
    journal_profile : dict
        Dict with 'word_limits': {section_name: int, 'default': int}.

    Returns
    -------
    list[dict]
        One entry per section:
        {section_name, word_count, limit, status}
        status ∈ {"ok", "warning", "over"}
    """
    word_limits: dict = journal_profile.get("word_limits", {})
    default_limit: int = int(word_limits.get("default", 0))
    report: list[dict] = []

    for sec in sections:
        name: str = sec.get("name", "")
        content: str = sec.get("content", "")
        word_count = _count_words(content)
        limit = int(word_limits.get(name, default_limit))

        if limit <= 0:
            status = "ok"  # no limit defined
        elif word_count <= limit:
            # within 90 % → ok; 90–100 % → warning
            ratio = word_count / limit
            status = "ok" if ratio <= 0.90 else "warning"
        else:
            status = "over"

        report.append(
            {
                "section_name": name,
                "word_count": word_count,
                "limit": limit if limit > 0 else None,
                "status": status,
            }
        )

    return report


def extract_keywords(text: str, top_n: int = 10) -> list[str]:
    """
    Extract the top *top_n* keywords from *text*.

    Uses TF-IDF via scikit-learn when available; falls back to term-frequency
    counting filtered by the built-in stopword list.

    Parameters
    ----------
    text : str
        Input text.
    top_n : int
        Number of keywords to return.

    Returns
    -------
    list[str]
        Top keywords, most significant first.
    """
    if not text.strip():
        return []

    # --- Attempt sklearn TF-IDF (single document → IDF is trivially 1,
    #     but we can still use TF + sublinear scaling for ranking) ----------
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        import numpy as np  # noqa: F401 — imported to confirm numpy is available

        vectorizer = TfidfVectorizer(
            stop_words=list(_STOPWORDS),
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]{2,}\b",
            sublinear_tf=True,
            max_features=200,
        )
        tfidf_matrix = vectorizer.fit_transform([text])
        feature_names: list[str] = vectorizer.get_feature_names_out().tolist()
        scores = tfidf_matrix.toarray()[0]
        ranked = sorted(zip(scores, feature_names), reverse=True)
        return [word for _, word in ranked[:top_n]]

    except Exception:
        pass  # fall through to simple frequency approach

    # --- Fallback: frequency count of non-stopword tokens ------------------
    tokens = _tokenize(text)
    counter = Counter(tokens)
    return [word for word, _ in counter.most_common(top_n)]


def check_compliance(
    project: dict,
    sections: list[dict],
    journal_profile: dict,
) -> dict:
    """
    Run all compliance checks against the journal profile.

    Checks performed:
    1. Required sections are present.
    2. Word limits are not exceeded.
    3. Citation style is consistent (simple heuristic).

    Parameters
    ----------
    project : dict
        Project metadata.
    sections : list[dict]
        Article sections [{name, content}, ...].
    journal_profile : dict
        Dict with: sections (list[str]), word_limits (dict), citation_style (str).

    Returns
    -------
    dict
        {passed: bool, issues: [str]}
    """
    issues: list[str] = []
    section_names: set[str] = {s.get("name", "") for s in sections}

    # 1. Required sections
    required: list[str] = journal_profile.get("sections", [])
    for req in required:
        if req not in section_names:
            issues.append(f"Missing required section: '{req}'")

    # 2. Word limits
    wc_report = check_word_counts(sections, journal_profile)
    for entry in wc_report:
        if entry["status"] == "over":
            issues.append(
                f"Section '{entry['section_name']}' exceeds word limit "
                f"({entry['word_count']} / {entry['limit']} words)."
            )
        elif entry["status"] == "warning":
            issues.append(
                f"Section '{entry['section_name']}' is near word limit "
                f"({entry['word_count']} / {entry['limit']} words)."
            )

    # 3. Citation style heuristic
    citation_style: str = (journal_profile.get("citation_style") or "").upper()
    if citation_style and sections:
        full_text = " ".join(s.get("content", "") for s in sections)
        if citation_style == "APA" and re.search(r"\[\d+\]", full_text):
            issues.append(
                "Citation style appears to use numeric brackets [1] but journal "
                "requires APA (author-year) style."
            )
        elif citation_style in {"VANCOUVER", "NLM"} and re.search(
            r"\(\w+,\s*\d{4}\)", full_text
        ):
            issues.append(
                f"Citation style appears to use author-year format but journal "
                f"requires {citation_style} (numeric) style."
            )

    passed = len(issues) == 0
    return {"passed": passed, "issues": issues}
