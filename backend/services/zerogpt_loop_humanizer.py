"""
services/zerogpt_loop_humanizer.py — Iterative rewrite + detector-feedback pipeline.

Design notes
- Pass 1 rewrites each paragraph with an LLM in a plain scholarly register.
- Optional verification checks the result with ZeroGPT and surgically rewrites
  flagged sentences, keeping ONLY the best-scoring candidate (regressions are discarded).
- A failed detector call means "unverified". It is never reported as 0% AI.
- The text returned to the user is never run through the detector sanitizer.
- Scores are a snapshot from one detector at one moment, not a guarantee. They vary
  between runs and rarely transfer to other detectors.
"""

from __future__ import annotations

import re
import time
import logging
from typing import Any, Optional, List, Dict, Tuple

from services.providers.manager import provider_manager
from services.content_preserver import ContentPreserver
from services.humanize_progress import emit_progress, is_job_cancelled
from services.zerogpt_service import check_zerogpt
from services.quality_analyzer import WritingQualityAnalyzer

logger = logging.getLogger(__name__)

REWRITE_SYSTEM_PROMPT = """You are a ghost-drafter for academic and technical journal/conference papers. Your output must read like a paper written by a human researcher in the 2000s–2010s, before generative AI. Match a plain house style rather than trying to sound "helpful" or "engaging."

RULES:
1. VOICE & CONNECTIONS: Direct, concrete academic phrasing ("we use / we obtain", "this study examines", passive voice for procedures) with clean grammar and exact spelling (NEVER inject typos, missing articles, broken syntax, or contradictions). Prefer connectors: Thus, Hence, Therefore, However, By contrast, Based on..., According to..., As shown in...
2. SENTENCE & PARAGRAPH BURSTINESS: Vary paragraph sizes sharply and mix sentence lengths unevenly—alternate blunt 6–11 word declarative claims with 32–52 word multi-clause sentences. Never leave 4+ consecutive sentences of similar length, and rotate sentence openers across conditions, parameters, authors, and mechanisms.
3. FORBIDDEN LLM TELLS: Never use delve, tapestry, landscape (figurative), realm, pivotal, paramount, leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "it is worth noting", "it is important to note that", "plays a vital/crucial/pivotal role", "a testament to", "navigate the complexities", "paves the way", "in the ever-evolving", participial tails (", highlighting...", ", underscoring...", ", demonstrating..."), stock paragraph openers ("Moreover,", "Additionally,", "In conclusion,"), rule-of-three lists as a habit, "not only... but also", "X, not Y" reversal slogans, rhetorical questions, em dashes, or moralizing paragraph endings.
4. CONCRETENESS & CITATIONS: Every paragraph must retain concrete specifics (numbers with units, named tools/methods, citations, or defined terms). Maintain the exact existing citation style (e.g., (Johnson et al., 2022) or Author (2022) — do NOT convert author-year citations to [1] bracketed style). Keep every sample size, p-value, number, and placeholder token like __AID_TOKEN_X__ or __CORE_TOKEN_X__ verbatim.
5. OUTPUT: Only the rewritten prose. No markdown fences, no bold inside paragraphs, no introductions."""

TARGETED_REWRITE_SYSTEM_PROMPT = """You are a ghost-drafter revising specific sentences flagged by a detector so they read like authentic 2000s–2010s peer-reviewed writing before generative AI.

RULES:
1. Rewrite ONLY the flagged sentences, restructuring them unevenly (mix 8–12 word statements with 30–50 word multi-clause sentences) with plain scholarly phrasing.
2. Eliminate ALL AI clichés (delve, tapestry, landscape, realm, pivotal, paramount, leverage, harness, foster, underscore, showcase, seamless, intricate, "plays a pivotal role", "a testament to", rule-of-three lists, "not only... but also", "X, not Y", em dashes).
3. Maintain the exact existing citation style (never convert `(Author, Year)` to `[1]`) and keep all citations, statistics, numbers, units, and placeholder tokens (__AID_TOKEN_X__) verbatim. Do not invent facts.
4. Output the complete passage with only the flagged sentences replaced. No introductions."""


def _clean_llm_output(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    s = re.sub(r"^(?:Here\s+is|Below\s+is|The\s+following\s+is)[^\n]*\n+", "", s, flags=re.IGNORECASE)
    return s


def _build_paragraph_rewrite_prompt(
    paragraph: str,
    tone: str = "academic",
    custom_instructions: Optional[str] = None,
    protected_tokens_info: Optional[str] = None,
) -> str:
    if tone in ("academic", "journal_ready"):
        tone_guidance = "Maintain an authoritative scholarly register suitable for a peer-reviewed journal."
    elif tone in ("simple_english", "simplified"):
        tone_guidance = "Use clear, direct, plain English without jargon. Short, active sentences."
    elif tone in ("conversational", "casual"):
        tone_guidance = "Write in a natural voice, as an experienced researcher explaining the work directly."
    else:
        tone_guidance = "Write with natural scholarly clarity and restraint."

    token_note = f"\n\nPROTECTED TOKENS:\n{protected_tokens_info}\nPreserve every placeholder token exactly as written." if protected_tokens_info else ""
    custom_note = f"\n\nADDITIONAL USER INSTRUCTIONS:\n{custom_instructions}" if custom_instructions else ""

    return f"""Rewrite the following text so it reads as natural human prose with varied sentence rhythm:

TONE: {tone_guidance}{token_note}{custom_note}

TEXT TO REWRITE:
\"\"\"
{paragraph}
\"\"\"

Output ONLY the rewritten prose."""


def _build_targeted_rewrite_prompt(full_text: str, flagged_sentences: List[str]) -> str:
    flagged_list = "\n".join(f'  {i + 1}. "{s}"' for i, s in enumerate(flagged_sentences))
    return f"""These sentences were flagged as machine-like by a detector:

{flagged_list}

FULL CURRENT TEXT:
\"\"\"
{full_text}
\"\"\"

Rewrite the full passage, replacing ONLY the flagged sentences. Preserve all citations, statistics and tokens verbatim. Return ONLY the updated text."""


def _score_of(report: Dict[str, Any]) -> Optional[float]:
    """Return a real score, or None when the detector failed."""
    if not report.get("ok"):
        return None
    v = report.get("fake_percentage")
    return float(v) if v is not None else None


def _resolve_loop_provider(provider: Optional[str], model: Optional[str]) -> Tuple[str, Optional[str]]:
    prov_clean = (provider or "").lower().strip()
    mod_clean = (model or "").strip()
    if mod_clean.lower() in ("default", "zerogpt-feedback-loop", "iterative-humanizer") or mod_clean.lower().startswith(("zerogpt-", "kiwix-", "iterative-")):
        mod_clean = ""

    if not prov_clean or prov_clean in ("auto", "zerogpt_loop", "zerogpt-loop", "loop", "iterative"):
        if mod_clean:
            low = mod_clean.lower()
            if low.startswith(("gemini-", "gemma-")):
                return "gemini", mod_clean
            if low.startswith(("nvidia/", "google/gemma-", "mistralai/", "z-ai/", "minimaxai/", "moonshotai/")):
                return "nvidia", mod_clean
            if ":free" in low:
                return "openrouter", mod_clean
        return "auto", (mod_clean or None)
    return prov_clean, (mod_clean or None)


def run_zerogpt_loop_pipeline(
    text: str,
    tone: str = "academic",
    provider: str = "auto",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    custom_keywords: Optional[List[str]] = None,
    custom_instructions: Optional[str] = None,
    max_iterations: int = 3,
    target_ai_percent: float = 15.0,
    section_type: Optional[str] = None,
    verify: bool = True,
    until_zero: bool = False,
) -> Dict[str, Any]:
    start_ts = time.time()
    raw_input = text.strip() if text else ""
    if not raw_input:
        return {"success": False, "error": "Input text cannot be empty.",
                "original": "", "humanized": "", "humanizedText": ""}

    if until_zero:
        verify = True
        target_ai_percent = 0.0
        max_iterations = 50
    else:
        max_iterations = max(0, min(int(max_iterations), 5))
    iteration_log: List[Dict[str, Any]] = []
    tested_loop_versions: List[Dict[str, Any]] = []

    # Step 1: protect citations / numbers / keywords
    masked_text, token_map = ContentPreserver.protect(raw_input, custom_keywords=custom_keywords)
    emit_progress(
        10,
        "Protected citations & metrics",
        f"Masked {len(token_map)} items; starting paragraph-level rewriting...",
        phase="protect",
        metrics={"protectedCount": len(token_map)},
    )
    tokens_info = None
    if token_map:
        samples = list(token_map.keys())[:10]
        tokens_info = f"Protected placeholder tokens present: {', '.join(samples)}. Preserve them exactly."

    target_provider, clean_model = _resolve_loop_provider(provider, model)
    used_provider = target_provider
    used_model = clean_model or "default"

    # Step 2: paragraph-level rewrite
    paragraphs = [p.strip() for p in masked_text.split("\n\n") if p.strip()]
    rewritten: List[str] = []
    failed_paragraphs = 0

    total_p = max(1, len(paragraphs))
    for p_idx, para in enumerate(paragraphs):
        emit_progress(
            18 + int((34 * p_idx) / total_p),
            f"Rewriting paragraph {p_idx + 1}/{total_p}",
            f"Synthesizing varied cadence via {target_provider}...",
            phase="draft",
        )
        if len(para.split()) < 6:
            rewritten.append(para)
            continue
        prompt = f"{REWRITE_SYSTEM_PROMPT}\n\n" + _build_paragraph_rewrite_prompt(
            para, tone, custom_instructions, tokens_info
        )
        try:
            out, used_provider, used_model, _ = provider_manager.generate(
                prompt=prompt, provider=target_provider, model=clean_model,
                api_key=api_key, temperature=0.6, exclude_offline=True,
            )
            rewritten.append(_clean_llm_output(out))
        except Exception as exc:
            logger.warning("Pass 1 rewrite failed on paragraph: %s", exc)
            failed_paragraphs += 1
            rewritten.append(para)

    recombined = "\n\n".join(rewritten)
    restored, _ = ContentPreserver.restore(recombined, token_map)

    # Safety net: never return an empty string — fall back to raw input
    best_text = restored.strip() if restored and restored.strip() else raw_input
    best_report: Dict[str, Any] = {}
    best_score: Optional[float] = None

    # Step 3: initial verification
    if verify:
        emit_progress(
            58,
            "Scoring initial draft on ZeroGPT",
            "Sending rewritten text to live detector...",
            phase="zerogpt",
        )
        best_report = check_zerogpt(best_text)      # sanitizes internally for the detector
        best_score = _score_of(best_report)
        if best_score is not None:
            tested_loop_versions.append({
                "label": f"Initial Rewrite ({best_score}% AI)",
                "strategy": "initial_rewrite",
                "text": best_text,
                "report": dict(best_report),
            })
        emit_progress(
            66,
            f"ZeroGPT Pass 1: {best_score}% AI" if best_score is not None else "ZeroGPT Pass 1: Unverified",
            f"{len(best_report.get('flagged_sentences', []))} flagged sentences",
            phase="zerogpt",
            metrics={"zerogptPercent": best_score},
        )
        iteration_log.append({
            "iteration": 0, "phase": "initial_rewrite",
            "ai_percent": best_score, "verified": best_report.get("ok", False),
            "flagged_count": len(best_report.get("flagged_sentences", [])),
            "feedback": best_report.get("feedback", ""),
            "error": best_report.get("error"),
        })

    # Step 4: targeted refinement, keeping only improvements
    iteration = 0
    while (
        verify
        and best_score is not None
        and best_score > target_ai_percent
        and best_report.get("flagged_sentences")
        and iteration < max_iterations
        and not is_job_cancelled()
    ):
        iteration += 1
        flagged = [s.strip() for s in best_report["flagged_sentences"] if len(s.strip()) > 8][:6]
        if not flagged:
            break

        masked_current, iter_map = ContentPreserver.protect(best_text, custom_keywords=custom_keywords)
        emit_progress(
            min(92, 68 + iteration * 6),
            f"Targeted refinement pass {iteration}/{max_iterations}",
            f"Rewriting {len(flagged)} ZeroGPT-flagged sentences via {target_provider}...",
            phase="draft",
        )
        prompt = f"{TARGETED_REWRITE_SYSTEM_PROMPT}\n\n" + _build_targeted_rewrite_prompt(masked_current, flagged)

        try:
            out, used_provider, used_model, _ = provider_manager.generate(
                prompt=prompt, provider=target_provider, model=clean_model,
                api_key=api_key, temperature=0.7, exclude_offline=True,
            )
            candidate, _ = ContentPreserver.restore(_clean_llm_output(out), iter_map)
        except Exception as exc:
            logger.warning("Targeted rewrite pass %d failed: %s", iteration, exc)
            iteration_log.append({"iteration": iteration, "phase": "targeted_refinement",
                                  "ai_percent": best_score, "verified": False,
                                  "flagged_count": len(flagged), "feedback": "Rewrite call failed",
                                  "error": str(exc), "accepted": False})
            break

        if len(candidate.split()) < len(best_text.split()) * 0.6:
            iteration_log.append({"iteration": iteration, "phase": "targeted_refinement",
                                  "ai_percent": best_score, "verified": False,
                                  "flagged_count": len(flagged),
                                  "feedback": "Candidate discarded (too short)", "accepted": False})
            continue

        time.sleep(1.5)  # be polite to the detector; routes run this in a threadpool
        cand_report = check_zerogpt(candidate)
        cand_score = _score_of(cand_report)

        if cand_score is None:
            iteration_log.append({"iteration": iteration, "phase": "targeted_refinement",
                                  "ai_percent": None, "verified": False,
                                  "flagged_count": 0, "feedback": cand_report.get("feedback", ""),
                                  "error": cand_report.get("error"), "accepted": False})
            break  # detector went away; keep best verified text

        accepted = cand_score < best_score
        emit_progress(
            min(95, 71 + iteration * 6),
            f"ZeroGPT Pass {iteration + 1}: {cand_score}% AI",
            f"{'Accepted improvement' if accepted else 'Kept best prior'} ({len(cand_report.get('flagged_sentences', []))} flagged)",
            phase="zerogpt",
            metrics={"zerogptPercent": cand_score if accepted else best_score},
        )
        iteration_log.append({"iteration": iteration, "phase": "targeted_refinement",
                              "ai_percent": cand_score, "verified": True,
                              "flagged_count": len(cand_report.get("flagged_sentences", [])),
                              "feedback": cand_report.get("feedback", ""), "accepted": accepted})
        tested_loop_versions.append({
            "label": f"Pass {iteration + 1} ({cand_score}% AI)",
            "strategy": f"refinement_pass_{iteration}",
            "text": candidate,
            "report": dict(cand_report),
        })
        if accepted:
            best_text, best_report, best_score = candidate, cand_report, cand_score

    verified = bool(verify and best_score is not None)
    zg_report: Optional[Dict[str, Any]] = None
    if verify:
        zg_report = dict(best_report) if best_report else {"ok": False, "fake_percentage": None,
                                                           "ai_percentage": None, "feedback": "Unverified"}
        zg_report["checked_at"] = int(time.time())

    versions_out: List[Dict[str, Any]] = []
    seen_loop_norms = set()
    for cand_v in sorted(
        tested_loop_versions,
        key=lambda item: float((item.get("report") or {}).get("fake_percentage", 999.0)),
    ):
        txt_v = (cand_v.get("text") or "").strip()
        n_v = " ".join(txt_v.lower().split())
        if not txt_v or n_v in seen_loop_norms:
            continue
        seen_loop_norms.add(n_v)
        rep_v = cand_v.get("report") or {}
        sc_v = _score_of(rep_v)
        versions_out.append({
            "id": f"v{len(versions_out) + 1}",
            "label": cand_v["label"],
            "strategy": cand_v["strategy"],
            "text": txt_v,
            "word_count": len(txt_v.split()),
            "ai_percent": sc_v,
            "verified": sc_v is not None,
            "flagged_count": len(rep_v.get("flagged_sentences") or []),
            "surrogate_risk_percent": None,
            "semantic_similarity": None,
            "zerogpt": rep_v,
            "is_best_pick": False,
        })
    if not versions_out:
        versions_out.append({
            "id": "v1",
            "label": f"Primary Output ({best_score}% AI)" if best_score is not None else "Primary Output",
            "strategy": "zerogpt_loop",
            "text": best_text,
            "word_count": len(best_text.split()),
            "ai_percent": best_score,
            "verified": verified,
            "flagged_count": len((zg_report or {}).get("flagged_sentences") or []),
            "surrogate_risk_percent": None,
            "semantic_similarity": None,
            "zerogpt": zg_report,
            "is_best_pick": True,
        })
    else:
        versions_out[0]["is_best_pick"] = True

    quality_review = WritingQualityAnalyzer.analyze(best_text, original_text=raw_input)
    words_in = len(raw_input.split())
    words_out = len(best_text.split())

    return {
        "success": True,
        "engine": "zerogpt_loop",
        "provider": used_provider,
        "model": used_model,
        "tone": tone,
        "original": raw_input,
        "humanized": best_text,
        "rewritten": best_text,
        "originalText": raw_input,
        "humanizedText": best_text,
        "wordCount": {"original": words_in, "rewritten": words_out},
        "processingTime": round(time.time() - start_ts, 2),
        "qualityReview": quality_review,
        "zerogpt": zg_report,
        "iterationLog": iteration_log,
        "totalIterations": len(iteration_log),
        "finalAiPercent": best_score,
        "verified": verified,
        "untilZero": bool(until_zero),
        "versions": versions_out,
        "recommended_version_index": 0,
        "failedParagraphs": failed_paragraphs,
        "preservedTokensCount": len(token_map),
        "notice": "Detector scores are a single-run snapshot from one detector and do not transfer reliably to others.",
    }
