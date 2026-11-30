"""
services/humanize_service.py — Multi-Engine AI Humanization & Quality Service.
"""

from __future__ import annotations

import re
import time
import logging
from typing import Any, Optional, List, Dict

from services.providers.manager import provider_manager
from services.content_preserver import ContentPreserver
from services.humanize_progress import emit_progress
from services.table_utils import protect_markdown_tables, restore_and_repair_tables_and_figures as restore_and_repair_tables
from services.humanize_prompts import (
    HumanizationPromptManager,
    HUMANIZATION_MODES,
    TONE_PROFILES,
    STYLE_PROFILES,
)
from services.quality_analyzer import WritingQualityAnalyzer
from services.zerogpt_service import check_zerogpt
from services.dadananjesha_humanizer import run_dadananjesha_pipeline
from services.lynote_humanizer import run_lynote_pipeline
from services.kiwix_humanizer import run_kiwix_pipeline
from services.zerogpt_loop_humanizer import run_zerogpt_loop_pipeline
from services.providers.jialinyyzz_provider import run_jialinyyzz_pipeline
from services.stealth_humanizer import run_stealth_pipeline

logger = logging.getLogger(__name__)

PROFILES = {
    "zerogpt_stealth": {
        "name": "Detector-Aware Rewrite",
        "description": "High syntactic variety, active agency, no stock AI phrasing. Detector scores vary and are not guaranteed.",
        "mode": "deep",
        "tone": "zerogpt_stealth",
    },
    "academic": {
        "name": "Academic Senior Scholar",
        "description": "Elevates formal scholarly register, expands contractions, and refines syntactic flow.",
        "mode": "academic",
        "tone": "academic",
    },
    "simple_english": {
        "name": "Simple English (High Comprehension)",
        "description": "Direct active voice, clear syntax, eliminates convoluted jargon while preserving citations.",
        "mode": "standard",
        "tone": "simple_english",
    },
    "journal_ready": {
        "name": "Peer-Reviewed Journal Standard",
        "description": "Strict publication standard, objective empirical framing, and rigorous precision.",
        "mode": "academic",
        "tone": "journal_ready",
    },
    "conversational": {
        "name": "Natural Human Cadence",
        "description": "Authentic conversational rhythm with natural contractions and varied cadences.",
        "mode": "standard",
        "tone": "conversational",
    },
}


def _safe_check(text: str) -> Dict[str, Any]:
    try:
        return check_zerogpt(text)
    except Exception as exc:
        return {"ok": False, "fake_percentage": None, "ai_percentage": None,
                "feedback": "Detector unreachable", "error": str(exc), "flagged_sentences": []}


class HumanizationService:
    @classmethod
    def humanize(
        cls,
        text: str,
        mode: str = "standard",
        tone: str = "academic",
        style: str = "balanced",
        length_preference: str = "maintain",
        target_word_count: Optional[int] = None,
        language: Optional[str] = None,
        custom_keywords: Optional[List[str]] = None,
        provider: str = "dadananjesha",
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        instructions: Optional[str] = None,
        verify_zerogpt: bool = True,
        profile: Optional[str] = None,
        author_sample: Optional[str] = None,
        section_type: Optional[str] = None,
        max_iterations: Optional[int] = None,
        target_ai_percent: Optional[float] = None,
        llm_provider: Optional[str] = None,
        stealth_tier: Optional[str] = None,
        readability: Optional[str] = None,
        purpose: Optional[str] = None,
        candidates_per_pass: Optional[int] = None,
        until_zero: bool = False,
    ) -> Dict[str, Any]:
        start_ts = time.time()
        cleaned_input = text.strip() if text else ""
        if not cleaned_input:
            return {"success": False, "error": "Input text cannot be empty.",
                    "original": "", "humanized": "", "originalText": "", "humanizedText": ""}

        resolved_tone = tone
        if profile and profile in PROFILES:
            resolved_tone = PROFILES[profile].get("tone", tone)
        elif tone in ("simplified", "simple"):
            resolved_tone = "simple_english"
        elif tone in ("stealth", "zerogpt"):
            resolved_tone = "zerogpt_stealth"

        prov_clean = (provider or "").lower().strip()
        mod_clean = (model or "").lower().strip()

        def _resolve_backbone() -> str:
            if llm_provider and str(llm_provider).strip():
                return str(llm_provider).lower().strip()
            if mod_clean.startswith(("gemini-", "gemma-")):
                return "gemini"
            if mod_clean.startswith(("nvidia/", "google/gemma-", "mistralai/", "z-ai/", "minimaxai/", "moonshotai/")):
                return "nvidia"
            if ":free" in mod_clean:
                return "openrouter"
            return "auto"

        if until_zero:
            verify_zerogpt = True
            target_ai_percent = 0.0

        def _finalize_tables(res: Dict[str, Any]) -> Dict[str, Any]:
            if isinstance(res, dict):
                out_txt = res.get("humanized") or res.get("humanizedText") or res.get("rewritten")
                if isinstance(out_txt, str) and out_txt.strip():
                    repaired = restore_and_repair_tables(cleaned_input, out_txt)
                    for k in ("humanized", "humanizedText", "rewritten"):
                        if k in res and isinstance(res[k], str):
                            res[k] = repaired
                if isinstance(res.get("versions"), list):
                    for ver in res["versions"]:
                        if isinstance(ver, dict) and isinstance(ver.get("text"), str) and ver["text"].strip():
                            ver["text"] = restore_and_repair_tables(cleaned_input, ver["text"])
            return res

        # 0a. Stealth Mode (Cloud + Local CPU ONNX Surrogate Best-of-N Engine)
        if (
            prov_clean in ("stealth", "stealth_mode", "stealth-mode", "stealth_surrogate", "stealth-surrogate", "undetectable")
            or "stealth-surrogate" in mod_clean
            or mod_clean in ("stealth-basic", "stealth-stealth", "stealth-undetectable")
        ):
            tier_val = stealth_tier or (
                mod_clean.split("stealth-", 1)[1] if mod_clean in ("stealth-basic", "stealth-stealth", "stealth-undetectable") else mode
            )
            return _finalize_tables(run_stealth_pipeline(
                text=cleaned_input,
                stealth_tier=tier_val,
                readability=readability,
                purpose=purpose,
                tone=resolved_tone,
                provider=_resolve_backbone(),
                model=None if (not model or "stealth" in mod_clean) else model,
                api_key=api_key,
                custom_keywords=custom_keywords,
                instructions=instructions,
                author_sample=author_sample,
                section_type=section_type,
                verify_zerogpt=verify_zerogpt,
                max_iterations=max_iterations,
                target_ai_percent=target_ai_percent,
                candidates_per_pass=candidates_per_pass,
                until_zero=until_zero,
            ))

        max_iterations = 10 if max_iterations is None else max_iterations
        target_ai_percent = 0.0 if target_ai_percent is None else target_ai_percent

        # 0. Detector-feedback loop engine
        if prov_clean in ("zerogpt_loop", "zerogpt-loop", "loop", "iterative") or "zerogpt_loop" in mod_clean:
            return _finalize_tables(run_zerogpt_loop_pipeline(
                text=cleaned_input, tone=resolved_tone, provider=_resolve_backbone(), model=model,
                api_key=api_key, custom_keywords=custom_keywords,
                custom_instructions=instructions, max_iterations=max_iterations,
                target_ai_percent=target_ai_percent, section_type=section_type,
                verify=verify_zerogpt,
                until_zero=until_zero,
            ))

        # 1a. Clever AI Style Humanizer (Normal / Clear & Structured)
        if prov_clean in ("clever", "clever_ai", "clever_humanizer") or "clever" in mod_clean:
            clever_style_key = (style or resolved_tone or "normal").lower().strip()
            tone_alias_map = {
                "normal": "balanced",
                "clear_structured": "academic",
                "clear & structured": "academic",
                "structured": "academic",
            }
            mapped_tone = tone_alias_map.get(clever_style_key, "balanced")
            mapped_intensity = "balanced" if clever_style_key == "clear_structured" else "deep"
            clever_res = run_kiwix_pipeline(
                text=cleaned_input,
                tone=mapped_tone,
                intensity=mapped_intensity,
                custom_keywords=custom_keywords,
                verify_zerogpt=verify_zerogpt,
                author_sample=author_sample,
                section_type=section_type,
                instructions=instructions,
                provider=_resolve_backbone(),
                model=None if (not model or "clever" in mod_clean) else model,
                api_key=api_key,
                max_iterations=max(1, min(max_iterations, 2)),
                target_ai_percent=target_ai_percent,
                until_zero=until_zero,
            )
            if isinstance(clever_res, dict):
                clever_res["provider"] = "clever"
                clever_res["model"] = f"clever-{clever_style_key}"
                clever_res["writingStyle"] = clever_style_key
            return _finalize_tables(clever_res)

        # 1. Kiwix (Kiwix Humanizer Engine v3 + Closed-Loop ZeroGPT Auto-Testing)
        if prov_clean in ("kiwix", "kiwix_humanizer", "the_kiwix_humanizer_engine") or "kiwix" in mod_clean:
            return _finalize_tables(run_kiwix_pipeline(
                text=cleaned_input, tone=resolved_tone, intensity=style,
                custom_keywords=custom_keywords, verify_zerogpt=verify_zerogpt,
                author_sample=author_sample, section_type=section_type,
                instructions=instructions, provider=_resolve_backbone(), model=model, api_key=api_key,
                max_iterations=max_iterations, target_ai_percent=target_ai_percent,
                stealth_tier=stealth_tier, readability=readability, purpose=purpose,
                until_zero=until_zero,
            ))

        # 1b. jialinyyzz/humanizer HF ZeroGPU Space (12B Gemma 4 fine-tune)
        if prov_clean in ("jialinyyzz", "jialinyyzz-space", "jialinyyzz_space", "humanizer-12b-space") or "jialinyyzz" in mod_clean:
            return _finalize_tables(run_jialinyyzz_pipeline(
                text=cleaned_input, tone=resolved_tone, intensity=style,
                custom_keywords=custom_keywords, verify_zerogpt=verify_zerogpt,
                api_key=api_key, author_sample=author_sample, section_type=section_type,
                instructions=instructions, max_iterations=max_iterations,
                target_ai_percent=target_ai_percent,
            ))

        # 2. DadaNanjesha
        if prov_clean in ("dadananjesha", "dadananjesha_humanizer", "transformer") or "dadananjesha" in mod_clean:
            return _finalize_tables(run_dadananjesha_pipeline(
                text=cleaned_input, tone=resolved_tone, intensity=style,
                custom_keywords=custom_keywords, verify_zerogpt=verify_zerogpt,
            ))

        # 3. Lynote
        if prov_clean in ("lynote", "lynote_ai", "lynote_humanizer") or "lynote" in mod_clean:
            return _finalize_tables(run_lynote_pipeline(
                text=cleaned_input, tone=resolved_tone, intensity=style,
                custom_keywords=custom_keywords, verify_zerogpt=verify_zerogpt,
            ))

        # 4. External cloud LLM request
        is_cloud_request = bool(prov_clean) and prov_clean not in (
            "auto", "self_hosted_nlp", "offline", "heuristic-rule-engine-v2",
        )

        if is_cloud_request:
            try:
                masked_text, token_map = ContentPreserver.protect(cleaned_input, custom_keywords=custom_keywords)
                emit_progress(
                    12,
                    f"Routing via {provider} backbone",
                    f"Locked {len(token_map)} protected tokens; splitting document into chunks...",
                    phase="protect",
                    metrics={"protectedCount": len(token_map), "backbone": provider},
                )

                tokens_info = None
                if token_map:
                    tokens_info = f"Protected tokens present: {', '.join(list(token_map.keys())[:10])}."

                chunks = ContentPreserver.chunk_document(masked_text, max_words=700)
                humanized_chunks: List[str] = []
                used_provider = provider
                used_model = model or "default"

                for idx_c, chunk in enumerate(chunks):
                    emit_progress(
                        20 + int((55 * idx_c) / max(1, len(chunks))),
                        f"Rewriting chunk {idx_c + 1}/{max(1, len(chunks))}",
                        f"Generating humanized prose via {used_provider} ({used_model})...",
                        phase="draft",
                    )
                    sys_prompt, usr_prompt = HumanizationPromptManager.build_prompt(
                        text=chunk, mode=mode, tone=resolved_tone, style=style,
                        length_preference=length_preference, target_word_count=target_word_count,
                        language=language, custom_instructions=instructions,
                        protected_tokens_info=tokens_info, author_sample=author_sample,
                        section_type=section_type,
                    )
                    chunk_out, used_p, used_m, _ = provider_manager.generate(
                        prompt=f"{sys_prompt}\n\n{usr_prompt}",
                        provider=provider, model=model, api_key=api_key,
                    )
                    used_provider, used_model = used_p, used_m
                    chunk_clean = chunk_out.strip()
                    if chunk_clean.startswith("```"):
                        chunk_clean = re.sub(r"^```[a-zA-Z]*\n?", "", chunk_clean)
                        chunk_clean = re.sub(r"\n?```$", "", chunk_clean).strip()
                    humanized_chunks.append(chunk_clean)

                recombined = "\n\n".join(humanized_chunks)
                restored_text, _missing = ContentPreserver.restore(recombined, token_map)
                restored_text = restore_and_repair_tables(cleaned_input, restored_text)
                # NOTE: output is intentionally NOT run through the detector sanitizer.

                emit_progress(
                    82,
                    "Analyzing writing quality",
                    "Computing stylistic fluency and citation integrity...",
                    phase="surrogate",
                )
                quality_review = WritingQualityAnalyzer.analyze(restored_text, original_text=cleaned_input)

                zg_report = None
                if verify_zerogpt:
                    emit_progress(
                        88,
                        "Checking live ZeroGPT score",
                        "Verifying rewritten text on ZeroGPT...",
                        phase="zerogpt",
                    )
                    zg_report = _safe_check(restored_text)
                    if isinstance(zg_report, dict) and zg_report.get("fake_percentage") is not None:
                        emit_progress(
                            96,
                            f"ZeroGPT: {zg_report['fake_percentage']}% AI",
                            "Restoring final layout...",
                            phase="finalize",
                            metrics={"zerogptPercent": zg_report["fake_percentage"]},
                        )

                return {
                    "success": True,
                    "engine": used_provider,
                    "provider": used_provider,
                    "model": used_model,
                    "tone": resolved_tone,
                    "style": style,
                    "original": cleaned_input,
                    "humanized": restored_text,
                    "rewritten": restored_text,
                    "originalText": cleaned_input,
                    "humanizedText": restored_text,
                    "wordCount": {"original": len(cleaned_input.split()), "rewritten": len(restored_text.split())},
                    "processingTime": round(time.time() - start_ts, 2),
                    "qualityReview": quality_review,
                    "zerogpt": zg_report,
                }
            except Exception:
                logger.exception("Cloud humanization failed; falling back to DadaNanjesha pipeline")

        return run_dadananjesha_pipeline(
            text=cleaned_input, tone=resolved_tone, intensity=style,
            custom_keywords=custom_keywords, verify_zerogpt=verify_zerogpt,
        )

    @classmethod
    def humanize_dual_versions(
        cls,
        text: str,
        writing_style: str = "normal",
        provider: str = "auto",
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        custom_keywords: Optional[List[str]] = None,
        section_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate 2 distinct ZeroGPT-aware humanized versions (Normal or Clear & Structured),
        score both against live ZeroGPT, and recommend the lowest-AI version as Best Pick.
        """
        from concurrent.futures import ThreadPoolExecutor
        from services.pre_ai_guard import (
            PRE_2016_CONVERSION_SYSTEM,
            _clean_generated_prose,
            _fast_background_model,
            ensure_human_written,
        )

        cleaned_input = (text or "").strip()
        if not cleaned_input:
            return {"success": False, "error": "Input text cannot be empty.", "versions": []}

        style_key = "clear_structured" if "clear" in (writing_style or "").lower() else "normal"
        eff_provider = (provider or "auto").lower().strip()
        if eff_provider in ("", "clever", "dadananjesha", "lynote", "offline"):
            eff_provider = "auto"

        fast_model = _fast_background_model(eff_provider, model)
        style_instr_v1 = (
            "Rewrite in a Clear & Structured human scholarly voice: make topic progression crisp, tighten logical transitions, "
            "alternate short 8-12 word statements with layered 26-40 word empirical sentences, and eliminate stock AI phrasing."
            if style_key == "clear_structured"
            else "Rewrite in a Normal, natural human scholarly flow: use active academic phrasing with varied sentence lengths (8-12 words mixed with 26-42 word multi-clause sentences) and authentic researcher cadence."
        )
        style_instr_v2 = (
            "Write in a Clear & Structured scholarly style (Version 2 — Alternative Phrasing): invert sentence openings relative to the original, "
            "lead each paragraph with a crisp topic claim, alternate short 8-12 word sentences with 28-40 word multi-clause sentences, "
            "and use fresh academic transitions while keeping EVERY citation, statistic, and [[TABLE_BLOCK_...]] marker verbatim."
            if style_key == "clear_structured"
            else "Write in a Normal, natural human scholarly flow (Version 2 — Distinct Cadence): restructure every paragraph's sentence order and openings, "
            "mix concise 7-11 word statements with layered subordinate sentences, and eliminate uniform AI rhythm while keeping EVERY citation, statistic, and [[TABLE_BLOCK_...]] marker verbatim."
        )

        def _direct_humanize_rewrite(src_text: str, style_hint: str, temp: float = 0.92) -> str:
            """Direct multi-provider rewrite fallback ensuring we never return unchanged original prose."""
            tbl_masked, tbl_map = protect_markdown_tables(src_text)
            preserver = ContentPreserver()
            protected, placeholder_map = preserver.protect(tbl_masked, custom_keywords=custom_keywords)

            kw_note = (
                f"Preserve these domain keywords verbatim: {', '.join(custom_keywords)}.\n"
                if custom_keywords else ""
            )
            prompt = (
                f"Section: {section_type or 'Manuscript Section'}\n"
                f"Style Goal: {style_hint}\n"
                f"{kw_note}"
                "CRITICAL RULES:\n"
                "- Preserve EVERY [[PRESERVED_...]] and [[TABLE_BLOCK_...]] token verbatim.\n"
                "- Preserve ALL citations, statistics, and scientific findings accurately.\n"
                "- Rewrite every paragraph's syntax and wording genuinely so it does NOT echo the input phrasing.\n"
                "- Output ONLY the rewritten prose paragraphs (no headings, no preamble, no notes).\n\n"
                f"SOURCE TEXT TO REWRITE:\n{protected}"
            )
            candidates: List[str] = []
            for p_name in ([eff_provider] if eff_provider != "auto" else []) + [
                "groq", "gemini", "nvidia", "openrouter", "huggingface", "mistral", "cohere"
            ]:
                if p_name and p_name != "auto" and p_name not in candidates:
                    candidates.append(p_name)

            for p_name in candidates:
                try:
                    p_key = api_key if (eff_provider == p_name and api_key) else None
                    p_model = _fast_background_model(p_name, model if eff_provider == p_name else None)
                    raw = provider_manager.generate(
                        provider=p_name,
                        prompt=prompt,
                        system_prompt=PRE_2016_CONVERSION_SYSTEM,
                        model=p_model,
                        api_key=p_key,
                        temperature=temp,
                        max_tokens=4096,
                    )
                    cleaned_cand = _clean_generated_prose(raw or "")
                    restored = preserver.restore(cleaned_cand, placeholder_map)
                    final_cand = restore_and_repair_tables(src_text, restored)
                    if (
                        final_cand.strip()
                        and final_cand.strip() != src_text.strip()
                        and len(final_cand.split()) >= max(15, int(len(src_text.split()) * 0.45))
                    ):
                        return final_cand
                except Exception as exc:
                    logger.debug("Direct dual rewrite provider %s failed: %s", p_name, exc)
                    continue
            return ""

        def _run_v1():
            v1_cand = ""
            v1_init_rep: Dict[str, Any] = {}
            try:
                g_res = ensure_human_written(
                    text=cleaned_input,
                    section_name=section_type or "",
                    provider_name=eff_provider,
                    model=fast_model,
                    api_key=api_key,
                    target_ai_percent=0.0,
                    max_surgical_rounds=1,
                    use_jialinyyzz_fallback=False,
                    allow_cross_model_align=True,
                    max_wall_seconds=28.0,
                    fast_mode=True,
                )
                txt = restore_and_repair_tables(cleaned_input, g_res.get("text") or cleaned_input)
                if txt.strip() and txt.strip() != cleaned_input.strip():
                    return txt, (g_res.get("zerogpt") or {})
            except Exception as exc:
                logger.warning("Dual humanize Version 1 guard fallback: %s", exc)

            # Never stay identical to original if ZeroGPT-tied/timed-out guard kept best_text == input
            v1_cand = _direct_humanize_rewrite(cleaned_input, style_instr_v1, temp=0.90)
            if v1_cand:
                return v1_cand, v1_init_rep

            try:
                l_res = run_lynote_pipeline(
                    text=cleaned_input,
                    tone="academic" if style_key == "clear_structured" else "balanced",
                    intensity="balanced",
                    custom_keywords=custom_keywords,
                    verify_zerogpt=False,
                )
                l_txt = restore_and_repair_tables(cleaned_input, l_res.get("humanized") or "")
                if l_txt.strip() and l_txt.strip() != cleaned_input.strip():
                    return l_txt, {}
            except Exception as exc:
                logger.warning("Dual humanize Version 1 local fallback failed: %s", exc)
            return cleaned_input, {}

        def _run_v2():
            try:
                k_res = run_kiwix_pipeline(
                    text=cleaned_input,
                    tone="conversational" if style_key == "normal" else "journal_ready",
                    intensity="balanced",
                    custom_keywords=custom_keywords,
                    verify_zerogpt=False,
                    section_type=section_type,
                    instructions=style_instr_v2,
                    provider=eff_provider,
                    model=fast_model,
                    api_key=api_key,
                    max_iterations=0,
                    target_ai_percent=0.0,
                )
                v2_cand = restore_and_repair_tables(
                    cleaned_input, k_res.get("humanized") or k_res.get("humanizedText") or ""
                )
                if v2_cand.strip() and v2_cand.strip() != cleaned_input.strip():
                    return v2_cand, (k_res.get("zerogpt") or {})
            except Exception as exc:
                logger.warning("Dual humanize Version 2 kiwix fallback: %s", exc)

            v2_direct = _direct_humanize_rewrite(cleaned_input, style_instr_v2, temp=0.98)
            if v2_direct:
                return v2_direct, {}
            return cleaned_input, {}

        deadline = time.monotonic() + 40.0
        emit_progress(
            18,
            f"Generating Version 1 & Version 2 ({style_key.replace('_', ' & ')})",
            "Synthesizing two parallel cadence strategies while locking citations & tables...",
            phase="draft",
        )
        pool = ThreadPoolExecutor(max_workers=2)
        f1 = pool.submit(_run_v1)
        f2 = pool.submit(_run_v2)
        try:
            rem1 = max(1.0, deadline - time.monotonic())
            v1_text, v1_rep = f1.result(timeout=rem1)
        except Exception as exc:
            logger.warning("Dual humanize Version 1 timed out/failed: %s", exc)
            v1_text, v1_rep = cleaned_input, {}
        emit_progress(
            42,
            "Version 1 ready — finishing Version 2",
            "Ensuring distinct cadence and empirical phrasing across both branches...",
            phase="draft",
        )
        try:
            rem2 = max(1.0, deadline - time.monotonic())
            v2_text, v2_rep = f2.result(timeout=rem2)
        except Exception as exc:
            logger.warning("Dual humanize Version 2 timed out/failed: %s", exc)
            v2_text, v2_rep = cleaned_input, {}
        pool.shutdown(wait=False, cancel_futures=True)

        emit_progress(
            58,
            "Comparing semantic distinctiveness",
            "Checking lexical divergence between Version 1, Version 2, and original...",
            phase="surrogate",
        )

        # Guarantee Version 1 never returns identical to the original input
        if v1_text.strip() == cleaned_input.strip():
            try:
                l1_res = run_lynote_pipeline(
                    text=cleaned_input,
                    tone="academic" if style_key == "clear_structured" else "balanced",
                    intensity="balanced",
                    custom_keywords=custom_keywords,
                    verify_zerogpt=False,
                )
                cand_1 = restore_and_repair_tables(cleaned_input, l1_res.get("humanized") or "")
                if cand_1.strip() and cand_1.strip() != cleaned_input.strip():
                    v1_text = cand_1
                    v1_rep = {}
            except Exception:
                pass

        # Ensure Version 2 is meaningfully distinct from Version 1 and original
        from difflib import SequenceMatcher
        sim_v1_v2 = SequenceMatcher(None, v1_text.lower(), v2_text.lower()).ratio()
        if v2_text.strip() == v1_text.strip() or v2_text.strip() == cleaned_input.strip() or sim_v1_v2 > 0.88:
            try:
                l_res = run_lynote_pipeline(
                    text=v2_text if v2_text.strip() != cleaned_input.strip() else v1_text,
                    tone="academic" if style_key == "clear_structured" else "balanced",
                    intensity="deep",
                    custom_keywords=custom_keywords,
                    verify_zerogpt=False,
                )
                cand_l = restore_and_repair_tables(cleaned_input, l_res.get("humanized") or "")
                if cand_l.strip() and cand_l.strip() != v1_text.strip():
                    v2_text = cand_l
                    v2_rep = {}
            except Exception:
                pass

        # Score both versions with ZeroGPT concurrently so it completes quickly
        emit_progress(
            74,
            "Scoring Version 1 & Version 2 on live ZeroGPT",
            "Running concurrent detector evaluation to rank both versions...",
            phase="zerogpt",
        )
        zg_pool = ThreadPoolExecutor(max_workers=2)
        zg_f1 = zg_pool.submit(_safe_check, v1_text) if (not v1_rep or not v1_rep.get("ok")) else None
        zg_f2 = zg_pool.submit(_safe_check, v2_text) if (not v2_rep or not v2_rep.get("ok")) else None
        if zg_f1 is not None:
            try:
                v1_rep = zg_f1.result(timeout=10.0)
            except Exception:
                v1_rep = {"ok": False, "fake_percentage": None, "flagged_sentences": []}
        if zg_f2 is not None:
            try:
                v2_rep = zg_f2.result(timeout=10.0)
            except Exception:
                v2_rep = {"ok": False, "fake_percentage": None, "flagged_sentences": []}
        zg_pool.shutdown(wait=False, cancel_futures=True)

        def _pack(idx: int, txt: str, rep: Dict[str, Any]) -> Dict[str, Any]:
            ok = bool(rep and rep.get("ok") is not False and rep.get("fake_percentage") is not None)
            ai_pct = float(rep["fake_percentage"]) if ok else None
            flagged = len(rep.get("flagged_sentences") or []) if isinstance(rep, dict) else 0
            return {
                "id": idx,
                "label": f"Version {idx}",
                "text": txt,
                "word_count": len(txt.split()),
                "ai_percent": ai_pct,
                "verified": ok,
                "flagged_count": flagged,
                "zerogpt": rep,
                "is_best_pick": False,
            }

        versions = [_pack(1, v1_text, v1_rep), _pack(2, v2_text, v2_rep)]

        # Pick Best Pick: lowest AI%, then fewest flagged sentences
        def _rank(v: Dict[str, Any]) -> tuple:
            pct = v["ai_percent"] if v["ai_percent"] is not None else 999.0
            return (pct, v["flagged_count"], -v["word_count"])

        best_idx = 0 if _rank(versions[0]) <= _rank(versions[1]) else 1
        versions[best_idx]["is_best_pick"] = True
        best_v = versions[best_idx]
        emit_progress(
            96,
            f"Best Pick selected: Version {best_v['id']}",
            (
                f"ZeroGPT: V1 {versions[0]['ai_percent']}% vs V2 {versions[1]['ai_percent']}%"
                if versions[0].get("ai_percent") is not None or versions[1].get("ai_percent") is not None
                else "Prepared both versions cleanly"
            ),
            phase="finalize",
            metrics={"zerogptPercent": best_v.get("ai_percent")},
        )

        return {
            "success": True,
            "writing_style": style_key,
            "recommended_index": best_idx,
            "versions": versions,
        }


def humanize_text(
    text: str,
    profile: str = "zerogpt_stealth",
    custom_keywords: list[str] | None = None,
    provider_name: str = "dadananjesha",
    model_name: str = "spacy-wordnet-engine",
    api_key: Optional[str] = None,
    verify_zerogpt: bool = True,
) -> dict[str, Any]:
    return HumanizationService.humanize(
        text=text, profile=profile, custom_keywords=custom_keywords,
        provider=provider_name, model=model_name, api_key=api_key,
        verify_zerogpt=verify_zerogpt,
    )


def rewrite_text_tone(
    text: str,
    tone_key: str = "simple_english",
    custom_tone_desc: str = "",
    custom_keywords: list[str] | None = None,
    provider_name: str = "dadananjesha",
    model_name: str = "spacy-wordnet-engine",
    api_key: Optional[str] = None,
) -> dict[str, Any]:
    mapped_tone = "simple_english" if tone_key == "simple_english" else "academic"
    return HumanizationService.humanize(
        text=text, tone=mapped_tone, style="balanced",
        provider=provider_name, model=model_name,
        custom_keywords=custom_keywords, verify_zerogpt=True,
    )
