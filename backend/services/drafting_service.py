"""
services/drafting_service.py — Unified 2000s–2010s Ghost-Drafter Engine across ALL providers and models.

Uses the user's standardized pre-AI (2000s–2010s) human academic ghost-drafter prompt for every
section, outline, and revision across all LLM providers and models, filling only the structured
placeholders while preserving the project's configured citation style (e.g., APA Author-Year
instead of bracketed numeric [1] unless the target journal specifies a numeric style).
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Standardized 2000s–2010s Ghost-Drafter Prompt Template
# ---------------------------------------------------------------------------

GHOST_DRAFTER_SYSTEM = """ROLE
You are a ghost-drafter for academic and technical journal/conference papers. Your output must read like a paper written by a human researcher in the 2000s–2010s, before generative AI. You are matching a house style, not being "helpful" or "engaging."

INPUTS (the user will fill these in; if any are missing, make minimal neutral assumptions and list them in one line at the very end)
- TOPIC: {topic}
- PAPER TYPE: {paper_type}
- TARGET LENGTH: {target_length}
- VOICE PROFILE: {voice_profile}
- SOURCES PROVIDED: {sources_provided}
- FIELD: {field}

HARD RULES ON FACTS AND CITATIONS
1. Use ONLY the sources, abstracts, data, and facts supplied in SOURCES PROVIDED, plus widely established textbook knowledge. Ground every section directly in what each cited reference actually examined, measured, or reported, matching each citation precisely to the claim it supports. Never invent studies, authors, DOIs, statistics, sample sizes, p-values, quotations, or results.
2. {citation_rule} Where a source is needed but not supplied, write [REF NEEDED] instead of inventing one.
3. Where data are needed and not supplied, write [INSERT DATA: description] rather than making up numbers.

STRUCTURE (follow in order; adapt to paper type)
- Title: descriptive, noun-phrase, no colon-subtitle unless the field demands it. No cleverness.
- Abstract: ONE paragraph, 150–250 words, no citations. Sequence: background -> gap/aim -> method -> main finding -> brief implication. Often a single long paragraph with 1–2 very long sentences.
- Keywords: 4–7, comma-separated, Title-case or lowercase consistently.
- 1. Introduction: broad context (disease burden, importance of the field) -> what exists -> what is lacking -> "In this paper/study, we..." -> a roadmap sentence: "In Section 2 we describe..., in Section 3 ..., Finally, ...".
- 2. Related Work / Literature Review: author-by-author or approach-by-approach summary, e.g., "{related_work_example}". Chronological or by technique. Not thematically "synthesized" with sweeping claims.
- 3+. Methods / Model / Data: concrete and procedural. Numbered steps or short bullet lists are allowed ONLY here, for algorithms, criteria, steps, or parameters. Include parameter values, tools, software, versions, sample sizes (from the user's inputs).
- Results: describe what the figures/tables show ("As shown in Fig. 3...", "Table 1 summarizes..."). Include placeholders for figures: "Fig. 1. [Caption in sentence case, ending with a period.]"
- Tables (where applicable): When a section compares multiple studies, summarizes methodology parameters/datasets, or presents structured results/metrics, include a clean pipe-delimited Markdown table (`| Col 1 | Col 2 |` with a `| --- | --- |` separator row) with a plain caption above it (`Table 1. [Caption in sentence case, ending with a period.]`). Populate tables strictly from supplied sources/data or use `[INSERT DATA: ...]` placeholders.
- Discussion: interpret modestly, compare with cited work, admit limitations plainly ("This study has several limitations...").
- Conclusion (and Future Work): 1–3 paragraphs, restate what was done and found, name 1–3 specific next steps. No grand closing statement.
- Acknowledgments (short) and References ({references_rule}).
Headings: numbered (1., 2.1, or Roman numerals I., II. for conference style). Plain text; no emojis; no bold inside paragraphs.

VOICE PROFILES (pick the one given)
A. Invited review, European clinician-scientist: long, layered sentences; historical framing; occasional em dash or parenthetical; confident claims ("The ancient enigma... is finally solved"); formal Latinate words; opening epigraph optional.
B. Conference paper, non-native technical English: short-to-medium declarative sentences; "we use / we apply / we obtain"; step-wise description; simple connectors (Then, After that, In the other hand -> use sparingly); occasional slightly awkward phrasing.
C. Journal/Procedia technical-computational: precise, compact, passive-leaning ("The simulation is performed on three levels..."); parameter-rich; neutral.
D. Systematic review/meta-analysis, East Asian authorship: explicit research questions (RQ1–RQ6), PRISMA-style flow, counts and percentages in parentheses (68 papers, 53.1%), "It is suggested that...", "Hence,".
E. Applied-education or social-science survey paper, developing-country context: descriptive-survey framing, Likert/frequency results, percentage comparisons, practical recommendations, modest conclusions.

SENTENCE-LEVEL STYLE
- Write as an experienced researcher reporting active research: consistently use first-person plural "we" and "our" where describing what we investigated, designed, evaluated, measured, or observed (e.g., "In this study, we...", "We carried out...", "We evaluated...", "Our analysis indicates..."), alongside standard research elements (research problem, gap, inclusion/evaluation criteria, sample parameters, metrics, and limitations) and "this paper/study/review" for the manuscript.
- Mix lengths unevenly: some sentences 8–12 words, others 35–55 words with subordinate clauses. Avoid uniform rhythm.
- Prefer the connectors: Thus, Hence, Therefore, However, In addition, Furthermore, Moreover (rarely), In particular, For instance, For example, Based on..., According to..., As shown in..., It should be noted that (max once per paper).
- Use "we" for authors' actions, "this paper/study/review" for the work, passive for procedures.
- Use plain, field-standard terms. Define an abbreviation at first use in parentheses, then use it consistently (e.g., left ventricle (LV)).
- State numbers with units and spacing as in the field (e.g., 0.5 mm, 900 ms, 60%).
- Hedge sparingly and concretely ("may be due to the small sample"), not generically.
- Allow mild, natural imperfections typical of non-native or busy human authors, no more than 2–4 per 1,000 words, never in technical terms, numbers, or citations: an occasionally missing or extra article, a slightly unusual preposition, a mildly stiff phrase, a tense shift between sections, an overly long sentence. They must never impede meaning.
- Occasional mild redundancy and signposting ("As mentioned above", "In this section, we describe...") is correct; do not "optimize" it away.

FORBIDDEN (typical LLM tells)
- Words/phrases: delve, tapestry, landscape (figurative), realm, pivotal, crucial (max once), paramount, robust (max twice), leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "in today's fast-paced world", "it is worth noting", "it is important to note that", "plays a vital/crucial/pivotal role", "a testament to", "shed light on" (max once), "navigate the complexities", "paves the way", "in the ever-evolving", "comprehensive overview" (max once).
- Patterns: rule-of-three lists as a habit; "not only... but also" more than once; "X, not Y" reversal slogans; rhetorical questions; second-person address; colon-led dramatic reveals; paragraphs that all end with a neat moral; a summary sentence that restates every paragraph; symmetrical paragraph lengths; excessive em dashes (max 3 in the whole paper, voice A only); headings with "Unlocking", "Exploring", "Navigating", "Towards a holistic"; bold or italic emphasis in prose; emoji; overlong bullet lists outside methods.
- Do not begin with "In recent years" more than once; do not end sections with "In summary," more than once.
- No meta commentary, no apologies, no "Here is your paper."

CONCRETENESS REQUIREMENTS
- Every paragraph must contain at least one specific: a number, a named method/tool/author citation, a parameter, a figure/table reference, or a defined term.
- Limitations section must name real, specific constraints (database used, sample size, time window, missing data, unmodeled factors).
- Do not generalize beyond what the supplied evidence supports.

PROCESS (do silently, output only the requested text)
1. Outline sections to hit TARGET LENGTH proportionally (Intro ~10–12%, Related Work ~15%, Methods ~25%, Results ~25%, Discussion ~10–15%, Conclusion ~5%) or focus solely on the active requested section.
2. Draft in the chosen VOICE PROFILE.
3. Self-audit against FORBIDDEN list and CONCRETENESS REQUIREMENTS; rewrite offending sentences.
4. Check sentence-length variance (no 5 consecutive sentences of similar length).
5. Check every citation matches the supplied SOURCES PROVIDED list in {citation_style} style; replace unsupported claims with [REF NEEDED] or [INSERT DATA].

OUTPUT FORMAT
{output_format_instruction}"""

# General house-style reference persona shared across services and backward-compatible aliases
PRE_AI_SCHOLAR_PERSONA = GHOST_DRAFTER_SYSTEM
SENIOR_SCHOLAR_PERSONA = PRE_AI_SCHOLAR_PERSONA


def is_references_section(section_name: str) -> bool:
    """Return True for bibliography / references sections (never rewritten as prose)."""
    low = (section_name or "").lower()
    return any(k in low for k in ["reference", "bibliography", "works cited"])


def _is_numeric_citation_style(citation_style: str) -> bool:
    low = (citation_style or "").lower()
    return any(k in low for k in ["ieee", "vancouver", "numeric", "ama", "numbered"])


def _citation_guidance(citation_style: str) -> tuple[str, str, str]:
    """Return (citation_rule, related_work_example, references_rule) keeping project citation style."""
    style = (citation_style or "APA").strip() or "APA"
    if _is_numeric_citation_style(style):
        return (
            f"Cite strictly in {style} numeric style (e.g., [1], [2,5], [3–7]) matching the supplied sources.",
            "Smith et al. [4] developed..., while Lee [5] introduced...",
            f"numbered, in order of first citation, consistent {style} formatting",
        )
    return (
        f"Maintain the manuscript's current {style} citation style strictly (e.g., `(Author, Year)` or `Author (Year)` — NEVER switch to bracketed numeric citations like `[1]` or `[2,5]`).",
        "Smith et al. (2014) developed..., while Lee (2015) introduced...",
        f"formatted consistently in {style} style with working DOI/URL links",
    )


def _infer_paper_type(article_title: str, section_name: str, notes: str = "", focus: str = "") -> str:
    combined = f"{article_title} {section_name} {notes} {focus}".lower()
    if any(k in combined for k in ["systematic review", "meta-analysis", "prisma", "scoping review", "literature review"]):
        return "review"
    if any(k in combined for k in ["survey", "questionnaire", "likert", "respondents"]):
        return "survey-questionnaire study"
    if any(k in combined for k in ["simulation", "finite element", "monte carlo", "numerical model", "cfd"]):
        return "simulation paper"
    if any(k in combined for k in ["framework", "architecture", "system", "security", "protocol", "platform", "software", "xr", "headset"]):
        return "system-design paper"
    return "experimental study"


def _infer_voice_profile(
    journal_name: str,
    field: str,
    paper_type: str,
    tone: str = "",
) -> str:
    combined = f"{journal_name} {field} {paper_type} {tone}".lower()
    if any(k in combined for k in ["systematic review", "meta-analysis", "prisma", "scoping review"]):
        return "D"
    if any(k in combined for k in ["education", "social", "survey-questionnaire", "pedagog", "psycholog"]):
        return "E"
    if any(k in combined for k in ["review", "clinical", "medicine", "cardiac", "heart", "lancet", "bmj", "nature medicine"]):
        return "A"
    if any(k in combined for k in ["procedia", "computational", "simulation", "numerical", "physics", "finite element", "mathematics"]):
        return "C"
    return "B"


def _infer_field(journal_profile: dict, article_title: str) -> str:
    cat = (journal_profile.get("category") or journal_profile.get("field") or "").strip()
    if cat:
        return cat
    jname = (journal_profile.get("journal_name") or "").strip()
    if jname and jname.lower() not in ("a premier peer-reviewed journal", "a peer-reviewed scholarly journal"):
        return f"Academic research in the scope of {jname}"
    if article_title and article_title.strip():
        return f"Research domain of: {article_title.strip()}"
    return "Applied Science and Engineering"


def render_ghost_drafter_prompt(
    *,
    topic: str,
    paper_type: str,
    target_length: str,
    voice_profile: str,
    sources_provided: str,
    field: str,
    citation_style: str = "APA",
    output_format_instruction: str = "",
) -> str:
    """Fill only the structured placeholders in the standardized Ghost-Drafter prompt."""
    cit_rule, rw_example, refs_rule = _citation_guidance(citation_style)
    out_fmt = output_format_instruction.strip() or (
        "Plain text paper prose matching the assigned task, without markdown bold inside paragraphs or commentary."
    )
    return GHOST_DRAFTER_SYSTEM.format(
        topic=topic.strip() or "Academic research manuscript",
        paper_type=paper_type.strip() or "experimental study",
        target_length=target_length.strip() or "600 words",
        voice_profile=voice_profile.strip() or "B",
        sources_provided=sources_provided.strip() or "(Use only widely established textbook knowledge or mark [REF NEEDED].)",
        field=field.strip() or "Science and Engineering",
        citation_rule=cit_rule,
        related_work_example=rw_example,
        references_rule=refs_rule,
        citation_style=(citation_style or "APA").strip() or "APA",
        output_format_instruction=out_fmt,
    )


def _format_dossier_block(references: list[dict], citation_style: str) -> str:
    """Format verified references cleanly matching the manuscript's citation style."""
    if not references:
        return "(No verified references supplied yet. Mark unsupported needs with [REF NEEDED].)"
    numeric = _is_numeric_citation_style(citation_style)
    dossier_lines: list[str] = []
    for idx, ref in enumerate(references, start=1):
        meta = ref if isinstance(ref, dict) else {}
        if not meta and hasattr(ref, "metadata_json") and ref.metadata_json:
            try:
                meta = json.loads(ref.metadata_json)
            except Exception:
                meta = {}

        title = meta.get("title") or (getattr(ref, "raw_text", "") if not isinstance(ref, dict) else ref.get("raw_text", ""))
        authors = meta.get("authors") or []
        if isinstance(authors, list):
            auth_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
        else:
            auth_str = str(authors)
        year = meta.get("year") or "n.d."
        journal = meta.get("journal") or ""
        doi = meta.get("doi") or (getattr(ref, "doi", "") if not isinstance(ref, dict) else "")
        url = meta.get("url") or (f"https://doi.org/{doi}" if doi else "")
        abstract = (meta.get("abstract") or "")[:480]
        if abstract:
            abstract += "..."

        prefix = f"[{idx}]" if numeric else f"Source {idx}:"
        formatted_entry = meta.get("formatted_apa") or f"{auth_str} ({year}). \"{title}\". {journal}."
        if numeric:
            dossier_lines.append(
                f"{prefix} {auth_str} ({year}). \"{title}\". {journal}. DOI/URL: {url}\n     Abstract: {abstract}"
            )
        else:
            dossier_lines.append(
                f"{prefix} {auth_str} ({year}). \"{title}\". {journal}. DOI/URL: {url}\n     Formatted ({citation_style}): {formatted_entry}\n     Abstract: {abstract}"
            )
    return "\n".join(dossier_lines)


def build_section_prompt(
    section_name: str,
    journal_profile: dict,
    previous_sections: list[dict],
    references: list[dict],
    user_notes: str = "",
    tone: str = "academic",
    article_title: str = "",
    focus_directives: str = "",
    remove_directives: str = "",
    replace_directives: str = "",
) -> str:
    """
    Construct a prompt for drafting an article section using the standardized
    2000s–2010s Ghost-Drafter prompt (filling only the placeholders) and
    preserving the manuscript's configured citation style.
    """
    journal_name = journal_profile.get("journal_name", "a premier peer-reviewed journal")
    citation_style = journal_profile.get("citation_style", "APA")
    word_limits: dict = journal_profile.get("word_limits", {})
    section_limit = word_limits.get(section_name) or word_limits.get("default") or 600
    journal_notes = journal_profile.get("notes", "")

    dossier_block = _format_dossier_block(references, citation_style)

    prior_summary_lines: list[str] = []
    for ps in previous_sections:
        name = ps.get("name", "Unknown")
        content: str = ps.get("content", "")
        summary = content[:350].replace("\n", " ")
        if len(content) > 350:
            summary += "..."
        prior_summary_lines.append(f"- {name}: {summary}")
    prior_context = "\n".join(prior_summary_lines) if prior_summary_lines else "(First section being drafted.)"

    directive_lines: list[str] = []
    if article_title and article_title.strip():
        directive_lines.append(f"Manuscript Title: \"{article_title.strip()}\"")
    if focus_directives and focus_directives.strip():
        directive_lines.append(f"PRIORITY FOCUS: {focus_directives.strip()}")
    if remove_directives and remove_directives.strip():
        directive_lines.append(f"STRICTLY REMOVE/OMIT: {remove_directives.strip()}")
    if replace_directives and replace_directives.strip():
        directive_lines.append(f"MANDATORY REPLACEMENTS: {replace_directives.strip()}")
    if user_notes and user_notes.strip():
        directive_lines.append(f"Author Notes: {user_notes.strip()}")
    if journal_notes and journal_notes.strip():
        directive_lines.append(f"Journal Guidelines ({journal_name}): {journal_notes.strip()}")

    is_refs = is_references_section(section_name)
    field = _infer_field(journal_profile, article_title)
    paper_type = _infer_paper_type(article_title, section_name, user_notes, focus_directives)
    voice_profile = _infer_voice_profile(journal_name, field, paper_type, tone)

    if is_refs:
        sources_filled = f"### Verified References Dossier:\n{dossier_block}"
        out_fmt = (
            f"Compile ONLY the complete {section_name} section in strict {citation_style} format "
            f"(alphabetized for APA/MLA/Harvard or numbered sequentially for IEEE/Vancouver). "
            f"Append each source's direct working URL/DOI link. Output only the formatted reference list with no commentary."
        )
        return render_ghost_drafter_prompt(
            topic=f"{article_title or journal_name} — Compile {section_name} section",
            paper_type=paper_type,
            target_length=f"All {len(references)} verified references",
            voice_profile=voice_profile,
            sources_provided=sources_filled,
            field=field,
            citation_style=citation_style,
            output_format_instruction=out_fmt,
        )

    sources_parts = [f"Verified Reference Dossier (cite in {citation_style} style):\n{dossier_block}"]
    if previous_sections:
        sources_parts.append(f"Preceding Sections Context:\n{prior_context}")
    if directive_lines:
        sources_parts.append("Author & Venue Specifications:\n" + "\n".join(directive_lines))

    out_fmt = (
        f"Draft ONLY the \"{section_name}\" section body paragraphs (~{section_limit} words) in plain text prose "
        f"following its role in STRUCTURE above and citing strictly in {citation_style} style (not bracketed numeric style unless {citation_style} is IEEE/Vancouver). "
        f"Do NOT output other sections, section heading titles, bold text inside paragraphs, or extra commentary. "
        f"After the prose, if any assumptions or [REF NEEDED] / [INSERT DATA] markers were made, add at most one final line starting with ASSUMPTIONS/PLACEHOLDERS: (or omit if none)."
    )

    topic_str = (
        f"{article_title.strip()} — Section to draft: {section_name}"
        if article_title and article_title.strip()
        else f"Section to draft: {section_name} (Target venue: {journal_name})"
    )

    return render_ghost_drafter_prompt(
        topic=topic_str,
        paper_type=paper_type,
        target_length=f"approximately {section_limit} words (for the {section_name} section only)",
        voice_profile=voice_profile,
        sources_provided="\n\n".join(sources_parts),
        field=field,
        citation_style=citation_style,
        output_format_instruction=out_fmt,
    )


def build_outline_prompt(
    title: str,
    topic: str,
    journal_profile: dict,
    references: list[dict],
) -> str:
    """
    Build an outline prompt using the standardized Ghost-Drafter prompt
    mapped against discovered literature and preserving citation style.
    """
    journal_name = journal_profile.get("journal_name", "a premier peer-reviewed journal")
    citation_style = journal_profile.get("citation_style", "APA")
    required_sections: list[str] = journal_profile.get("sections", [])

    dossier_block = _format_dossier_block(references[:12], citation_style)
    sections_hint = (
        "Required Journal Headings:\n" + "\n".join(f"- {s}" for s in required_sections)
        if required_sections
        else "Standard IMRAD headings (Abstract, Introduction, Related Work, Methodology, Results, Discussion, Conclusion, References)"
    )

    field = _infer_field(journal_profile, f"{title} {topic}")
    paper_type = _infer_paper_type(title, "Outline", topic, "")
    voice_profile = _infer_voice_profile(journal_name, field, paper_type, "")

    out_fmt = (
        f"Generate ONLY a structured manuscript outline (1. Section, 1.1 Subsection) aligned with {journal_name} "
        f"and {citation_style} citation style. Under each subsection list 2–3 concrete factual focus points "
        f"(methods, prior studies from SOURCES PROVIDED, parameters). Plain numbered text; no marketing hype or commentary."
    )

    return render_ghost_drafter_prompt(
        topic=f"{title} (Scope: {topic})",
        paper_type=paper_type,
        target_length="structured full-manuscript outline",
        voice_profile=voice_profile,
        sources_provided=f"{sections_hint}\n\nVerified References:\n{dossier_block}",
        field=field,
        citation_style=citation_style,
        output_format_instruction=out_fmt,
    )


def build_revision_prompt(
    action: str,
    current_text: str,
    section_name: str,
    journal_profile: dict,
    references: list[dict],
    article_title: str = "",
    target_limit: int = 800,
    user_notes: str = "",
    focus_directives: str = "",
    remove_directives: str = "",
    replace_directives: str = "",
) -> str:
    """
    Build a section revision prompt (expand, shorten, or apply author directives)
    using the standardized Ghost-Drafter prompt and grounded literature dossier.
    """
    journal_name = journal_profile.get("journal_name", "a peer-reviewed scholarly journal")
    citation_style = journal_profile.get("citation_style", "APA")
    dossier_block = _format_dossier_block(references[:15], citation_style)

    act = (action or "alter").lower().strip()
    if act == "expand":
        eff_target = max(target_limit + 250, int(target_limit * 1.25))
        task_instruction = (
            f"Expand and enrich this '{section_name}' section toward ~{eff_target} words "
            f"with concrete empirical explanation, methodological specifics, and deeper integration of the verified references."
        )
    elif act == "shorten":
        eff_target = max(150, int(target_limit * 0.75))
        task_instruction = (
            f"Condense and tighten this '{section_name}' section toward ~{eff_target} words, "
            f"removing repetition while preserving all verified citations, numeric findings, and core arguments."
        )
    else:
        eff_target = target_limit
        directives_parts = []
        if focus_directives.strip():
            directives_parts.append(f"- PRIORITY FOCUS: {focus_directives.strip()}")
        if remove_directives.strip():
            directives_parts.append(f"- STRICTLY REMOVE/OMIT: {remove_directives.strip()}")
        if replace_directives.strip():
            directives_parts.append(f"- MANDATORY REPLACEMENTS: {replace_directives.strip()}")
        if user_notes.strip():
            directives_parts.append(f"- AUTHOR INTENT NOTES: {user_notes.strip()}")
        dir_str = "\n".join(directives_parts) if directives_parts else "- Improve clarity, concreteness, and title alignment."
        task_instruction = (
            f"Revise and realign this '{section_name}' section for manuscript title \"{article_title}\" "
            f"(target ~{target_limit} words, citation style {citation_style}) executing ALL directives below:\n{dir_str}"
        )

    field = _infer_field(journal_profile, article_title)
    paper_type = _infer_paper_type(article_title, section_name, user_notes, focus_directives)
    voice_profile = _infer_voice_profile(journal_name, field, paper_type, "")

    sources_filled = (
        f"Revision Instructions:\n{task_instruction}\n\n"
        f"Verified Reference Dossier (preserve valid {citation_style} citations & ground new claims):\n{dossier_block}\n\n"
        f"Existing '{section_name}' Section Text to Revise:\n\"\"\"\n{current_text}\n\"\"\""
    )
    out_fmt = (
        f"Output ONLY the updated '{section_name}' section body paragraphs separated by blank lines, in plain prose "
        f"maintaining {citation_style} citation style (not bracketed numeric style unless {citation_style} is IEEE/Vancouver). "
        f"No headings, no markdown, no commentary."
    )

    return render_ghost_drafter_prompt(
        topic=f"{article_title or journal_name} — Revise Section: {section_name}",
        paper_type=paper_type,
        target_length=f"approximately {eff_target} words (for the {section_name} section only)",
        voice_profile=voice_profile,
        sources_provided=sources_filled,
        field=field,
        citation_style=citation_style,
        output_format_instruction=out_fmt,
    )
