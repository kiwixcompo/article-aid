/**
 * Shared HTML <-> Markdown serialization and targeted unrendered-node repair utilities
 * so TipTap tables, figures, and Markdown stay cleanly rendered across drafting & humanization.
 */

const SEP_CELL_RE = /^\s*:?-{2,}:?\s*$|^[\s:=-]+\|[\s:|=-]+$/;
const FIG_CAP_RE = /^(?:\*\*|__)?(?:Fig(?:ure)?\.?\s*\d+[.:]\s*.+)$/i;
const INLINE_FIG_SPLIT_RE = /(?<=[.!?])\s+(?=(?:\*\*|__)?Fig(?:ure)?\.?\s+\d+[.:]\s*(?:\[[^\]]+\]|[A-Z]))/g;

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function renderInlineMarkdown(text) {
  let s = escapeHtml(text);
  // Bold (**text** or __text__)
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  // Italic (*text*)
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>');
  // Inline code (`code`)
  s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>');
  return s;
}

function isSeparatorRow(line) {
  const s = String(line || '').trim();
  if (!s.includes('|') || !s.includes('-')) return false;
  const cells = s.replace(/^\|/, '').replace(/\|$/, '').split('|');
  return cells.length > 0 && cells.every((c) => /^\s*:?-{2,}:?\s*$/.test(c));
}

function looksLikePipeRow(line) {
  const s = String(line || '').trim();
  if (!s || !s.includes('|')) return false;
  const parts = s.replace(/^\|/, '').replace(/\|$/, '').split('|');
  return parts.length >= 2;
}

function parseCells(line) {
  return String(line || '')
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim());
}

function normalizeRow(cells, colCount) {
  const padded = cells.slice(0, colCount);
  while (padded.length < colCount) padded.push('');
  if (cells.length > colCount && colCount > 0) {
    padded[colCount - 1] = [padded[colCount - 1], ...cells.slice(colCount)]
      .filter(Boolean)
      .join(' / ');
  }
  return `| ${padded.join(' | ')} |`;
}

function splitMergedRows(line) {
  const s = String(line || '').trim();
  if (s.includes('| |') && (s.match(/\|/g) || []).length >= 6) {
    return s.split(/\|\s+\|/).map((piece) => {
      let chunk = piece.trim();
      if (!chunk.startsWith('|')) chunk = `| ${chunk}`;
      if (!chunk.endsWith('|')) chunk = `${chunk} |`;
      return chunk;
    });
  }
  return [line];
}

export function repairMarkdownTables(text) {
  if (!text || !String(text).includes('|')) return text || '';
  const rawLines = [];
  for (const ln of String(text).replace(/\r\n/g, '\n').split('\n')) {
    rawLines.push(...splitMergedRows(ln));
  }

  const outLines = [];
  let i = 0;
  const n = rawLines.length;

  while (i < n) {
    const ln = rawLines[i];
    const nextLn = i + 1 < n ? rawLines[i + 1] : '';
    if (looksLikePipeRow(ln) && (isSeparatorRow(nextLn) || looksLikePipeRow(nextLn))) {
      const block = [];
      while (i < n && looksLikePipeRow(rawLines[i])) {
        block.push(rawLines[i]);
        i += 1;
      }
      const headerCells = parseCells(block[0]);
      const colCount = Math.max(2, headerCells.length);
      const sepRow = `| ${Array.from({ length: colCount }, () => '---').join(' | ')} |`;

      const normalized = [normalizeRow(headerCells, colCount), sepRow];
      const bodyStart = block.length >= 2 && isSeparatorRow(block[1]) ? 2 : 1;
      for (let b = bodyStart; b < block.length; b += 1) {
        if (!isSeparatorRow(block[b])) {
          normalized.push(normalizeRow(parseCells(block[b]), colCount));
        }
      }

      if (outLines.length > 0 && outLines[outLines.length - 1].trim() !== '') {
        outLines.push('');
      }
      outLines.push(...normalized);
      if (i < n && rawLines[i].trim() !== '') {
        outLines.push('');
      }
      continue;
    }
    outLines.push(ln);
    i += 1;
  }

  return outLines.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

export function extractMarkdownTables(text) {
  const repaired = repairMarkdownTables(text);
  const lines = repaired.split('\n');
  const tables = [];
  let i = 0;
  while (i < lines.length) {
    if (looksLikePipeRow(lines[i]) && i + 1 < lines.length && isSeparatorRow(lines[i + 1])) {
      const block = [lines[i], lines[i + 1]];
      i += 2;
      while (i < lines.length && looksLikePipeRow(lines[i])) {
        block.push(lines[i]);
        i += 1;
      }
      tables.push(block.join('\n'));
      continue;
    }
    i += 1;
  }
  return tables;
}

export function extractFigures(text) {
  const figs = [];
  const figNumRe = /(?:Fig(?:ure)?\.?\s*(\d+))/i;
  for (const raw of String(text || '').replace(/\r\n/g, '\n').split('\n')) {
    const s = raw.trim();
    if (FIG_CAP_RE.test(s)) {
      const m = figNumRe.exec(s);
      figs.push({ num: m ? m[1] : String(figs.length + 1), caption: s });
    }
  }
  return figs;
}

export function repairFigures(text) {
  if (!text) return '';
  const expanded = [];
  for (const raw of String(text).replace(/\r\n/g, '\n').split('\n')) {
    expanded.push(...raw.replace(INLINE_FIG_SPLIT_RE, '\n\n').split('\n'));
  }
  const out = [];
  for (let i = 0; i < expanded.length; i += 1) {
    const ln = expanded[i];
    if (FIG_CAP_RE.test(ln.trim())) {
      if (out.length > 0 && out[out.length - 1].trim() !== '') out.push('');
      out.push(ln.trim());
      if (i + 1 < expanded.length && expanded[i + 1].trim() !== '') out.push('');
    } else {
      out.push(ln);
    }
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

export function restoreAndRepairTables(originalText, rewrittenText) {
  if (!rewrittenText) return rewrittenText || '';
  let result = repairMarkdownTables(rewrittenText);
  const origTables = extractMarkdownTables(originalText || '');

  if (origTables.length > 0) {
    const existingTables = extractMarkdownTables(result);
    const existingHeaders = new Set(
      existingTables.map((t) => (parseCells(t.split('\n')[0])[0] || '').toLowerCase())
    );

    origTables.forEach((origTbl, idx) => {
      const hdr = (parseCells(origTbl.split('\n')[0])[0] || '').toLowerCase();
      if (hdr && existingHeaders.has(hdr)) return;

      const lines = result.split('\n');
      const capRe = new RegExp(`^\\s*(?:\\*\\*|__)?Table\\s+${idx + 1}\\b`, 'i');
      const anchorIdx = lines.findIndex((ln) => capRe.test(ln.trim()));
      if (anchorIdx !== -1) {
        lines.splice(anchorIdx + 1, 0, '', origTbl, '');
        result = lines.join('\n');
      } else {
        result = `${result.trim()}\n\n${origTbl}`;
      }
    });
  }

  result = repairFigures(repairMarkdownTables(result));
  const origFigs = extractFigures(originalText || '');
  if (origFigs.length > 0) {
    const currentNums = new Set(extractFigures(result).map((f) => f.num));
    const origLen = Math.max(1, String(originalText || '').length);
    for (const { num, caption } of origFigs) {
      if (currentNums.has(num)) continue;
      const pos = String(originalText || '').indexOf(caption);
      const ratio = pos >= 0 ? pos / origLen : 1.0;
      const paras = result.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
      const insertIdx = Math.min(paras.length, Math.max(0, Math.round(ratio * paras.length)));
      paras.splice(insertIdx, 0, caption);
      result = paras.join('\n\n');
    }
  }

  return result.replace(/\n{3,}/g, '\n\n').trim();
}

export const restoreAndRepairTablesAndFigures = restoreAndRepairTables;

/**
 * Render Markdown / structured text (pipe tables, headings, lists, blockquotes, inline styles)
 * into clean TipTap-compatible HTML.
 */
export function textToEditorHtml(rawText) {
  if (!rawText) return '<p></p>';
  const normalized = repairFigures(repairMarkdownTables(rawText));
  const lines = normalized.replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let paraLines = [];
  let i = 0;

  const flushPara = () => {
    if (paraLines.length === 0) return;
    const joined = paraLines.map((l) => renderInlineMarkdown(l)).join('<br/>');
    if (joined.trim()) {
      blocks.push(`<p>${joined}</p>`);
    }
    paraLines = [];
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    const nextLine = i + 1 < lines.length ? lines[i + 1] : '';

    // 1. Markdown pipe table
    if (looksLikePipeRow(line) && isSeparatorRow(nextLine)) {
      flushPara();
      const headers = parseCells(line);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim() !== '' && looksLikePipeRow(lines[i])) {
        bodyRows.push(parseCells(lines[i]));
        i += 1;
      }
      const thead = `<thead><tr>${headers.map((h) => `<th>${renderInlineMarkdown(h)}</th>`).join('')}</tr></thead>`;
      const tbody = bodyRows.length
        ? `<tbody>${bodyRows
            .map(
              (r) =>
                `<tr>${headers.map((_, idx) => `<td>${renderInlineMarkdown(r[idx] ?? '')}</td>`).join('')}</tr>`
            )
            .join('')}</tbody>`
        : '';
      blocks.push(`<table>${thead}${tbody}</table>`);
      continue;
    }

    // 2. Markdown heading (# / ## / ###)
    const hdrMatch = /^(#{1,3})\s+(.+)$/.exec(trimmed);
    if (hdrMatch) {
      flushPara();
      const lvl = Math.min(3, hdrMatch[1].length);
      blocks.push(`<h${lvl}>${renderInlineMarkdown(hdrMatch[2])}</h${lvl}>`);
      i += 1;
      continue;
    }

    // 3. Unordered / Ordered lists
    if (/^[-*•]\s+/.test(trimmed)) {
      flushPara();
      const items = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(`<li><p>${renderInlineMarkdown(lines[i].trim().replace(/^[-*•]\s+/, ''))}</p></li>`);
        i += 1;
      }
      blocks.push(`<ul>${items.join('')}</ul>`);
      continue;
    }
    if (/^\d+\.\s+/.test(trimmed)) {
      flushPara();
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(`<li><p>${renderInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, ''))}</p></li>`);
        i += 1;
      }
      blocks.push(`<ol>${items.join('')}</ol>`);
      continue;
    }

    // 4. Blockquote
    if (trimmed.startsWith('> ')) {
      flushPara();
      blocks.push(`<blockquote><p>${renderInlineMarkdown(trimmed.slice(2))}</p></blockquote>`);
      i += 1;
      continue;
    }

    if (trimmed === '') {
      flushPara();
    } else {
      paraLines.push(line);
    }
    i += 1;
  }
  flushPara();

  return blocks.length > 0 ? blocks.join('') : '<p></p>';
}

function hasUnrenderedMarkdownOrFigureOrTable(rawText) {
  const s = String(rawText || '');
  if (!s.trim()) return false;
  // Pipe table rows
  const lines = s.split('\n');
  if (lines.some((ln) => looksLikePipeRow(ln))) return true;
  // Scattered figure caption inside a longer paragraph or multiple lines
  if (INLINE_FIG_SPLIT_RE.test(s) || (lines.length > 1 && lines.some((ln) => FIG_CAP_RE.test(ln.trim())))) {
    INLINE_FIG_SPLIT_RE.lastIndex = 0;
    return true;
  }
  INLINE_FIG_SPLIT_RE.lastIndex = 0;
  // Unrendered Markdown headings, lists, blockquotes, bold, italic, code
  if (lines.some((ln) => /^(#{1,3}|[-*•]|\d+\.|>)\s+/.test(ln.trim()))) return true;
  if (/\*\*[^*]+\*\*|__[^_]+__|(^|[^*])\*[^*\n]+\*(?!\*)|`[^`\n]+`/.test(s)) return true;
  return false;
}

/**
 * Inspect live TipTap HTML and ONLY fix/render nodes that contain unrendered tables,
 * scattered figure captions, or unrendered Markdown, leaving already-rendered nodes
 * (<table>, <h1>-<h3>, <ul>, <ol>, normal prose) untouched.
 * Also restores any dropped tables/figures from `originalSnapshotText` if missing.
 */
export function fixUnrenderedTablesFiguresAndMarkdownInHtml(currentHtml, originalSnapshotText = '') {
  if (!currentHtml) return { html: '<p></p>', fixedCount: 0 };

  const doc = new DOMParser().parseFromString(currentHtml, 'text/html');
  const alreadyRenderedTags = new Set(['table', 'ul', 'ol', 'h1', 'h2', 'h3', 'h4', 'blockquote']);
  const outChunks = [];
  let fixedCount = 0;

  Array.from(doc.body.children).forEach((child) => {
    const tag = child.tagName.toLowerCase();
    if (alreadyRenderedTags.has(tag)) {
      outChunks.push(child.outerHTML);
      return;
    }

    // Extract text preserving <br> as newlines
    const clone = child.cloneNode(true);
    clone.querySelectorAll('br').forEach((br) => br.replaceWith('\n'));
    const plain = (clone.textContent || '').trim();

    if (hasUnrenderedMarkdownOrFigureOrTable(plain)) {
      fixedCount += 1;
      outChunks.push(textToEditorHtml(plain));
    } else {
      outChunks.push(child.outerHTML);
    }
  });

  let updatedHtml = outChunks.join('') || currentHtml;

  // Check if original snapshot had tables or figures that were completely dropped
  if (originalSnapshotText) {
    const updatedDoc = new DOMParser().parseFromString(updatedHtml, 'text/html');
    const existingTableHeaders = new Set(
      Array.from(updatedDoc.body.querySelectorAll('table')).map((tbl) =>
        (tbl.querySelector('th, td')?.textContent || '').trim().toLowerCase()
      )
    );
    const origTables = extractMarkdownTables(originalSnapshotText);
    const missingTables = origTables.filter((t) => {
      const hdr = (parseCells(t.split('\n')[0])[0] || '').toLowerCase();
      return hdr && !existingTableHeaders.has(hdr);
    });

    const currentPlainAll = updatedDoc.body.textContent || '';
    const origFigs = extractFigures(originalSnapshotText);
    const missingFigs = origFigs.filter(({ num }) => !new RegExp(`Fig(?:ure)?\\.?\\s*${num}\\b`, 'i').test(currentPlainAll));

    if (missingTables.length > 0 || missingFigs.length > 0) {
      fixedCount += missingTables.length + missingFigs.length;
      const appendHtml = [...missingTables, ...missingFigs.map((f) => f.caption)]
        .map((blk) => textToEditorHtml(blk))
        .join('');
      updatedHtml = `${updatedHtml}${appendHtml}`;
    }
  }

  return { html: updatedHtml, fixedCount };
}

/**
 * Convert TipTap HTML into clean Markdown/text while preserving <table> blocks as
 * Markdown pipe tables instead of flattening cells with editor.getText().
 */
export function editorToMarkdownText(editor) {
  if (!editor) return '';
  const html = editor.getHTML();
  if (!html || !html.includes('<table')) {
    return editor.getText();
  }
  try {
    const doc = new DOMParser().parseFromString(html, 'text/html');
    const blocks = [];

    const serializeTable = (tableEl) => {
      const rows = Array.from(tableEl.querySelectorAll('tr'));
      if (rows.length === 0) return '';
      const parsedRows = rows.map((tr) =>
        Array.from(tr.querySelectorAll('th, td')).map((cell) =>
          (cell.textContent || '').replace(/\s+/g, ' ').trim()
        )
      );
      const colCount = Math.max(2, ...parsedRows.map((r) => r.length));
      const mdRows = [
        normalizeRow(parsedRows[0], colCount),
        `| ${Array.from({ length: colCount }, () => '---').join(' | ')} |`,
        ...parsedRows.slice(1).map((r) => normalizeRow(r, colCount)),
      ];
      return mdRows.join('\n');
    };

    const serializeParagraphHtml = (el) => {
      const clone = el.cloneNode(true);
      clone.querySelectorAll('br').forEach((br) => br.replaceWith('\n'));
      return (clone.textContent || '').trim();
    };

    Array.from(doc.body.children).forEach((child) => {
      const tag = child.tagName.toLowerCase();
      if (tag === 'table') {
        const tblMd = serializeTable(child);
        if (tblMd) blocks.push(tblMd);
      } else if (tag === 'ul' || tag === 'ol') {
        const items = Array.from(child.querySelectorAll('li')).map((li, i) =>
          `${tag === 'ol' ? `${i + 1}.` : '-'} ${(li.textContent || '').trim()}`
        );
        if (items.length) blocks.push(items.join('\n'));
      } else {
        const txt = serializeParagraphHtml(child);
        if (txt) blocks.push(txt);
      }
    });

    return blocks.join('\n\n') || editor.getText();
  } catch {
    return editor.getText();
  }
}
