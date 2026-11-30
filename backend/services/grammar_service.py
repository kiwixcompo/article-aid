"""
services/grammar_service.py — Scholarly Grammar Checking and Auto-Correction Service.

Detects and auto-corrects:
- Spelling and typographic errors
- Grammatical issues (subject-verb agreement, tense consistency, dangling modifiers)
- Punctuation (comma splices, misplaced semicolons, unclosed quotation marks)
- Clarity and academic phrasing improvements
- Preserves citations and technical domain keywords
- Powered by centralized Multi-Provider Manager with offline deterministic fallback
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from services.providers.manager import provider_manager


def _heuristic_grammar_fallback(clean_text: str) -> dict[str, Any]:
    """
    Offline heuristic rule-based grammar and typo check when LLMs are unavailable.
    """
    issues = []
    corrected = clean_text

    rules = [
        (r"\b([Tt]his|[Tt]hat)\s+are\b", r"\1 is", "Subject-verb agreement", "grammar"),
        (r"\b([Tt]hese|[Tt]hose)\s+is\b", r"\1 are", "Subject-verb agreement", "grammar"),
        (r"\ban\s+([bcdfghjklmnpqrstvwxyz][a-z]+)\b", r"a \1", "Article usage before consonant sound", "grammar"),
        (r"\ba\s+([aeio][a-z]+)\b", r"an \1", "Article usage before vowel sound", "grammar"),
        (r"\bteh\b", "the", "Typographical error", "spelling"),
        (r"\brecieve\b", "receive", "Typographical error", "spelling"),
        (r"\bseperate\b", "separate", "Typographical error", "spelling"),
        (r"\boccured\b", "occurred", "Typographical error", "spelling"),
        (r"\s+,", ",", "Spurious space before comma", "punctuation"),
        (r"\s+\.", ".", "Spurious space before period", "punctuation"),
    ]

    issue_id = 1
    for pat, rep, explanation, issue_type in rules:
        matches = list(re.finditer(pat, corrected, flags=re.IGNORECASE))
        for m in matches:
            orig = m.group(0)
            corr = re.sub(pat, rep, orig, flags=re.IGNORECASE)
            issues.append({
                "id": issue_id,
                "original": orig,
                "corrected": corr,
                "type": issue_type,
                "explanation": explanation,
            })
            issue_id += 1
        corrected = re.sub(pat, rep, corrected, flags=re.IGNORECASE)

    score = max(70, 100 - (len(issues) * 5))
    return {
        "original_text": clean_text,
        "corrected_text": corrected,
        "issues": issues,
        "issues_count": len(issues),
        "grammar_score": score,
    }


def check_and_correct_grammar(
    text: str,
    provider_name: str = "groq",
    model_name: str = "openai/gpt-oss-120b",
    api_key: Optional[str] = None,
) -> dict[str, Any]:
    """
    Run detailed academic grammar check, returning:
    - corrected_text: Full auto-corrected text
    - issues: list of individual issues with original snippet, corrected snippet, and rule explanation
    - score: 0-100 grammar health score
    """
    clean_text = text.strip()
    if not clean_text:
        return {
            "original_text": text,
            "corrected_text": text,
            "issues": [],
            "issues_count": 0,
            "grammar_score": 100,
        }

    prompt = f"""You are a professional academic copyeditor and master grammarian for a high-impact peer-reviewed journal.

Analyze the following manuscript excerpt for all grammar, spelling, punctuation, and clarity errors.
Provide the full corrected version and an itemized list of every correction made with clear explanations.

CRITICAL RULES:
1. PRESERVE ALL CITATIONS (e.g., `(Smith et al., 2021)` or `[1]`) AND NUMERICAL DATA EXACTLY.
2. DO NOT rewrite the content into a different style; focus strictly on grammatical correctness, spelling, punctuation, and clarity.
3. Use simple, precise grammar explanations.

Input Passage:
\"\"\"
{clean_text}
\"\"\"

Respond strictly in valid JSON matching this exact structure:
{{
  "corrected_text": "The entire text with all grammatical corrections applied.",
  "grammar_score": 92,
  "issues": [
    {{
      "id": 1,
      "original": "the exact error snippet from input",
      "corrected": "the corrected replacement snippet",
      "type": "grammar | spelling | punctuation | clarity",
      "explanation": "Clear reason for the correction (e.g. Subject-verb agreement, missing comma, misspelled word)."
    }}
  ]
}}

Return ONLY valid JSON with no markdown fences, no conversational preamble.
"""

    try:
        response_text, used_prov, used_mod, dur = provider_manager.generate(
            prompt=prompt,
            provider=provider_name or "auto",
            model=model_name or "openai/gpt-oss-120b",
            api_key=api_key,
        )

        clean_json = re.sub(r"^```(?:json)?\s*", "", response_text.strip(), flags=re.MULTILINE)
        clean_json = re.sub(r"```\s*$", "", clean_json.strip(), flags=re.MULTILINE).strip()

        data = json.loads(clean_json)
        corrected_text = data.get("corrected_text") or clean_text
        issues = data.get("issues") or []
        score = int(data.get("grammar_score", 95))
        return {
            "original_text": clean_text,
            "corrected_text": corrected_text,
            "issues": issues,
            "issues_count": len(issues),
            "grammar_score": max(0, min(100, score)),
            "provider": used_prov,
            "model": used_mod,
        }
    except Exception as exc:
        # If LLM generation or parsing fails, return heuristic rule-based correction rather than crashing
        fallback_res = _heuristic_grammar_fallback(clean_text)
        fallback_res["provider"] = "offline_fallback"
        fallback_res["note"] = f"Heuristic analysis applied (LLM unavailable: {exc})"
        return fallback_res
