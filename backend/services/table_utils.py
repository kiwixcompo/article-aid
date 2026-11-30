"""
services/table_utils.py — Protect, repair, and restore Markdown tables across drafting,
rewriting, ZeroGPT alignment, and humanization passes.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple


_SEP_CELL_RE = re.compile(r"^\s*:?-{2,}:?\s*$")


def _is_separator_row(line: str) -> bool:
    s = line.strip()
    if "|" not in s or "-" not in s:
        return False
    cells = s.strip("|").split("|")
    return bool(cells) and all(_SEP_CELL_RE.match(c) for c in cells)


def _looks_like_pipe_row(line: str) -> bool:
    s = line.strip()
    if not s or "|" not in s:
        return False
    # At least 2 cells separated by |
    parts = [p for p in s.strip("|").split("|")]
    return len(parts) >= 2


def _split_merged_table_rows(line: str) -> List[str]:
    """Split lines where multiple pipe-table rows were accidentally joined onto one line (e.g. '| a | b | | c | d |')."""
    s = line.strip()
    if "| |" in s and s.count("|") >= 6:
        pieces = re.split(r"\|\s+\|", s)
        out: List[str] = []
        for idx, p in enumerate(pieces):
            chunk = p.strip()
            if not chunk.startswith("|"):
                chunk = "| " + chunk
            if not chunk.endswith("|"):
                chunk = chunk + " |"
            out.append(chunk)
        return out
    return [line]


def _normalize_row(cells: List[str], col_count: int) -> str:
    padded = list(cells[:col_count])
    while len(padded) < col_count:
        padded.append("")
    if len(cells) > col_count and col_count > 0:
        # Merge overflow text cleanly into the final cell rather than breaking column alignment
        padded[-1] = " / ".join([padded[-1], *cells[col_count:]]).strip(" /")
    return "| " + " | ".join(c.strip() for c in padded) + " |"


def _parse_cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def repair_markdown_tables(text: str) -> str:
    """
    Normalize and repair destabilized Markdown pipe tables:
    - Splits accidentally merged table rows (`| ... | | ... |`)
    - Ensures leading/trailing pipes and balanced column counts across rows
    - Inserts a missing `| --- | --- |` separator row under pipe-table headers
    - Surrounds every table block with blank lines so prose never fuses into table rows
    """
    if not text or "|" not in text:
        return text

    raw_lines: List[str] = []
    for ln in text.replace("\r\n", "\n").split("\n"):
        raw_lines.extend(_split_merged_table_rows(ln))

    out_lines: List[str] = []
    i = 0
    n = len(raw_lines)

    while i < n:
        ln = raw_lines[i]
        # Start of candidate table block: either header + separator, or >= 2 consecutive pipe rows
        next_ln = raw_lines[i + 1] if i + 1 < n else ""
        if _looks_like_pipe_row(ln) and (_is_separator_row(next_ln) or _looks_like_pipe_row(next_ln)):
            block: List[str] = []
            while i < n and _looks_like_pipe_row(raw_lines[i]):
                block.append(raw_lines[i])
                i += 1

            # Determine target column count from header row
            header_cells = _parse_cells(block[0])
            col_count = max(2, len(header_cells))
            sep_row = "| " + " | ".join("---" for _ in range(col_count)) + " |"

            normalized_block = [_normalize_row(header_cells, col_count)]
            if len(block) >= 2 and _is_separator_row(block[1]):
                normalized_block.append(sep_row)
                body_rows = block[2:]
            else:
                normalized_block.append(sep_row)
                body_rows = block[1:]

            for b_ln in body_rows:
                if _is_separator_row(b_ln):
                    continue
                normalized_block.append(_normalize_row(_parse_cells(b_ln), col_count))

            # Ensure blank line before table
            if out_lines and out_lines[-1].strip() != "":
                out_lines.append("")
            out_lines.extend(normalized_block)
            # Ensure blank line after table if more non-empty content follows
            if i < n and raw_lines[i].strip() != "":
                out_lines.append("")
            continue

        out_lines.append(ln)
        i += 1

    return "\n".join(out_lines)


def _extract_tables(text: str) -> List[str]:
    """Return list of normalized Markdown table blocks found in text."""
    repaired = repair_markdown_tables(text)
    lines = repaired.split("\n")
    tables: List[str] = []
    i = 0
    n = len(lines)
    while i < n:
        if _looks_like_pipe_row(lines[i]) and i + 1 < n and _is_separator_row(lines[i + 1]):
            block = [lines[i], lines[i + 1]]
            i += 2
            while i < n and _looks_like_pipe_row(lines[i]):
                block.append(lines[i])
                i += 1
            tables.append("\n".join(block))
            continue
        i += 1
    return tables


def protect_markdown_tables(text: str) -> Tuple[str, Dict[str, str]]:
    """
    Repair any Markdown tables in `text` and mask each table with a locked placeholder
    `[[TABLE_BLOCK_i]]` so rewriters/humanizers cannot destabilize or paraphrase table cells.
    """
    if not text or "|" not in text:
        return text, {}

    repaired = repair_markdown_tables(text)
    lines = repaired.split("\n")
    out_lines: List[str] = []
    token_map: Dict[str, str] = {}
    i = 0
    n = len(lines)
    idx = 0

    while i < n:
        if _looks_like_pipe_row(lines[i]) and i + 1 < n and _is_separator_row(lines[i + 1]):
            block = [lines[i], lines[i + 1]]
            i += 2
            while i < n and _looks_like_pipe_row(lines[i]):
                block.append(lines[i])
                i += 1
            token = f"[[TABLE_BLOCK_{idx}]]"
            token_map[token] = "\n".join(block)
            idx += 1
            out_lines.append(token)
            continue
        out_lines.append(lines[i])
        i += 1

    return "\n".join(out_lines), token_map


def _find_best_table_anchor_index(lines: List[str], table_num_hint: int) -> Optional[int]:
    """Locate a caption line such as 'Table 1.' to re-anchor a dropped table beneath it."""
    cap_re = re.compile(rf"^\s*(?:\*\*|__)?Table\s+{table_num_hint}\b", re.IGNORECASE)
    for idx, ln in enumerate(lines):
        if cap_re.match(ln.strip()):
            return idx + 1
    any_cap_re = re.compile(r"^\s*(?:\*\*|__)?Table\s+\d+\b", re.IGNORECASE)
    matches = [idx + 1 for idx, ln in enumerate(lines) if any_cap_re.match(ln.strip())]
    if matches and table_num_hint - 1 < len(matches):
        return matches[table_num_hint - 1]
    return None


def restore_and_repair_tables(
    original_text: str,
    rewritten_text: str,
    token_map: Optional[Dict[str, str]] = None,
) -> str:
    """
    Restore protected table tokens after rewriting/humanizing, recover any original tables
    that were dropped or destabilized during rewriting, and repair remaining table formatting.
    """
    if not rewritten_text:
        return rewritten_text

    result = rewritten_text
    t_map = dict(token_map) if token_map else {}
    if not t_map and original_text and "|" in original_text:
        for i, tbl in enumerate(_extract_tables(original_text)):
            t_map[f"[[TABLE_BLOCK_{i}]]"] = tbl

    # 1. Restore explicit placeholder tokens (even if brackets/spaces were slightly altered)
    missing_tables: List[Tuple[int, str]] = []
    for idx, (token, table_md) in enumerate(t_map.items()):
        core = token.strip("[]")
        pattern = re.compile(rf"\[?\s*\[?\s*{re.escape(core)}\s*\]?\s*\]?", re.IGNORECASE)
        if pattern.search(result):
            result = pattern.sub(f"\n\n{table_md}\n\n", result)
        else:
            missing_tables.append((idx, table_md))

    # 2. Repair whatever tables already exist in rewritten output
    result = repair_markdown_tables(result)

    # 3. If an original table was dropped or mangled (e.g. rewritten text lost a table or header),
    # strip any mangled fragment lacking separator and restore intact original tables cleanly
    if missing_tables:
        repaired_tables = _extract_tables(result)
        existing_headers = {_parse_cells(t.split("\n")[0])[0].lower() for t in repaired_tables if t}
        for idx, orig_tbl in missing_tables:
            orig_hdr = _parse_cells(orig_tbl.split("\n")[0])[0].lower()
            if orig_hdr in existing_headers:
                continue
            lines = result.split("\n")
            anchor = _find_best_table_anchor_index(lines, idx + 1)
            if anchor is not None:
                lines = lines[:anchor] + ["", orig_tbl, ""] + lines[anchor:]
                result = "\n".join(lines)
            else:
                result = result.rstrip() + f"\n\n{orig_tbl}"

    result = repair_markdown_tables(result)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


_FIGURE_CAPTION_LINE_RE = re.compile(
    r"^\s*(?:\*\*|__)?(?:Fig(?:ure)?\.?\s*\d+[.:]\s*.+)$",
    re.IGNORECASE,
)
_INLINE_FIGURE_SPLIT_RE = re.compile(
    r"(?<=[.!?])\s+(?=(?:\*\*|__)?Fig(?:ure)?\.?\s+\d+[.:]\s*(?:\[[^\]]+\]|[A-Z]))"
)
_FIG_NUM_RE = re.compile(r"(?:Fig(?:ure)?\.?\s*(\d+))", re.IGNORECASE)


def _extract_figures(text: str) -> List[Tuple[str, str]]:
    """Extract (fig_number, caption_line) pairs from standalone figure caption blocks."""
    out: List[Tuple[str, str]] = []
    for ln in (text or "").replace("\r\n", "\n").split("\n"):
        s = ln.strip()
        if _FIGURE_CAPTION_LINE_RE.match(s):
            m = _FIG_NUM_RE.search(s)
            num = m.group(1) if m else str(len(out) + 1)
            out.append((num, s))
    return out


def repair_figures(text: str) -> str:
    """
    Re-isolate figure caption blocks ('Fig. 1. ...' / 'Figure 2: ...') that were collapsed
    or scattered inline inside surrounding paragraphs during humanization.
    """
    if not text:
        return text

    expanded_lines: List[str] = []
    for raw_ln in text.replace("\r\n", "\n").split("\n"):
        ln = _INLINE_FIGURE_SPLIT_RE.sub("\n\n", raw_ln)
        expanded_lines.extend(ln.split("\n"))

    out_lines: List[str] = []
    n = len(expanded_lines)
    for i, ln in enumerate(expanded_lines):
        if _FIGURE_CAPTION_LINE_RE.match(ln.strip()):
            if out_lines and out_lines[-1].strip() != "":
                out_lines.append("")
            out_lines.append(ln.strip())
            if i + 1 < n and expanded_lines[i + 1].strip() != "":
                out_lines.append("")
        else:
            out_lines.append(ln)

    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()


def restore_and_repair_tables_and_figures(
    original_text: str,
    rewritten_text: str,
    token_map: Optional[Dict[str, str]] = None,
) -> str:
    """
    Repair both Markdown tables and scattered/missing figure captions relative to `original_text`.
    """
    fixed = restore_and_repair_tables(original_text, rewritten_text, token_map=token_map)
    fixed = repair_figures(fixed)

    orig_figs = _extract_figures(original_text or "")
    if orig_figs:
        current_nums = {num for num, _ in _extract_figures(fixed)}
        orig_len = max(1, len(original_text or ""))
        for num, cap in orig_figs:
            if num in current_nums:
                continue
            pos = (original_text or "").find(cap)
            ratio = pos / orig_len if pos >= 0 else 1.0
            paras = [p.strip() for p in re.split(r"\n\s*\n", fixed) if p.strip()]
            insert_idx = min(len(paras), max(0, int(round(ratio * len(paras)))))
            paras.insert(insert_idx, cap)
            fixed = "\n\n".join(paras)

    return re.sub(r"\n{3,}", "\n\n", fixed).strip()
