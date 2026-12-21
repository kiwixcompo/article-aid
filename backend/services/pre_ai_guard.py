"""
services/pre_ai_guard.py — Pre-2016 Academic Voice Aligner & Background ZeroGPT Guard.

Runs automatically at the point of writing/revising manuscript sections (regardless of
which LLM model drafted the initial text):
  1. Applies deterministic hygiene (strips markdown fences/headings, normalizes
     non-breaking hyphens and em dashes) without dropping citations or stats.
  2. Verifies against live ZeroGPT (`check_zerogpt`), honoring the `ok=False` ->
     "unverified" contract (never fakes 0% AI when detector is unavailable).
  3. When AI probability > target_ai_percent (default 0.0%):
     - Locks citations/statistics via `ContentPreserver` inventory + citation recovery.
     - Pass 1: Converts prose to verified pre-2016 human academic voice (modeled
       against peer-reviewed 2005-2016 articles & verified 0%-AI academic exemplars).
     - Pass 2: Programmatic sentence-level ZeroGPT surgery — locks all unflagged
       sentences verbatim in Python and iterates ONLY over flagged sentences, keeping
       strict improvements down to 0.0% AI.
     - Pass 3 (optional safety net): If still >15% AI and HF `jialinyyzz` Space is
       within quota, attempts one alignment pass with missing-citation recovery,
       keeping only strict score reductions.
  4. Tracks async background verification jobs per section so non-blocking UI
     writes can run `verify_in_background=True` seamlessly.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.content_preserver import ContentPreserver
from services.table_utils import protect_markdown_tables, repair_markdown_tables, restore_and_repair_tables
from services.zerogpt_service import check_zerogpt

logger = logging.getLogger(__name__)

# In-memory background status registry keyed by section_id (thread-safe)
_STATUS_LOCK = threading.Lock()
_BACKGROUND_STATUS: Dict[int, Dict[str, Any]] = {}

# Verified clean human exemplars anchored from 2008-2018 science/tech papers (high burstiness, exact specs, zero errors)
PRE_2016_VERIFIED_EXEMPLARS = """Example 1 (Biomedical Engineering — Yalcinkaya et al., 2013):
"Advances in signal processing have enabled diagnostic medical instruments that detect hazardous cardiac arrhythmias before clinical onset. Although numerical solvers have replaced physical phantoms in routine screening, benchtop electrical analogues remain indispensable for verifying the control stability and fault tolerance of implanted pacemakers (Yalcinkaya et al., 2013). We tested three operating loads. Under a 500 ohm load, ripple voltage remained below 12 mV across a 40 Hz bandwidth."

Example 2 (Experimental Design & Remote Sensing — Camacho et al., 2016):
"Selecting an appropriate experimental model requires balancing data volume against physiological relevance under field conditions. In many semi-arid basins, crop yields drop sharply when root-zone soil moisture falls below threshold capacity during the flowering weeks, which accounts for most seasonal production losses. Monitoring basin-scale soil water changes for irrigation management requires satellite microwave sensors capable of frequent spatial coverage across the region of interest (Owe et al., 2008). Water stored inside a dense vegetation canopy attenuates the incoming microwave signal, introducing a calibration bias that must be corrected using land surface temperature (Jackson et al., 2012)."

Example 3 (Systems, Simulation & Hardware — Pravdin et al., 2015; Chebbi et al., 2016):
"Head-mounted display units carrying optical cameras, inertial sensors, and micro-OLED panels are widely deployed to field engineers and clinical staff for spatial overlay tasks. Initial investigations focused on isolating spatial telemetry inside a single device (Lebeck & Kohno, 2018). Those studies prevented direct eavesdropping through a device-centered sandbox, yet they did not examine multi-unit interference in shared workspaces. We evaluated solver scaling on a 915,000-vertex electrical grid at 0.5 mm resolution with a 0.005 ms time step on six Xeon E5-2620 v2 cores. Electrical execution achieved a 4x speedup, whereas coupled electromechanical execution dropped to 2x because mass-spring convergence required additional iterations (Pravdin et al., 2015)." """

PRE_2016_CONVERSION_SYSTEM = f"""You are a ghost-drafter revising an academic/technical passage so it reads like authentic human Science & Technology scholarship (2000s-2010s style) with ZERO misspellings, ZERO broken syntax, and ZERO contradictions.

VERIFIED HUMAN EXEMPLARS (IMITATE ONLY THIS CLEAN CADENCE AND SPECIFICITY — NEVER COPY EXEMPLAR FACTS):
{PRE_2016_VERIFIED_EXEMPLARS}

CLEAN HUMAN CADENCE & SPECIFICITY RULES:
- ZERO ERRORS: Use clean standard academic grammar, exact spelling, proper articles/prepositions, and 100% factual/numeric consistency. NEVER inject typos, missing articles, awkward ESL errors, or contradictions.
- ERRATIC BURSTINESS: Mix terse 1-2 sentence paragraphs with dense 5-7 sentence analytical paragraphs. Inside paragraphs, oscillate sharply between blunt 6-11 word declarative statements and 32-52 word multi-clause sentences with subordinate qualifiers. Never write 4+ consecutive sentences of similar length.
- VARIED OPENERS & DIRECT STANCE: Rotate openings across experimental conditions, numeric bounds, author attributions, passive mechanisms, and direct "we/our" actions. State supported claims decisively without hedging every sentence; tie caveats to concrete mechanisms.
- CONCRETE ANCHORS: Every paragraph must retain concrete specifics (numbers with SI units such as 0.5 mm / 900 ms / 60%, named instruments/algorithms, author citations, or failure reasons).
- SCIENCE & TECH BOUNDARY LOCK: Preserve all SI units, hyperparameters, complexity bounds, p-values, confidence intervals, equations, and IMRAD section boundaries verbatim (never inject citations into an Abstract or Discussion speculation into Results).
- FORBIDDEN LLM TELLS: delve, tapestry, landscape (figurative), realm, pivotal, crucial, paramount, robust, leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "in today's fast-paced world", "it is worth noting", "it is important to note that", "plays a vital/crucial/pivotal role", "a testament to", "shed light on", "navigate the complexities", "paves the way", "in the ever-evolving", "comprehensive overview", participial summary tails (", highlighting...", ", underscoring...", ", demonstrating..."), stock paragraph openers ("Moreover,", "Additionally,", "In conclusion,"), rule-of-three triplets as a habit, "not only... but also", "X, not Y" slogans, rhetorical questions, em dashes, bold/italic emphasis in prose, or paragraph-ending morals.
- CITATION PRESERVATION: Maintain the exact citation style already in the passage (e.g., `(Author, Year)` or `Author (Year)` — NEVER switch author-year citations to bracketed `[1]` style). Preserve EVERY citation, number, percentage, p-value, and technical fact verbatim.
- Output ONLY clean body paragraphs separated by blank lines. No headings, no markdown, no preamble."""

PRE_2016_SURGICAL_SYSTEM = f"""Revise ONLY the numbered flagged sentences so they read like clean, authentic Science & Technology human prose (2000s-2010s cadence) with ZERO typos or broken grammar:

VERIFIED HUMAN EXEMPLARS:
{PRE_2016_VERIFIED_EXEMPLARS}

RULES:
- Maintain clean academic grammar and exact spelling (never inject misspellings or broken syntax).
- Create sharp sentence-length contrast (mix blunt 6-11 word technical claims with 32-48 word multi-clause sentences; vary sentence openers; break rule-of-three lists, participial tails, and "not only... but also" / "X, not Y" phrasing).
- Use plain field-standard verbs, direct assertions, and concrete technical specifics rather than vague abstractions.
- STRICTLY FORBIDDEN: delve, tapestry, landscape, realm, pivotal, paramount, leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, "it is worth/important to note", "plays a pivotal role", "a testament to", em dashes, participial ", creating..."/", underscoring..."/", highlighting..." tails.
- Keep the existing citation style intact (do NOT change `(Author, Year)` to `[1]`) and keep EVERY citation, number, and unit verbatim.
- Return ONLY the numbered list `1. ...` matching the input numbering with no commentary."""


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="ignore")).hexdigest()[:16]


def set_background_status(section_id: int, data: Dict[str, Any]) -> None:
    with _STATUS_LOCK:
        prev = _BACKGROUND_STATUS.get(section_id, {})
        _BACKGROUND_STATUS[section_id] = {
            **prev,
            **data,
            "section_id": section_id,
            "updated_at": int(time.time()),
        }


def get_background_status(section_id: int) -> Dict[str, Any]:
    with _STATUS_LOCK:
        entry = _BACKGROUND_STATUS.get(section_id)
        if not entry:
            return {
                "section_id": section_id,
                "status": "idle",
                "refined": False,
                "zerogpt": None,
                "updated_at": None,
            }
        return dict(entry)


def _clean_generated_prose(text: str) -> str:
    """Clean markdown wrappers, LLM preambles, trailing assumption notes, and non-standard spaces/dashes."""
    if not text:
        return ""
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    s = re.sub(
        r"^(?:(?:Here|Below|The\s+following)\s+(?:is|are)\s+[^:\n]*|Here\s+is|Below\s+is|The\s+following\s+is|Revised\s+section|Rewritten\s+section|Output)\s*:[^\n]*\n+",
        "",
        s,
        flags=re.IGNORECASE,
    )
    # Strip stray markdown headings (# Intro) or bold markers if model emitted them
    s = re.sub(r"^#{1,6}\s+[^\n]*\n+", "", s, flags=re.MULTILINE)
    # Strip leading standalone or inline section headers (e.g. "1. Introduction  " or "II. Methodology\n")
    s = re.sub(
        r"^(?:(?:\d+(?:\.\d+)?|[IVX]+)\.\s+|Section\s+\d+\s*:\s*)?(?:Abstract|Introduction|Related Work|Literature Review|Methods?|Methodology|Results(?:\s+and\s+(?:Analysis|Discussion))?|Discussion|Conclusion(?:\s+and\s+Future\s+Work)?|Acknowledgments?)\s*[:.]?\s*(?:\n+|\s{2,})",
        "",
        s,
        count=1,
        flags=re.IGNORECASE,
    )
    # Strip trailing Ghost-Drafter meta line if emitted inside section prose
    s = re.sub(r"\n+ASSUMPTIONS/PLACEHOLDERS\s*:[^\n]*\s*$", "", s, flags=re.IGNORECASE)
    s = s.replace("**", "")
    # Flatten non-breaking spaces, non-breaking hyphens, and em dashes to standard punctuation
    s = s.replace("\u202f", " ").replace("\u00a0", " ")
    s = s.replace("\u2011", "-").replace("\u2014", ", ").replace(" , ", ", ")
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


_AI_VOCAB_SUBS: Tuple[Tuple[str, str], ...] = (
    (r"\bdelves?\s+into\b", "examines"),
    (r"\bdelving\s+into\b", "examining"),
    (r"\bdelve\b", "examine"),
    (r"\butilizes\b", "uses"),
    (r"\butilize\b", "use"),
    (r"\butilizing\b", "using"),
    (r"\butilization\b", "use"),
    (r"\bleverages\b", "uses"),
    (r"\bleverage\b", "use"),
    (r"\bleveraging\b", "using"),
    (r"\bpivotal\b", "central"),
    (r"\bparamount\b", "essential"),
    (r"\bseamlessly\b", "directly"),
    (r"\bseamless\b", "direct"),
    (r"\bmultifaceted\b", "multi-part"),
    (r"\bmyriad\b", "numerous"),
    (r"\bunderscores\b", "highlights"),
    (r"\bunderscore\b", "highlight"),
    (r"\bunderscoring\b", "highlighting"),
    (r"\bshowcases\b", "presents"),
    (r"\bshowcase\b", "present"),
    (r"\bshowcasing\b", "presenting"),
    (r"\bcutting-edge\b", "modern"),
    (r"\bgame-changing\b", "substantial"),
    (r"\btapestry of\b", "set of"),
    (r"\bfoster(?:s|ed|ing)?\b", "support"),
    (r"\bharness(?:es|ed|ing)?\b", "apply"),
)

_FILLER_OPENERS_RE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:It is (?:worth|important) to note that|Notably,|Importantly,|In today's fast-paced world,|In summary,|In conclusion,)\s+([a-zA-Z])",
    re.MULTILINE,
)

_PARA_STOCK_TRANSITION_RE = re.compile(
    r"^(Moreover|Furthermore|Additionally|Consequently),\s+([a-zA-Z])"
)


def _match_case(src: str, repl: str) -> str:
    if src and src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl


def sanitize_ai_tells(text: str) -> str:
    """
    Deterministically scrub overt LLM lexical tells and repetitive stock paragraph openers
    without injecting misspellings, broken syntax, or touching citations/tables/URLs.
    """
    if not text or not text.strip():
        return text

    protected, token_map = ContentPreserver.protect(text)

    # 1. Strip stock AI meta-fillers ("It is important to note that ...") and capitalize cleanly
    def _strip_opener(m: re.Match) -> str:
        return m.group(1).upper()

    out = _FILLER_OPENERS_RE.sub(_strip_opener, protected)

    # 2. Replace explicit AI buzzwords with plain academic equivalents
    for pattern, repl in _AI_VOCAB_SUBS:
        rx = re.compile(pattern, re.IGNORECASE)
        out = rx.sub(lambda m, r=repl: _match_case(m.group(0), r), out)

    # 3. Thin out stacked paragraph-initial stock transitions (keep at most 1 per section)
    paras = [p.strip() for p in re.split(r"\n\s*\n", out) if p.strip()]
    seen_stock_para = 0
    cleaned_paras: List[str] = []
    for p in paras:
        m = _PARA_STOCK_TRANSITION_RE.match(p)
        if m:
            seen_stock_para += 1
            if seen_stock_para > 1:
                p = m.group(2).upper() + p[m.end():]
        cleaned_paras.append(p)
    out = "\n\n".join(cleaned_paras)

    restored, _ = ContentPreserver.restore(out, token_map)
    return re.sub(r"[ \t]{2,}", " ", restored).strip()


def compute_human_cadence_audit(text: str) -> Dict[str, Any]:
    """
    Evaluate clean human academic burstiness and residual AI structural tells.
    """
    import statistics as _stats
    from services.kiwix.tells import scan as scan_tells

    paras = _split_paras_sents(text)
    flat_sents = [s for p in paras for s in p]
    sent_lens = [len(s.split()) for s in flat_sents if s.strip()]
    para_lens = [sum(len(s.split()) for s in p) for p in paras if p]

    sent_cv = 0.0
    if len(sent_lens) >= 2 and _stats.mean(sent_lens) > 0:
        sent_cv = round(_stats.pstdev(sent_lens) / _stats.mean(sent_lens), 3)

    para_cv = 0.0
    if len(para_lens) >= 2 and _stats.mean(para_lens) > 0:
        para_cv = round(_stats.pstdev(para_lens) / _stats.mean(para_lens), 3)

    max_uniform_run = 1
    cur_run = 1
    for i in range(1, len(sent_lens)):
        if abs(sent_lens[i] - sent_lens[i - 1]) <= 4:
            cur_run += 1
            max_uniform_run = max(max_uniform_run, cur_run)
        else:
            cur_run = 1

    tell_scan = scan_tells(text or "")
    tell_count = len(tell_scan.tells)
    needs_rewrite = (
        len(sent_lens) >= 4
        and (sent_cv < 0.24 or max_uniform_run >= 4 or tell_count >= 2 or len(tell_scan.low_variance_paragraphs) >= 1)
    )

    return {
        "sentence_count": len(sent_lens),
        "paragraph_count": len(para_lens),
        "sentence_cv": sent_cv,
        "paragraph_cv": para_cv,
        "max_uniform_run": max_uniform_run,
        "tell_count": tell_count,
        "low_variance_paragraphs": len(tell_scan.low_variance_paragraphs),
        "flagged_tell_sentences": tell_scan.flagged_sentences,
        "needs_onset_rewrite": needs_rewrite,
    }


def enforce_clean_human_onset(
    text: str,
    section_name: str = "",
    provider_name: str = "groq",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    allow_llm_rewrite: bool = False,
    generate_fn: Optional[Callable[[str, str, float, Optional[str]], str]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """
    Apply immediate onset humanization hygiene (clean prose, table repair, AI-tell scrub,
    and optional burstiness alignment when cadence is overly uniform) with ZERO errors.
    """
    from services.drafting_service import is_references_section

    if not text or not text.strip():
        return text, {"onset_sanitized": False, "onset_rewritten": False}
    if is_references_section(section_name):
        return text, {"onset_sanitized": False, "onset_rewritten": False}

    cleaned = repair_markdown_tables(_clean_generated_prose(text))
    sanitized = sanitize_ai_tells(cleaned)
    audit_before = compute_human_cadence_audit(sanitized)
    onset_sanitized = _norm(sanitized) != _norm(cleaned)

    result_text = sanitized
    onset_rewritten = False

    if allow_llm_rewrite and audit_before["needs_onset_rewrite"]:
        try:
            llm_call = generate_fn or _default_llm_generate_factory(provider_name, model, api_key)
            required_items = _extract_required_items(sanitized)
            masked, table_map = protect_markdown_tables(sanitized)
            cand_raw = llm_call(
                PRE_2016_CONVERSION_SYSTEM,
                (
                    f"Restructure this {section_name or 'academic'} section so its paragraph lengths and sentence lengths "
                    f"are strongly varied (mix blunt 6-11 word technical claims with 32-50 word multi-clause sentences), "
                    f"while maintaining clean grammar, exact spelling, and keeping EVERY citation, number, SI unit, and "
                    f"[[TABLE_BLOCK_...]] marker verbatim:\n\n{masked}"
                ),
                0.85,
                None,
            )
            cand = restore_and_repair_tables(sanitized, sanitize_ai_tells(_clean_generated_prose(cand_raw)), table_map)
            cand, _, _ = recover_missing_citations(sanitized, cand, required_items)
            if _should_accept_length(sanitized, cand):
                audit_after = compute_human_cadence_audit(cand)
                improved_cv = audit_after["sentence_cv"] > audit_before["sentence_cv"]
                fewer_tells = audit_after["tell_count"] < audit_before["tell_count"]
                if (improved_cv or fewer_tells) and audit_after["tell_count"] <= audit_before["tell_count"]:
                    result_text = cand
                    onset_rewritten = True
        except Exception as exc:
            logger.debug("Onset burstiness rewrite skipped: %s", exc)

    return result_text, {
        "onset_sanitized": onset_sanitized,
        "onset_rewritten": onset_rewritten,
        "cadence_audit": compute_human_cadence_audit(result_text),
    }


def _split_paras_sents(text: str) -> List[List[str]]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    return [
        [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(\u2018\u201c])", p) if s.strip()]
        for p in paras
    ]


def _join_paras_sents(struct: List[List[str]]) -> str:
    return "\n\n".join(" ".join(s for s in sents if s) for sents in struct if sents)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _extract_required_items(text: str) -> List[str]:
    _, token_map = ContentPreserver.protect(text or "")
    return list(dict.fromkeys(token_map.values()))


def recover_missing_citations(original: str, rewritten: str, required_items: List[str]) -> Tuple[str, List[str], int]:
    """Ensure parenthetical/bracketed citations and stats survive style rewriting."""
    if not required_items:
        return rewritten, [], 0
    cit_re = re.compile(r"^\([^\)]+\d{4}[^\)]*\)$|^\[\d+(?:[\-,\s]*\d+)*\]$")
    updated = rewritten
    missing: List[str] = []
    recovered = 0
    orig_len = max(1, len(original))

    for item in required_items:
        present = (item in updated) or (item.lower() in updated.lower() and not cit_re.match(item))
        if present:
            continue
        if cit_re.match(item):
            pos_ratio = max(0.0, min(1.0, original.find(item) / orig_len))
            sent_ends = [m.start() for m in re.finditer(r"[.!?](?=\s|$)", updated)]
            if sent_ends:
                target_char = pos_ratio * len(updated)
                best_pos = min(sent_ends, key=lambda idx: abs(idx - target_char))
                updated = f"{updated[:best_pos]} {item}{updated[best_pos:]}"
                recovered += 1
                continue
        missing.append(item)

    return updated, missing, recovered


def _safe_zerogpt(text: str, retries: int = 1) -> Dict[str, Any]:
    report: Dict[str, Any] = {}
    for attempt in range(retries + 1):
        try:
            report = check_zerogpt(text)
        except Exception as exc:
            report = {
                "ok": False,
                "fake_percentage": None,
                "ai_percentage": None,
                "feedback": "Detector unreachable",
                "error": str(exc),
                "flagged_sentences": [],
            }
        if report.get("ok") is True and report.get("fake_percentage") is not None:
            report["checked_at"] = int(time.time())
            return report
        if attempt < retries:
            time.sleep(1.0)
    report["checked_at"] = int(time.time())
    return report


def _score_of(report: Dict[str, Any]) -> Optional[float]:
    if not report or not report.get("ok"):
        return None
    val = report.get("fake_percentage")
    if val is None:
        val = report.get("ai_percentage")
    return float(val) if val is not None else None


def _default_llm_generate_factory(
    provider_name: str,
    model: Optional[str],
    api_key: Optional[str],
) -> Callable[[str, str, float, Optional[str]], str]:
    """
    Create a provider-agnostic generation callable for Pre-2016 refinement.
    Uses caller's configured provider (`PROVIDER_REGISTRY`) and handles models that
    need an explicit non-GPT-OSS alignment backbone cleanly when available.
    """
    from services.llm_service import PROVIDER_REGISTRY

    prov_clean = (provider_name or "groq").lower().strip()

    def _call(system: str, user: str, temperature: float = 0.9, override_model: Optional[str] = None) -> str:
        target_prov = prov_clean
        target_model = override_model or model

        cls = PROVIDER_REGISTRY.get(target_prov)
        if cls is None:
            raise ValueError(f"Unknown provider '{target_prov}'.")
        inst = cls()
        combined = f"{system}\n\n---\n\n{user}" if system else user
        try:
            res = inst.generate(
                prompt=user if system else combined,
                model=target_model or "",
                stream=False,
                api_key=api_key,
                system=system,
                temperature=temperature,
            )
        except TypeError:
            # Backward compatibility for providers expecting strictly 4 positional/keyword args
            res = inst.generate(
                prompt=combined,
                model=target_model or "",
                stream=False,
                api_key=api_key,
            )
        out = res if isinstance(res, str) else "".join(res)
        return _clean_generated_prose(out)

    return _call


def _should_accept_length(orig: str, cand: str) -> bool:
    ow = max(1, len((orig or "").split()))
    cw = len((cand or "").split())
    return cw >= max(12, int(ow * 0.55)) and cw <= max(ow + 120, int(ow * 1.9))


def _fast_background_model(provider_name: str, model: Optional[str]) -> Optional[str]:
    """Use a fast model on the same provider when background-verifying drafts from slow/reasoning models."""
    prov = (provider_name or "").lower().strip()
    mod = (model or "").lower()
    is_slow = any(tag in mod for tag in ("reasoning", "thinking", "-r1", "550b", "405b", "ultra", "pro", "120b"))
    if not is_slow:
        return model
    fast_map = {
        "gemini": "gemini-3.5-flash",
        "groq": "openai/gpt-oss-20b",
        "nvidia": "meta/llama-3.1-8b-instruct",
        "openrouter": "openrouter/free",
        "huggingface": "meta-llama/Llama-3.1-8B-Instruct",
    }
    return fast_map.get(prov, model)


def ensure_human_written(
    text: str,
    section_name: str = "",
    provider_name: str = "groq",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    target_ai_percent: float = 0.0,
    max_surgical_rounds: int = 3,
    use_jialinyyzz_fallback: bool = True,
    allow_cross_model_align: bool = True,
    generate_fn: Optional[Callable[[str, str, float, Optional[str]], str]] = None,
    max_wall_seconds: Optional[float] = None,
    fast_mode: bool = False,
) -> Dict[str, Any]:
    """
    Verify freshly generated or revised prose against ZeroGPT and refine in a
    citation-locked Pre-2016 academic loop until it scores 0% AI (or best verified score).
    """
    from services.drafting_service import is_references_section

    started_at = time.monotonic()

    def _time_exceeded() -> bool:
        return max_wall_seconds is not None and (time.monotonic() - started_at) >= max_wall_seconds

    cleaned = repair_markdown_tables(_clean_generated_prose(text))
    if not cleaned:
        return {
            "text": cleaned,
            "initial_zerogpt": None,
            "zerogpt": None,
            "verified": False,
            "ai_percent": None,
            "refined": False,
            "refinement_log": [],
            "fallback_used": False,
        }

    if is_references_section(section_name):
        return {
            "text": cleaned,
            "initial_zerogpt": None,
            "zerogpt": None,
            "verified": True,
            "ai_percent": 0.0,
            "refined": False,
            "refinement_log": [{"phase": "skipped_references", "accepted": False}],
            "fallback_used": False,
        }

    required_items = _extract_required_items(cleaned)
    init_report = _safe_zerogpt(cleaned)
    init_score = _score_of(init_report)
    refinement_log: List[Dict[str, Any]] = [
        {
            "iteration": 0,
            "phase": "initial_draft",
            "ai_percent": init_score,
            "verified": bool(init_report.get("ok")),
            "flagged_count": len(init_report.get("flagged_sentences") or []),
            "feedback": init_report.get("feedback", ""),
        }
    ]

    if init_score is None or init_score <= target_ai_percent:
        return {
            "text": cleaned,
            "initial_zerogpt": init_report,
            "zerogpt": init_report,
            "verified": bool(init_report.get("ok")),
            "ai_percent": init_score,
            "refined": False,
            "refinement_log": refinement_log,
            "fallback_used": False,
        }

    llm_call = generate_fn or _default_llm_generate_factory(provider_name, model, api_key)

    # When caller selected an OpenAI GPT-OSS model on Groq, qwen/qwen3.8-27b on the
    # same Groq key excels at escaping OpenAI GPT token log-probability detection.
    mod_low = (model or "").lower()
    align_model_override: Optional[str] = None
    if allow_cross_model_align and (provider_name or "").lower() == "groq" and "gpt-oss" in mod_low:
        align_model_override = "qwen/qwen3.8-27b"

    best_text = cleaned
    best_masked, table_map = protect_markdown_tables(cleaned)
    best_report = init_report
    best_score = init_score
    refined = False
    fallback_used = False

    # Stage 1: Full-passage Pre-2016 Tone Conversion
    stage1_attempts = [(0.92, align_model_override)] if fast_mode else [(0.9, align_model_override), (1.02, align_model_override)]
    if align_model_override and not fast_mode:
        stage1_attempts.append((0.95, None))
    for temp, m_override in stage1_attempts:
        if _time_exceeded():
            break
        try:
            prompt_body, _ = protect_markdown_tables(best_text)
            cand_raw = llm_call(
                PRE_2016_CONVERSION_SYSTEM,
                f"Rewrite this {section_name or 'academic'} section into authentic 2000s-2010s human academic style while maintaining the exact existing citation style and keeping EVERY citation, number, [[TABLE_BLOCK_...]] marker, and technical fact intact:\n\n{prompt_body}",
                temp,
                m_override,
            )
            cand = restore_and_repair_tables(cleaned, _clean_generated_prose(cand_raw), table_map)
            cand, _, _ = recover_missing_citations(cleaned, cand, required_items)
        except Exception as exc:
            logger.warning("Pre-2016 alignment pass failed (t=%.2f, model=%s): %s", temp, m_override or model, exc)
            continue

        if _norm(cand) == _norm(best_text) or not _should_accept_length(best_text, cand):
            continue

        if not fast_mode:
            time.sleep(0.5)
        cand_rep = _safe_zerogpt(cand)
        cand_score = _score_of(cand_rep)
        if cand_score is None:
            refinement_log.append({
                "iteration": len(refinement_log),
                "phase": "pre_ai_align",
                "ai_percent": None,
                "verified": False,
                "accepted": False,
            })
            break

        accepted = cand_score < best_score
        refinement_log.append({
            "iteration": len(refinement_log),
            "phase": "pre_ai_align",
            "ai_percent": cand_score,
            "verified": True,
            "flagged_count": len(cand_rep.get("flagged_sentences") or []),
            "accepted": accepted,
        })
        if accepted:
            best_text, best_report, best_score = cand, cand_rep, cand_score
            refined = True
            if best_score <= target_ai_percent:
                break

    # Stage 2: Programmatic Flagged-Sentence Surgery (locks all unflagged sentences untouched!)
    for rnd in range(1, max(0, max_surgical_rounds) + 1):
        if best_score <= target_ai_percent or _time_exceeded():
            break
        flagged_norms = [
            _norm(f)
            for f in (best_report.get("flagged_sentences") or [])
            if isinstance(f, str) and len(_norm(f)) > 10
        ]
        if not flagged_norms:
            break

        struct = _split_paras_sents(best_text)
        targets: List[Tuple[int, int, str]] = []
        for pi, sents in enumerate(struct):
            for si, sent in enumerate(sents):
                ns = _norm(sent)
                if any(fn in ns or ns in fn for fn in flagged_norms):
                    targets.append((pi, si, sent))
        if not targets:
            break

        numbered = "\n".join(f"{idx + 1}. {t[2]}" for idx, t in enumerate(targets))
        temps = (0.92,) if fast_mode else (0.9, 1.05)
        for temp in temps:
            if _time_exceeded():
                break
            try:
                resp = llm_call(
                    PRE_2016_SURGICAL_SYSTEM,
                    f"Context:\n{best_text}\n\nRewrite ONLY these {len(targets)} numbered sentences in plain pre-2016 university journal prose matching Examples 1-3:\n{numbered}",
                    temp,
                    align_model_override,
                )
            except Exception as exc:
                logger.warning("Pre-2016 surgical round %d failed: %s", rnd, exc)
                break

            parsed: Dict[int, str] = {}
            for line in resp.splitlines():
                m = re.match(r"^\s*(\d+)[\.\)]\s+(.+)$", line)
                if m:
                    parsed[int(m.group(1)) - 1] = m.group(2).strip()

            if not parsed:
                continue

            new_struct = [list(s) for s in struct]
            changed = False
            for idx, (pi, si, orig_s) in enumerate(targets):
                if idx in parsed and len(parsed[idx].split()) >= 7:
                    rep = _clean_generated_prose(parsed[idx])
                    for cit in re.findall(r"\([A-Za-z][^)]*\d{4}[^)]*\)", orig_s):
                        if cit not in rep:
                            rep = rep.rstrip(".!?") + f" {cit}."
                    if rep != new_struct[pi][si]:
                        new_struct[pi][si] = rep
                        changed = True

            if not changed:
                continue

            cand_joined = _join_paras_sents(new_struct)
            cand_joined = restore_and_repair_tables(cleaned, cand_joined, table_map)
            cand_joined, _, _ = recover_missing_citations(cleaned, cand_joined, required_items)
            time.sleep(0.5)
            cand_rep = _safe_zerogpt(cand_joined)
            cand_score = _score_of(cand_rep)
            if cand_score is None:
                break

            orig_flag_cnt = len(best_report.get("flagged_sentences") or [])
            new_flag_cnt = len(cand_rep.get("flagged_sentences") or [])
            accepted = (cand_score < best_score) or (
                cand_score == best_score and new_flag_cnt < orig_flag_cnt
            )
            refinement_log.append({
                "iteration": len(refinement_log),
                "phase": f"surgical_round_{rnd}",
                "ai_percent": cand_score,
                "verified": True,
                "flagged_count": new_flag_cnt,
                "accepted": accepted,
            })
            if accepted:
                best_text, best_report, best_score = cand_joined, cand_rep, cand_score
                refined = True
                if best_score <= target_ai_percent:
                    break

    # Stage 3: Optional jialinyyzz HF ZeroGPU Space fallback only if still flagged > 15%
    if use_jialinyyzz_fallback and best_score is not None and best_score > max(target_ai_percent, 15.0):
        try:
            from services.providers.jialinyyzz_provider import JialinyyzzSpaceProvider

            sp = JialinyyzzSpaceProvider()
            rewritten, _ = sp.humanize_chunks(best_text, timeout_s=35.0)
            if rewritten and _should_accept_length(best_text, rewritten):
                cand, _, _ = recover_missing_citations(cleaned, _clean_generated_prose(rewritten), required_items)
                cand_rep = _safe_zerogpt(cand)
                cand_score = _score_of(cand_rep)
                if cand_score is not None and cand_score < best_score:
                    best_text, best_report, best_score = cand, cand_rep, cand_score
                    refined = True
                    fallback_used = True
                    refinement_log.append({
                        "iteration": len(refinement_log),
                        "phase": "jialinyyzz_fallback",
                        "ai_percent": cand_score,
                        "verified": True,
                        "flagged_count": len(cand_rep.get("flagged_sentences") or []),
                        "accepted": True,
                    })
        except Exception as exc:
            logger.info("Optional jialinyyzz fallback skipped/unavailable: %s", exc)

    best_text = restore_and_repair_tables(cleaned, best_text, table_map)
    return {
        "text": best_text,
        "initial_zerogpt": init_report,
        "zerogpt": best_report,
        "verified": bool(best_report.get("ok")),
        "ai_percent": best_score,
        "refined": refined,
        "refinement_log": refinement_log,
        "fallback_used": fallback_used,
    }


async def run_background_verification_task(
    section_id: int,
    initial_text: str,
    section_name: str,
    provider_name: str,
    model: Optional[str],
    api_key: Optional[str],
    target_ai_percent: float = 0.0,
) -> None:
    """Async FastAPI background task: verifies ZeroGPT & refines DB section quietly."""
    from fastapi.concurrency import run_in_threadpool
    from database import AsyncSessionLocal
    from models.section import Section

    source_hash = content_hash(initial_text)
    set_background_status(section_id, {
        "status": "checking",
        "source_hash": source_hash,
        "refined": False,
        "error": None,
    })

    try:
        bg_model = _fast_background_model(provider_name, model)
        res = await run_in_threadpool(
            ensure_human_written,
            text=initial_text,
            section_name=section_name,
            provider_name=provider_name,
            model=bg_model,
            api_key=api_key,
            target_ai_percent=target_ai_percent,
            max_surgical_rounds=1,
            use_jialinyyzz_fallback=False,
            max_wall_seconds=18.0,
            fast_mode=True,
        )
        final_text = res["text"]
        if res["refined"] and final_text:
            async with AsyncSessionLocal() as db:
                sec = await db.get(Section, section_id)
                if sec is not None:
                    # Only auto-apply to DB if user hasn't radically overwritten it since Stage 1
                    current_plain = re.sub(r"<[^>]+>", " ", sec.content or "").strip()
                    if not current_plain or content_hash(current_plain) == source_hash or content_hash(_clean_generated_prose(sec.content or "")) == source_hash:
                        sec.content = final_text
                        await db.commit()

        set_background_status(section_id, {
            "status": "done",
            "source_hash": source_hash,
            "refined": res["refined"],
            "content": final_text,
            "zerogpt": res["zerogpt"],
            "initial_zerogpt": res["initial_zerogpt"],
            "ai_percent": res["ai_percent"],
            "verified": res["verified"],
            "needs_clever_humanizer": bool(res.get("ai_percent") is not None and res["ai_percent"] > 0),
            "refinement_log": res["refinement_log"],
            "fallback_used": res["fallback_used"],
            "error": None,
        })
    except Exception as exc:
        logger.exception("Background verification failed for section %s", section_id)
        set_background_status(section_id, {
            "status": "error",
            "error": str(exc),
        })
