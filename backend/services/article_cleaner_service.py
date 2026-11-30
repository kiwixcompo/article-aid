"""
services/article_cleaner_service.py — End-to-End Post-Draft Article Cleaner.

Executes a 4-stage publish-readiness pipeline across an entire generated manuscript:
  1. Reference & Citation Audit + Auto-Sync: validates every inline citation against
     the project reference ledger, flags/recovers ungrounded markers, identifies uncited
     references, and builds a clean sorted bibliography.
  2. Formatting, Text, Figures & Tables Normalization: converts stray HTML fragments cleanly,
     repairs pipe tables and standalone Table/Figure captions, strips stray LLM fences/preambles,
     and deduplicates spacing/adjacent repeated words.
  3. Section-by-Section ZeroGPT Scan + Reiterate-to-0% Stealth/Kiwix Humanization: checks live
     ZeroGPT per section, skips already-0% sections, and reiterates Stealth/Kiwix surgery on
     flagged sections toward 0% AI while locking citations, numbers, figures, and tables.
  4. Publication Grammar & Quality Polish + Final Detector Verification: runs grammar/spelling
     fixes (mechanical/punctuation/spelling safe-apply without altering citations) plus final
     WritingQualityAnalyzer, ZeroGPT, and (when configured) Undetectable AI audit.
"""
from __future__ import annotations

import html as html_lib
import logging
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from services.citation_service import verify_inline_citations
from services.grammar.checker import grammar_checker
from services.humanize_progress import emit_progress, is_job_cancelled
from services.kiwix_humanizer import run_kiwix_pipeline
from services.pre_ai_guard import _extract_required_items, recover_missing_citations
from services.quality_analyzer import WritingQualityAnalyzer
from services.stealth_humanizer import run_stealth_pipeline
from services.table_utils import (
    _extract_figures,
    _extract_tables,
    restore_and_repair_tables_and_figures,
)
from services.undetectable_detector_service import get_undetectable_key, run_multi_detector_audit
from services.zerogpt_service import check_zerogpt

logger = logging.getLogger(__name__)


def _html_to_clean_text(raw: str) -> str:
    """Convert TipTap HTML or mixed HTML/Markdown cleanly into normalized plain/Markdown prose."""
    s = (raw or "").strip()
    if not s:
        return ""
    if "<" not in s or ">" not in s:
        return s.replace("\r\n", "\n").strip()

    # Preserve simple HTML tables into Markdown pipe format before stripping block tags
    def _conv_html_table(match: re.Match) -> str:
        tbl_html = match.group(0)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl_html, flags=re.I | re.S)
        md_rows: List[str] = []
        for r_idx, r_html in enumerate(rows):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r_html, flags=re.I | re.S)
            if not cells:
                continue
            cleaned_cells = [
                re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                for c in cells
            ]
            md_rows.append("| " + " | ".join(cleaned_cells) + " |")
            if r_idx == 0:
                md_rows.append("| " + " | ".join("---" for _ in cleaned_cells) + " |")
        return ("\n\n" + "\n".join(md_rows) + "\n\n") if md_rows else ""

    s = re.sub(r"<table[^>]*>.*?</table>", _conv_html_table, s, flags=re.I | re.S)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</?(?:p|div|li|h[1-6]|blockquote)[^>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def _normalize_article_formatting(raw_text: str) -> Tuple[str, Dict[str, int]]:
    """
    Deterministic formatting cleanup for text, Markdown tables, and Table/Figure captions.
    Returns (cleaned_text, stats_dict).
    """
    text = _html_to_clean_text(raw_text)
    if not text:
        return "", {"tables_repaired": 0, "figures_repaired": 0, "formatting_fixes": 0}

    fixes = 0
    before = text

    # Strip accidental code fences or boilerplate LLM intro lines
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text).strip()
    text = re.sub(
        r"^(?:Here is the (?:cleaned|rewritten|revised)[^:\n]*:\s*\n+)+",
        "",
        text,
        flags=re.I,
    )
    # Collapse repeated horizontal whitespace & unicode dash glitches
    text = text.replace("\u2011", "-").replace("\u00a0", " ")
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Remove stray spaces before punctuation
    text = re.sub(r"[ \t]+([,.;:!?])", r"\1", text)
    # Deduplicate accidentally doubled words ("the the", "effective effective")
    text = re.sub(r"\b([A-Za-z]{2,})\s+\1\b", r"\1", text, flags=re.I)
    # Normalize Table X. / Figure Y. captions spacing cleanly and detach from fused table pipe tails
    text = re.sub(
        r"\|\s+(?=(?:\*\*|__)?(?:Fig(?:ure)?\.?|Table)\s+\d+[.:])",
        "|\n\n",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"(?m)^\s*(?:\*\*|__)?(Table|Figure|Fig\.?)\s+(\d+)\s*([.:])\s*(.+?)(?:\*\*|__)?\s*$",
        lambda m: f"{'Figure' if m.group(1).lower().startswith('fig') else 'Table'} {m.group(2)}{m.group(3)} {m.group(4).strip()}",
        text,
    )

    repaired = restore_and_repair_tables_and_figures(text, text)
    if repaired != before:
        fixes += 1

    tbl_count = len(_extract_tables(repaired))
    fig_count = len(_extract_figures(repaired))
    repaired = re.sub(r"\n{3,}", "\n\n", repaired).strip()

    return repaired, {
        "tables_repaired": tbl_count,
        "figures_repaired": fig_count,
        "formatting_fixes": fixes,
    }


def _safe_grammar_polish(text: str) -> Tuple[str, Dict[str, Any]]:
    """
    Run fast deterministic/LanguageTool grammar audit and auto-apply strictly safe
    mechanical/typo/spacing fixes without altering citations or adding AI phrasing.
    """
    if not text or len(text.split()) < 4:
        return text, {"score_before": 100, "score_after": 100, "fixed_count": 0, "remaining_issues": 0}

    # Protect tables separately so grammar spans never cross pipe rows
    report = grammar_checker.check(text, tone="academic", mode="fast", use_languagetool=True)
    issues = report.get("issues") or []
    score_before = report.get("score", 100)

    safe_issues = [
        iss for iss in issues
        if iss.get("replacement") is not None
        and (iss.get("category") or "").lower() in ("spelling", "punctuation", "typography", "grammar", "mechanics")
        and "|" not in str(iss.get("original") or "")
        and not re.search(r"\(\s*[A-Z][A-Za-z\-]+.*?\d{4}\s*\)|\[\d+\]|\d+(?:\.\d+)?%", str(iss.get("original") or ""))
    ]
    if not safe_issues:
        return text, {
            "score_before": score_before,
            "score_after": score_before,
            "fixed_count": 0,
            "remaining_issues": len(issues),
        }

    applied = grammar_checker.apply(text, safe_issues)
    polished_txt = applied.get("text") or text
    # Verify no citation or percentage regressed during grammar apply
    req_orig = _extract_required_items(text)
    if req_orig:
        polished_txt, _, _ = recover_missing_citations(text, polished_txt, req_orig)

    after_rep = grammar_checker.check(polished_txt, tone="academic", mode="fast", use_languagetool=True)
    return polished_txt, {
        "score_before": score_before,
        "score_after": after_rep.get("score", score_before),
        "fixed_count": applied.get("applied", 0),
        "remaining_issues": len(after_rep.get("issues") or []),
    }


def _build_references_bibliography(references: List[Dict[str, Any]], newly_added: List[Dict[str, Any]]) -> str:
    """Build a clean alphabetized Reference list text when updating or repairing a References section."""
    items: List[str] = []
    seen = set()
    for r in references:
        line = (r.get("formatted_apa") or r.get("raw_text") or "").strip()
        if line and line.lower() not in seen:
            seen.add(line.lower())
            items.append(line)
    for na in newly_added:
        line = (na.get("formatted_apa") or "").strip()
        if line and line.lower() not in seen:
            seen.add(line.lower())
            items.append(line)
    items.sort(key=lambda x: x.lower())
    return "\n\n".join(items)


class ArticleCleanerService:
    """
    Runs end-to-end article cleaning across all manuscript sections and references:
      1) Reference check & repair
      2) Formatting, tables, figures & text normalization
      3) Section ZeroGPT flagging + Stealth/Kiwix reiterate-to-0% humanization
      4) Grammar polish & final detector/quality verification
    """

    @classmethod
    def clean_article(
        cls,
        *,
        project_id: int,
        project_title: str,
        sections: List[Dict[str, Any]],
        references: List[Dict[str, Any]],
        engine: str = "kiwix",
        llm_provider: Optional[str] = "auto",
        stealth_tier: str = "stealth",
        custom_keywords: Optional[List[str]] = None,
        max_iterations_per_section: int = 10,
        target_ai_percent: float = 0.0,
        undetectable_api_key: Optional[str] = None,
        until_zero: bool = False,
    ) -> Dict[str, Any]:
        start_ts = time.time()
        emit_progress(
            3,
            "Preparing Article Cleaner audit",
            f"Inspecting {len(sections)} sections and {len(references)} project references...",
            phase="protect",
        )

        # ------------------------------------------------------------------
        # Segment A: Extract text + check & fix Formatting / Tables / Figures + References
        # ------------------------------------------------------------------
        formatted_sections: List[Dict[str, Any]] = []
        total_fmt_stats = {"tables_repaired": 0, "figures_repaired": 0, "formatting_fixes": 0}
        body_texts_for_refs: List[str] = []

        for sec in sections:
            raw_content = sec.get("content") or ""
            sec_name = sec.get("name") or f"Section {sec.get('id')}"
            is_ref_sec = sec_name.strip().lower() in ("references", "bibliography", "works cited")
            cleaned_fmt, fmt_stats = _normalize_article_formatting(raw_content)
            for k in total_fmt_stats:
                total_fmt_stats[k] += fmt_stats[k]
            formatted_sections.append({
                "id": sec.get("id"),
                "name": sec_name,
                "is_references_section": is_ref_sec,
                "original_clean": cleaned_fmt,
                "cleaned_text": cleaned_fmt,
                "fmt_stats": fmt_stats,
            })
            if not is_ref_sec and cleaned_fmt:
                body_texts_for_refs.append(cleaned_fmt)

        emit_progress(
            12,
            "Auditing in-text citations & references",
            "Cross-checking all author-year and numeric citations against reference ledger...",
            phase="protect",
        )
        full_body_pre = "\n\n".join(body_texts_for_refs)
        ref_report = verify_inline_citations(full_body_pre, references)
        newly_added_refs: List[Dict[str, Any]] = []

        for marker in ref_report.get("ungrounded_citations") or []:
            clean_marker = marker.strip("()[] ")
            parts = clean_marker.rsplit(",", 1)
            author_part = parts[0].strip() if len(parts) == 2 else clean_marker
            year_part = parts[1].strip() if len(parts) == 2 else "n.d."
            search_q = f"{author_part} {year_part}".strip()
            where_url = f"https://scholar.google.com/scholar?q={urllib.parse.quote_plus(search_q)}"
            formatted_apa = f"{author_part} ({year_part}). [In-Text Citation Recovery]. Direct Source: {where_url}"
            newly_added_refs.append({
                "marker": clean_marker,
                "raw_text": clean_marker,
                "authors": [author_part],
                "year": year_part,
                "url": where_url,
                "formatted_apa": formatted_apa,
            })

        emit_progress(
            22,
            "Formatting, tables & references aligned",
            f"Matched {ref_report.get('matched_count', 0)} citations · Recovered {len(newly_added_refs)} missing · {total_fmt_stats['tables_repaired']} tables / {total_fmt_stats['figures_repaired']} figures checked",
            phase="distill",
            metrics={"protectedCount": ref_report.get("total_inline_citations", 0)},
        )

        # ------------------------------------------------------------------
        # Segment B: Check each content section on ZeroGPT -> Reiterate Stealth/Kiwix to 0%
        # ------------------------------------------------------------------
        content_secs = [s for s in formatted_sections if not s["is_references_section"] and len(s["cleaned_text"].split()) >= 20]
        section_reports: List[Dict[str, Any]] = []
        engine_key = "stealth" if (engine or "").lower().strip() in ("stealth", "stealth_mode", "undetectable") else "kiwix"

        n_content = max(1, len(content_secs))
        for idx_s, sec_obj in enumerate(content_secs):
            if is_job_cancelled():
                break

            sec_name = sec_obj["name"]
            sec_txt = sec_obj["cleaned_text"]
            prog_base = 25 + int((58 * idx_s) / n_content)
            prog_end = 25 + int((58 * (idx_s + 1)) / n_content)

            emit_progress(
                prog_base,
                f"Checking ZeroGPT on {sec_name} ({idx_s + 1}/{n_content})",
                "Scanning section to isolate AI-flagged sentences before rewriting...",
                phase="zerogpt",
            )
            before_zg = check_zerogpt(sec_txt)
            before_ai = (
                float(before_zg["fake_percentage"])
                if before_zg.get("ok") and before_zg.get("fake_percentage") is not None
                else None
            )
            flagged_sents = before_zg.get("flagged_sentences") or []

            after_txt = sec_txt
            after_zg = before_zg
            after_ai = before_ai
            rewritten = False
            passes_used = 0

            needs_humanize = (before_ai is None) or (before_ai > float(target_ai_percent))
            if needs_humanize and not is_job_cancelled():
                emit_progress(
                    min(prog_end - 2, prog_base + 3),
                    f"Humanizing {sec_name} ({engine_key.upper()} -> 0% target)",
                    f"Initial ZeroGPT: {before_ai if before_ai is not None else 'Unverified'}% ({len(flagged_sents)} flagged) · Reiterating toward 0% AI...",
                    phase="draft",
                )
                req_items = _extract_required_items(sec_txt)
                if engine_key == "stealth":
                    h_res = run_stealth_pipeline(
                        text=sec_txt,
                        stealth_tier=stealth_tier or "stealth",
                        provider=llm_provider or "auto",
                        custom_keywords=custom_keywords,
                        section_type=sec_name,
                        verify_zerogpt=True,
                        max_iterations=max_iterations_per_section,
                        target_ai_percent=0.0 if until_zero else float(target_ai_percent),
                        max_wall_seconds=120.0,
                        until_zero=until_zero,
                    )
                else:
                    h_res = run_kiwix_pipeline(
                        text=sec_txt,
                        tone="academic",
                        intensity="balanced",
                        stealth_tier=stealth_tier or "stealth",
                        provider=llm_provider or "auto",
                        custom_keywords=custom_keywords,
                        section_type=sec_name,
                        verify_zerogpt=True,
                        max_iterations=max_iterations_per_section,
                        target_ai_percent=0.0 if until_zero else float(target_ai_percent),
                        until_zero=until_zero,
                    )
                cand_out = h_res.get("humanized") or h_res.get("humanizedText") or sec_txt
                cand_out = restore_and_repair_tables_and_figures(sec_txt, cand_out)
                if req_items:
                    cand_out, _, _ = recover_missing_citations(sec_txt, cand_out, req_items)

                cand_zg = h_res.get("zerogpt") or after_zg
                cand_ai = (
                    float(cand_zg["fake_percentage"])
                    if isinstance(cand_zg, dict) and cand_zg.get("ok") and cand_zg.get("fake_percentage") is not None
                    else h_res.get("finalAiPercent")
                )
                passes_used = len(h_res.get("iterationLog") or [])

                # Keep strictly better or first verified rewrite if initial was higher/unverified
                if (before_ai is None and cand_out.strip()) or (
                    cand_ai is not None and (before_ai is None or cand_ai <= before_ai)
                ):
                    after_txt = cand_out
                    after_zg = cand_zg
                    after_ai = cand_ai
                    rewritten = after_txt.strip() != sec_txt.strip()

            sec_obj["cleaned_text"] = after_txt
            section_reports.append({
                "section_id": sec_obj["id"],
                "section_name": sec_name,
                "word_count_before": len(sec_txt.split()),
                "word_count_after": len(after_txt.split()),
                "before_ai_percent": before_ai,
                "after_ai_percent": after_ai,
                "flagged_before": len(flagged_sents),
                "flagged_after": len((after_zg or {}).get("flagged_sentences") or []),
                "rewritten": rewritten,
                "passes_used": passes_used,
            })
            emit_progress(
                prog_end,
                f"{sec_name}: {after_ai if after_ai is not None else 'Unverified'}% AI",
                f"ZeroGPT reduced {before_ai}% -> {after_ai}%" if (before_ai is not None and after_ai is not None) else "Section pass complete",
                phase="zerogpt",
                metrics={"zerogptPercent": after_ai} if after_ai is not None else None,
            )

        # ------------------------------------------------------------------
        # Segment C: Safe Publication Grammar Polish + Rebuild References Section
        # ------------------------------------------------------------------
        emit_progress(
            86,
            "Polishing grammar, typography & reference list",
            "Running academic grammar checks and ensuring publication formatting...",
            phase="finalize",
        )
        grammar_totals = {"fixed_count": 0, "remaining_issues": 0, "scores": []}
        for sec_obj in formatted_sections:
            if sec_obj["is_references_section"]:
                bib_text = _build_references_bibliography(references, newly_added_refs)
                if bib_text:
                    sec_obj["cleaned_text"] = bib_text
                continue
            polished, g_stats = _safe_grammar_polish(sec_obj["cleaned_text"])
            sec_obj["cleaned_text"], _ = _normalize_article_formatting(polished)
            grammar_totals["fixed_count"] += g_stats["fixed_count"]
            grammar_totals["remaining_issues"] += g_stats["remaining_issues"]
            grammar_totals["scores"].append(g_stats["score_after"])

        # Re-check inline citation completeness after cleaning
        final_body_txt = "\n\n".join(
            s["cleaned_text"] for s in formatted_sections if not s["is_references_section"] and s["cleaned_text"]
        )
        post_ref_report = verify_inline_citations(
            final_body_txt,
            list(references) + newly_added_refs,
        )

        # Final combined article AI & Quality verification (ZeroGPT + Undetectable AI if key set)
        emit_progress(
            93,
            "Running final whole-article verification",
            "Verifying final ZeroGPT, Undetectable AI (if configured), and writing quality...",
            phase="finalize",
        )
        final_detectors = (
            run_multi_detector_audit(final_body_txt, undetectable_api_key=undetectable_api_key)
            if final_body_txt.strip()
            else {"zerogpt": None, "undetectable": None, "undetectable_configured": bool(get_undetectable_key(undetectable_api_key))}
        )
        overall_quality = WritingQualityAnalyzer.analyze(final_body_txt) if final_body_txt.strip() else {"overall_score": 100}

        final_zg = final_detectors.get("zerogpt") or {}
        final_zg_pct = (
            float(final_zg["fake_percentage"])
            if final_zg.get("ok") and final_zg.get("fake_percentage") is not None
            else None
        )
        avg_grammar_score = (
            round(sum(grammar_totals["scores"]) / len(grammar_totals["scores"]))
            if grammar_totals["scores"]
            else 100
        )

        cleaned_sections_payload = [
            {
                "id": s["id"],
                "name": s["name"],
                "original_text": s["original_clean"],
                "cleaned_text": s["cleaned_text"],
                "changed": s["cleaned_text"].strip() != s["original_clean"].strip(),
            }
            for s in formatted_sections
        ]

        return {
            "success": True,
            "project_id": project_id,
            "project_title": project_title,
            "cancelled": is_job_cancelled(),
            "processingTime": round(time.time() - start_ts, 2),
            "cleaned_sections": cleaned_sections_payload,
            "reference_audit": {
                "total_inline_citations": ref_report.get("total_inline_citations", 0),
                "matched_count": post_ref_report.get("matched_count", ref_report.get("matched_count", 0)),
                "recovered_count": len(newly_added_refs),
                "newly_added_references": newly_added_refs,
                "uncited_count": post_ref_report.get("uncited_count", 0),
                "uncited_references": post_ref_report.get("uncited_references", []),
                "grounding_score": post_ref_report.get("score", 100),
            },
            "formatting_audit": total_fmt_stats,
            "section_ai_reports": section_reports,
            "grammar_audit": {
                "average_score": avg_grammar_score,
                "fixed_count": grammar_totals["fixed_count"],
                "remaining_issues": grammar_totals["remaining_issues"],
            },
            "quality_review": overall_quality,
            "final_zerogpt": final_zg,
            "finalAiPercent": final_zg_pct,
            "final_undetectable": final_detectors.get("undetectable"),
            "publish_ready": bool(
                (final_zg_pct is not None and final_zg_pct <= float(target_ai_percent))
                and post_ref_report.get("is_grounded", True)
                and avg_grammar_score >= 80
            ),
        }
