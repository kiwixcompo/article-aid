"""
Export Service — generates Publication-Grade Word (.docx), PDF, and Markdown exports of an article.

Features:
  - Deep HTML parsing (converts HTML p, strong, em, h1-h4, lists, blockquotes, tables into true docx runs)
  - Eliminates raw HTML tags (<p>, </p>, <br/>) and token artifacts (__CORE_TOKEN_X__)
  - Journal Formatting Presets (APA 7th, IEEE Transactions, Nature/Springer, Elsevier, ACM)
  - True academic hanging indents for reference lists
  - Markdown sanitizer converting HTML to clean GFM Markdown
"""

from __future__ import annotations

import io
import re
import html
from typing import Any, Optional, List, Dict
import bs4

# ---------------------------------------------------------------------------
# Journal Template Configuration
# ---------------------------------------------------------------------------
JOURNAL_TEMPLATES = {
    "researchgate": {
        "id": "researchgate",
        "name": "ResearchGate Preprint",
        "font_family": "Arial",
        "font_size": 11,
        "line_spacing": 1.15,
        "space_after": 8,
        "margins_in": 1.0,
        "title_size": 18,
        "title_bold": True,
        "title_align": "center",
        "heading_prefix": "none",
        "reference_style": "hanging",
        "columns": 1,
    },
    "apa": {
        "id": "apa",
        "name": "APA 7th Edition (Standard Academic)",
        "font_family": "Times New Roman",
        "font_size": 12,
        "line_spacing": 1.5,
        "space_after": 6,
        "margins_in": 1.0,
        "title_size": 16,
        "title_bold": True,
        "title_align": "center",
        "heading_prefix": "none",
        "reference_style": "hanging",
        "columns": 1,
    },
    "ieee": {
        "id": "ieee",
        "name": "IEEE Transactions",
        "font_family": "Times New Roman",
        "font_size": 10,
        "line_spacing": 1.05,
        "space_after": 4,
        "margins_in": 0.75,
        "title_size": 20,
        "title_bold": True,
        "title_align": "center",
        "heading_prefix": "roman",  # I. INTRODUCTION
        "reference_style": "bracket",
        "columns": 2,
    },
    "nature": {
        "id": "nature",
        "name": "Nature / Springer",
        "font_family": "Arial",
        "font_size": 10.5,
        "line_spacing": 1.15,
        "space_after": 5,
        "margins_in": 1.0,
        "title_size": 18,
        "title_bold": True,
        "title_align": "left",
        "heading_prefix": "number",  # 1. Introduction
        "reference_style": "number",
        "columns": 1,
    },
    "elsevier": {
        "id": "elsevier",
        "name": "Elsevier / ScienceDirect",
        "font_family": "Times New Roman",
        "font_size": 11,
        "line_spacing": 1.5,
        "space_after": 6,
        "margins_in": 1.0,
        "title_size": 17,
        "title_bold": True,
        "title_align": "left",
        "heading_prefix": "decimal",  # 1.1 Introduction
        "reference_style": "hanging",
        "columns": 1,
    },
    "acm": {
        "id": "acm",
        "name": "ACM SIGCHI / Conference",
        "font_family": "Times New Roman",
        "font_size": 10,
        "line_spacing": 1.1,
        "space_after": 4,
        "margins_in": 0.75,
        "title_size": 18,
        "title_bold": True,
        "title_align": "center",
        "heading_prefix": "number",
        "reference_style": "bracket",
        "columns": 2,
    },
}

ROMAN_NUMERALS = [
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX",
]


def _clean_token_artifacts(text: str) -> str:
    """Strip stray tokens like __AID_TOKEN_X__, __CORE_TOKEN_X__, and trailing underscores."""
    if not text:
        return ""
    text = re.sub(r"__AID_TOKEN_\d+__", "", text)
    text = re.sub(r"__CORE_TOKEN_\d+__", "", text)
    text = re.sub(r"__+", "", text)
    return text


def _clean_html_for_markdown(html_str: str) -> str:
    """Converts raw HTML into clean, readable GitHub-Flavored Markdown."""
    if not html_str:
        return ""
    soup = bs4.BeautifulSoup(html_str, "html.parser")

    # Replace breaks
    for br in soup.find_all("br"):
        br.replace_with("\n")

    # Replace strong/b
    for b in soup.find_all(["strong", "b"]):
        b.replace_with(f"**{b.get_text()}**")

    # Replace em/i
    for i in soup.find_all(["em", "i"]):
        i.replace_with(f"*{i.get_text()}*")

    # Replace headers
    for h1 in soup.find_all("h1"):
        h1.replace_with(f"\n# {h1.get_text()}\n")
    for h2 in soup.find_all("h2"):
        h2.replace_with(f"\n## {h2.get_text()}\n")
    for h3 in soup.find_all("h3"):
        h3.replace_with(f"\n### {h3.get_text()}\n")

    # Replace list items
    for li in soup.find_all("li"):
        li.replace_with(f"\n- {li.get_text()}")

    # Replace paragraphs
    paras = []
    for p in soup.find_all("p"):
        t = p.get_text().strip()
        if t:
            paras.append(t)

    if paras:
        result = "\n\n".join(paras)
    else:
        result = soup.get_text()

    result = _clean_token_artifacts(result)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


class HtmlToDocxParser:
    """
    Parses rich HTML from section editors and renders native, beautifully styled
    python-docx paragraphs, headings, runs, lists, and tables.
    """

    def __init__(self, doc: Any, font_family: str, font_size_pt: float, line_spacing: float, space_after_pt: float):
        self.doc = doc
        self.font_family = font_family
        self.font_size_pt = font_size_pt
        self.line_spacing = line_spacing
        self.space_after_pt = space_after_pt

    def parse_html_to_doc(self, html_content: str, is_abstract: bool = False):
        if not html_content or not html_content.strip():
            return

        # Pre-clean stray token markers
        cleaned_html = _clean_token_artifacts(html_content)

        soup = bs4.BeautifulSoup(cleaned_html, "html.parser")
        block_tags = ["p", "h1", "h2", "h3", "h4", "ul", "ol", "blockquote", "table"]
        elements = soup.find_all(block_tags)

        if not elements:
            # Fallback for plain text without HTML wrapper
            lines = [l.strip() for l in cleaned_html.split("\n\n") if l.strip()]
            for line in lines:
                p = self.doc.add_paragraph()
                self._format_paragraph(p, is_abstract=is_abstract)
                run = p.add_run(line)
                self._format_run(run)
            return

        for elem in elements:
            tag_name = elem.name.lower()

            if tag_name == "p":
                text = elem.get_text().strip()
                if not text:
                    continue
                p = self.doc.add_paragraph()
                self._format_paragraph(p, is_abstract=is_abstract)
                self._process_inline_children(elem, p, is_abstract=is_abstract)

            elif tag_name in ("h1", "h2", "h3", "h4"):
                level_map = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}
                lvl = level_map.get(tag_name, 2)
                h_text = elem.get_text().strip()
                if h_text:
                    h = self.doc.add_heading(level=lvl)
                    self._format_subheading(h, lvl)
                    run = h.add_run(h_text)
                    self._format_run(run, bold=True, size_offset=(2 if lvl <= 2 else 1))

            elif tag_name in ("ul", "ol"):
                style_name = "List Bullet" if tag_name == "ul" else "List Number"
                for li in elem.find_all("li", recursive=False):
                    li_text = li.get_text().strip()
                    if li_text:
                        p = self.doc.add_paragraph(style=style_name)
                        self._format_paragraph(p, space_after=3)
                        self._process_inline_children(li, p)

            elif tag_name == "blockquote":
                b_text = elem.get_text().strip()
                if b_text:
                    from docx.shared import Inches
                    p = self.doc.add_paragraph()
                    self._format_paragraph(p)
                    p.paragraph_format.left_indent = Inches(0.5)
                    p.paragraph_format.right_indent = Inches(0.5)
                    self._process_inline_children(elem, p, italic_override=True)

            elif tag_name == "table":
                self._render_table(elem)

    def _process_inline_children(self, parent_elem: Any, paragraph: Any, is_abstract: bool = False, italic_override: bool = False):
        from docx.shared import Pt, RGBColor

        for child in parent_elem.contents:
            if isinstance(child, bs4.element.NavigableString):
                text_val = str(child)
                text_val = _clean_token_artifacts(text_val)
                if text_val:
                    run = paragraph.add_run(text_val)
                    self._format_run(run, italic=italic_override)
            elif isinstance(child, bs4.element.Tag):
                tag = child.name.lower()
                text_val = _clean_token_artifacts(child.get_text())
                if not text_val and tag != "br":
                    continue

                if tag == "br":
                    paragraph.add_run().add_break()
                elif tag in ("strong", "b"):
                    run = paragraph.add_run(text_val)
                    self._format_run(run, bold=True, italic=italic_override)
                elif tag in ("em", "i"):
                    run = paragraph.add_run(text_val)
                    self._format_run(run, italic=True)
                elif tag == "u":
                    run = paragraph.add_run(text_val)
                    run.underline = True
                    self._format_run(run, italic=italic_override)
                elif tag == "code":
                    run = paragraph.add_run(text_val)
                    run.font.name = "Consolas"
                    run.font.size = Pt(self.font_size_pt - 1.5)
                    run.font.color.rgb = RGBColor(70, 70, 70)
                elif tag == "sup":
                    run = paragraph.add_run(text_val)
                    run.font.superscript = True
                    self._format_run(run)
                elif tag == "sub":
                    run = paragraph.add_run(text_val)
                    run.font.subscript = True
                    self._format_run(run)
                elif tag == "a":
                    run = paragraph.add_run(text_val)
                    run.underline = True
                    run.font.color.rgb = RGBColor(30, 80, 180)
                    self._format_run(run)
                else:
                    run = paragraph.add_run(text_val)
                    self._format_run(run, italic=italic_override)

    def _render_table(self, table_elem: Any):
        from docx.shared import Pt, Inches, RGBColor

        rows = table_elem.find_all("tr")
        if not rows:
            return

        max_cols = max(len(r.find_all(["td", "th"])) for r in rows)
        if max_cols == 0:
            return

        table = self.doc.add_table(rows=len(rows), cols=max_cols)
        table.style = "Table Grid"

        for row_idx, r in enumerate(rows):
            cells = r.find_all(["th", "td"])
            for col_idx, c in enumerate(cells):
                if col_idx < max_cols:
                    cell = table.cell(row_idx, col_idx)
                    cell.text = _clean_token_artifacts(c.get_text().strip())
                    for p in cell.paragraphs:
                        p.paragraph_format.space_after = Pt(2)
                        p.paragraph_format.line_spacing = 1.05
                        for run in p.runs:
                            run.font.name = self.font_family
                            run.font.size = Pt(self.font_size_pt - 1.5)
                            if c.name == "th" or row_idx == 0:
                                run.bold = True
                                run.font.color.rgb = RGBColor(20, 20, 20)

        # Spacing after table
        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(6)

    def _format_paragraph(self, paragraph: Any, space_after: Optional[float] = None, is_abstract: bool = False):
        from docx.shared import Pt, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        sa = space_after if space_after is not None else self.space_after_pt
        paragraph.paragraph_format.space_after = Pt(sa)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.line_spacing = self.line_spacing

        if is_abstract:
            paragraph.paragraph_format.left_indent = Inches(0.4)
            paragraph.paragraph_format.right_indent = Inches(0.4)

    def _format_subheading(self, heading_para: Any, level: int):
        from docx.shared import Pt
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        heading_para.paragraph_format.space_before = Pt(10 if level == 2 else 6)
        heading_para.paragraph_format.space_after = Pt(4)
        heading_para.paragraph_format.keep_with_next = True
        heading_para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    def _format_run(self, run: Any, bold: bool = False, italic: bool = False, size_offset: float = 0):
        from docx.shared import Pt, RGBColor

        run.font.name = self.font_family
        run.font.size = Pt(self.font_size_pt + size_offset)
        run.font.color.rgb = RGBColor(20, 20, 20)  # Professional near-black
        if bold:
            run.bold = True
        if italic:
            run.italic = True


def _render_author_block(
    doc: Any,
    authors: List[Dict[str, Any]],
    tpl: Dict[str, Any],
    font_family: str,
    font_size: float,
    target_journal: str,
):
    from docx.shared import Pt, RGBColor, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    tpl_id = tpl["id"]

    if tpl_id == "ieee" and len(authors) > 1:
        # IEEE Multi-Column Author Table
        table = doc.add_table(rows=1, cols=min(3, len(authors)))
        table.autofit = True
        row = table.rows[0]
        for idx, a in enumerate(authors[:3]):
            cell = row.cells[idx]
            cp = cell.paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_after = Pt(2)
            cp.paragraph_format.line_spacing = 1.05

            r_name = cp.add_run(a.get("name", "Author"))
            r_name.bold = True
            r_name.font.name = font_family
            r_name.font.size = Pt(font_size)
            r_name.font.color.rgb = RGBColor(15, 23, 42)

            dept_inst = "\n".join(filter(None, [a.get("department"), a.get("institution")]))
            if dept_inst:
                r_dept = cp.add_run(f"\n{dept_inst}")
                r_dept.italic = True
                r_dept.font.name = font_family
                r_dept.font.size = Pt(font_size - 1.5)
                r_dept.font.color.rgb = RGBColor(60, 60, 60)

            if a.get("email"):
                r_email = cp.add_run(f"\n{a['email']}")
                r_email.font.name = "Consolas"
                r_email.font.size = Pt(font_size - 2)
                r_email.font.color.rgb = RGBColor(90, 90, 90)

        spacer = doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(8)

    elif tpl_id in ("nature", "elsevier"):
        # Nature / Elsevier Superscript Style
        p_names = doc.add_paragraph()
        if tpl["title_align"] == "center":
            p_names.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_names.paragraph_format.space_after = Pt(4)

        for idx, a in enumerate(authors):
            r_name = p_names.add_run(a.get("name", "Author"))
            r_name.bold = True
            r_name.font.name = font_family
            r_name.font.size = Pt(font_size + 0.5)

            sup_char = chr(97 + idx) if tpl_id == "elsevier" else str(idx + 1)
            if a.get("is_corresponding"):
                sup_char += "*"
            r_sup = p_names.add_run(sup_char)
            r_sup.font.superscript = True
            r_sup.font.name = font_family

            if idx < len(authors) - 1:
                p_names.add_run(", ")

        for idx, a in enumerate(authors):
            sup_char = chr(97 + idx) if tpl_id == "elsevier" else str(idx + 1)
            dept_inst = ", ".join(filter(None, [a.get("department"), a.get("institution")]))
            if dept_inst:
                p_aff = doc.add_paragraph()
                if tpl["title_align"] == "center":
                    p_aff.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_aff.paragraph_format.space_after = Pt(2)

                r_idx = p_aff.add_run(f"{sup_char} ")
                r_idx.font.superscript = True
                r_idx.font.name = font_family

                r_text = p_aff.add_run(dept_inst)
                r_text.italic = True
                r_text.font.name = font_family
                r_text.font.size = Pt(font_size - 1.5)
                r_text.font.color.rgb = RGBColor(80, 80, 80)

        corr = next((a for a in authors if a.get("is_corresponding") and a.get("email")), None)
        if corr:
            p_corr = doc.add_paragraph()
            p_corr.paragraph_format.space_after = Pt(10)
            if tpl["title_align"] == "center":
                p_corr.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rc = p_corr.add_run(f"*Corresponding author: {corr['email']}")
            rc.font.name = font_family
            rc.font.size = Pt(font_size - 2)
            rc.font.color.rgb = RGBColor(100, 100, 100)

    else:
        # APA 7th / ACM / Standard Author Block
        for a in authors:
            p = doc.add_paragraph()
            if tpl["title_align"] == "center":
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(2)

            r_name = p.add_run(a.get("name", "Author"))
            r_name.bold = True
            r_name.font.name = font_family
            r_name.font.size = Pt(font_size)

            dept_inst = ", ".join(filter(None, [a.get("department"), a.get("institution")]))
            if dept_inst:
                p_dept = doc.add_paragraph()
                if tpl["title_align"] == "center":
                    p_dept.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_dept.paragraph_format.space_after = Pt(2)
                rd = p_dept.add_run(dept_inst)
                rd.font.name = font_family
                rd.font.size = Pt(font_size - 1)
                rd.font.color.rgb = RGBColor(70, 70, 70)

            if a.get("email"):
                p_mail = doc.add_paragraph()
                if tpl["title_align"] == "center":
                    p_mail.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_mail.paragraph_format.space_after = Pt(4)
                rm = p_mail.add_run(a["email"])
                rm.font.name = font_family
                rm.font.size = Pt(font_size - 2)
                rm.font.color.rgb = RGBColor(110, 110, 110)

    # Target Journal Subtitle
    if target_journal:
        meta_p = doc.add_paragraph()
        if tpl["title_align"] == "center":
            meta_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        meta_p.paragraph_format.space_before = Pt(4)
        meta_p.paragraph_format.space_after = Pt(14)
        mrun = meta_p.add_run(f"Prepared for submission to: {target_journal} • Format: {tpl['name']}")
        mrun.font.name = font_family
        mrun.font.size = Pt(9.5)
        mrun.italic = True
        mrun.font.color.rgb = RGBColor(100, 100, 100)


# ---------------------------------------------------------------------------
# DOCX Export
# ---------------------------------------------------------------------------

def export_docx(
    project: dict,
    sections: list[dict],
    references: list[dict],
    template: str = "apa",
) -> bytes:
    """
    Assemble and return a publication-ready Word (.docx) document as raw bytes.

    Parameters
    ----------
    project : dict
        Project info (title, target_journal, journal_profile …).
    sections : list[dict]
        Ordered list of {name, content} dicts.
    references : list[dict]
        List of reference dicts (formatted_apa, raw_text, doi, etc.).
    template : str
        Journal style identifier ("apa", "ieee", "nature", "elsevier", "acm").

    Returns
    -------
    bytes
        Raw .docx file bytes.
    """
    try:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError as exc:
        raise ImportError(
            "python-docx is required for DOCX export. Install it with: pip install python-docx"
        ) from exc

    tpl = JOURNAL_TEMPLATES.get(template.lower(), JOURNAL_TEMPLATES["apa"])

    doc = Document()

    # Set page margins based on template
    margins = Inches(tpl["margins_in"])
    for s in doc.sections:
        s.top_margin = margins
        s.bottom_margin = margins
        s.left_margin = margins
        s.right_margin = margins
        s.different_first_page_header_footer = True

        # Running header on subsequent pages
        header = s.header
        hp = header.paragraphs[0]
        hp.text = f"{project.get('title', 'Academic Manuscript')[:60]}..."
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for r in hp.runs:
            r.font.name = tpl["font_family"]
            r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(120, 120, 120)

    font_family = tpl["font_family"]
    font_size = tpl["font_size"]
    line_spacing = tpl["line_spacing"]
    space_after = tpl["space_after"]

    parser = HtmlToDocxParser(
        doc=doc,
        font_family=font_family,
        font_size_pt=font_size,
        line_spacing=line_spacing,
        space_after_pt=space_after,
    )

    # -----------------------------------------------------------------------
    # Document Header: Title, Target Journal, Author Block
    # -----------------------------------------------------------------------
    title_text = project.get("title", "Untitled Manuscript").strip()
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(12)
    title_p.paragraph_format.space_after = Pt(8)
    if tpl["title_align"] == "center":
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        title_p.alignment = WD_ALIGN_PARAGRAPH.LEFT

    title_run = title_p.add_run(title_text)
    title_run.font.name = font_family
    title_run.font.size = Pt(tpl["title_size"])
    title_run.bold = tpl["title_bold"]
    title_run.font.color.rgb = RGBColor(15, 23, 42)

    # Target Journal & Manuscript Metadata
    target_journal = project.get("target_journal") or project.get("journal_name") or ""
    authors = project.get("authors") or []
    if not authors and project.get("author_name"):
        authors = [{
            "name": project["author_name"],
            "department": project.get("author_department", ""),
            "institution": project.get("author_institution", ""),
            "email": project.get("author_email", ""),
            "is_corresponding": True,
        }]

    if not authors:
        authors = [{
            "name": "Primary Investigator & Research Co-Authors",
            "department": "Department of Computer Science & Engineering",
            "institution": "Academic Research Institute",
            "email": "",
            "is_corresponding": True,
        }]

    # Render Author(s) and Affiliations based on Template Style
    _render_author_block(doc, authors, tpl, font_family, font_size, target_journal)

    # Decorative Rule / Border for IEEE or Nature
    if tpl["id"] in ("ieee", "nature"):
        rule_p = doc.add_paragraph()
        rule_p.paragraph_format.space_after = Pt(12)
        rrun = rule_p.add_run("―" * (55 if tpl["id"] == "ieee" else 45))
        rrun.font.color.rgb = RGBColor(180, 180, 180)
        if tpl["title_align"] == "center":
            rule_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rule_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # -----------------------------------------------------------------------
    # Sections Loop
    # -----------------------------------------------------------------------
    is_two_col = tpl.get("columns", 1) == 2
    switched_to_body_columns = False

    for idx, sec in enumerate(sections):
        sec_name = sec.get("name", "Section").strip()
        sec_content = sec.get("content", "").strip()
        is_abstract = sec_name.lower() == "abstract"

        if is_two_col and not switched_to_body_columns and not is_abstract:
            from docx.enum.section import WD_SECTION_START
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn

            body_sec = doc.add_section(WD_SECTION_START.CONTINUOUS)
            body_sec.top_margin = margins
            body_sec.bottom_margin = margins
            body_sec.left_margin = margins
            body_sec.right_margin = margins
            body_sec.different_first_page_header_footer = True

            sectPr = body_sec._sectPr
            cols = sectPr.xpath('./w:cols')
            if cols:
                col = cols[0]
            else:
                col = OxmlElement('w:cols')
                sectPr.append(col)
            col.set(qn('w:num'), '2')
            col.set(qn('w:space'), '720')

            switched_to_body_columns = True

        # Format Heading Text by template
        prefix_style = tpl["heading_prefix"]
        if is_abstract:
            display_heading = "Abstract"
        elif prefix_style == "roman":
            roman = ROMAN_NUMERALS[idx] if idx < len(ROMAN_NUMERALS) else f"{idx + 1}"
            display_heading = f"{roman}.  {sec_name.upper()}"
        elif prefix_style == "number":
            display_heading = f"{idx + 1}.  {sec_name}"
        elif prefix_style == "decimal":
            display_heading = f"{idx + 1}. {sec_name}"
        else:
            display_heading = sec_name

        # Section Heading Paragraph
        h_p = doc.add_paragraph()
        h_p.paragraph_format.space_before = Pt(14 if idx > 0 else 6)
        h_p.paragraph_format.space_after = Pt(6)
        h_p.paragraph_format.keep_with_next = True

        if is_abstract and tpl["title_align"] == "center":
            h_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            h_p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        hrun = h_p.add_run(display_heading)
        hrun.font.name = font_family
        hrun.font.size = Pt(font_size + 1.5 if not is_abstract else font_size + 0.5)
        hrun.bold = True
        hrun.font.color.rgb = RGBColor(15, 23, 42)

        # Body parsing
        if sec_content:
            parser.parse_html_to_doc(sec_content, is_abstract=is_abstract)
        else:
            empty_p = doc.add_paragraph()
            empty_p.paragraph_format.space_after = Pt(space_after)
            er = empty_p.add_run("[Section content not yet drafted]")
            er.font.name = font_family
            er.font.size = Pt(font_size)
            er.italic = True
            er.font.color.rgb = RGBColor(160, 160, 160)

    # -----------------------------------------------------------------------
    # References Section
    # -----------------------------------------------------------------------
    if references:
        ref_h_p = doc.add_paragraph()
        ref_h_p.paragraph_format.space_before = Pt(18)
        ref_h_p.paragraph_format.space_after = Pt(8)
        ref_h_p.paragraph_format.keep_with_next = True

        ref_title = "REFERENCES" if tpl["id"] == "ieee" else "References"
        if tpl["heading_prefix"] == "roman":
            roman = ROMAN_NUMERALS[len(sections)] if len(sections) < len(ROMAN_NUMERALS) else "X"
            ref_title = f"{roman}.  REFERENCES"

        ref_run = ref_h_p.add_run(ref_title)
        ref_run.font.name = font_family
        ref_run.font.size = Pt(font_size + 1.5)
        ref_run.bold = True
        ref_run.font.color.rgb = RGBColor(15, 23, 42)

        for ref_idx, ref in enumerate(references):
            ref_text = (
                ref.get("formatted_apa")
                or ref.get("formatted_mla")
                or ref.get("formatted_vancouver")
                or ref.get("raw_text")
                or ref.get("doi")
                or ""
            ).strip()

            ref_text = _clean_token_artifacts(ref_text)
            if not ref_text:
                continue

            ref_p = doc.add_paragraph()
            ref_p.paragraph_format.space_after = Pt(5)
            ref_p.paragraph_format.line_spacing = line_spacing

            # Hanging Indent (Standard Academic Reference Format)
            if tpl["reference_style"] in ("hanging", "number"):
                ref_p.paragraph_format.left_indent = Inches(0.4)
                ref_p.paragraph_format.first_line_indent = Inches(-0.4)
                r_run = ref_p.add_run(ref_text)
            else:
                # IEEE / ACM Bracket Numbered: [1] Author, Title...
                ref_p.paragraph_format.left_indent = Inches(0.35)
                ref_p.paragraph_format.first_line_indent = Inches(-0.35)
                bracket_prefix = f"[{ref_idx + 1}]\t"
                r_num = ref_p.add_run(bracket_prefix)
                r_num.bold = True
                r_num.font.name = font_family
                r_num.font.size = Pt(font_size - 0.5)
                r_run = ref_p.add_run(ref_text)

            r_run.font.name = font_family
            r_run.font.size = Pt(font_size - 0.5)
            r_run.font.color.rgb = RGBColor(30, 30, 30)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PDF Export (WeasyPrint when available, ReportLab native fallback)
# ---------------------------------------------------------------------------
try:
    import weasyprint as _weasyprint
    _WEASYPRINT_AVAILABLE = True
except Exception:
    _WEASYPRINT_AVAILABLE = False


def _rl_escape(text: str) -> str:
    """Escape XML special characters for ReportLab Paragraph markup."""
    if not text:
        return ""
    return html.escape(text, quote=False)


def _rl_inline_markup(elem: Any) -> str:
    """Convert a BeautifulSoup inline element tree to safe ReportLab XML markup."""
    parts: list[str] = []
    for child in elem.contents:
        if isinstance(child, bs4.element.NavigableString):
            txt = _clean_token_artifacts(str(child))
            if txt:
                parts.append(_rl_escape(txt))
        elif isinstance(child, bs4.element.Tag):
            tag = child.name.lower()
            if tag == "br":
                parts.append("<br/>")
                continue
            inner = _rl_inline_markup(child)
            if not inner.strip():
                continue
            if tag in ("strong", "b"):
                parts.append(f"<b>{inner}</b>")
            elif tag in ("em", "i"):
                parts.append(f"<i>{inner}</i>")
            elif tag == "u":
                parts.append(f"<u>{inner}</u>")
            elif tag == "code":
                parts.append(f'<font name="Courier">{inner}</font>')
            elif tag == "sup":
                parts.append(f"<super>{inner}</super>")
            elif tag == "sub":
                parts.append(f"<sub>{inner}</sub>")
            elif tag == "a":
                parts.append(f'<font color="#1E50B4"><u>{inner}</u></font>')
            else:
                parts.append(inner)
    return "".join(parts)


def _safe_rl_paragraph(markup: str, style: Any, fallback_plain: str = ""):
    """Create a ReportLab Paragraph, falling back to escaped plain text on malformed markup."""
    from reportlab.platypus import Paragraph

    try:
        return Paragraph(markup, style)
    except Exception:
        plain = fallback_plain or re.sub(r"<[^>]+>", " ", markup)
        return Paragraph(_rl_escape(_clean_token_artifacts(plain)), style)


def export_article_pdf(
    project: dict,
    sections: list[dict],
    references: list[dict],
    template: str = "apa",
) -> bytes:
    """
    Generate a clean, publication-grade PDF of the manuscript using ReportLab.
    Cross-platform with zero external native binary dependencies.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            HRFlowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:
        raise ImportError(
            "reportlab is required for PDF export. Install it with: pip install reportlab"
        ) from exc

    tpl = JOURNAL_TEMPLATES.get((template or "apa").lower(), JOURNAL_TEMPLATES["apa"])
    is_sans = tpl["font_family"].lower() == "arial"
    body_font = "Helvetica" if is_sans else "Times-Roman"
    bold_font = "Helvetica-Bold" if is_sans else "Times-Bold"
    italic_font = "Helvetica-Oblique" if is_sans else "Times-Italic"

    margin_pts = tpl["margins_in"] * inch
    buf = io.BytesIO()
    title_text = _clean_token_artifacts(project.get("title") or "Untitled Manuscript").strip()

    def _draw_page_chrome(canvas_obj, doc_obj):
        canvas_obj.saveState()
        canvas_obj.setFont(body_font, 8.5)
        canvas_obj.setFillColor(colors.HexColor("#6B7280"))
        page_num = canvas_obj.getPageNumber()
        if page_num > 1:
            short_title = title_text[:65] + ("..." if len(title_text) > 65 else "")
            canvas_obj.drawString(margin_pts, letter[1] - 0.55 * inch, short_title)
        canvas_obj.drawRightString(letter[0] - margin_pts, 0.5 * inch, f"Page {page_num}")
        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=margin_pts,
        rightMargin=margin_pts,
        topMargin=margin_pts,
        bottomMargin=margin_pts,
        title=title_text,
        author=project.get("author_name") or "ArticleAid Author",
    )

    styles = getSampleStyleSheet()
    title_align = TA_CENTER if tpl["title_align"] == "center" else TA_LEFT

    title_style = ParagraphStyle(
        "ManuscriptTitle",
        parent=styles["Title"],
        fontName=bold_font,
        fontSize=min(20, max(15, tpl["title_size"])),
        leading=min(24, max(19, tpl["title_size"] + 4)),
        alignment=title_align,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=8,
    )
    author_style = ParagraphStyle(
        "AuthorNames",
        fontName=bold_font,
        fontSize=10.5,
        leading=14,
        alignment=title_align,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=3,
    )
    affil_style = ParagraphStyle(
        "AuthorAffil",
        fontName=italic_font,
        fontSize=9.5,
        leading=12.5,
        alignment=title_align,
        textColor=colors.HexColor("#475569"),
        spaceAfter=3,
    )
    subtitle_style = ParagraphStyle(
        "JournalSub",
        fontName=italic_font,
        fontSize=9,
        leading=12,
        alignment=title_align,
        textColor=colors.HexColor("#64748B"),
        spaceAfter=10,
    )
    base_fs = max(10.0, min(12.0, float(tpl["font_size"])))
    leading = round(base_fs * max(1.25, min(1.55, float(tpl["line_spacing"]))), 1)

    h1_style = ParagraphStyle(
        "SecHeading",
        fontName=bold_font,
        fontSize=base_fs + 2,
        leading=base_fs + 6,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=12,
        spaceAfter=5,
        keepWithNext=True,
    )
    subh_style = ParagraphStyle(
        "SubHeading",
        fontName=bold_font,
        fontSize=base_fs + 0.5,
        leading=base_fs + 4,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#1E293B"),
        spaceBefore=8,
        spaceAfter=3,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "BodyText",
        fontName=body_font,
        fontSize=base_fs,
        leading=leading,
        alignment=TA_JUSTIFY,
        textColor=colors.HexColor("#141414"),
        spaceAfter=6,
    )
    abstract_style = ParagraphStyle(
        "AbstractBody",
        parent=body_style,
        leftIndent=18,
        rightIndent=18,
        fontSize=base_fs - 0.5,
        leading=leading - 0.5,
        spaceAfter=6,
    )
    quote_style = ParagraphStyle(
        "BlockQuote",
        parent=body_style,
        fontName=italic_font,
        leftIndent=22,
        rightIndent=22,
        textColor=colors.HexColor("#334155"),
    )
    bullet_style = ParagraphStyle(
        "BulletItem",
        parent=body_style,
        leftIndent=18,
        firstLineIndent=-10,
        spaceAfter=3,
    )
    ref_style = ParagraphStyle(
        "ReferenceItem",
        fontName=body_font,
        fontSize=max(9.0, base_fs - 1.0),
        leading=max(12.0, leading - 1.5),
        alignment=TA_LEFT,
        leftIndent=22,
        firstLineIndent=-22,
        textColor=colors.HexColor("#1E1E1E"),
        spaceAfter=4,
    )

    story: list[Any] = []
    story.append(_safe_rl_paragraph(_rl_escape(title_text), title_style, title_text))

    # Authors
    authors = project.get("authors") or []
    if not authors and project.get("author_name"):
        authors = [{
            "name": project["author_name"],
            "department": project.get("author_department", ""),
            "institution": project.get("author_institution", ""),
            "email": project.get("author_email", ""),
            "is_corresponding": True,
        }]

    if authors:
        names_line = ", ".join(a.get("name", "Author").strip() for a in authors if a.get("name"))
        if names_line:
            story.append(_safe_rl_paragraph(_rl_escape(names_line), author_style, names_line))
        seen_affils: list[str] = []
        for a in authors:
            aff = ", ".join(filter(None, [a.get("department", "").strip(), a.get("institution", "").strip()]))
            if aff and aff not in seen_affils:
                seen_affils.append(aff)
        if seen_affils:
            aff_text = " | ".join(seen_affils)
            story.append(_safe_rl_paragraph(_rl_escape(aff_text), affil_style, aff_text))
        corr = next((a for a in authors if a.get("is_corresponding") and a.get("email")), None)
        if corr:
            corr_text = f"Corresponding author: {corr['email']}"
            story.append(_safe_rl_paragraph(_rl_escape(corr_text), affil_style, corr_text))

    target_journal = project.get("target_journal") or project.get("journal_name") or ""
    if target_journal:
        sub_txt = f"Prepared for: {target_journal} ({tpl['name']})"
        story.append(_safe_rl_paragraph(_rl_escape(sub_txt), subtitle_style, sub_txt))

    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=0.75, color=colors.HexColor("#CBD5E1"), spaceAfter=10))

    # Sections
    for idx, sec in enumerate(sections):
        sec_name = (sec.get("name") or f"Section {idx + 1}").strip()
        sec_content = (sec.get("content") or "").strip()
        if sec_name.lower() == "references" and not sec_content and references:
            continue

        is_abstract = sec_name.lower() == "abstract"
        prefix_style = tpl["heading_prefix"]
        if is_abstract:
            display_heading = "Abstract"
        elif prefix_style == "roman":
            roman = ROMAN_NUMERALS[idx] if idx < len(ROMAN_NUMERALS) else str(idx + 1)
            display_heading = f"{roman}. {sec_name.upper()}"
        elif prefix_style in ("number", "decimal"):
            display_heading = f"{idx + 1}. {sec_name}"
        else:
            display_heading = sec_name

        story.append(_safe_rl_paragraph(_rl_escape(display_heading), h1_style, display_heading))

        p_style = abstract_style if is_abstract else body_style
        if not sec_content:
            story.append(
                _safe_rl_paragraph(
                    "<i>[Section content not yet drafted]</i>",
                    p_style,
                    "[Section content not yet drafted]",
                )
            )
            continue

        cleaned_html = _clean_token_artifacts(sec_content)
        soup = bs4.BeautifulSoup(cleaned_html, "html.parser")
        block_tags = ["p", "h1", "h2", "h3", "h4", "ul", "ol", "blockquote", "table"]
        elements = soup.find_all(block_tags)

        if not elements:
            for block in [b.strip() for b in cleaned_html.split("\n\n") if b.strip()]:
                story.append(_safe_rl_paragraph(_rl_escape(block), p_style, block))
            continue

        for elem in elements:
            tag = elem.name.lower()
            if tag == "p":
                if elem.find_parent(["li", "blockquote", "td", "th"]):
                    continue
                plain = _clean_token_artifacts(elem.get_text().strip())
                if not plain:
                    continue
                markup = _rl_inline_markup(elem)
                story.append(_safe_rl_paragraph(markup, p_style, plain))
            elif tag in ("h1", "h2", "h3", "h4"):
                plain = _clean_token_artifacts(elem.get_text().strip())
                if plain:
                    story.append(_safe_rl_paragraph(_rl_escape(plain), subh_style, plain))
            elif tag in ("ul", "ol"):
                for li_idx, li in enumerate(elem.find_all("li", recursive=False), 1):
                    plain = _clean_token_artifacts(li.get_text().strip())
                    if not plain:
                        continue
                    marker = f"{li_idx}." if tag == "ol" else "&bull;"
                    markup = f"{marker} {_rl_inline_markup(li)}"
                    story.append(_safe_rl_paragraph(markup, bullet_style, f"- {plain}"))
            elif tag == "blockquote":
                plain = _clean_token_artifacts(elem.get_text().strip())
                if plain:
                    markup = _rl_inline_markup(elem)
                    story.append(_safe_rl_paragraph(markup, quote_style, plain))
            elif tag == "table":
                rows = elem.find_all("tr")
                if not rows:
                    continue
                max_cols = max((len(r.find_all(["th", "td"])) for r in rows), default=0)
                if max_cols == 0:
                    continue
                table_data = []
                cell_style = ParagraphStyle(
                    "TblCell",
                    fontName=body_font,
                    fontSize=max(8.0, base_fs - 1.5),
                    leading=max(10.5, base_fs + 0.5),
                )
                header_cell_style = ParagraphStyle(
                    "TblHeader",
                    parent=cell_style,
                    fontName=bold_font,
                )
                for r_idx, r in enumerate(rows):
                    row_cells = []
                    cells = r.find_all(["th", "td"])
                    for c_idx in range(max_cols):
                        if c_idx < len(cells):
                            c = cells[c_idx]
                            txt = _clean_token_artifacts(c.get_text().strip())
                            st = header_cell_style if (c.name == "th" or r_idx == 0) else cell_style
                            row_cells.append(_safe_rl_paragraph(_rl_escape(txt), st, txt))
                        else:
                            row_cells.append("")
                    table_data.append(row_cells)
                avail_w = letter[0] - 2 * margin_pts
                col_w = avail_w / max_cols
                rl_table = Table(table_data, colWidths=[col_w] * max_cols, repeatRows=1)
                rl_table.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]))
                story.append(Spacer(1, 4))
                story.append(rl_table)
                story.append(Spacer(1, 6))

    # References
    if references:
        ref_title = "REFERENCES" if tpl["id"] == "ieee" else "References"
        if tpl["heading_prefix"] == "roman":
            roman = ROMAN_NUMERALS[len(sections)] if len(sections) < len(ROMAN_NUMERALS) else "X"
            ref_title = f"{roman}. REFERENCES"
        story.append(_safe_rl_paragraph(_rl_escape(ref_title), h1_style, ref_title))

        for ref_idx, ref in enumerate(references):
            ref_text = (
                ref.get("formatted_apa")
                or ref.get("formatted_mla")
                or ref.get("formatted_vancouver")
                or ref.get("raw_text")
                or ref.get("doi")
                or ""
            ).strip()
            ref_text = _clean_token_artifacts(ref_text)
            if not ref_text:
                continue
            if tpl["reference_style"] in ("hanging", "number"):
                story.append(_safe_rl_paragraph(_rl_escape(ref_text), ref_style, ref_text))
            else:
                line = f"<b>[{ref_idx + 1}]</b> {_rl_escape(ref_text)}"
                story.append(_safe_rl_paragraph(line, ref_style, f"[{ref_idx + 1}] {ref_text}"))

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return buf.getvalue()


def export_pdf(html_content: str) -> bytes:
    """Convert HTML string to a PDF and return raw bytes (WeasyPrint or ReportLab fallback)."""
    if _WEASYPRINT_AVAILABLE:
        pdf_bytes: bytes = _weasyprint.HTML(string=html_content).write_pdf()
        return pdf_bytes

    soup = bs4.BeautifulSoup(html_content or "", "html.parser")
    title = soup.find("h1").get_text().strip() if soup.find("h1") else "Manuscript"
    sections = []
    current_name = "Document"
    current_chunks: list[str] = []
    for elem in soup.find_all(["h1", "h2", "h3", "p", "li", "blockquote", "table"]):
        if elem.name == "h1":
            continue
        if elem.name == "h2":
            if current_chunks:
                sections.append({"name": current_name, "content": "".join(current_chunks)})
                current_chunks = []
            current_name = elem.get_text().strip() or "Section"
        else:
            current_chunks.append(str(elem))
    if current_chunks:
        sections.append({"name": current_name, "content": "".join(current_chunks)})
    return export_article_pdf({"title": title}, sections, [], template="apa")


# ---------------------------------------------------------------------------
# Markdown Export
# ---------------------------------------------------------------------------
def export_markdown(
    project: dict,
    sections: list[dict],
    references: list[dict],
) -> str:
    """Render the article as a clean, publication-ready GitHub-Flavored Markdown string."""
    lines: list[str] = []

    # Title
    title = project.get("title", "Untitled Article")
    lines.append(f"# {title}")
    lines.append("")

    # Authors
    authors = project.get("authors") or []
    if authors:
        author_strs = []
        for a in authors:
            parts = [f"**{a.get('name', 'Author')}**"]
            dept_inst = ", ".join(filter(None, [a.get("department"), a.get("institution")]))
            if dept_inst:
                parts.append(f"*({dept_inst})*")
            if a.get("email"):
                parts.append(f"<{a['email']}>")
            author_strs.append(" ".join(parts))
        lines.append(f"**Authors:** {', '.join(author_strs)}")
        lines.append("")
    elif project.get("author_name"):
        dept = f" *({project['author_department']})*" if project.get("author_department") else ""
        lines.append(f"**Author:** **{project['author_name']}**{dept}")
        lines.append("")

    journal_name = project.get("target_journal") or project.get("journal_name") or ""
    if journal_name:
        lines.append(f"**Target Journal:** {journal_name}")
        lines.append("")

    # Sections
    for sec in sections:
        lines.append(f"## {sec.get('name', 'Section')}")
        lines.append("")
        raw_content = sec.get("content", "")
        clean_md = _clean_html_for_markdown(raw_content)
        lines.append(clean_md if clean_md else "*[Section content not yet drafted]*")
        lines.append("")

    # References
    if references:
        lines.append("## References")
        lines.append("")
        for idx, ref in enumerate(references):
            ref_text = (
                ref.get("formatted_apa")
                or ref.get("formatted_mla")
                or ref.get("formatted_vancouver")
                or ref.get("raw_text")
                or ref.get("doi")
                or ""
            ).strip()
            ref_text = _clean_token_artifacts(ref_text)
            if ref_text:
                lines.append(f"[{idx + 1}] {ref_text}")
        lines.append("")

    return "\n".join(lines)
