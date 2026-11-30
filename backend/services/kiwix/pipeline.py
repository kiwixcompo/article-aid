from __future__ import annotations
import copy
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .config import HumanizerConfig
from .detectors import Detector, DetectorResult
from .llm import LLMClient, STYLE_SYSTEM, HEADING_SYSTEM, FIX_SYSTEM
from .rules import RuleEngine
from .tells import scan, split_sentences, normalise

logger = logging.getLogger(__name__)


@dataclass
class Section:
    heading: str | None
    paragraphs: list[str]


@dataclass
class HumanizeResult:
    text: str
    passes: int
    tells_per_100_words: float
    remaining_flagged: list[str] = field(default_factory=list)
    detector_score: float | None = None
    pass_logs: list[dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------- parsing
def _is_heading(block: str) -> bool:
    b = block.strip()
    if b.startswith("#"):
        return True
    return "\n" not in b and len(b) <= 80 and not re.search(r"[.!?:;,]$", b) and len(b.split()) <= 10


def parse(text: str) -> tuple[str | None, list[Section]]:
    blocks = [b.strip() for b in re.split(r"\n{2,}", text.strip()) if b.strip()]
    title, sections = None, [Section(None, [])]
    for i, b in enumerate(blocks):
        if _is_heading(b):
            clean = re.sub(r"^#+\s*", "", b).strip()
            if i == 0:
                title = clean
            else:
                sections.append(Section(clean, []))
        else:
            sections[-1].paragraphs.append(b)
    return title, [s for s in sections if s.paragraphs or s.heading]


# ---------------------------------------------------------------- helpers
def _paras(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]


def _chunk_paragraphs(body: str, max_words: int = 600) -> list[str]:
    paras = _paras(body)
    if len(body.split()) <= max_words or len(paras) <= 1:
        return [body]
    chunks: list[str] = []
    cur: list[str] = []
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


def _protect_and_run(
    text: str,
    fn: Callable[[str, dict[str, str]], str],
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
    fallback: Optional[str] = None,
) -> str:
    if protect_fn is None or restore_fn is None:
        return fn(text, {})

    masked, token_map = protect_fn(text)
    out = fn(masked, token_map)
    if not out or not out.strip():
        return fallback if fallback is not None else text

    restored, missing = restore_fn(out, token_map)
    # If too many protected tokens were lost by an LLM rewrite, revert to original safe text
    if missing and len(token_map) > 0:
        logger.warning("Protected tokens dropped during transform (%d/%d); checking fidelity.", len(missing), len(token_map))
        if len(missing) > max(1, len(token_map) // 2):
            return fallback if fallback is not None else text
    return restored


def _rewrite_chunk(
    llm: LLMClient,
    cfg: HumanizerConfig,
    body: str,
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
) -> str:
    wc = len(body.split())

    def _call(masked_body: str, token_map: dict[str, str]) -> str:
        sys_prompt = STYLE_SYSTEM
        if token_map:
            sys_prompt += "\n- Preserve every placeholder token such as __AID_TOKEN_0__ verbatim."

        best_out = ""
        for attempt in range(2):
            user = masked_body if attempt == 0 else (
                masked_body + f"\n\n(Previous attempt had the wrong length. Target {int(wc * 0.9)} words.)"
            )
            try:
                out = llm.complete(sys_prompt, user, cfg.temperature)
            except Exception as exc:
                logger.warning("LLM rewrite attempt %d failed: %s", attempt + 1, exc)
                continue
            if not out or len(out.split()) < max(2, int(wc * 0.25)):
                continue
            best_out = out
            ratio = len(out.split()) / max(wc, 1)
            if cfg.min_length_ratio <= ratio <= cfg.max_length_ratio:
                return out
        return best_out or masked_body

    return _protect_and_run(body, _call, protect_fn, restore_fn, fallback=body)


def _rewrite_section(
    llm: LLMClient,
    cfg: HumanizerConfig,
    body: str,
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
) -> str:
    chunks = _chunk_paragraphs(body, max_words=600)
    if len(chunks) == 1:
        return _rewrite_chunk(llm, cfg, body, protect_fn, restore_fn)
    out_chunks = [_rewrite_chunk(llm, cfg, c, protect_fn, restore_fn) for c in chunks]
    return "\n\n".join(out_chunks)


def _fix_paragraph(
    llm: LLMClient | None,
    cfg: HumanizerConfig,
    rules: RuleEngine,
    para: str,
    flagged: list[str],
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
) -> str:
    if llm is None:
        sents = split_sentences(para)
        fl = {normalise(f) for f in flagged}
        return " ".join(rules.defang(s) if normalise(s) in fl else s for s in sents)

    def _call(masked_para: str, token_map: dict[str, str]) -> str:
        sys_prompt = FIX_SYSTEM
        rev_flagged = list(flagged)
        if token_map:
            sys_prompt += "\n- Preserve every placeholder token such as __AID_TOKEN_0__ verbatim."
            for tok, orig_val in token_map.items():
                rev_flagged = [f.replace(orig_val, tok) for f in rev_flagged]
        user = "PARAGRAPH:\n" + masked_para + "\n\nFLAGGED SENTENCES:\n" + "\n".join(f"- {f}" for f in rev_flagged)
        try:
            out = llm.complete(sys_prompt, user, cfg.temperature).strip()
        except Exception as exc:
            logger.warning("LLM targeted fix failed: %s", exc)
            return ""
        if not out or len(out.split()) < max(3, int(len(masked_para.split()) * 0.45)):
            return ""
        return out

    result = _protect_and_run(para, _call, protect_fn, restore_fn, fallback=para)
    # If LLM failed and fell back unchanged on obvious regex tells, apply deterministic defang
    if result == para:
        sents = split_sentences(para)
        fl = {normalise(f) for f in flagged}
        defanged = " ".join(rules.defang(s) if normalise(s) in fl else s for s in sents)
        return defanged
    return result


def _hit(para: str, flagged_norm: list[str]) -> list[str]:
    pn = normalise(para)
    hits: list[str] = []
    for f in flagged_norm:
        if not f or len(f) < 6:
            continue
        if re.search(rf"(?:^| ){re.escape(f)}(?: |$)", pn):
            hits.append(f)
    return hits


def _safe_rules_apply(
    rules: RuleEngine,
    text: str,
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
) -> str:
    if not text:
        return text
    return _protect_and_run(text, lambda masked, _: rules.apply(masked), protect_fn, restore_fn, fallback=rules.apply(text))


# ---------------------------------------------------------------- main
def humanize(
    text: str,
    cfg: HumanizerConfig | None = None,
    llm: LLMClient | None = None,
    detector: Detector | None = None,
    protect_fn: Optional[Callable[[str], tuple[str, dict[str, str]]]] = None,
    restore_fn: Optional[Callable[[str, dict[str, str]], tuple[str, list[str]]]] = None,
) -> HumanizeResult:
    cfg = cfg or HumanizerConfig()
    rules = RuleEngine(cfg)
    title, sections = parse(text)

    # stage 1: LLM rewrite (skipped if llm is None -> rules only)
    out_sections: list[Section] = []
    for s in sections:
        body = "\n\n".join(s.paragraphs)
        new_body = _rewrite_section(llm, cfg, body, protect_fn, restore_fn) if (llm and body) else body
        heading = s.heading
        if heading and llm:
            try:
                rewritten_h = _protect_and_run(
                    heading,
                    lambda mh, _: llm.complete(HEADING_SYSTEM, mh, 0.7).strip().strip('."'),
                    protect_fn,
                    restore_fn,
                    fallback=heading,
                )
                if rewritten_h and len(rewritten_h.split()) <= 12:
                    heading = rewritten_h
            except Exception as exc:
                logger.warning("Heading rewrite failed; keeping original: %s", exc)
        applied_body = _safe_rules_apply(rules, new_body, protect_fn, restore_fn) if new_body else ""
        out_sections.append(Section(heading, _paras(applied_body) if applied_body else []))

    # flat paragraph list with section markers so we can re-assemble after fixes
    def flatten() -> list[tuple[int, int, str]]:
        return [(si, pi, p) for si, s in enumerate(out_sections) for pi, p in enumerate(s.paragraphs)]

    # stage 2: verify + targeted fixes
    passes = 0
    det: DetectorResult | None = None
    pass_logs: list[dict[str, Any]] = []
    best_sections: list[Section] | None = None
    best_det_score: float | None = None

    for passes in range(1, cfg.max_passes + 1):
        joined = "\n\n".join(p for _, _, p in flatten())
        sc = scan(joined)
        det = detector.check(joined) if detector else None

        det_score = det.score if (det and det.ok) else None
        det_flagged = det.flagged_sentences if (det and det.ok) else []
        flagged = sc.flagged_sentences + det_flagged
        clean = sc.per_100_words <= cfg.max_tells_per_100_words and not flagged
        det_satisfied = (det is None) or (det_score is None) or (det_score <= cfg.target_ai_score)

        # Keep best detector-scored candidate across passes
        accepted: Optional[bool] = None
        if det_score is not None:
            if best_det_score is None or det_score < best_det_score:
                best_det_score = det_score
                best_sections = copy.deepcopy(out_sections)
                accepted = True if passes > 1 else None
            else:
                accepted = False

        pass_logs.append({
            "iteration": passes - 1,
            "phase": "initial_rewrite" if passes == 1 else "targeted_refinement",
            "tells_per_100_words": round(sc.per_100_words, 3),
            "ai_percent": round(det_score * 100.0, 1) if det_score is not None else None,
            "verified": bool(det and det.ok),
            "flagged_count": len(flagged),
            "accepted": accepted,
            "feedback": (det.raw or {}).get("feedback", "") if (det and det.raw) else "",
            "error": (det.raw or {}).get("error") if (det and det.raw and not det.ok) else None,
        })

        if clean and det_satisfied:
            passes -= 1
            break

        # If detector degraded compared to earlier pass and we have a better snapshot, don't overwrite best later
        fn = [normalise(f) for f in flagged]
        changed = False
        for si, pi, p in flatten():
            hits = _hit(p, fn)
            if hits or p in sc.low_variance_paragraphs:
                matching_flags = [f for f in flagged if normalise(f) and normalise(f) in normalise(p)] or [p]
                fixed = _fix_paragraph(llm, cfg, rules, p, matching_flags, protect_fn, restore_fn)
                applied_fixed = _safe_rules_apply(rules, fixed, protect_fn, restore_fn)
                if applied_fixed and applied_fixed != p:
                    out_sections[si].paragraphs[pi] = applied_fixed
                    changed = True

        if not changed:
            break

    # If a detector ran and later passes scored worse than an earlier pass, restore best snapshot
    if best_sections is not None and det is not None and det.ok and det.score is not None:
        if best_det_score is not None and best_det_score < det.score:
            out_sections = best_sections
            det = DetectorResult(score=best_det_score, flagged_sentences=[], ok=True, raw=det.raw)

    # stage 3: connectors (once, document-wide) + assembly
    for s in out_sections:
        if protect_fn and restore_fn and s.paragraphs:
            protected_paras = []
            maps = []
            for p in s.paragraphs:
                mp, tmap = protect_fn(p)
                protected_paras.append(mp)
                maps.append(tmap)
            with_conn = rules.inject_connectors(protected_paras)
            restored_paras = []
            for p_conn, tmap in zip(with_conn, maps):
                r_p, _ = restore_fn(p_conn, tmap)
                restored_paras.append(r_p)
            s.paragraphs = restored_paras
        else:
            s.paragraphs = rules.inject_connectors(s.paragraphs)

    blocks: list[str] = []
    if title:
        blocks.append(_safe_rules_apply(rules, title, protect_fn, restore_fn))
    for s in out_sections:
        if s.heading:
            blocks.append(_safe_rules_apply(rules, s.heading, protect_fn, restore_fn))
        blocks.extend(s.paragraphs)
    final = "\n\n".join(blocks)

    sc = scan(final)
    return HumanizeResult(
        text=final,
        passes=passes,
        tells_per_100_words=round(sc.per_100_words, 3),
        remaining_flagged=sc.flagged_sentences,
        detector_score=det.score if (det and det.ok) else None,
        pass_logs=pass_logs,
    )
