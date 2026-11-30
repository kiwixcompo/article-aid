"""
services/kiwix/engine_v3.py — Kiwix Humanizer Engine v3.

Synthesizes the strongest mechanisms identified in adversarial humanization research
and live empirical ZeroGPT testing:
  1. Strict artifact, table, citation, number, and custom keyword isolation.
  2. Neutral proposition distillation to sever source AI n-gram trajectories.
  3. Parallel multi-strategy synthesis combining:
       - Verified pre-AI human discourse frame slot-mapping (anti-3gram enforced,
         zero fabricated citations, singular/plural grammar sanitization)
       - Concrete empirical scholarly register (appositive noun clauses, active verbs,
         high burstiness variance, zero LLM tell transitions or participial tails)
       - Cross-family blind proposition composition
  4. Hard quality, fabrication, grammar, and MiniLM semantic similarity gating,
     ranked locally by the CPU ONNX StealthSurrogateEnsemble (Fakespot, TMR, E5).
  5. Bounded closed-loop live ZeroGPT auto-testing and targeted sentence-level
     surgery keeping strictly the lowest-AI candidate passing the fidelity gate.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.content_preserver import ContentPreserver
from services.humanize_progress import emit_progress, is_job_cancelled
from services.kiwix.tells import scan as scan_tells
from services.pre_ai_guard import (
    _extract_required_items,
    recover_missing_citations,
)
from services.quality_analyzer import WritingQualityAnalyzer
from services.stealth_surrogate import get_stealth_surrogate

logger = logging.getLogger(__name__)

# Empirically verified human pre-AI rhetorical templates (NO invented {cite} tags!).
# Every citation/stat token must come verbatim from input __AID_TOKEN_x__ placeholders.
VERIFIED_HUMAN_TEMPLATES: Dict[str, str] = {
    "H_ATTN_SG": "{singular_noun_phrase} has elicited much attention across {domain}",
    "H_ATTN_PL": "{plural_noun_phrase} have elicited much attention across {domain}",
    "H_PROMISE_PCT": "{plural_methods} offer great promise for fast and accurate {action} across {target}, cutting {metric} by {pct}",
    "H_PROMISE_GEN": "{plural_methods} offer great promise for fast and accurate {action} across {target}, {outcome_participle}",
    "H_MAY_HELP": "These may help {actors} approach {object_np} and recognize {finding_np}",
    "H_RAISED": "The use of {topic} has also raised {adjectives} concerns, including issues such as {issues_list}",
    "H_EXAMINED": "Studies have also examined concerns among {stakeholders} about {topic} in {setting}",
    "H_BECAUSE_STRUGGLE": "Because {finite_cause_clause}, {plural_actors} may struggle to {verb_phrase}",
    "H_LEGACY": "Recent developments set out the legacy of {cause_np}, and explain how {finite_effect_clause}",
    "H_CONDITIONS": "Decision makers face a number of conditions necessary for effective {noun_goal}",
    "H_CONSEQ": "Observers weigh the positive and negative consequences of {topic}, including {item_a} and {item_b}",
    "H_SHIFTED": "Because {finite_cause_clause}, {plural_actors} have recorded {outcome_np} relative to {baseline_np}",
    "H_DIFFICULT": "{plural_subjects} are often hard to inspect in practice because {finite_cause_clause}",
}

AI_CLICHE_BANS = (
    "furthermore", "moreover", "consequently", "nevertheless", "ultimately",
    "it is worth noting", "it is important to note", "delve", "tapestry",
    "landscape", "pivotal", "underscore", "testament", "paradigm shift",
    "seamless", "cutting-edge", "game-changer", "multifaceted", "unprecedented",
    "remains essential", "comprehensive workforce adaptation",
)

TIER_BUDGETS: Dict[str, Dict[str, Any]] = {
    "fast": {"max_zg_rounds": 4, "wall_budget_s": 95.0, "min_sim": 0.72, "run_cross_family": False},
    "basic": {"max_zg_rounds": 4, "wall_budget_s": 95.0, "min_sim": 0.72, "run_cross_family": False},
    "balanced": {"max_zg_rounds": 6, "wall_budget_s": 150.0, "min_sim": 0.72, "run_cross_family": True},
    "stealth": {"max_zg_rounds": 10, "wall_budget_s": 210.0, "min_sim": 0.70, "run_cross_family": True},
    "deep": {"max_zg_rounds": 12, "wall_budget_s": 240.0, "min_sim": 0.68, "run_cross_family": True},
    "undetectable": {"max_zg_rounds": 12, "wall_budget_s": 240.0, "min_sim": 0.68, "run_cross_family": True},
}


def _strip_code_fences(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    return s


def _sanitize_grammar(sentence: str) -> str:
    s = re.sub(r"\s+([,.;:!?])", r"\1", (sentence or "").strip())
    s = re.sub(r"\s{2,}", " ", s).strip()
    # Dedup any accidentally doubled adjacent word (e.g. "effective effective", "the the") or synonym stacking
    s = re.sub(r"\b([A-Za-z]{2,})\s+\1\b", r"\1", s, flags=re.I)
    s = re.sub(r"\b(concerns|issues|problems|worries)\s+(concerns|issues|problems)\b", r"\1", s, flags=re.I)
    # Fix plural subject noun ending in -s followed by "has elicited", or singular gerund/mass-noun + "offer great promise"
    s = re.sub(r"\b([A-Za-z]+s)\s+has elicited\b", r"\1 have elicited", s)
    s = re.sub(r"\b(Machine learning|Artificial intelligence|[A-Za-z]+ing)\s+offer\s+great\s+promise\b", r"\1 offers great promise", s)
    # Fix gerund clause accidentally placed after "Because"
    s = re.sub(r"\bBecause\s+(using|leveraging|adopting|applying|relying)\b", lambda m: f"When {m.group(1).lower()}", s)
    # Ensure trailing stats stay parenthesized cleanly when detached
    s = re.sub(r"\s+p\s*<\s*(0?\.\d+)\.", r" (p < \1).", s)
    s = s.rstrip(" ,;:")
    if s and not s.endswith((".", "!", "?")):
        s += "."
    if s:
        s = s[0].upper() + s[1:]
    return s


_SLOT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "singular_noun_phrase": ("subj", "subject", "singular_subj", "topic", "sing_subj"),
    "plural_noun_phrase": ("subj", "subject", "plural_subj", "plural_methods", "plural_subjects"),
    "plural_methods": ("plural_subj", "methods", "subj", "plural_subjects"),
    "plural_subjects": ("plural_noun_phrase", "plural_subj", "subj"),
    "plural_actors": ("actors", "actors_pl", "stakeholders"),
    "actors": ("plural_actors", "stakeholders"),
    "object_np": ("object", "target_np", "target"),
    "finding_np": ("finding", "findings"),
    "noun_goal": ("goal", "gerund_goal", "domain"),
    "cause_np": ("cause", "topic"),
    "finite_cause_clause": ("cause", "cause_clause", "full_clause_svo"),
    "finite_effect_clause": ("effect", "effect_clause", "full_clause_svo"),
    "pct": ("percent", "percentage", "stat"),
    "metric": ("measure", "target_metric"),
    "outcome_participle": ("outcome", "effect_participle"),
}


def _render_template(item: Dict[str, Any]) -> Optional[str]:
    if not isinstance(item, dict):
        return None
    tname = item.get("template")
    tmpl = VERIFIED_HUMAN_TEMPLATES.get(tname or "")
    slots = dict(item.get("slots") or {})
    if not tmpl or not isinstance(slots, dict):
        return None
    for canonical, aliases in _SLOT_ALIASES.items():
        if canonical not in slots or not str(slots.get(canonical) or "").strip():
            for al in aliases:
                if str(slots.get(al) or "").strip():
                    slots[canonical] = slots[al]
                    break
    rendered = tmpl
    for k, v in slots.items():
        rendered = rendered.replace("{" + str(k) + "}", str(v or "").strip())
    cite_val = str(slots.get("cite") or "").strip()
    if cite_val and cite_val not in rendered:
        rendered = f"{rendered} {cite_val}".strip()
    rendered = rendered.replace("{cite}", "")
    if re.search(r"\{[a-z0-9_]+\}", rendered):
        return None
    return _sanitize_grammar(rendered)


def _looks_ungrammatical(text: str, orig_text: str) -> bool:
    s = (text or "").strip()
    if not s or "{" in s or "}" in s or "__AID_TOKEN_" in s:
        return True
    wc_orig = max(6, len(orig_text.split()))
    wc_out = len(s.split())
    if wc_out < max(5, int(0.50 * wc_orig)) or wc_out > int(1.65 * wc_orig) + 8:
        return True
    # Catch dangling prepositions before a period or broken template verbs
    if re.search(r"\b(?:across|for|into|from|of|about|toward|towards|with|by)\s*\.", s, re.I):
        return True
    if re.search(r"\b(of|to|in|for|with|by|from|at|the|and|or)\s+\1\b", s, re.I):
        return True
    # Catch missing article / broken infinitive fragments like "for the effective adapting"
    if re.search(r"\bfor the effective [a-z]+ing\b", s, re.I):
        return True
    return False


_CITE_YEAR_RE = re.compile(r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?\)|\[\d+\]")
_STAT_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?%")


def _has_fabricated_citations(orig: str, cand: str) -> bool:
    """Reject candidates that invent citations like (Doe, 2023) or [1] absent from source."""
    orig_markers = set(_CITE_YEAR_RE.findall(orig or ""))
    cand_markers = set(_CITE_YEAR_RE.findall(cand or ""))
    return bool(cand_markers - orig_markers)


def _missing_stats_count(orig: str, cand: str) -> int:
    """Count exact percentages present in source that went missing in candidate."""
    return len(set(_STAT_PCT_RE.findall(orig or "")) - set(_STAT_PCT_RE.findall(cand or "")))


def _extract_json_obj(raw: str) -> Dict[str, Any]:
    s = _strip_code_fences(raw)
    m = re.search(r"\{.*\}", s, re.S)
    if not m:
        return {}
    blob = m.group(0)
    try:
        parsed = json.loads(blob)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        # Recover common trailing-comma LLM JSON defects without altering semantics
        cleaned = re.sub(r",\s*([}\]])", r"\1", blob)
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}


def _extract_banned_bigrams(masked_text: str, limit: int = 20) -> List[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", masked_text or "") if not w.lower().startswith("aid_token")]
    seen: List[str] = []
    for i in range(len(words) - 1):
        bg = f"{words[i]} {words[i + 1]}"
        if bg not in seen:
            seen.append(bg)
            if len(seen) >= limit:
                break
    return seen


def _normalize_item_grid(raw_grid: Any, target_para_count: int) -> List[List[Dict[str, Any]]]:
    """Normalize LLM-returned item grids (e.g. accidental per-sentence sublists) to match paragraphs."""
    if not isinstance(raw_grid, list) or not raw_grid:
        return []
    if all(isinstance(it, dict) for it in raw_grid):
        norm = [raw_grid]
    else:
        norm = [[it for it in sub if isinstance(it, dict)] for sub in raw_grid if isinstance(sub, list)]
        norm = [row for row in norm if row]
    if not norm:
        return []
    if target_para_count == 1 and len(norm) > 1:
        norm = [[it for row in norm for it in row]]
    return norm


def _dedup_and_render_grid(grid_items: List[List[Dict[str, Any]]]) -> List[List[str]]:
    """Render template items while enforcing distinct templates per chunk whenever possible."""
    out: List[List[str]] = []
    for row in grid_items:
        sents: List[str] = []
        for it in row:
            s = _render_template(it)
            if s:
                sents.append(s)
        if sents:
            out.append(sents)
    return out


def _distill_propositions(
    client: Any,
    masked_text: str,
) -> Optional[List[List[str]]]:
    """Distill paragraphs into crisp everyday factual notes preserving __AID_TOKEN_x__."""
    sys_p = (
        "Distill EACH sentence in each paragraph into concise 6-12 word plain everyday factual notes. "
        "Keep EVERY __AID_TOKEN_x__ and number verbatim. "
        "Replace essay jargon with ordinary concrete words (e.g. 'healthcare delivery'->'health care', "
        "'clinical datasets'->'patient records', 'interpretation times'->'reading time', "
        "'technological landscape'->'tech sector', 'market performance'->'business revenue', "
        "'operational efficiency'->'work output', 'workforce adaptation'->'worker training', "
        "'validation frameworks'->'safety testing', 'fiscal challenges'->'budget gaps'). "
        'JSON ONLY: {"paras": [[note_str, ...], ...]}'
    )
    try:
        raw = client.complete(sys_p, masked_text, temperature=0.15)
        data = _extract_json_obj(raw)
        paras = data.get("paras")
        if isinstance(paras, list) and paras and all(isinstance(p, list) for p in paras):
            cleaned = [[str(b).strip() for b in p if str(b).strip()] for p in paras]
            if any(cleaned):
                return cleaned
    except Exception as exc:
        logger.debug("Kiwix v3 proposition distill JSON fallback: %s", exc)
    return None


def _generate_human_frame_grids(
    client: Any,
    paras_bullets: List[List[str]],
    masked_text: str,
    exclude_templates: Optional[List[str]] = None,
) -> Tuple[List[List[str]], List[List[str]]]:
    """Generate primary (H1) and backup (H2) slot-mapped grids using verified pre-AI templates."""
    avail_items = [
        (k, v) for k, v in VERIFIED_HUMAN_TEMPLATES.items()
        if not exclude_templates or k not in exclude_templates
    ] or list(VERIFIED_HUMAN_TEMPLATES.items())
    tmpl_txt = "\n".join(f'  {k}: "{v}"' for k, v in avail_items)
    banned_2g = _extract_banned_bigrams(masked_text, limit=18)
    banned_rule = f"BANNED PHRASES (do NOT copy): {', '.join(banned_2g)}. " if banned_2g else ""
    sys_p = (
        "Map EVERY factual note in `paras` to `paragraphs` (one list of template objects per paragraph) "
        "and a shorter `backup_paragraphs` array using DIFFERENT template names.\n"
        "RULES:\n"
        "1. CRITICAL: Output the EXACT same number of objects in paragraphs[i] as notes in paras[i] (do NOT skip sentences), and use a DIFFERENT template per sentence across the ENTIRE text (NEVER use both H_ATTN_SG and H_ATTN_PL in the same candidate).\n"
        "2. Keep every {slot} crisp (2-4 everyday concrete words MAX; NEVER chain abstract nouns like 'workflow adoption validation implementation'). "
        + banned_rule
        + "ZERO buzzwords (" + ", ".join(AI_CLICHE_BANS[:10]) + ").\n"
        "3. Use H_PROMISE_PCT ONLY when keeping a % figure; preserve EVERY __AID_TOKEN_x__ in the exact sentence it came from, and NEVER invent citations.\n"
        "4. Match singular/plural grammar strictly.\n"
        'JSON ONLY: {"paragraphs": [[{"template": "H_...", "slots": {...}}, ...]], "backup_paragraphs": [[{"template": "H_...", "slots": {...}}, ...]]}'
    )
    try:
        raw = client.complete(
            sys_p,
            f"TEMPLATES:\n{tmpl_txt}\n\nPARAGRAPHS ({len(paras_bullets)}):\n{json.dumps(paras_bullets)}",
            temperature=0.55,
        )
        data = _extract_json_obj(raw)
        n_paras = max(1, len(paras_bullets))
        p_norm = _normalize_item_grid(data.get("paragraphs"), n_paras)
        b_norm = _normalize_item_grid(data.get("backup_paragraphs"), n_paras)
        return _dedup_and_render_grid(p_norm), _dedup_and_render_grid(b_norm)
    except Exception as exc:
        logger.debug("Kiwix v3 human-frame mapping skipped: %s", exc)
        return [], []


def _generate_empirical_stealth(
    client: Any,
    source_or_bullets: str,
    tone: str,
    custom_keywords: Optional[List[str]],
    readability: Optional[str],
    purpose: Optional[str],
    temperature: float = 0.92,
) -> str:
    """Empirical scholarly human register candidate (non-anchored, asymmetric burstiness)."""
    kw_note = f"Keep these keywords verbatim: {', '.join(custom_keywords)}. " if custom_keywords else ""
    reg_note = f"Target readability: {readability}. Purpose: {purpose}. " if (readability or purpose) else ""
    sys_p = (
        "Rewrite ONLY the supplied factual propositions into authentic empirical academic prose. "
        "STRICT RULES:\n"
        "1. NEVER invent or extrapolate unstated technical details (never add things like 'labeled images', 'weight matrices', or extra examples not in the input).\n"
        "2. Use concrete subjects, active verbs, and natural appositive definitions.\n"
        "3. Vary sentence length sharply (8-13w alongside 24-35w clauses). Zero LLM transitions (NEVER use Furthermore, Moreover, Consequently, Nevertheless, Ultimately, It is worth noting) and ZERO participial ', enabling/reducing/accelerating...' comma tails.\n"
        "4. Keep the EXACT number of paragraphs as the input—join sentences inside each paragraph cleanly with single spaces; NEVER insert blank lines between individual sentences.\n"
        "5. Preserve EVERY __AID_TOKEN_x__ placeholder verbatim.\n"
        f"{kw_note}{reg_note}"
        "Output plain prose paragraphs only (no markdown, no bullets, no headings)."
    )
    raw = _strip_code_fences(client.complete(sys_p, source_or_bullets, temperature=temperature))
    return raw


def _finalize_candidate(
    raw_text: str,
    orig_text: str,
    token_map: Dict[str, str],
    required_items: List[str],
) -> str:
    s = _strip_code_fences(raw_text)
    s = s.replace("—", ", ").replace("\u2011", "-")
    s = re.sub(r"^\s*#{1,6}\s+", "", s, flags=re.M)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s, _ = ContentPreserver.restore(s, token_map)
    if required_items:
        s, _, _ = recover_missing_citations(orig_text, s, required_items)
    # Restore missing "by" before restored percentages (e.g. "shorter reading times 34.2%" -> "shorter reading times by 34.2%")
    s = re.sub(
        r"\b(reducing|cutting|lowering|dropping|decreasing|shorter|faster|lower)\s+([A-Za-z][A-Za-z\s]{2,28}?)\s+(\d+(?:\.\d+)?%)",
        r"\1 \2 by \3",
        s,
        flags=re.I,
    )
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def _build_grid_text(grid: List[List[str]], target_para_count: Optional[int] = None) -> str:
    if target_para_count == 1:
        flat = [s for row in grid for s in row if s]
        return " ".join(flat)
    return "\n\n".join(" ".join(row) for row in grid if row)


def _split_paragraphs_and_sentences(text: str) -> List[List[str]]:
    paras = [p.strip() for p in re.split(r"\n{2,}", (text or "").strip()) if p.strip()]
    return [[s.strip() for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()] for p in paras]


def _extract_zerogpt_percent(rep: Optional[Dict[str, Any]]) -> Optional[float]:
    if not rep or rep.get("ok") is not True:
        return None
    val = rep.get("fake_percentage") if rep.get("fake_percentage") is not None else rep.get("ai_percentage")
    return float(val) if val is not None else None


def run_kiwix_v3_chunk(
    client: Any,
    chunk_text: str,
    *,
    tone: str = "academic",
    intensity: str = "balanced",
    stealth_tier: Optional[str] = None,
    readability: Optional[str] = None,
    purpose: Optional[str] = None,
    custom_keywords: Optional[List[str]] = None,
    legacy_fallback_fn: Optional[Callable[[], str]] = None,
    log: Optional[List[str]] = None,
    chunk_idx: int = 0,
    total_chunks: int = 1,
    progress_range: Tuple[int, int] = (18, 66),
) -> Dict[str, Any]:
    """
    Produce and rank multi-strategy candidates for a 1-2 paragraph chunk using
    local CPU surrogates + grammar/fabrication vetting.
    """
    p_lo, p_hi = progress_range
    p_span = max(8, p_hi - p_lo)
    c_prefix = f"Chunk {chunk_idx + 1}/{total_chunks} · " if total_chunks > 1 else ""

    tier_key = (stealth_tier or intensity or "balanced").lower().strip()
    cfg = TIER_BUDGETS.get(tier_key, TIER_BUDGETS["balanced"])

    masked, token_map = ContentPreserver.protect(chunk_text, custom_keywords=custom_keywords)
    req_items = _extract_required_items(chunk_text)

    src_para_count = len([p for p in re.split(r"\n{2,}", chunk_text.strip()) if p.strip()]) or 1

    emit_progress(
        p_lo,
        f"{c_prefix}Distilling core propositions",
        f"Locking {len(token_map)} protected tokens and extracting plain factual notes...",
        phase="distill",
        metrics={"protectedCount": len(token_map)},
    )

    # 1. Distill propositions cleanly
    bullets = _distill_propositions(client, masked)
    if bullets and src_para_count == 1 and len(bullets) > 1:
        bullets = [[b for sub in bullets for b in sub]]
    bullets_str = json.dumps(bullets) if bullets else masked

    emit_progress(
        p_lo + int(p_span * 0.28),
        f"{c_prefix}Synthesizing human discourse drafts",
        "Mapping pre-AI sentence structures & concrete empirical rewrites...",
        phase="draft",
    )

    # 2. Generate primary strategies sequentially to stay well within Groq TPM limits
    candidates: List[Dict[str, Any]] = []
    h1_grid: List[List[str]] = []
    h2_grid: List[List[str]] = []

    if bullets:
        try:
            h1_grid, h2_grid = _generate_human_frame_grids(client, bullets, masked)
            if h1_grid:
                candidates.append({"name": "human_frame_h1", "raw": _build_grid_text(h1_grid, src_para_count), "grid": h1_grid})
            if h2_grid:
                candidates.append({"name": "human_frame_h2", "raw": _build_grid_text(h2_grid, src_para_count), "grid": h2_grid})
        except Exception as exc:
            logger.debug("Kiwix v3 human_frame failed: %s", exc)

    try:
        emp_raw = _generate_empirical_stealth(
            client, bullets_str, tone, custom_keywords, readability, purpose, temperature=0.92
        )
        if emp_raw:
            candidates.append({"name": "empirical_stealth", "raw": emp_raw})
    except Exception as exc:
        logger.debug("Kiwix v3 empirical_stealth failed: %s", exc)

    if cfg["run_cross_family"] and len(candidates) < 2:
        try:
            blind_raw = _generate_empirical_stealth(
                client, masked, tone, custom_keywords, readability, purpose, temperature=1.02
            )
            if blind_raw:
                candidates.append({"name": "blind_cross", "raw": blind_raw})
        except Exception as exc:
            logger.debug("Kiwix v3 blind_cross failed: %s", exc)

    # Fallback if mocked/minimal client did not satisfy JSON formats
    if not candidates and legacy_fallback_fn is not None:
        fb = legacy_fallback_fn()
        if fb:
            candidates.append({"name": "legacy_kiwix", "raw": fb})

    backbone_lbl = (
        f"{getattr(client, 'last_provider', None)}: {getattr(client, 'last_model', None) or 'default'}"
        if getattr(client, "last_provider", None)
        else None
    )
    emit_progress(
        p_lo + int(p_span * 0.72),
        f"{c_prefix}Running local CPU detector audit",
        f"Evaluating {len(candidates)} candidate drafts on ONNX models & similarity guard...",
        phase="surrogate",
        metrics={"backbone": backbone_lbl} if backbone_lbl else None,
    )

    # 3. Restore tokens + verify grammar/fabrication/similarity + surrogate rank
    ens = get_stealth_surrogate()
    verified_cands: List[Dict[str, Any]] = []
    for c in candidates:
        fin = _finalize_candidate(c["raw"], chunk_text, token_map, req_items)
        if _has_fabricated_citations(chunk_text, fin) or _looks_ungrammatical(fin, chunk_text):
            if log is not None:
                log.append(f"rejected {c['name']} on fabrication/grammar gate")
            continue
        tells = scan_tells(fin)
        tell_count = len(tells.tells)
        verified_cands.append({
            "name": c["name"],
            "text": fin,
            "grid": c.get("grid"),
            "tell_count": tell_count,
        })

    if not verified_cands and legacy_fallback_fn is not None:
        fb = _finalize_candidate(legacy_fallback_fn(), chunk_text, token_map, req_items)
        verified_cands.append({"name": "legacy_fallback", "text": fb, "tell_count": 0})

    if not verified_cands:
        verified_cands.append({"name": "source_safe", "text": chunk_text, "tell_count": 0})

    # Batch ONNX surrogate evaluation (fast ~0.4s CPU)
    try:
        evs = ens.evaluate_batch(
            [c["text"] for c in verified_cands],
            reference_text=chunk_text,
            include_gpt2=False,
        )
    except Exception as exc:
        logger.debug("Stealth surrogate batch evaluation skipped: %s", exc)
        evs = [{"stealth_risk_percent": 50.0, "semantic_similarity": 0.85, "classifiers": {}} for _ in verified_cands]

    for c, ev in zip(verified_cands, evs):
        sim = float(ev.get("semantic_similarity") if ev.get("semantic_similarity") is not None else 0.85)
        risk = float(ev.get("stealth_risk_percent") if ev.get("stealth_risk_percent") is not None else 50.0)
        c["sim"] = sim
        c["risk"] = risk
        c["surrogate"] = ev
        sim_penalty = 65.0 if sim < cfg["min_sim"] else 0.0
        stat_penalty = _missing_stats_count(chunk_text, c["text"]) * 40.0
        # Prioritize verified human discourse frames when similarity and stats pass cleanly
        frame_bonus = -25.0 if (c["name"] == "human_frame_h1" and sim >= cfg["min_sim"] and stat_penalty == 0) else (
            -18.0 if (c["name"] == "human_frame_h2" and sim >= cfg["min_sim"] and stat_penalty == 0) else 0.0
        )
        c["rank_score"] = risk + (c["tell_count"] * 2.5) + sim_penalty + stat_penalty + frame_bonus

    verified_cands.sort(key=lambda c: c["rank_score"])
    top = verified_cands[0]
    if log is not None:
        log.append(f"kiwix-v3 picked {top['name']} (surr={top['risk']}%, sim={top['sim']:.2f})")
    emit_progress(
        p_hi,
        f"{c_prefix}Selected best local draft ({top['name']})",
        f"ONNX risk {top['risk']:.1f}% · Semantic similarity {round(top['sim'] * 100)}%",
        phase="surrogate",
        metrics={
            "surrogatePercent": round(float(top["risk"]), 1),
            "similarity": round(float(top["sim"]) * 100),
        },
    )

    return {
        "best": verified_cands[0],
        "ranked": verified_cands,
        "h1_grid": h1_grid,
        "h2_grid": h2_grid,
        "token_map": token_map,
        "req_items": req_items,
    }


def build_kiwix_candidate_versions(
    chunk_results: List[Dict[str, Any]],
    tested_versions: Optional[List[Dict[str, Any]]] = None,
    winning_text: str = "",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Assemble deduplicated candidate versions (from tested ZeroGPT loop candidates plus
    untested ranked multi-strategy chunk outputs) and mark the lowest-AI / best-ranked
    pick as `is_best_pick`.
    """
    versions: List[Dict[str, Any]] = []
    seen_norm = set()

    def _add(
        txt: str,
        strategy: str,
        ai_pct: Optional[float] = None,
        verified: bool = False,
        flagged_cnt: int = 0,
        zerogpt_rep: Optional[Dict[str, Any]] = None,
        surr_risk: Optional[float] = None,
        sim: Optional[float] = None,
    ) -> None:
        clean = (txt or "").strip()
        if not clean:
            return
        key = re.sub(r"\s+", " ", clean.lower())
        if key in seen_norm:
            return
        seen_norm.add(key)
        idx_num = len(versions) + 1
        versions.append({
            "id": idx_num,
            "label": f"Version {idx_num}",
            "strategy": strategy,
            "text": clean,
            "word_count": len(clean.split()),
            "ai_percent": ai_pct,
            "verified": verified,
            "flagged_count": flagged_cnt,
            "surrogate_risk_percent": surr_risk,
            "semantic_similarity": sim,
            "zerogpt": zerogpt_rep,
            "is_best_pick": False,
        })

    for tv in tested_versions or []:
        _add(
            tv.get("text", ""),
            strategy=str(tv.get("strategy") or "candidate"),
            ai_pct=tv.get("ai_percent"),
            verified=bool(tv.get("verified")),
            flagged_cnt=int(tv.get("flagged_count") or 0),
            zerogpt_rep=tv.get("zerogpt"),
            surr_risk=tv.get("surrogate_risk_percent"),
            sim=tv.get("semantic_similarity"),
        )

    if winning_text and re.sub(r"\s+", " ", winning_text.strip().lower()) not in seen_norm:
        _add(winning_text, strategy="selected_best")

    max_alts = max((len(cr.get("ranked") or []) for cr in chunk_results), default=0)
    for rank_idx in range(min(4, max_alts)):
        if len(versions) >= 5:
            break
        parts = []
        strats = []
        risks = []
        sims = []
        for cr in chunk_results:
            ranked = cr.get("ranked") or []
            if not ranked:
                continue
            pick = ranked[min(rank_idx, len(ranked) - 1)]
            parts.append(pick["text"])
            strats.append(pick.get("name", "variant"))
            if pick.get("risk") is not None:
                risks.append(float(pick["risk"]))
            if pick.get("sim") is not None:
                sims.append(float(pick["sim"]))
        if parts:
            _add(
                "\n\n".join(parts),
                strategy=strats[0] if len(set(strats)) == 1 else "hybrid_mix",
                surr_risk=round(sum(risks) / len(risks), 1) if risks else None,
                sim=round(sum(sims) / len(sims), 4) if sims else None,
            )

    if not versions:
        return [], 0

    def _sort_key(v: Dict[str, Any]) -> tuple:
        ai_val = float(v["ai_percent"]) if (v["verified"] and v["ai_percent"] is not None) else 999.0
        surr_val = float(v["surrogate_risk_percent"]) if v["surrogate_risk_percent"] is not None else 500.0
        match_win = 0 if (winning_text and v["text"] == winning_text.strip()) else 1
        return (ai_val, match_win, int(v["flagged_count"]), surr_val, -int(v["word_count"]))

    best_pos = min(range(len(versions)), key=lambda i: _sort_key(versions[i]))
    versions[best_pos]["is_best_pick"] = True
    return versions, best_pos


def run_zerogpt_closed_loop_v3(
    client: Any,
    orig_doc: str,
    chunk_results: List[Dict[str, Any]],
    zerogpt_fn: Callable[[str], Dict[str, Any]],
    *,
    target_ai_percent: float = 0.0,
    max_iterations: int = 10,
    wall_budget_s: float = 210.0,
    until_zero: bool = False,
    out_versions: Optional[List[Dict[str, Any]]] = None,
    custom_keywords: Optional[List[str]] = None,
    start_ts: float,
) -> Tuple[str, Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Auto-test against live ZeroGPT in a bounded closed loop:
      - Iteration 0: Score surrogate winner.
      - Cross-strategy pass: Test highest alternate strategy if AI% > target.
      - Targeted Sentence-Level Surgery: Swap ONLY flagged sentences using alternate
        chunk strategies/frames while holding already-passing human sentences fixed.
    """
    iter_log: List[Dict[str, Any]] = []

    def _build_from(
        base_chunks: List[str],
        overrides: Optional[Dict[Tuple[int, int, int], str]] = None,
    ) -> Tuple[str, List[str]]:
        if not overrides:
            return "\n\n".join(base_chunks), list(base_chunks)
        new_chunks: List[str] = []
        for ci, chunk_txt in enumerate(base_chunks):
            p_sents = _split_paragraphs_and_sentences(chunk_txt)
            for pi in range(len(p_sents)):
                for si in range(len(p_sents[pi])):
                    if (ci, pi, si) in overrides:
                        p_sents[pi][si] = overrides[(ci, pi, si)]
            new_chunks.append("\n\n".join(" ".join(row) for row in p_sents if row))
        return "\n\n".join(new_chunks), new_chunks

    def _call_zg(doc_txt: str) -> Dict[str, Any]:
        for attempt in range(2):
            try:
                rep = zerogpt_fn(doc_txt)
            except Exception as exc:
                rep = {
                    "ok": False, "fake_percentage": None, "ai_percentage": None,
                    "feedback": "Detector unreachable", "error": str(exc), "flagged_sentences": [],
                }
            if rep and rep.get("ok") is True:
                rep["checked_at"] = int(time.time())
                return rep
            err_l = str((rep or {}).get("error") or "").lower()
            if attempt == 0 and ("timeout" in err_l or "429" in err_l):
                time.sleep(2.0)
                continue
            if rep is not None:
                rep["checked_at"] = int(time.time())
            return rep or {"ok": False, "flagged_sentences": []}
        return {"ok": False, "flagged_sentences": []}

    active_idxs = [0] * len(chunk_results)
    working_chunks = [cr["ranked"][0]["text"] for cr in chunk_results]
    best_text, working_chunks = _build_from(working_chunks)
    seen_texts = {best_text}
    tested_records: List[Dict[str, Any]] = []

    def _avg_surr(chunks_idxs: Optional[List[int]] = None) -> Tuple[Optional[float], Optional[float]]:
        idxs_to_use = chunks_idxs if chunks_idxs is not None else active_idxs
        risks, sims = [], []
        for ci, cr in enumerate(chunk_results):
            rk = cr["ranked"][min(idxs_to_use[ci], len(cr["ranked"]) - 1)]
            if rk.get("risk") is not None:
                risks.append(float(rk["risk"]))
            if rk.get("sim") is not None:
                sims.append(float(rk["sim"]))
        return (round(sum(risks) / len(risks), 1) if risks else None, round(sum(sims) / len(sims), 4) if sims else None)

    emit_progress(
        72,
        "Auto-testing candidate on live ZeroGPT",
        "Submitting top-ranked draft to ZeroGPT API...",
        phase="zerogpt",
    )
    best_report = _call_zg(best_text)

    best_score = _extract_zerogpt_percent(best_report)
    fl_cnt_0 = len((best_report or {}).get("flagged_sentences") or [])
    s0_risk, s0_sim = _avg_surr(active_idxs)
    tested_records.append({
        "strategy": chunk_results[0]["best"]["name"] if chunk_results else "initial",
        "text": best_text,
        "ai_percent": best_score,
        "verified": bool(best_report and best_report.get("ok") is True and best_score is not None),
        "flagged_count": fl_cnt_0,
        "zerogpt": best_report,
        "surrogate_risk_percent": s0_risk,
        "semantic_similarity": s0_sim,
    })
    emit_progress(
        77,
        f"ZeroGPT Pass 1: {best_score}% AI" if best_score is not None else "ZeroGPT Pass 1: Unverified",
        f"{fl_cnt_0} flagged sentences · Target ≤ {0.0 if until_zero else target_ai_percent}%",
        phase="zerogpt",
        metrics={"zerogptPercent": best_score, "flaggedCount": fl_cnt_0},
    )
    iter_log.append({
        "iteration": 0,
        "phase": "initial_surrogate_pick",
        "strategy": chunk_results[0]["best"]["name"] if chunk_results else "none",
        "ai_percent": best_score,
        "verified": bool(best_report and best_report.get("ok") is True and best_score is not None),
        "flagged_count": fl_cnt_0,
        "feedback": (best_report or {}).get("feedback", ""),
        "error": (best_report or {}).get("error"),
    })

    eff_target = 0.0 if until_zero else float(target_ai_percent)
    if best_score is None or best_score <= eff_target or (max_iterations <= 0 and not until_zero) or is_job_cancelled():
        if out_versions is not None:
            built, _ = build_kiwix_candidate_versions(chunk_results, tested_records, best_text)
            out_versions[:] = built
        return best_text, best_report, iter_log

    ens = get_stealth_surrogate()
    rounds_left = 50 if until_zero else min(15, max(0, int(max_iterations)))
    round_num = 0
    consecutive_zg_errors = 0

    def _within_budget() -> bool:
        return True if until_zero else ((time.monotonic() - start_ts) < (wall_budget_s - 6.0))

    # Round 1: Try switching chunks to next ranked orthogonal strategy if not yet tested
    if rounds_left > 0 and _within_budget() and not is_job_cancelled():
        alt_idxs = [1 if len(cr["ranked"]) > 1 else 0 for cr in chunk_results]
        alt_chunks = [cr["ranked"][min(alt_idxs[ci], len(cr["ranked"]) - 1)]["text"] for ci, cr in enumerate(chunk_results)]
        cand_text, _ = _build_from(alt_chunks)
        if alt_idxs != active_idxs and cand_text not in seen_texts:
            round_num += 1
            seen_texts.add(cand_text)
            emit_progress(
                80,
                f"Probing alternate framing on ZeroGPT (Pass {round_num}{' · Until 0%' if until_zero else f'/{rounds_left}'})",
                "Testing alternate candidate version against live detector...",
                phase="zerogpt",
            )
            time.sleep(1.3)
            cand_rep = _call_zg(cand_text)
            cand_score = _extract_zerogpt_percent(cand_rep)
            accepted = cand_score is not None and cand_score < best_score
            fl_cnt_1 = len((cand_rep or {}).get("flagged_sentences") or [])
            s1_risk, s1_sim = _avg_surr(alt_idxs)
            tested_records.append({
                "strategy": chunk_results[0]["ranked"][min(alt_idxs[0], len(chunk_results[0]["ranked"]) - 1)]["name"] if chunk_results else "alt_strategy",
                "text": cand_text,
                "ai_percent": cand_score,
                "verified": cand_score is not None,
                "flagged_count": fl_cnt_1,
                "zerogpt": cand_rep,
                "surrogate_risk_percent": s1_risk,
                "semantic_similarity": s1_sim,
            })
            emit_progress(
                84,
                f"ZeroGPT Pass {round_num + 1}: {cand_score}% AI" if cand_score is not None else "ZeroGPT probe unverified",
                f"{'Accepted improvement' if accepted else 'Kept prior best'} ({fl_cnt_1} flagged)",
                phase="zerogpt",
                metrics={"zerogptPercent": best_score if not accepted else cand_score, "flaggedCount": fl_cnt_1 if accepted else fl_cnt_0},
            )
            iter_log.append({
                "iteration": round_num,
                "phase": "cross_strategy_probe",
                "ai_percent": cand_score,
                "verified": cand_score is not None,
                "flagged_count": fl_cnt_1,
                "accepted": accepted,
                "error": (cand_rep or {}).get("error"),
            })
            if accepted:
                best_text, best_report, best_score = cand_text, cand_rep, cand_score
                active_idxs = alt_idxs
                working_chunks = alt_chunks
            if best_score <= eff_target:
                if out_versions is not None:
                    built, _ = build_kiwix_candidate_versions(chunk_results, tested_records, best_text)
                    out_versions[:] = built
                return best_text, best_report, iter_log

    def _is_flagged_sent(sent: str, fl_set: set[str]) -> bool:
        sl = sent.strip().lower()
        if not sl:
            return False
        for f in fl_set:
            fl = f.strip().lower()
            if not fl:
                continue
            if sl == fl or (len(sl) >= 20 and sl[:32] in fl) or (len(fl) >= 16 and fl[:28] in sl):
                return True
        return False

    # Round 2+: Reiterate targeted sentence surgery on ONLY ZeroGPT-flagged sentences until target (or 0% in until_zero)
    while (
        round_num < rounds_left
        and best_score > eff_target
        and _within_budget()
        and not is_job_cancelled()
    ):
        round_num += 1
        flagged = {s.strip() for s in ((best_report or {}).get("flagged_sentences") or []) if isinstance(s, str) and len(s.strip()) > 8}
        if not flagged and not until_zero:
            break

        overrides: Dict[Tuple[int, int, int], str] = {}
        # First try unused grid swaps on early rounds
        if round_num <= 3:
            for alt_offset in (2, 1, 3, 0):
                trial_ovr: Dict[Tuple[int, int, int], str] = {}
                for ci, cr in enumerate(chunk_results):
                    cur_grid = _split_paragraphs_and_sentences(working_chunks[ci])
                    if alt_offset < len(cr["ranked"]):
                        ag = _split_paragraphs_and_sentences(cr["ranked"][alt_offset]["text"])
                        for pi, prow in enumerate(cur_grid):
                            for si, sent in enumerate(prow):
                                is_fl = _is_flagged_sent(sent, flagged) if flagged else True
                                if is_fl and pi < len(ag) and si < len(ag[pi]) and ag[pi][si] != sent:
                                    trial_ovr[(ci, pi, si)] = ag[pi][si]
                if trial_ovr and _build_from(working_chunks, overrides=trial_ovr)[0] not in seen_texts:
                    overrides = trial_ovr
                    break

        # Strategy rotation on ONLY flagged sentences: alternate pre-AI frame mapping (even rounds) vs crisp SVO breakdown (odd rounds)
        if not overrides:
            flagged_items: List[Tuple[int, int, int, str]] = []
            all_items: List[Tuple[int, int, int, str]] = []
            for ci, _cr in enumerate(chunk_results):
                cur_grid = _split_paragraphs_and_sentences(working_chunks[ci])
                for pi, prow in enumerate(cur_grid):
                    for si, sent in enumerate(prow):
                        all_items.append((ci, pi, si, sent))
                        if flagged and _is_flagged_sent(sent, flagged):
                            flagged_items.append((ci, pi, si, sent))
            if not flagged_items and until_zero:
                flagged_items = all_items[:4]
            elif not flagged_items and best_score > eff_target:
                flagged_items = all_items[:4]
            if flagged_items:
                batch = flagged_items[:6]
                snip_text = "\n".join(item[3] for item in batch)
                snip_masked, snip_tmap = ContentPreserver.protect(snip_text, custom_keywords=custom_keywords)
                req_snip = _extract_required_items(orig_doc)
                if round_num % 2 == 0:
                    try:
                        b_notes = _distill_propositions(client, snip_masked)
                        if b_notes:
                            flat_notes = [[n for sub in b_notes for n in sub]]
                            fg1, _fg2 = _generate_human_frame_grids(client, flat_notes, snip_masked)
                            flat_rendered = [s for row in fg1 for s in row if s]
                            for idx_b, (ci, pi, si, orig_s) in enumerate(batch):
                                if idx_b >= len(flat_rendered):
                                    break
                                cand_s = _finalize_candidate(flat_rendered[idx_b], orig_s, snip_tmap, req_snip)
                                if (
                                    cand_s
                                    and cand_s != orig_s
                                    and not _has_fabricated_citations(orig_doc, cand_s)
                                    and not _looks_ungrammatical(cand_s, orig_s)
                                    and _missing_stats_count(orig_s, cand_s) == 0
                                ):
                                    overrides[(ci, pi, si)] = cand_s
                    except Exception:
                        pass

                if not overrides:
                    try:
                        style_dir = (
                            "Rewrite EACH numbered sentence into 1-2 short, plain, concrete SVO sentences (8-14 words each). "
                            if round_num % 3 == 1
                            else "Rewrite EACH numbered line in brisk 2016 everyday scholarly English on a totally different grammatical opening. "
                        )
                        rew = client.complete(
                            style_dir
                            + "Keep exact facts, every __AID_TOKEN_x__ verbatim, exact same numbered lines (1 line per input item), "
                            "ZERO AI buzzwords or participial comma tails, and ZERO shared 2-grams with input.",
                            "\n".join(f"{idx+1}. {ln}" for idx, ln in enumerate(snip_masked.splitlines())),
                            temperature=min(1.12, 0.85 + 0.05 * round_num),
                        )
                        rew_lines = [
                            re.sub(r"^\s*\d+\.\s*", "", ln.strip())
                            for ln in _strip_code_fences(rew).splitlines()
                            if ln.strip()
                        ]
                        if len(rew_lines) < len(batch):
                            rew_lines = [s.strip() for s in re.split(r"(?<=[.!?])\s+", _strip_code_fences(rew)) if s.strip()]
                        for idx_b, (ci, pi, si, orig_s) in enumerate(batch):
                            if idx_b >= len(rew_lines):
                                break
                            cand_s = _finalize_candidate(rew_lines[idx_b], orig_s, snip_tmap, req_snip)
                            if (
                                cand_s
                                and cand_s != orig_s
                                and not _has_fabricated_citations(orig_doc, cand_s)
                                and not _looks_ungrammatical(cand_s, orig_s)
                                and _missing_stats_count(orig_s, cand_s) == 0
                            ):
                                overrides[(ci, pi, si)] = cand_s
                    except Exception:
                        pass

        if not overrides:
            continue

        cand_text, cand_chunks = _build_from(working_chunks, overrides=overrides)
        if cand_text in seen_texts:
            continue
        seen_texts.add(cand_text)
        pct_prog = min(94, 78 + int((16 * round_num) / max(1, rounds_left)))
        pass_label = f"Pass {round_num} (Until 0%)" if until_zero else f"Pass {round_num}/{rounds_left}"
        emit_progress(
            pct_prog,
            f"Targeted surgery on {len(overrides)} flagged sentences ({pass_label})",
            f"Reiterating toward {eff_target}% AI · Locking safe sentences (best {best_score}%)",
            phase="zerogpt",
        )
        try:
            sim_val = float(ens.compute_similarities(orig_doc, [cand_text])[0])
            sim_ok = sim_val >= (0.64 if until_zero else 0.68)
        except Exception:
            sim_val = None
            sim_ok = True
        if not sim_ok or _has_fabricated_citations(orig_doc, cand_text):
            continue

        time.sleep(1.3)
        cand_rep = _call_zg(cand_text)
        cand_score = _extract_zerogpt_percent(cand_rep)
        fl_cnt_r = len((cand_rep or {}).get("flagged_sentences") or [])
        if cand_score is None:
            consecutive_zg_errors += 1
            iter_log.append({
                "iteration": round_num,
                "phase": "targeted_sentence_surgery",
                "ai_percent": None,
                "verified": False,
                "flagged_count": 0,
                "accepted": False,
                "error": (cand_rep or {}).get("error"),
            })
            if consecutive_zg_errors >= (4 if until_zero else 2):
                break
            time.sleep(2.5)
            continue
        consecutive_zg_errors = 0

        accepted = cand_score < best_score
        tested_records.append({
            "strategy": f"surgery_pass_{round_num}",
            "text": cand_text,
            "ai_percent": cand_score,
            "verified": True,
            "flagged_count": fl_cnt_r,
            "zerogpt": cand_rep,
            "semantic_similarity": round(sim_val, 4) if sim_val is not None else None,
        })
        emit_progress(
            min(95, pct_prog + 1),
            f"ZeroGPT Pass {round_num}: {cand_score}% AI",
            f"{'Improved & accepted' if accepted else 'No improvement over'} ({best_score}% best · {fl_cnt_r} flagged)",
            phase="zerogpt",
            metrics={"zerogptPercent": cand_score if accepted else best_score, "flaggedCount": fl_cnt_r},
        )

        iter_log.append({
            "iteration": round_num,
            "phase": "targeted_sentence_surgery",
            "ai_percent": cand_score,
            "verified": True,
            "flagged_count": fl_cnt_r,
            "accepted": accepted,
        })
        if accepted:
            best_text, best_report, best_score = cand_text, cand_rep, cand_score
            working_chunks = cand_chunks
            if best_score <= eff_target:
                break

    if out_versions is not None:
        built, _ = build_kiwix_candidate_versions(chunk_results, tested_records, best_text)
        out_versions[:] = built

    return best_text, best_report, iter_log
