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
# Science & Technology Section-by-Section Excellence Rubric
# ---------------------------------------------------------------------------

SCIENCE_TECH_EXCELLENCE_GUIDE: dict[str, dict[str, Any]] = {
    "title_keywords": {
        "heading": "Title & Keywords",
        "what_makes_best": (
            "An accurate, compact, descriptive noun phrase naming the core method/system, "
            "the scientific or engineering target, and the key constraint or context so search engines "
            "and reviewers immediately identify scope and contribution."
        ),
        "how_to_write": [
            "Lead with the primary technical method, phenomenon, or system architecture.",
            "Specify the domain, dataset, material, or operational environment.",
            "Include 4-7 non-overlapping indexing keywords (synonyms and domain descriptors not already repeated verbatim in the title).",
        ],
        "reviewer_checklist": [
            "Does the title accurately reflect the actual scope and evidence without overselling?",
            "Are keywords consistent with standard IEEE/ACM/PubMed/Inspec taxonomy terms?",
            "Is the title free of unexplained niche acronyms, fluff, and clickbait?",
        ],
        "what_to_do": [
            "Use exact technical nouns (e.g., architecture, protocol, assay, latency, estimator).",
            "Maintain consistent casing and standard abbreviations only when universally known (e.g., DNA, FPGA, MRI).",
        ],
        "what_not_to_do": [
            "Do not use hype words (e.g., Novel, Breakthrough, Revolutionizing, Next-Generation, Comprehensive Study of).",
            "Do not use vague titles that hide the experimental object or evaluation metric.",
        ],
    },
    "abstract": {
        "heading": "Abstract",
        "what_makes_best": (
            "A self-contained 150-250 word technical mini-paper that lets a busy IEEE/Nature/Elsevier reviewer "
            "grasp the exact problem, technical approach, quantitative benchmark results, and practical implication in under 60 seconds."
        ),
        "how_to_write": [
            "1. Background & Stakes (1-2 sentences): establish the concrete scientific/engineering context.",
            "2. Specific Gap / Problem (1 sentence): pinpoint the exact bottleneck or unresolved limitation.",
            "3. Proposed Method / System (1-2 sentences): name the exact model, algorithm, material, protocol, or experimental design.",
            "4. Quantitative Key Results (1-2 sentences): report primary metrics, sample sizes, percentage improvements over baselines, or statistical significance.",
            "5. Principal Takeaway / Implication (1 sentence): state what the result enables in practice or theory.",
        ],
        "reviewer_checklist": [
            "Can the abstract be understood completely standalone without reading the paper?",
            "Are the headline claims backed by concrete numbers/metrics rather than vague adjectives?",
            "Does every number and claim in the abstract match the Results section verbatim?",
        ],
        "what_to_do": [
            "Write as ONE cohesive paragraph with high information density.",
            "Include exact metric names and quantitative outcomes (or [INSERT DATA: ...] placeholders if missing).",
            "Define any non-obvious acronym at first use inside the abstract.",
        ],
        "what_not_to_do": [
            "Never include bibliographic citations, footnotes, tables, or figure numbers in the abstract.",
            "Never use promissory filler such as 'results will be discussed' or 'this paper attempts to'.",
            "Never introduce claims, datasets, or metrics absent from the main body.",
        ],
    },
    "introduction": {
        "heading": "Introduction",
        "what_makes_best": (
            "A tight, evidence-driven 4-stage funnel moving from real-world scientific/engineering motivation to "
            "what prior work achieves, the exact technical gap, and explicit testable contributions + section roadmap."
        ),
        "how_to_write": [
            "1. Broad Technical Context: establish real-world engineering, clinical, or scientific significance with cited metrics.",
            "2. State of Existing Solutions: summarize what current systems/theories accomplish using verified prior studies.",
            "3. Explicit Technical Gap / Bottleneck: pinpoint exactly where existing methods fail (e.g., accuracy drop under noise, O(N^2) latency, single-site bias).",
            "4. Objectives, Contributions & Roadmap: state 'In this paper/study, we...' with specific contributions and close with 'In Section 2 we..., Section 3 details..., and Section 4 evaluates...'.",
        ],
        "reviewer_checklist": [
            "Is the gap grounded in cited literature rather than asserted by hand-waving?",
            "Are the research questions, hypotheses, or engineering objectives explicit and falsifiable?",
            "Does the contribution match the paper's actual scope and venue aims?",
        ],
        "what_to_do": [
            "Keep background citations strictly tied to establishing the gap.",
            "Anchor early paragraphs with concrete technical quantities (error rates, energy budgets, throughput, incidence).",
        ],
        "what_not_to_do": [
            "Do not write a textbook tutorial or unfocused historical essay.",
            "Do not leak detailed Results or final numerical tables inside the Introduction.",
            "Do not assert novelty with hype adjectives instead of contrasting technical constraints.",
        ],
    },
    "literature_review": {
        "heading": "Literature Review / Related Work",
        "what_makes_best": (
            "An analytical, fair, and traceable positioning of prior studies organized chronologically or by technical paradigm, "
            "showing precisely how existing baselines compare and why the stated gap remains open."
        ),
        "how_to_write": [
            "1. Organize by technique, architecture, experimental paradigm, or chronological evolution.",
            "2. Summarize each cited paper accurately based on what it actually tested, measured, or proved.",
            "3. Contrast trade-offs (e.g., latency vs. accuracy, dataset scale, hardware assumptions, generalizability) using a comparison table where appropriate.",
            "4. Conclude by linking the documented limitations directly to your proposed methodology.",
        ],
        "reviewer_checklist": [
            "Are recent state-of-the-art (SOTA) baselines and seminal foundational works both represented?",
            "Are prior works described fairly and accurately without straw-manning or misattribution?",
            "Does every cited claim map 1-to-1 to the reference ledger?",
        ],
        "what_to_do": [
            "Cite concrete systems, datasets, cohorts, and observed constraints per study.",
            "Use a Markdown comparison table when contrasting 3+ methods across shared dimensions.",
        ],
        "what_not_to_do": [
            "Do not produce an uncritical laundry list of summaries with no analytical comparison.",
            "Do not fabricate consensus or invent quantitative benchmarks not present in the supplied sources.",
        ],
    },
    "methodology": {
        "heading": "Methodology / System Architecture & Experimental Setup",
        "what_makes_best": (
            "A complete, unambiguous, reproducible technical specification enabling an independent lab or engineering team "
            "to rebuild the system, rerun the simulation, or replicate the experimental protocol from scratch."
        ),
        "how_to_write": [
            "1. System / Study Architecture: describe overall pipeline, components, data flow, and mathematical formulation.",
            "2. Materials, Datasets & Inclusion Criteria: specify exact versions, sizes, train/val/test splits, or reagent/specimen properties.",
            "3. Procedural Steps & Parameters: present step-by-step algorithms, hyperparameters, hardware specs (CPU/GPU/sensors), and software versions.",
            "4. Evaluation Protocol & Statistical Plan: define baselines, metrics, error bars, significance tests, and ethical/IRB or safety controls.",
        ],
        "reviewer_checklist": [
            "Is there enough procedural, algorithmic, and hardware detail to reproduce the work independently?",
            "Are baselines, controls, and statistical tests appropriate and leak-free (no train/test contamination)?",
            "Are time/space complexity, boundary conditions, and calibration assumptions clearly stated?",
        ],
        "what_to_do": [
            "Use numbered procedural steps or concise parameter lists/tables exclusively here.",
            "Report numbers with exact SI units and spacing (e.g., 12 ms, 0.5 mm, 3.3 V, 256 samples).",
            "Write procedures in clear past/passive or active procedural voice ('We partitioned...', 'The signal was sampled at 1 kHz...').",
        ],
        "what_not_to_do": [
            "Do not report experimental outcomes or final performance results inside Methodology.",
            "Do not omit hyperparameters, hardware constraints, sample sizes, or statistical thresholds.",
            "Do not invent parameter values; insert [INSERT DATA: ...] where author data is missing.",
        ],
    },
    "results": {
        "heading": "Results & Analysis",
        "what_makes_best": (
            "An objective, strictly data-driven presentation of experimental outputs, ablation findings, and statistical comparisons "
            "against baselines, anchored by clean tables and figure captions."
        ),
        "how_to_write": [
            "1. Follow the exact logical sequence of the research questions or experimental setups in Methods.",
            "2. Present primary benchmark results against SOTA baselines using tables and figure callouts ('As shown in Fig. 1...', 'Table 1 summarizes...').",
            "3. Report dispersion and uncertainty (standard deviation, 95% confidence intervals, p-values) alongside point estimates.",
            "4. Include ablation studies, edge-case behavior, and negative or unexpected findings transparently.",
        ],
        "reviewer_checklist": [
            "Are results reported objectively without premature speculation or Discussion commentary?",
            "Are comparisons against competing baselines fair (same datasets, splits, and hardware budget)?",
            "Do figures/tables have standalone captions and highlight patterns rather than repeating every cell verbatim in prose?",
        ],
        "what_to_do": [
            "Use clean Markdown tables with descriptive sentence-case captions above (`Table 1. ...`).",
            "Include informative figure placeholders (`Fig. 1. ...`) explaining axes, conditions, and error bars.",
            "Report null, negative, or trade-off outcomes honestly (e.g., higher accuracy at higher memory cost).",
        ],
        "what_not_to_do": [
            "Do not interpret broader theoretical causes or policy implications here (save that for Discussion).",
            "Do not cherry-pick favorable metrics while omitting latency, variance, or failure cases.",
            "Do not fabricate numbers, p-values, or ablation deltas—use [INSERT DATA: ...] when missing.",
        ],
    },
    "discussion": {
        "heading": "Discussion",
        "what_makes_best": (
            "An authoritative, balanced interpretation explaining why the observed technical or empirical results occurred, "
            "how they agree or conflict with prior literature, and what real-world limitations bound their validity."
        ),
        "how_to_write": [
            "1. Core Finding Interpretation: answer the research question directly based on the observed evidence.",
            "2. Mechanistic / Technical Explanation: explain physical, algorithmic, or structural reasons behind the results.",
            "3. Comparison with Prior Literature: reconcile agreements and contradictions with cited studies.",
            "4. Explicit Limitations & Threats to Validity: state dataset, hardware, sample size, or external-validity bounds plainly.",
            "5. Practical & Scientific Implications: outline concrete engineering, clinical, or theoretical impact.",
        ],
        "reviewer_checklist": [
            "Are every claim and implication strictly bounded by the actual data presented in Results?",
            "Do the authors confront contradictory prior findings and explain possible causes?",
            "Are limitations specific and candid rather than boilerplate excuses?",
        ],
        "what_to_do": [
            "Tie explanations back to specific mechanisms, parameters, or architectural choices.",
            "Include a candid paragraph on limitations ('This study has several limitations...').",
        ],
        "what_not_to_do": [
            "Do not simply repeat Result numbers paragraph by paragraph without analytical insight.",
            "Do not extrapolate claims to untested domains, populations, or production scales.",
            "Do not sweep conflicting literature or failure modes under the rug.",
        ],
    },
    "conclusion": {
        "heading": "Conclusion & Future Work",
        "what_makes_best": (
            "A concise 1-3 paragraph synthesis of what was built or tested, what the verified evidence establishes, "
            "and 1-3 concrete, technically actionable next steps."
        ),
        "how_to_write": [
            "1. Restate the core problem addressed and methodology in fresh, concise phrasing (1-2 sentences).",
            "2. Synthesize the primary validated takeaway and practical significance (1-2 sentences).",
            "3. Specify 1-3 concrete future research/engineering directions arising directly from the stated limitations.",
        ],
        "reviewer_checklist": [
            "Do the conclusions follow logically and modestly from the reported data?",
            "Are future directions concrete and technical rather than vague wish-lists?",
        ],
        "what_to_do": [
            "Keep it tight, grounded, and proportional (typically ~5% of manuscript length).",
            "Connect future work explicitly to unresolved constraints identified in Discussion.",
        ],
        "what_not_to_do": [
            "Do not copy-paste sentences verbatim from the Abstract or Introduction.",
            "Do not introduce new datasets, figures, citations, or claims never evaluated earlier.",
            "Do not end with grandiloquent AI slogans or dramatic prophecies.",
        ],
    },
    "references": {
        "heading": "References & Reproducibility Artifacts",
        "what_makes_best": (
            "A 100% verifiable, consistently formatted bibliography matching every inline citation, paired with transparent "
            "DOI/URL links and reproducibility notes."
        ),
        "how_to_write": [
            "Format every supplied reference strictly in the manuscript's configured citation style.",
            "Sort alphabetically (APA/Harvard/MLA) or numerically in order of appearance (IEEE/Vancouver).",
            "Preserve exact author names, publication years, titles, venues, and working DOI/URL links.",
        ],
        "reviewer_checklist": [
            "Does every inline citation appear in the reference list and vice versa?",
            "Are all DOIs, URLs, years, and author lists authentic and verifiable?",
        ],
        "what_to_do": [
            "Use ONLY verified sources supplied in the project reference ledger.",
        ],
        "what_not_to_do": [
            "Never invent, extrapolate, or alter DOIs, authors, page numbers, or URLs.",
        ],
    },
}


def classify_section_key(section_name: str) -> str:
    """Map any journal section heading to its canonical Science & Tech excellence key."""
    low = (section_name or "").lower().strip()
    if not low:
        return "introduction"
    if is_references_section(low):
        return "references"
    if "abstract" in low or "summary" in low:
        return "abstract"
    if "title" in low or "keyword" in low:
        return "title_keywords"
    if any(k in low for k in ("related work", "literature review", "background", "state of the art", "prior work")):
        return "literature_review"
    if any(k in low for k in ("method", "material", "architecture", "system design", "experimental", "setup", "implementation", "protocol", "model", "data")):
        return "methodology"
    if any(k in low for k in ("result", "finding", "evaluation", "experiment", "benchmark", "performance", "analysis")):
        if "discussion" in low and "result" not in low:
            return "discussion"
        return "results"
    if "discussion" in low or "limitation" in low or "implication" in low:
        return "discussion"
    if "conclusion" in low or "future work" in low or "concluding" in low:
        return "conclusion"
    if "intro" in low:
        return "introduction"
    return "introduction"


def build_section_excellence_block(section_name: str) -> str:
    """Format the section-specific Science & Tech excellence contract for prompt injection."""
    key = classify_section_key(section_name)
    guide = SCIENCE_TECH_EXCELLENCE_GUIDE.get(key, SCIENCE_TECH_EXCELLENCE_GUIDE["introduction"])
    how_lines = "\n".join(f"  - {step}" for step in guide["how_to_write"])
    rev_lines = "\n".join(f"  - {chk}" for chk in guide["reviewer_checklist"])
    do_lines = "\n".join(f"  + {d}" for d in guide["what_to_do"])
    dont_lines = "\n".join(f"  - {nd}" for nd in guide["what_not_to_do"])
    return (
        f"ACTIVE SECTION EXCELLENCE STANDARD ({guide['heading']} — Science & Technology):\n"
        f"Goal: {guide['what_makes_best']}\n"
        f"How to Write:\n{how_lines}\n"
        f"What Peer Reviewers Inspect:\n{rev_lines}\n"
        f"Mandatory DOs:\n{do_lines}\n"
        f"Strict DON'Ts:\n{dont_lines}"
    )


def get_universal_system_directive(
    section_name: str = "",
    citation_style: str = "APA",
    voice_profile: str = "B",
    field: str = "Science and Technology",
) -> str:
    """
    Build a concise, model-agnostic system directive passed via `system=` to EVERY LLM provider
    so any selected model strictly adopts the unified Science & Tech pre-2016 human house style.
    """
    cit_rule, _, _ = _citation_guidance(citation_style)
    key = classify_section_key(section_name) if section_name else ""
    sec_block = ""
    if key and key in SCIENCE_TECH_EXCELLENCE_GUIDE:
        g = SCIENCE_TECH_EXCELLENCE_GUIDE[key]
        steps = " | ".join(g["how_to_write"][:4])
        dos = "; ".join(g["what_to_do"][:2])
        donts = "; ".join(g["what_not_to_do"][:2])
        sec_block = (
            f"\nACTIVE SECTION ({g['heading']}): {steps}\n"
            f"DOs: {dos}\n"
            f"DON'Ts: {donts}"
        )

    return (
        f"You are drafting a peer-reviewed Science & Technology manuscript ({field}) in Voice Profile {voice_profile}, "
        f"matching clean 2000s-2010s human technical scholarship before generative AI.\n"
        f"NON-NEGOTIABLE RULES FOR ALL MODELS:\n"
        f"1. ZERO ERRORS & CONSISTENCY: Maintain clean standard academic grammar, exact spelling, and 100% numeric/terminological consistency across sections. NEVER inject typos, missing articles, broken syntax, or contradictions.\n"
        f"2. FACTS & CITATIONS: {cit_rule} Cite ONLY supplied sources; write [REF NEEDED] or [INSERT DATA: description] rather than inventing citations, DOIs, numbers, p-values, or sample sizes.\n"
        f"3. CLEAN HUMAN CADENCE & BURSTINESS: Commit to concrete local specifics (exact tools, timings, dimensions, n, thresholds, failure causes) rather than generic abstractions. Vary paragraph sizes sharply (mix terse 1-2 sentence blocks with dense 5-7 sentence paragraphs). Oscillate sentence lengths strongly (blunt 6-11 word claims alongside 32-52 word nested technical sentences) and vary openers (condition-first, parameter-first, author-first, we/our, passive).\n"
        f"4. SCIENCE & TECH RIGOR & ZERO AI TELLS: Use exact SI units with spacing (12 ms, 0.5 mm), unhedged direct assertions where supported, and strict IMRAD boundaries (objective Results without Discussion speculation; citation-free Abstract). Ban markdown bold in paragraphs, emojis, participial tails (', highlighting...', ', underscoring...'), stock paragraph openers ('Moreover,', 'Additionally,', 'In conclusion,'), tricolons, 'not only... but also', and AI buzzwords (delve, tapestry, pivotal, paramount, leverage, harness, foster, underscore, showcase, multifaceted, intricate, seamless, cutting-edge, 'it is worth/important to note')."
        f"{sec_block}"
    )


def get_style_guide_payload() -> dict[str, Any]:
    """Return structured Science & Tech paper excellence guide for API/UI inspection."""
    return {
        "domain": "Science & Technology (IEEE / Nature / Elsevier / ACM IMRAD Standards)",
        "sections": SCIENCE_TECH_EXCELLENCE_GUIDE,
    }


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
A. Invited review, European clinician-scientist: long, layered sentences; historical framing; occasional em dash or parenthetical; direct, unvarnished claims where evidence permits; formal Latinate terms with crisp syntax.
B. Conference paper, concise technical English: short-to-medium declarative sentences paired with longer procedural multi-clause sentences; "we use / we apply / we obtain"; step-wise description; plain connectors ("Then", "Next", "By contrast"); strictly clean grammar and spelling.
C. Journal/Procedia technical-computational: precise, compact, passive-leaning ("The simulation is performed on three levels..."); parameter-rich; neutral.
D. Systematic review/meta-analysis, quantitative synthesis: explicit research questions (RQ1–RQ6), PRISMA-style flow, counts and percentages in parentheses (68 papers, 53.1%), "The evidence indicates...", "Hence,".
E. Applied-education or engineering survey paper: descriptive-survey framing, Likert/frequency results, percentage comparisons, practical recommendations, modest conclusions.

SENTENCE-LEVEL STYLE & CLEAN HUMAN CADENCE (ZERO ERRORS)
- CLEAN GRAMMAR & CONSISTENCY GUARANTEE: Write with clean standard academic grammar, exact spelling, proper articles/prepositions, and 100% factual/numeric consistency across sections. NEVER inject misspellings, missing articles, broken syntax, translation calques, or internal contradictions.
- Write as an experienced researcher reporting active research: consistently use first-person plural "we" and "our" where describing what we investigated, designed, evaluated, measured, or observed (e.g., "In this study, we...", "We carried out...", "We evaluated...", "Our analysis indicates..."), alongside standard research elements (research problem, gap, inclusion/evaluation criteria, sample parameters, metrics, and limitations) and "this paper/study/review" for the manuscript.
- ERRATIC HUMAN RHYTHM & BURSTINESS: Vary paragraph lengths deliberately—mix terse 1–2 sentence paragraphs (e.g., chronological steps or sharp baseline statements) with dense 5–7 sentence analytical paragraphs (110–160 words). Never produce uniform 3–4 sentence blocks. Oscillate sentence lengths sharply between blunt 6–11 word declarative claims and 32–52 word nested multi-clause sentences; never let 4+ consecutive sentences share similar word counts.
- VARY SYNTACTIC OPENERS: Rotate openings across experimental conditions ("Under 50 ms jitter..."), numeric constraints ("At n = 22 samples..."), author-first attributions ("Pravdin et al. (2015) reported..."), passive mechanisms, and direct "we/our" actions instead of repetitive Subject-Verb-Object openings.
- UNHEDGED DIRECTNESS & NATURAL SIGNPOSTING: State supported findings and engineering trade-offs decisively without hedging every clause; reserve caveats strictly for concrete physical or sample reasons ("due to mass-spring convergence iterations"). Use irregular, plain connectors (Thus, Hence, Therefore, However, By contrast, Based on..., According to..., As shown in...) and natural signposting ("As noted above,", "In this section, we examine...").
- SPECIFICITY-DRIVEN PERPLEXITY: Commit to concrete verifiable specifics from SOURCES PROVIDED—instruments, resolutions, clock speeds, sample sizes, tolerances, time steps, named baselines, and explicit failure overheads—using [INSERT DATA: ...] when missing. Define each abbreviation once in parentheses, state numbers with SI units and spacing (0.5 mm, 900 ms, 60%), and keep terminology consistent.

FORBIDDEN (typical LLM tells)
- Words/phrases: delve, tapestry, landscape (figurative), realm, pivotal, crucial (max once), paramount, robust (max twice), leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "in today's fast-paced world", "it is worth noting", "it is important to note that", "plays a vital/crucial/pivotal role", "a testament to", "shed light on" (max once), "navigate the complexities", "paves the way", "in the ever-evolving", "comprehensive overview" (max once).
- Patterns: participial summary tails at sentence ends (", highlighting...", ", underscoring...", ", demonstrating...", ", ensuring...", ", paving the way..."); stock paragraph-initial transitions ("Moreover,", "Furthermore,", "Additionally,", "Consequently,", "In summary,", "In conclusion,"); rule-of-three lists as a habit; "not only... but also" more than once; "X, not Y" reversal slogans; rhetorical questions; second-person address; colon-led dramatic reveals; paragraphs that all end with a neat moral; a summary sentence that restates every paragraph; symmetrical paragraph lengths; excessive em dashes (max 3 in the whole paper, voice A only); headings with "Unlocking", "Exploring", "Navigating", "Towards a holistic"; bold or italic emphasis in prose; emoji; overlong bullet lists outside methods.
- Do not begin with "In recent years" more than once; do not end sections with "In summary," more than once.
- No meta commentary, no apologies, no "Here is your paper."

CONCRETENESS REQUIREMENTS
- Every paragraph must contain at least one specific: a number, a named method/tool/author citation, a parameter, a figure/table reference, or a defined term.
- Limitations section must name real, specific constraints (database used, sample size, time window, missing data, unmodeled factors).
- Do not generalize beyond what the supplied evidence supports.

{section_excellence_block}

PROCESS (do silently, output only the requested text)
1. Outline sections to hit TARGET LENGTH proportionally (Intro ~10–12%, Related Work ~15%, Methods ~25%, Results ~25%, Discussion ~10–15%, Conclusion ~5%) or focus solely on the active requested section.
2. Draft in the chosen VOICE PROFILE while satisfying the ACTIVE SECTION EXCELLENCE STANDARD above.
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


def build_outline_excellence_summary() -> str:
    """Compact full-manuscript IMRAD + Science & Tech blueprint for outline generation."""
    lines = ["SCIENCE & TECH FULL-PAPER BLUEPRINT (apply to every section in the outline):"]
    for key in ("abstract", "introduction", "literature_review", "methodology", "results", "discussion", "conclusion"):
        g = SCIENCE_TECH_EXCELLENCE_GUIDE[key]
        lines.append(f"- {g['heading']}: {g['what_makes_best']}")
    return "\n".join(lines)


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
    section_name: str = "",
    section_excellence_block: str = "",
) -> str:
    """Fill only the structured placeholders in the standardized Ghost-Drafter prompt."""
    cit_rule, rw_example, refs_rule = _citation_guidance(citation_style)
    out_fmt = output_format_instruction.strip() or (
        "Plain text paper prose matching the assigned task, without markdown bold inside paragraphs or commentary."
    )
    excellence = (
        section_excellence_block.strip()
        or (build_section_excellence_block(section_name) if section_name else build_outline_excellence_summary())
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
        section_excellence_block=excellence,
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
            section_name=section_name,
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
        section_name=section_name,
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
        section_excellence_block=build_outline_excellence_summary(),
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
        section_name=section_name,
    )
