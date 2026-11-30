"""
services/stealth_humanizer.py — Cloud + Local CPU Surrogate Stealth-Mode Engine.

Implements an Undetectable-style Stealth pipeline backed by Adversarial Paraphrasing
(arXiv:2506.07001) and multi-detector surrogate ensemble optimization (StealthRL,
arXiv:2602.08934) using free cloud LLM backbones and local quantized ONNX surrogates:
  1. Protects citations, DOIs, stats, URLs, Markdown tables, and custom keywords.
  2. Splits input into 1-2 paragraph windows (~240 words max) to prevent copy-edit anchoring.
  3. Generates N diverse candidate rewrites per chunk across heterogeneous cloud LLM
     families and distinct rewriting strategies (syntactic inversion, cross-family rewrite,
     blind proposition distill-and-compose, discourse-order pivot).
  4. Scores all candidates in a fast local CPU ONNX batch across:
       - Fakespot RoBERTa, RAID TMR RoBERTa, and E5-Small LoRA classifiers
       - Real GPT-2 Fast-DetectGPT conditional probability curvature & perplexity
       - MiniLM-L6-v2 semantic similarity guard + AI-tell & n-gram overlap checks
  5. Runs monotonic sentence-level surgical mutation on remaining high-risk sentences,
     followed by optional live ZeroGPT verification.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.content_preserver import ContentPreserver
from services.humanize_progress import emit_progress, is_job_cancelled
from services.humanize_prompts import AuthorVoiceProfiler, NegativeConstraintCompiler
from services.kiwix.tells import normalise as normalise_text, scan as scan_tells
from services.kiwix_humanizer import ngram_overlap
from services.pre_ai_guard import (
    _clean_generated_prose,
    _extract_required_items,
    recover_missing_citations,
)
from services.providers.manager import provider_manager
from services.quality_analyzer import WritingQualityAnalyzer
from services.stealth_surrogate import StealthSurrogateEnsemble, get_stealth_surrogate
from services.table_utils import (
    protect_markdown_tables,
    restore_and_repair_tables_and_figures,
)
from services.zerogpt_service import check_zerogpt

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Stealth Tiers, Readability, and Purpose Profiles
# ---------------------------------------------------------------------------
STEALTH_TIERS: Dict[str, Dict[str, Any]] = {
    "basic": {
        "name": "Basic",
        "description": "Fast single-pass structural rewrite with local CPU surrogate audit.",
        "candidates_per_chunk": 1,
        "surgical_rounds": 0,
        "min_similarity": 0.84,
        "target_risk": 40.0,
        "use_blind_candidate": False,
    },
    "stealth": {
        "name": "Stealth",
        "description": "Best-of-3 cross-family adversarial rewrite + blind re-authoring + sentence surgery.",
        "candidates_per_chunk": 3,
        "surgical_rounds": 2,
        "min_similarity": 0.78,
        "target_risk": 26.0,
        "use_blind_candidate": True,
    },
    "undetectable": {
        "name": "Undetectable",
        "description": "Maximum evasion: Best-of-4 multi-family ensemble + blind distill-compose + 3-round surgical mutation.",
        "candidates_per_chunk": 4,
        "surgical_rounds": 3,
        "min_similarity": 0.74,
        "target_risk": 18.0,
        "use_blind_candidate": True,
    },
}

READABILITY_PROFILES: Dict[str, Dict[str, str]] = {
    "high school": {
        "label": "High School",
        "directive": "Use accessible, clear vocabulary and straightforward clause links; avoid dense academic nominalizations. Contractions are acceptable where natural.",
        "contractions": "natural",
    },
    "university": {
        "label": "University",
        "directive": "Write in a measured, educated scholarly register with precise verbs and varied sentence lengths (mix 8-12 word claims with 25-42 word complex clauses). Avoid contractions.",
        "contractions": "none",
    },
    "doctorate": {
        "label": "Doctorate",
        "directive": "Write in an authoritative peer-reviewed research register preserving full technical precision, nuanced epistemic hedging, and uneven human academic cadence. No contractions.",
        "contractions": "none",
    },
    "journalist": {
        "label": "Journalist",
        "directive": "Write in crisp, engaging editorial prose favoring active agency, concrete detail, and varied sentence rhythm.",
        "contractions": "natural",
    },
    "marketing": {
        "label": "Marketing",
        "directive": "Write persuasively with punchy short hooks mixed with concrete explanatory sentences, zero corporate buzzwords.",
        "contractions": "natural",
    },
}

PURPOSE_PROFILES: Dict[str, str] = {
    "academic paper": "Genre: Peer-reviewed Academic Paper. Maintain objective empirical rigor, exact citations, and 2000s-2010s human scholarly rhythm.",
    "essay": "Genre: Analytical Essay. Develop clear thesis progression with natural transitions and varied sentence openings.",
    "article": "Genre: Editorial / Feature Article. Prioritize readable flow, vivid concrete verbs, and non-uniform sentence pacing.",
    "general writing": "Genre: General Writing. Natural, authentic human prose free of robotic transitions.",
    "report": "Genre: Technical / Analytical Report. Direct, concrete, evidence-first exposition.",
    "marketing material": "Genre: Marketing Copy. Compelling human voice without AI clichés or inflated adjectives.",
    "story": "Genre: Narrative / Story. Expressive cadence, varied pacing, natural human phrasing.",
    "cover letter": "Genre: Professional Cover Letter. Genuine, direct first-person voice without formulaic buzzwords.",
    "business material": "Genre: Business Communication. Clear, concise, action-oriented human prose.",
    "legal material": "Genre: Legal / Compliance Writing. Exact terminology, unambiguous conditions, formal structure without AI filler.",
}

# Cross-family provider diversity pool (avoids single-model probability curvature; fastest models first)
CROSS_FAMILY_BACKBONES: List[Tuple[str, Optional[str]]] = [
    ("groq", "qwen/qwen3.8-27b"),
    ("groq", "openai/gpt-oss-120b"),
    ("gemini", "gemini-2.5-flash"),
    ("groq", "openai/gpt-oss-20b"),
    ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b"),
    ("openrouter", "openrouter/free"),
    ("cloudflare", None),
]

STEALTH_BASE_SYSTEM = """You are an experienced human writer and editor rewriting passages so they read like authentic pre-2020 human prose—never like a helpful AI assistant.

HARD RULES:
1. BREAK PREDICTABILITY: Vary sentence length sharply (combine 7-12 word direct statements with 26-44 word multi-clause sentences). Never start consecutive sentences the same way or leave 4+ sentences of uniform length.
2. RESTRUCTURE SYNTAX GENUINELY: Do NOT copy the input's phrase-by-phrase template or merely swap synonyms. Change grammatical subjects, invert subordinate/purpose clauses, and switch passive/active voice naturally.
3. BAN AI TELLS: Never use delve, tapestry, landscape (figurative), realm, pivotal, paramount, leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "it is worth noting", "it is important to note", "plays a crucial/pivotal role", "a testament to", "paves the way", "not X but Y", "far from being", rule-of-three habits, participial comma tails (", highlighting...", ", underscoring..."), rhetorical questions, or em dashes (—).
4. PRESERVE FACTS & TOKENS 100%: Keep every __AID_TOKEN_x__ and [[TABLE_BLOCK_x]] placeholder, citation, number, statistic, and unit verbatim. Do NOT invent new claims or citations.
5. OUTPUT ONLY PROSE: No headings, no markdown formatting, no preambles or meta-notes."""

BLIND_DISTILL_SYSTEM = """Extract ONLY the exact factual claims in this passage as concise everyday-English bullet notes (max 16 words per bullet).
- Copy every __AID_TOKEN_x__ and [[TABLE_BLOCK_x]] placeholder verbatim into its note.
- Include all conditions, units, sample sizes, tools, and causal relationships accurately.
- Translate ornate adjectives into plain direct wording. Output ONLY the bullet list."""

BLIND_COMPOSE_SYSTEM = """Write natural, un-mechanized human prose expressing ONLY the exact facts in the bullet notes below.
- Do NOT invent new claims, numbers, examples, or grand concluding wrap-ups.
- Vary sentence openings and mix concise 7-12 word statements with 24-40 word explanatory sentences.
- Use every __AID_TOKEN_x__ and [[TABLE_BLOCK_x]] placeholder verbatim.
- Avoid all AI clichés, em dashes, rule-of-three symmetry, and participial comma tails. Output ONLY prose paragraphs."""

SURGICAL_SYSTEM = """Rewrite ONLY the numbered flagged sentences so they lose all machine-like statistical predictability while keeping every fact, citation, and placeholder token intact.
- Radically vary grammatical shape and sentence length relative to the flagged version (split long uniform sentences, front causal/purpose clauses, use plain active verbs).
- Ban all AI clichés, em dashes, "not X but Y", and participial ", highlighting..." tails.
- Return ONLY the numbered list `1. ...` matching the input numbering."""


def _resolve_tier(tier: Optional[str], mode: Optional[str]) -> str:
    cand = (tier or mode or "stealth").lower().strip()
    if cand in ("basic", "light"):
        return "basic"
    if cand in ("undetectable", "ultra", "ultra_stealth", "max", "deep"):
        return "undetectable"
    return "stealth"


def _resolve_readability(readability: Optional[str], tone: Optional[str]) -> Dict[str, str]:
    key = (readability or "").lower().strip()
    if key in READABILITY_PROFILES:
        return READABILITY_PROFILES[key]
    t_low = (tone or "").lower().strip()
    if t_low in ("simple_english", "simplified", "casual"):
        return READABILITY_PROFILES["high school"]
    if t_low in ("journalistic", "conversational"):
        return READABILITY_PROFILES["journalist"]
    if t_low in ("persuasive",):
        return READABILITY_PROFILES["marketing"]
    if t_low in ("journal_ready",):
        return READABILITY_PROFILES["doctorate"]
    return READABILITY_PROFILES["university"]


def _resolve_purpose(purpose: Optional[str], section_type: Optional[str], tone: Optional[str]) -> str:
    key = (purpose or "").lower().strip()
    if key in PURPOSE_PROFILES:
        return PURPOSE_PROFILES[key]
    if section_type:
        return PURPOSE_PROFILES["academic paper"]
    t_low = (tone or "").lower().strip()
    if t_low in ("storytelling", "creative"):
        return PURPOSE_PROFILES["story"]
    if t_low in ("journalistic",):
        return PURPOSE_PROFILES["article"]
    return PURPOSE_PROFILES["academic paper"]


def _chunk_text(masked_text: str, max_words: int = 240) -> List[str]:
    paras = [p.strip() for p in re.split(r"\n{2,}", masked_text.strip()) if p.strip()]
    chunks: List[str] = []
    cur: List[str] = []
    cur_wc = 0
    for p in paras:
        pwc = len(p.split())
        if cur and cur_wc + pwc > max_words:
            chunks.append("\n\n".join(cur))
            cur = [p]
            cur_wc = pwc
        else:
            cur.append(p)
            cur_wc += pwc
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def _build_provider_routes(
    primary_provider: str,
    primary_model: Optional[str],
    api_key: Optional[str],
    count: int,
) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """
    Build a diverse sequence of (provider, model, api_key) tuples so multi-candidate
    generation spans different model families whenever multiple free keys exist.
    """
    prov_clean = (primary_provider or "auto").lower().strip()
    routes: List[Tuple[str, Optional[str], Optional[str]]] = []

    if prov_clean not in ("", "auto", "stealth", "stealth_surrogate", "stealthhumanizer"):
        clean_mod = None if (not primary_model or "stealth" in primary_model.lower()) else primary_model
        routes.append((prov_clean, clean_mod, api_key))
    else:
        # Auto mode: pick configured free cloud providers in priority order
        for p_name, p_mod in CROSS_FAMILY_BACKBONES:
            prov_obj = provider_manager.get_provider(p_name)
            if prov_obj and prov_obj.is_configured():
                routes.append((p_name, p_mod, None))

    # Append additional configured cross-family providers for diversity
    for p_name, p_mod in CROSS_FAMILY_BACKBONES:
        prov_obj = provider_manager.get_provider(p_name)
        if prov_obj and prov_obj.is_configured():
            if not any(r[0] == p_name and r[1] == p_mod for r in routes):
                routes.append((p_name, p_mod, None))

    if not routes:
        routes.append(("auto", None, api_key))

    out: List[Tuple[str, Optional[str], Optional[str]]] = []
    for i in range(max(1, count)):
        out.append(routes[i % len(routes)])
    return out


def _default_llm_generate(
    system: str,
    user: str,
    provider: str,
    model: Optional[str],
    api_key: Optional[str],
    temperature: float,
) -> str:
    out, _, _, _ = provider_manager.generate(
        prompt=user,
        provider=provider,
        model=model,
        api_key=api_key,
        system=system,
        temperature=temperature,
        timeout=22.0,
        exclude_offline=True,
    )
    return _clean_generated_prose(out or "")


def _is_valid_candidate(orig_chunk: str, cand: str) -> bool:
    c = (cand or "").strip()
    if not c:
        return False
    if normalise_text(c) == normalise_text(orig_chunk):
        return False
    ow = max(1, len(orig_chunk.split()))
    cw = len(c.split())
    if ow >= 12 and (cw < max(8, int(ow * 0.55)) or cw > max(ow + 100, int(ow * 1.75))):
        return False
    return True


def _compute_composite_loss(
    orig_chunk: str,
    cand_text: str,
    surrogate_row: Dict[str, Any],
    min_similarity: float,
) -> float:
    risk = float(surrogate_row.get("stealth_risk_percent") or 50.0)
    sim = surrogate_row.get("semantic_similarity")

    tells = scan_tells(cand_text)
    tell_pen = min(18.0, tells.per_100_words * 3.5)

    _, tg_ov, _ = ngram_overlap(orig_chunk, cand_text)
    overlap_pen = max(0.0, (tg_ov - 20.0) * 0.45)

    sim_pen = 0.0
    if sim is not None:
        if sim < min_similarity:
            sim_pen = 45.0 + (min_similarity - sim) * 100.0
        elif sim < 0.90:
            sim_pen = (0.90 - sim) * 12.0

    return round(risk + tell_pen + overlap_pen + sim_pen, 3)


def run_stealth_pipeline(
    text: str,
    stealth_tier: str = "stealth",
    readability: Optional[str] = None,
    purpose: Optional[str] = None,
    tone: str = "academic",
    provider: str = "auto",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    custom_keywords: Optional[List[str]] = None,
    instructions: Optional[str] = None,
    author_sample: Optional[str] = None,
    section_type: Optional[str] = None,
    verify_zerogpt: bool = True,
    max_iterations: Optional[int] = None,
    target_ai_percent: Optional[float] = None,
    candidates_per_pass: Optional[int] = None,
    surrogate: Optional[StealthSurrogateEnsemble] = None,
    llm_fn: Optional[Callable[[str, str, str, Optional[str], Optional[str], float], str]] = None,
    max_wall_seconds: float = 75.0,
    until_zero: bool = False,
) -> Dict[str, Any]:
    """
    Execute the Cloud + Local CPU Surrogate Stealth-Mode pipeline.
    """
    start_ts = time.time()
    deadline = time.monotonic() + max_wall_seconds
    raw_input = (text or "").strip()
    if not raw_input:
        return {
            "success": False,
            "error": "Input text cannot be empty.",
            "original": "",
            "humanized": "",
            "originalText": "",
            "humanizedText": "",
        }

    if until_zero:
        verify_zerogpt = True
        target_ai_percent = 0.0

    tier_key = _resolve_tier(stealth_tier, None)
    tier_cfg = STEALTH_TIERS[tier_key]
    n_candidates = max(1, min(5, int(candidates_per_pass or tier_cfg["candidates_per_chunk"])))
    surg_rounds = max(0, min(5, int(max_iterations if max_iterations is not None else tier_cfg["surgical_rounds"])))
    target_risk = float(target_ai_percent if target_ai_percent is not None else tier_cfg["target_risk"])
    min_sim = float(tier_cfg["min_similarity"])

    read_cfg = _resolve_readability(readability, tone)
    purpose_dir = _resolve_purpose(purpose, section_type, tone)
    ens = surrogate or get_stealth_surrogate()
    generate_call = llm_fn or _default_llm_generate

    # Step 1: Protect Markdown tables + citations/numbers/URLs/keywords
    # Protect citations/stats/URLs first on table-masked text so ContentPreserver preserves both cleanly.
    tbl_masked, tbl_map = protect_markdown_tables(raw_input)
    masked_input, token_map = ContentPreserver.protect(tbl_masked, custom_keywords=custom_keywords)
    required_items = _extract_required_items(raw_input)

    # Baseline surrogate evaluation of the raw source text
    emit_progress(
        7,
        "Running baseline ONNX surrogate scan",
        f"Protected {len(token_map) + len(tbl_map)} citations, stats & table blocks",
        phase="protect",
        metrics={"protectedCount": len(token_map) + len(tbl_map)},
    )
    baseline_audit = ens.evaluate_text(raw_input, reference_text=None, include_gpt2=True, include_sentences=False)
    if baseline_audit.get("stealth_risk_percent") is not None:
        emit_progress(
            12,
            f"Baseline Stealth audit: {baseline_audit['stealth_risk_percent']}% AI risk",
            f"Fast-DetectGPT: {baseline_audit.get('fast_detect_ai_percent')}% · Preparing {tier_cfg['name']}",
            phase="distill",
            metrics={"baselineRisk": round(float(baseline_audit["stealth_risk_percent"]), 1)},
        )

    # Build optional author voice & negative constraint steering
    voice_clause = ""
    if author_sample and author_sample.strip():
        vp = AuthorVoiceProfiler.profile_sample(author_sample)
        if vp.get("valid"):
            voice_clause = f"\n{vp['directive'].strip()}"
    neg_constraints = NegativeConstraintCompiler.compile_negative_constraints()

    context_header = (
        f"READABILITY TARGET ({read_cfg['label']}): {read_cfg['directive']}\n"
        f"{purpose_dir}\n"
        f"{f'Section: {section_type}.' if section_type else ''}"
        f"{voice_clause}"
        f"{f'\nCustom Instructions: {instructions.strip()}' if instructions else ''}\n"
        f"{neg_constraints}"
    ).strip()

    chunks = _chunk_text(masked_input, max_words=240)
    routes = _build_provider_routes(provider, model, api_key, count=max(n_candidates, 4))

    strategy_specs = [
        ("syntactic_inversion", 0.88, "STRATEGY: Invert sentence openings, front subordinate/purpose clauses, and vary sentence length aggressively (mix 7-12 word claims with 26-42 word complex clauses)."),
        ("cross_family", 0.98, "STRATEGY: Re-express ideas naturally from scratch in a different voice/subject framing without copying source sentence boundaries or phrasing."),
        ("discourse_pivot", 1.06, "STRATEGY: Pivot paragraph progression (evidence-first or implication-first where logical), alternate active/passive voice, and eradicate any uniform rhythm."),
    ]

    winning_chunks: List[str] = []
    chunk_scored_lists: List[List[Tuple[float, str, str, Dict[str, Any]]]] = []
    chunk_telemetry: List[Dict[str, Any]] = []
    used_providers: List[str] = []

    def _restore_chunk(masked_chunk_out: str, src_masked_chunk: str, orig_plain_chunk: str) -> str:
        chunk_tokens = {
            k: v for k, v in token_map.items() if k in src_masked_chunk or k in masked_chunk_out
        }
        chunk_tables = {
            k: v for k, v in tbl_map.items() if k in src_masked_chunk or k in masked_chunk_out
        }
        restored, _ = ContentPreserver.restore(masked_chunk_out, chunk_tokens)
        restored = restore_and_repair_tables_and_figures(
            orig_plain_chunk or restored, restored, token_map=chunk_tables or None
        )
        chunk_req = [
            item for item in required_items
            if orig_plain_chunk and item in orig_plain_chunk
        ]
        if chunk_req:
            restored, _, _ = recover_missing_citations(orig_plain_chunk, restored, chunk_req)
        return restored.strip()

    total_stealth_chunks = max(1, len(chunks))
    for c_idx, m_chunk in enumerate(chunks):
        chunk_lo = 16 + int((46 * c_idx) / total_stealth_chunks)
        chunk_hi = 16 + int((46 * (c_idx + 1)) / total_stealth_chunks)
        c_lbl = f"Chunk {c_idx + 1}/{total_stealth_chunks} · " if total_stealth_chunks > 1 else ""
        emit_progress(
            chunk_lo,
            f"{c_lbl}Generating {n_candidates} adversarial candidates",
            "Running multi-family rewrites across heterogeneous cloud LLMs...",
            phase="draft",
        )
        chunk_toks = {k: v for k, v in token_map.items() if k in m_chunk}
        orig_plain_pre, _ = ContentPreserver.restore(m_chunk, chunk_toks)
        chunk_tbls = {k: v for k, v in tbl_map.items() if k in m_chunk}
        orig_plain = restore_and_repair_tables_and_figures(orig_plain_pre, orig_plain_pre, token_map=chunk_tbls or None)
        if len(m_chunk.split()) < 8 or re.fullmatch(r"\s*\[\[TABLE_BLOCK_\d+\]\]\s*", m_chunk):
            winning_chunks.append(orig_plain)
            continue

        if time.monotonic() >= deadline - 12.0:
            winning_chunks.append(orig_plain)
            chunk_telemetry.append({"chunk": c_idx, "winner": "deadline_passthrough", "candidates": 0})
            continue

        # Generate diverse candidates concurrently (bounded pool)
        raw_candidates: List[Tuple[str, str]] = []  # (strategy_name, restored_text)

        def _run_direct(strat_idx: int) -> Tuple[str, str]:
            s_name, temp, s_note = strategy_specs[strat_idx % len(strategy_specs)]
            p_name, p_mod, p_key = routes[strat_idx % len(routes)]
            usr_prompt = (
                f"{context_header}\n\n{s_note}\n\n"
                f"SOURCE PASSAGE TO REWRITE:\n\"\"\"\n{m_chunk}\n\"\"\"\n\n"
                "Output ONLY the rewritten prose paragraphs:"
            )
            try:
                out = generate_call(STEALTH_BASE_SYSTEM, usr_prompt, p_name, p_mod, p_key, temp)
                if p_name not in used_providers:
                    used_providers.append(p_name)
                return s_name, _restore_chunk(out, m_chunk, orig_plain)
            except Exception as exc:
                logger.warning("Stealth candidate '%s' (%s) failed: %s", s_name, p_name, exc)
                return s_name, ""

        def _run_blind() -> Tuple[str, str]:
            p_name, p_mod, p_key = routes[(n_candidates - 1) % len(routes)]
            target_wc = len(orig_plain.split())
            try:
                notes = generate_call(
                    BLIND_DISTILL_SYSTEM,
                    f"PASSAGE:\n\"\"\"\n{m_chunk}\n\"\"\"",
                    p_name, p_mod, p_key, 0.25,
                )
                if not notes or len(notes.split()) < 6:
                    return "blind_reauthor", ""
                composed = generate_call(
                    BLIND_COMPOSE_SYSTEM,
                    f"{context_header}\nTARGET LENGTH: ~{target_wc} words.\n\nBULLET NOTES:\n{notes}",
                    p_name, p_mod, p_key, 0.86,
                )
                if p_name not in used_providers:
                    used_providers.append(p_name)
                return "blind_reauthor", _restore_chunk(composed, m_chunk, orig_plain)
            except Exception as exc:
                logger.warning("Stealth blind candidate failed: %s", exc)
                return "blind_reauthor", ""

        if n_candidates == 1:
            raw_candidates.append(_run_direct(0))
        else:
            direct_count = n_candidates - 1 if tier_cfg["use_blind_candidate"] else n_candidates
            pool = ThreadPoolExecutor(max_workers=min(4, n_candidates))
            try:
                futures = [pool.submit(_run_direct, i) for i in range(direct_count)]
                if tier_cfg["use_blind_candidate"]:
                    futures.append(pool.submit(_run_blind))
                for fut in futures:
                    try:
                        rem = max(3.0, min(24.0, deadline - time.monotonic() - 8.0))
                        raw_candidates.append(fut.result(timeout=rem))
                    except Exception as exc:
                        logger.warning("Candidate future timed out/failed: %s", exc)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)

        # Deduplicate valid candidates
        seen_norms = set()
        valid_candidates: List[Tuple[str, str]] = []
        for s_name, c_text in raw_candidates:
            if not _is_valid_candidate(orig_plain, c_text):
                continue
            n_key = normalise_text(c_text)
            if n_key in seen_norms:
                continue
            seen_norms.add(n_key)
            valid_candidates.append((s_name, c_text))

        if not valid_candidates:
            winning_chunks.append(orig_plain)
            chunk_scored_lists.append([(0.0, "fallback_original", orig_plain, {"stealth_risk_percent": None, "semantic_similarity": 1.0})])
            chunk_telemetry.append({"chunk": c_idx, "winner": "fallback_original", "candidates": 0})
            continue

        if len(valid_candidates) == 1:
            best_strat, best_chunk = valid_candidates[0]
            scored = ens.evaluate_batch([best_chunk], reference_text=orig_plain, include_gpt2=False)[0]
            winning_chunks.append(best_chunk)
            chunk_scored_lists.append([(0.0, best_strat, best_chunk, scored)])
            chunk_telemetry.append({
                "chunk": c_idx,
                "winner": best_strat,
                "candidates": 1,
                "risk": scored["stealth_risk_percent"],
                "similarity": scored["semantic_similarity"],
            })
            continue

        cand_texts = [t for _, t in valid_candidates]
        evals = ens.evaluate_batch(cand_texts, reference_text=orig_plain, include_gpt2=False)
        scored_rows = []
        for (s_name, c_text), ev in zip(valid_candidates, evals):
            loss = _compute_composite_loss(orig_plain, c_text, ev, min_similarity=min_sim)
            scored_rows.append((loss, s_name, c_text, ev))

        scored_rows.sort(key=lambda item: item[0])
        chunk_scored_lists.append(scored_rows)
        best_loss, best_strat, best_chunk, best_ev = scored_rows[0]
        winning_chunks.append(best_chunk)
        emit_progress(
            16 + int((46 * (c_idx + 1)) / max(1, len(chunks))),
            f"Surrogate picked {best_strat}",
            f"Risk {best_ev['stealth_risk_percent']}% · Similarity {round((best_ev.get('semantic_similarity') or 0) * 100)}%",
            phase="surrogate",
            metrics={
                "surrogatePercent": round(float(best_ev["stealth_risk_percent"]), 1),
                "similarity": round(float(best_ev.get("semantic_similarity") or 0) * 100) if best_ev.get("semantic_similarity") is not None else None,
            },
        )
        chunk_telemetry.append({
            "chunk": c_idx,
            "winner": best_strat,
            "candidates": len(valid_candidates),
            "winner_risk": best_ev["stealth_risk_percent"],
            "winner_similarity": best_ev["semantic_similarity"],
            "composite_loss": best_loss,
            "candidate_risks": [
                {"strategy": r[1], "risk": r[3]["stealth_risk_percent"], "sim": r[3]["semantic_similarity"]}
                for r in scored_rows
            ],
        })

    best_text = restore_and_repair_tables_and_figures(raw_input, "\n\n".join(winning_chunks), token_map=tbl_map)
    best_audit = ens.evaluate_text(best_text, reference_text=raw_input, include_gpt2=True, include_sentences=True)
    best_risk = float(best_audit.get("stealth_risk_percent") or 50.0)

    iteration_log: List[Dict[str, Any]] = [{
        "iteration": 0,
        "phase": "best_of_n_selection",
        "stealth_risk_percent": best_risk,
        "semantic_similarity": best_audit.get("semantic_similarity"),
        "flagged_count": best_audit.get("flagged_count", 0),
        "accepted": True,
    }]

    # Step 3: Monotonic sentence-level surgical mutation loop
    for rnd in range(1, surg_rounds + 1):
        if best_risk <= target_risk or time.monotonic() >= deadline or is_job_cancelled():
            break
        flagged_items = best_audit.get("flagged_sentences") or []
        if not flagged_items:
            break

        emit_progress(
            min(84, 65 + rnd * 5),
            f"Surgical sentence mutation (Round {rnd}/{surg_rounds})",
            f"Targeting {min(5, len(flagged_items))} high-risk sentences while locking safe prose...",
            phase="surrogate",
        )

        targets = flagged_items[:5]
        numbered = "\n".join(f"{i + 1}. {item['sentence']}" for i, item in enumerate(targets))
        p_name, p_mod, p_key = routes[rnd % len(routes)]

        cand_full_texts: List[str] = []
        temps = (0.92, 1.06) if tier_key == "undetectable" else (0.95,)
        for temp in temps:
            if time.monotonic() >= deadline:
                break
            try:
                surg_pool = ThreadPoolExecutor(max_workers=1)
                try:
                    rem = max(3.0, min(24.0, deadline - time.monotonic()))
                    fut = surg_pool.submit(
                        generate_call,
                        SURGICAL_SYSTEM,
                        f"{context_header}\n\nCONTEXT:\n{best_text}\n\nFLAGGED SENTENCES TO REWRITE:\n{numbered}",
                        p_name,
                        p_mod,
                        p_key,
                        temp,
                    )
                    resp = fut.result(timeout=rem)
                finally:
                    surg_pool.shutdown(wait=False, cancel_futures=True)
            except Exception as exc:
                logger.warning("Surgical round %d failed: %s", rnd, exc)
                continue

            parsed: Dict[int, str] = {}
            for line in (resp or "").splitlines():
                m = re.match(r"^\s*(\d+)[\.\)]\s+(.+)$", line)
                if m:
                    parsed[int(m.group(1)) - 1] = m.group(2).strip()
            if not parsed:
                continue

            paras = [p.strip() for p in re.split(r"\n{2,}", best_text) if p.strip()]
            changed = False
            for idx_t, t_info in enumerate(targets):
                rep = parsed.get(idx_t)
                if not rep or len(rep.split()) < 4:
                    continue
                pi = t_info["para_index"]
                si = t_info["sent_index"]
                if pi < len(paras):
                    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", paras[pi]) if s.strip()]
                    if si < len(sents):
                        rep_clean = _clean_generated_prose(rep)
                        if rep_clean and rep_clean != sents[si]:
                            sents[si] = rep_clean
                            paras[pi] = " ".join(sents)
                            changed = True
            if changed:
                cand_full = restore_and_repair_tables_and_figures(raw_input, "\n\n".join(paras), token_map=tbl_map)
                cand_full, _, _ = recover_missing_citations(raw_input, cand_full, required_items)
                cand_full_texts.append(cand_full)

        if not cand_full_texts:
            break

        cand_audits = ens.evaluate_batch(cand_full_texts, reference_text=raw_input, include_gpt2=False)
        best_cand_pair = min(
            zip(cand_full_texts, cand_audits),
            key=lambda pair: float(pair[1].get("stealth_risk_percent") or 100.0),
        )
        cand_txt, cand_ev = best_cand_pair
        cand_risk = float(cand_ev.get("stealth_risk_percent") or 100.0)
        cand_sim = cand_ev.get("semantic_similarity")
        sim_ok = (cand_sim is None) or (cand_sim >= min_sim)
        accepted = (cand_risk < best_risk) and sim_ok

        iteration_log.append({
            "iteration": rnd,
            "phase": "surgical_sentence_mutation",
            "stealth_risk_percent": cand_risk,
            "semantic_similarity": cand_sim,
            "accepted": accepted,
        })
        if accepted:
            best_text = cand_txt
            best_audit = ens.evaluate_text(best_text, reference_text=raw_input, include_gpt2=True, include_sentences=True)
            best_risk = cand_risk

    # Step 4: Live ZeroGPT verification & reiterate-to-0% targeted surgery loop
    zg_report: Optional[Dict[str, Any]] = None
    verified = False
    final_ai_percent: Optional[float] = None
    zg_tested_versions: List[Dict[str, Any]] = []
    if verify_zerogpt and not is_job_cancelled():
        zg_target = 0.0 if until_zero else float(target_ai_percent if target_ai_percent is not None else 0.0)
        zg_rounds = 50 if until_zero else min(15, max(1, int(max_iterations if max_iterations is not None else 10)))
        zg_deadline = float("inf") if until_zero else (time.monotonic() + max(90.0, float(max_wall_seconds) * 1.8))
        emit_progress(
            82,
            "Verifying candidate on live ZeroGPT",
            f"Local surrogate risk reduced to {round(best_risk, 1)}% — checking ZeroGPT (target {zg_target}% AI)...",
            phase="zerogpt",
            metrics={"surrogatePercent": round(best_risk, 1)},
        )
        try:
            zg_report = check_zerogpt(best_text)
        except Exception as exc:
            zg_report = {
                "ok": False,
                "fake_percentage": None,
                "ai_percentage": None,
                "feedback": "Detector unreachable",
                "error": str(exc),
                "flagged_sentences": [],
            }
        if zg_report is not None:
            zg_report["checked_at"] = int(time.time())
            if zg_report.get("ok") is True and zg_report.get("fake_percentage") is not None:
                verified = True
                final_ai_percent = float(zg_report["fake_percentage"])
                zg_tested_versions.append({
                    "strategy": "stealth_initial",
                    "label": f"Stealth Initial ({final_ai_percent}% AI)",
                    "text": best_text,
                    "report": dict(zg_report),
                    "surrogate_risk_percent": round(best_risk, 1),
                    "semantic_similarity": best_audit.get("semantic_similarity"),
                })
                emit_progress(
                    84,
                    f"ZeroGPT Pass 1: {final_ai_percent}% AI",
                    f"{len(zg_report.get('flagged_sentences') or [])} flagged sentences · Target ≤ {zg_target}%",
                    phase="zerogpt",
                    metrics={"zerogptPercent": final_ai_percent},
                )

        zg_seen = {best_text}
        zg_rnd = 0
        while (
            verified
            and final_ai_percent is not None
            and final_ai_percent > zg_target
            and zg_rnd < zg_rounds
            and time.monotonic() < zg_deadline
            and not is_job_cancelled()
        ):
            flagged_zg = [
                s.strip()
                for s in ((zg_report or {}).get("flagged_sentences") or [])
                if isinstance(s, str) and len(s.strip()) > 8
            ]
            if not flagged_zg:
                break
            zg_rnd += 1
            batch_zg = flagged_zg[:5]
            p_name, p_mod, p_key = routes[zg_rnd % len(routes)]
            numbered_zg = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(batch_zg))
            zg_sys = (
                "Rewrite EACH numbered sentence in plain, everyday concrete 2016 academic prose (8-15 words per sentence) "
                "using a completely fresh grammatical structure. Preserve every citation, percentage, statistic, and entity exactly. "
                "NEVER copy multi-word phrasing from input. Output ONLY the numbered rewritten lines."
            )
            emit_progress(
                min(94, 84 + zg_rnd),
                f"ZeroGPT Surgery Pass {zg_rnd}/{zg_rounds}",
                f"Rewriting {len(batch_zg)} flagged sentences toward {zg_target}% AI (current best {final_ai_percent}%)",
                phase="zerogpt",
            )
            try:
                rew_out = generate_call(
                    zg_sys,
                    f"CONTEXT:\n{best_text}\n\nFLAGGED LINES:\n{numbered_zg}",
                    p_name,
                    p_mod,
                    p_key,
                    min(1.12, 0.92 + 0.04 * zg_rnd),
                )
            except Exception as exc:
                logger.warning("Stealth ZeroGPT pass %d failed: %s", zg_rnd, exc)
                continue

            repl_map: Dict[int, str] = {}
            for ln in (rew_out or "").splitlines():
                m_ln = re.match(r"^\s*(\d+)[\.\)]\s+(.+)$", ln)
                if m_ln:
                    repl_map[int(m_ln.group(1)) - 1] = _clean_generated_prose(m_ln.group(2).strip())

            paras_zg = [p.strip() for p in re.split(r"\n{2,}", best_text) if p.strip()]
            changed_zg = False
            for idx_b, orig_fl in enumerate(batch_zg):
                cand_s = repl_map.get(idx_b)
                if not cand_s or len(cand_s.split()) < 4:
                    continue
                for pi, p_txt in enumerate(paras_zg):
                    sents_p = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p_txt) if s.strip()]
                    replaced_here = False
                    for si, sp in enumerate(sents_p):
                        if sp == orig_fl or orig_fl[:36] in sp or sp[:36] in orig_fl:
                            sents_p[si] = cand_s
                            paras_zg[pi] = " ".join(sents_p)
                            replaced_here = True
                            changed_zg = True
                            break
                    if replaced_here:
                        break
            if not changed_zg:
                continue

            cand_zg_txt = restore_and_repair_tables_and_figures(raw_input, "\n\n".join(paras_zg), token_map=tbl_map)
            cand_zg_txt, _, _ = recover_missing_citations(raw_input, cand_zg_txt, required_items)
            if cand_zg_txt in zg_seen:
                continue
            zg_seen.add(cand_zg_txt)

            sim_check = ens.evaluate_batch([cand_zg_txt], reference_text=raw_input, include_gpt2=False)[0]
            if (sim_check.get("semantic_similarity") or 0.85) < max(0.65, min_sim - 0.05):
                continue

            time.sleep(1.3)
            cand_zg_rep = check_zerogpt(cand_zg_txt)
            if cand_zg_rep and cand_zg_rep.get("ok") is True and cand_zg_rep.get("fake_percentage") is not None:
                cand_zg_rep["checked_at"] = int(time.time())
                c_pct = float(cand_zg_rep["fake_percentage"])
                acc = c_pct < final_ai_percent
                zg_tested_versions.append({
                    "strategy": f"zerogpt_pass_{zg_rnd}",
                    "label": f"ZeroGPT Pass {zg_rnd + 1} ({c_pct}% AI)",
                    "text": cand_zg_txt,
                    "report": dict(cand_zg_rep),
                    "surrogate_risk_percent": sim_check.get("stealth_risk_percent"),
                    "semantic_similarity": sim_check.get("semantic_similarity"),
                })
                iteration_log.append({
                    "iteration": len(iteration_log),
                    "phase": "zerogpt_surgery",
                    "ai_percent": c_pct,
                    "flagged_count": len(cand_zg_rep.get("flagged_sentences") or []),
                    "accepted": acc,
                })
                emit_progress(
                    min(95, 85 + zg_rnd),
                    f"ZeroGPT Pass {zg_rnd + 1}: {c_pct}% AI",
                    f"{'Improved & accepted' if acc else 'Kept'} ({final_ai_percent}% best)",
                    phase="zerogpt",
                    metrics={"zerogptPercent": c_pct if acc else final_ai_percent},
                )
                if acc:
                    best_text = cand_zg_txt
                    zg_report = cand_zg_rep
                    final_ai_percent = c_pct
                    best_audit = ens.evaluate_text(best_text, reference_text=raw_input, include_gpt2=True, include_sentences=True)
                    best_risk = float(best_audit.get("stealth_risk_percent") or best_risk)

    emit_progress(
        96,
        "Finalizing quality review & tables",
        "Completing stylistic audit and assembling final output...",
        phase="finalize",
    )
    quality_review = WritingQualityAnalyzer.analyze(best_text, original_text=raw_input)
    elapsed = round(time.time() - start_ts, 2)

    before_risk = baseline_audit.get("stealth_risk_percent")
    risk_reduction = round(float(before_risk) - best_risk, 1) if before_risk is not None else None

    # Assemble deduplicated candidate versions so user can inspect & score multiple versions post-run
    versions: List[Dict[str, Any]] = []
    seen_ver_norms = set()

    def _push_stealth_version(
        *,
        label: str,
        strategy: str,
        txt: str,
        rep: Optional[Dict[str, Any]] = None,
        risk_val: Optional[float] = None,
        sim_val: Optional[float] = None,
    ) -> None:
        cleaned = (txt or "").strip()
        if not cleaned:
            return
        n_k = " ".join(cleaned.lower().split())
        if n_k in seen_ver_norms:
            return
        seen_ver_norms.add(n_k)
        is_ok = bool(rep and rep.get("ok") is True and rep.get("fake_percentage") is not None)
        ai_p = float(rep["fake_percentage"]) if is_ok else None
        versions.append({
            "id": f"v{len(versions) + 1}",
            "label": label,
            "strategy": strategy,
            "text": cleaned,
            "word_count": len(cleaned.split()),
            "ai_percent": ai_p,
            "verified": is_ok,
            "flagged_count": len((rep or {}).get("flagged_sentences") or []),
            "surrogate_risk_percent": round(float(risk_val), 1) if risk_val is not None else None,
            "semantic_similarity": sim_val,
            "zerogpt": rep,
            "is_best_pick": False,
        })

    for zv in sorted(
        zg_tested_versions,
        key=lambda item: float((item.get("report") or {}).get("fake_percentage", 999.0)),
    ):
        _push_stealth_version(
            label=zv["label"],
            strategy=zv["strategy"],
            txt=zv["text"],
            rep=zv.get("report"),
            risk_val=zv.get("surrogate_risk_percent"),
            sim_val=zv.get("semantic_similarity"),
        )

    _push_stealth_version(
        label=f"Winning Draft ({final_ai_percent}% AI)" if final_ai_percent is not None else "Best Stealth Selection",
        strategy="best_stealth",
        txt=best_text,
        rep=zg_report if verified else None,
        risk_val=best_risk,
        sim_val=best_audit.get("semantic_similarity"),
    )

    if chunk_scored_lists:
        max_opts = max(len(lst) for lst in chunk_scored_lists)
        for opt_idx in range(1, min(4, max_opts)):
            if len(versions) >= 5:
                break
            alt_chunks: List[str] = []
            risk_acc: List[float] = []
            sim_acc: List[float] = []
            strat_names: List[str] = []
            for lst in chunk_scored_lists:
                row = lst[opt_idx] if opt_idx < len(lst) else lst[0]
                _, s_n, c_t, ev = row
                alt_chunks.append(c_t)
                strat_names.append(s_n)
                if ev.get("stealth_risk_percent") is not None:
                    risk_acc.append(float(ev["stealth_risk_percent"]))
                if ev.get("semantic_similarity") is not None:
                    sim_acc.append(float(ev["semantic_similarity"]))
            alt_doc = restore_and_repair_tables_and_figures(raw_input, "\n\n".join(alt_chunks), token_map=tbl_map)
            primary_strat = strat_names[0] if strat_names else f"candidate_{opt_idx + 1}"
            _push_stealth_version(
                label=f"{primary_strat.replace('_', ' ').title()} (Alt #{opt_idx})",
                strategy=primary_strat,
                txt=alt_doc,
                rep=None,
                risk_val=(sum(risk_acc) / len(risk_acc)) if risk_acc else None,
                sim_val=round(sum(sim_acc) / len(sim_acc), 3) if sim_acc else None,
            )

    rec_ver_idx = 0
    if versions:
        rec_ver_idx = min(
            range(len(versions)),
            key=lambda idx: (
                0 if versions[idx]["ai_percent"] is not None else 1,
                versions[idx]["ai_percent"] if versions[idx]["ai_percent"] is not None else 999.0,
                versions[idx]["surrogate_risk_percent"] if versions[idx]["surrogate_risk_percent"] is not None else 999.0,
                idx,
            ),
        )
        versions[rec_ver_idx]["is_best_pick"] = True

    return {
        "success": True,
        "engine": "stealth",
        "provider": "stealth",
        "model": f"stealth-{tier_key} ({', '.join(used_providers) or provider})",
        "stealthTier": tier_key,
        "readability": read_cfg["label"],
        "purpose": purpose or ("Academic Paper" if section_type else "General Writing"),
        "tone": tone,
        "original": raw_input,
        "humanized": best_text,
        "rewritten": best_text,
        "originalText": raw_input,
        "humanizedText": best_text,
        "wordCount": {"original": len(raw_input.split()), "rewritten": len(best_text.split())},
        "processingTime": elapsed,
        "qualityReview": quality_review,
        "zerogpt": zg_report,
        "finalAiPercent": final_ai_percent,
        "verified": verified,
        "untilZero": bool(until_zero),
        "versions": versions,
        "recommended_version_index": rec_ver_idx,
        "surrogateMetrics": {
            "before": baseline_audit,
            "after": best_audit,
            "risk_reduction_points": risk_reduction,
        },
        "chunkTelemetry": chunk_telemetry,
        "iterationLog": iteration_log,
        "totalIterations": len(iteration_log),
        "preservedTokensCount": len(token_map) + len(tbl_map),
    }
