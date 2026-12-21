"""
services/humanize_prompts.py — Comprehensive Prompt Templates and Configuration
for the Multi-Provider Humanization Engine.

Supports:
- Humanization Modes: light, standard, deep, professional, academic
- 10 Tones: conversational, academic, journalistic, casual, formal, persuasive, creative, technical, storytelling, simplified
- 9 Styles: balanced, punchy, descriptive, minimalist, thoughtful, direct, analytical, engaging, authoritative
- Length Preferences: maintain, shorter, longer, custom
- Multilingual Support (preserves original language or translates)
"""

from typing import Optional, List, Dict, Any

# ---------------------------------------------------------------------------
# Humanization Modes
# ---------------------------------------------------------------------------
HUMANIZATION_MODES: Dict[str, Dict[str, Any]] = {
    "light": {
        "name": "Light Humanization",
        "description": "Subtle stylistic polish: breaks repetitive patterns and removes obvious AI transition markers while keeping the existing structure mostly intact.",
        "intensity": "low",
        "instructions": """
- LIGHT HUMANIZATION MODE:
1. Make surgical edits to eliminate artificial phrasing, clunky filler words, and robotic symmetry.
2. Remove obvious AI clichés (e.g., 'delve', 'tapestry', 'testament', 'pivotal', 'moreover', 'furthermore').
3. Keep the overall sentence order and paragraph architecture very close to the source.
4. Smooth transitions naturally without altering core terminology.
""",
    },
    "standard": {
        "name": "Standard Humanization",
        "description": "Balanced rewriting: elevates burstiness, alternates sentence lengths, introduces authentic human cadence, and eliminates formulaic AI tells.",
        "intensity": "medium",
        "instructions": """
- STANDARD HUMANIZATION MODE (BALANCED NATURAL CADENCE):
1. Restructure sentences to vary rhythm: mix concise statements (6-12 words) with fluid compound sentences (18-28 words).
2. Ban formulaic AI openers (Never start consecutive sentences with 'Moreover', 'Furthermore', 'Additionally', 'In conclusion').
3. Ban repetitive participial clause endings (e.g., ', highlighting the need to...', ', demonstrating that...').
4. Replace rigid corporate/AI vocabulary with natural human expressions.
5. Maintain perfect semantic equivalence and exact factual claims.
""",
    },
    "deep": {
        "name": "Deep Humanization",
        "description": "Comprehensive structural overhaul: reimagines paragraph flow, maximizes perplexity and burstiness, and writes in an authentic, un-mechanized human voice.",
        "intensity": "high",
        "instructions": """
- DEEP HUMANIZATION MODE (MAXIMUM BURSTINESS & PERPLEXITY):
1. Completely dismantle the predictable cadence of the original draft.
2. Reorganize ideas into fresh, compelling prose that reads as if written from scratch by a seasoned human author.
3. Maximize sentence length variability. Combine stark, punchy sentences with textured, layered observations.
4. Eliminate every trace of synthetic symmetry, robotic hedges, and formulaic paragraph wrap-ups.
5. Ensure authentic human idioms, nuanced transitions, and zero AI filler phrases.
""",
    },
    "professional": {
        "name": "Professional & Business",
        "description": "Executive polish: crisp, direct, results-oriented communication tailored for reports, proposals, and industry correspondence.",
        "intensity": "medium-high",
        "instructions": """
- PROFESSIONAL & BUSINESS MODE:
1. Adopt a confident, clear, and action-oriented executive register.
2. Favor active voice, direct verbs, and crisp efficiency over convoluted passive corporate jargon.
3. Keep assertions grounded in tangible business logic, facts, and outcomes.
4. Eradicate generic filler, syrupy praise, and artificial transitions.
""",
    },
    "academic": {
        "name": "Academic & Scholarly",
        "description": "Peer-review standard: authoritative scholarly register, precise methodological terminology, rigorous hedging, and strict citation preservation.",
        "intensity": "medium-high",
        "instructions": """
- ACADEMIC & SCHOLARLY MODE:
1. Write in the authoritative, nuanced voice of a senior scholarly peer reviewer.
2. Preserve methodological precision, technical terms, statistics, and citations with 100% fidelity.
3. Avoid superficial thesaurus substitutions; use domain-appropriate scholarly vocabulary.
4. Introduce genuine intellectual hedging ('these findings suggest', 'the divergence indicates') rather than synthetic platitudes.
5. Ban clichéd transition words ('Furthermore', 'Moreover', 'A testament to').
""",
    },
}

# ---------------------------------------------------------------------------
# Tones (10 supported)
# ---------------------------------------------------------------------------
TONE_PROFILES: Dict[str, Dict[str, str]] = {
    "conversational": {
        "name": "Conversational",
        "description": "Warm, natural, and accessible, like a knowledgeable colleague explaining an insight over coffee.",
        "directive": "Tone: Warm, conversational, and approachable. Use relatable language and natural conversational cadence.",
    },
    "academic": {
        "name": "Academic & Scholarly",
        "description": "Rigorous, peer-reviewed, domain-authoritative standard.",
        "directive": "Tone: Rigorous academic register. Objective, deeply informed, methodologically precise, and scholarly.",
    },
    "journalistic": {
        "name": "Journalistic",
        "description": "Objective, fact-driven, engaging reportage adhering to high editorial standards.",
        "directive": "Tone: Journalistic. Objective, incisive, prioritizing key facts, clarity, and narrative momentum.",
    },
    "casual": {
        "name": "Casual & Relaxed",
        "description": "Informal, breezy, and effortlessly readable for everyday audiences.",
        "directive": "Tone: Casual and relaxed. Simple contractions, everyday phrasing, and friendly delivery.",
    },
    "formal": {
        "name": "Formal & Dignified",
        "description": "Polished, dignified, and respectful for official documents and high-stakes contexts.",
        "directive": "Tone: Formal and dignified. Elevated vocabulary, respectful framing, and meticulous decorum.",
    },
    "persuasive": {
        "name": "Persuasive & Compelling",
        "description": "Rhetorically powerful, engaging, and structured to convince the reader.",
        "directive": "Tone: Persuasive and compelling. Build clear argumentative momentum, use compelling active verbs, and highlight impact.",
    },
    "creative": {
        "name": "Creative & Evocative",
        "description": "Vivid, textured, and metaphorically rich without compromising clarity.",
        "directive": "Tone: Creative and evocative. Rich imagery, expressive cadence, and imaginative sentence structures.",
    },
    "technical": {
        "name": "Technical & Analytical",
        "description": "Accurate, precise, and unambiguous for engineers, scientists, and analysts.",
        "directive": "Tone: Technical and analytical. Strict precision, unambiguous definitions, logical sequencing, and zero fluff.",
    },
    "storytelling": {
        "name": "Storytelling & Narrative",
        "description": "Hooking the reader with narrative arc, suspense, and human perspective.",
        "directive": "Tone: Storytelling and narrative. Weave ideas with narrative flow, tension, resolution, and relatable human stakes.",
    },
    "simplified": {
        "name": "Simple English (Maximum Comprehension)",
        "description": "Plain, crystal-clear English using simple Anglo-Saxon words and direct sentences.",
        "directive": "Tone: Simple English. Short sentences, everyday words, active verbs, zero jargon. Maximize readability and ease of understanding.",
    },
}

# ---------------------------------------------------------------------------
# Styles (9 supported)
# ---------------------------------------------------------------------------
STYLE_PROFILES: Dict[str, Dict[str, str]] = {
    "balanced": {
        "name": "Balanced",
        "description": "Harmonious blend of detail, rhythm, and clarity.",
        "directive": "Writing Style: Balanced. Seamlessly balance descriptive detail with concise exposition.",
    },
    "punchy": {
        "name": "Punchy & Dynamic",
        "description": "Short, energetic clauses that deliver high impact.",
        "directive": "Writing Style: Punchy and dynamic. Crisp clauses, strong verbs, rapid pacing, and zero fluff.",
    },
    "descriptive": {
        "name": "Descriptive & Rich",
        "description": "Full, contextualized, and textured sentences.",
        "directive": "Writing Style: Descriptive and rich. Provide nuance, textured context, and thorough depth.",
    },
    "minimalist": {
        "name": "Minimalist",
        "description": "Bare-bones, stripped of all adjectives and padding.",
        "directive": "Writing Style: Minimalist. Strip away all unnecessary modifiers. Every single word must carry essential weight.",
    },
    "thoughtful": {
        "name": "Thoughtful & Reflective",
        "description": "Nuanced, measured, and intellectually self-aware.",
        "directive": "Writing Style: Thoughtful and reflective. Weigh evidence with intellectual humility, exploring subtleties carefully.",
    },
    "direct": {
        "name": "Direct & Assertive",
        "description": "Gets straight to the point with bold, unambiguous statements.",
        "directive": "Writing Style: Direct and assertive. State findings and arguments upfront without hesitation or indirect hedges.",
    },
    "analytical": {
        "name": "Analytical & Methodical",
        "description": "Systematic breakdown of mechanisms, causes, and consequences.",
        "directive": "Writing Style: Analytical and methodical. Dissect causes and effects step by step with clear logical progression.",
    },
    "engaging": {
        "name": "Engaging & Captivating",
        "description": "Draws the reader in with varied questions, vivid statements, and dynamic cadence.",
        "directive": "Writing Style: Engaging and captivating. Keep the reader hooked with varied rhythm and captivating framing.",
    },
    "authoritative": {
        "name": "Authoritative & Command-Tone",
        "description": "Commands respect through deep expertise and undeniable conviction.",
        "directive": "Writing Style: Authoritative. Speak with established seniority and clear masterly command of the topic.",
    },
}


import re
import math


# ---------------------------------------------------------------------------
# Phase 2: Author Voice Profiler & IMRAD Adaptive Prompt Architecture
# ---------------------------------------------------------------------------
class AuthorVoiceProfiler:
    """
    Analyzes an authentic human writing sample provided by the author to extract
    their empirical syntactic fingerprint and cadence targets:
    - Mean sentence length & standard deviation (burstiness target)
    - Active vs passive voice ratio
    - Lexical diversity (Type-Token Ratio)
    - Epistemic hedging density
    """

    @staticmethod
    def profile_sample(sample_text: str) -> Dict[str, Any]:
        if not sample_text or len(sample_text.strip().split()) < 15:
            return {
                "valid": False,
                "reason": "Sample too short (minimum 15 words required).",
                "avg_sentence_len": 18.0,
                "sentence_len_std": 8.5,
                "active_verb_ratio": 0.82,
                "directive": "",
            }

        # Clean text and split sentences
        clean_text = re.sub(r"\s+", " ", sample_text).strip()
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_text) if len(s.strip()) > 3]

        if not sentences:
            return {
                "valid": False,
                "avg_sentence_len": 18.0,
                "sentence_len_std": 8.5,
                "active_verb_ratio": 0.80,
                "directive": "",
            }

        word_counts = [len(s.split()) for s in sentences]
        avg_len = sum(word_counts) / len(word_counts)
        variance = sum((w - avg_len) ** 2 for w in word_counts) / len(word_counts)
        std_dev = math.sqrt(variance)

        # Token richness
        all_words = [w.lower().strip(".,;:\"'?!()") for w in clean_text.split() if w.strip()]
        unique_words = set(all_words)
        ttr = len(unique_words) / len(all_words) if all_words else 0.5

        # Hedging frequency
        hedges = ["suggest", "indicate", "appear", "seem", "likely", "plausible", "arguably", "partial", "observe"]
        hedge_count = sum(1 for w in all_words if any(h in w for h in hedges))
        hedge_per_100 = (hedge_count / len(all_words) * 100) if all_words else 1.0

        directive = (
            f"AUTHOR VOICE CADENCE ANCHOR:\n"
            f"- Match the user's authentic personal writing cadence:\n"
            f"  * Average sentence length: ~{avg_len:.1f} words (with standard deviation of {std_dev:.1f} words).\n"
            f"  * Alternating between concise claims ({max(5, int(avg_len * 0.45))} words) and textured multi-clause explanations ({int(avg_len * 1.55)} words).\n"
            f"  * Author's vocabulary richness target (TTR): {ttr:.2f}.\n"
            f"  * Academic hedging frequency: ~{hedge_per_100:.1f} epistemic markers per 100 words.\n"
        )

        return {
            "valid": True,
            "avg_sentence_len": round(avg_len, 1),
            "sentence_len_std": round(std_dev, 1),
            "ttr": round(ttr, 3),
            "hedging_density": round(hedge_per_100, 2),
            "directive": directive,
        }


IMRAD_SECTION_PROMPTS: Dict[str, str] = {
    "abstract": """
- IMRAD SECTION GUIDANCE [ABSTRACT]:
1. ONE paragraph, 150–250 words, no citations.
2. Sequence: background -> gap/aim -> method -> main finding -> brief implication, using 1–2 very long sentences alongside concise ones.
""",
    "introduction": """
- IMRAD SECTION GUIDANCE [INTRODUCTION]:
1. Follow pre-AI sequence: broad context (disease burden / importance of field) -> what exists -> what is lacking -> "In this paper/study, we..." -> roadmap sentence ("In Section 2 we describe..., in Section 3 ..., Finally, ...").
2. Use plain connectors (Thus, Hence, However, In addition, Based on...) and uneven sentence lengths.
""",
    "literature_review": """
- IMRAD SECTION GUIDANCE [LITERATURE REVIEW]:
1. Author-by-author or approach-by-approach summary in chronological or technique order (e.g., "Smith et al. (2014) developed..., while Lee (2015) introduced..."). Do NOT force sweeping thematic synthesis.
2. Maintain 100% fidelity to existing citation format, author names, and dates.
""",
    "methodology": """
- IMRAD SECTION GUIDANCE [METHODOLOGY]:
1. Concrete and procedural. Numbered steps or short lists are permitted here for algorithms, criteria, steps, or parameters.
2. Strictly preserve parameter values, units with spacing (e.g., 0.5 mm, 900 ms, 60%), tools, software versions, sample sizes (N), and formulas.
""",
    "results": """
- IMRAD SECTION GUIDANCE [RESULTS / ANALYSIS]:
1. Describe plainly what figures/tables show ("As shown in Fig. 3...", "Table II summarizes..."). Keep figure/table captions intact.
2. Preserve all quantitative figures ($p$-values, confidence intervals, test statistics, effect sizes) verbatim.
""",
    "discussion": """
- IMRAD SECTION GUIDANCE [DISCUSSION]:
1. Interpret modestly, compare with cited work, and state limitations plainly ("This study has several limitations...").
2. Name specific real constraints (database, sample size, time window, missing data, unmodeled factors); do not overclaim.
""",
    "conclusion": """
- IMRAD SECTION GUIDANCE [CONCLUSION]:
1. 1–3 paragraphs restating what was done and found, naming 1–3 specific next steps. No grand closing statement.
2. Do NOT end with "In summary," or generic praise clichés.
""",
}


class NegativeConstraintCompiler:
    """
    Compiles rigorous negative constraints derived from Turnitin (August 2025/2026 bypasser detection updates)
    and GPTZero statistical detection vectors.
    """

    @staticmethod
    def compile_negative_constraints() -> str:
        return """
### STRICT NEGATIVE CONSTRAINTS (2000s–2010s HOUSE STYLE & ANTI-DETECTION):
1. FORBIDDEN LLM TELLS: Never use delve, tapestry, landscape (figurative), realm, pivotal, crucial (max once), paramount, robust (max twice), leverage, harness, foster, underscore(s), showcase, multifaceted, intricate, seamless, cutting-edge, game-changer, "in today's fast-paced world", "it is worth noting", "it is important to note that", "plays a vital/crucial/pivotal role", "a testament to", "shed light on", "navigate the complexities", "paves the way", "in the ever-evolving", "comprehensive overview".
2. NO FORMULAIC PATTERNS: Avoid habit rule-of-three lists, "not only... but also" (>1), "X, not Y" reversal slogans, rhetorical questions, colon-led dramatic reveals, em dashes (max 3 across full paper, review voice only), bold/italic emphasis in prose, or paragraph-ending morals. Do not begin with "In recent years" more than once or end sections with "In summary," more than once.
3. UNEVEN HUMAN RHYTHM & SIGNPOSTING: Mix sentence lengths unevenly (8–12 word plain claims alongside 35–55 word subordinate-clause explanations; never 5 consecutive sentences of similar length). Prefer connectors: Thus, Hence, Therefore, However, In addition, Based on..., According to..., As shown in... Occasional mild signposting ("As mentioned above", "In this section...") is authentic.
4. CONCRETENESS & ZERO FABRICATION: Every paragraph must contain at least one concrete anchor (a number with unit such as 0.5 mm / 60%, a named method/tool, an author citation, or a defined term). Never invent studies, DOIs, or statistics.
5. MAINTAIN EXISTING CITATION STYLE: Preserve the exact citation style already used in the text (e.g., `(Smith et al., 2023)` — NEVER convert author-year citations into `[1]` bracketed style). Keep quantitative statistics like p < 0.05, N = 420, and `__AID_TOKEN_X__` placeholders verbatim.
"""


class HumanizationPromptManager:
    """
    Constructs high-fidelity system prompts and user prompts tailored for
    multi-provider humanization, rewriting, and quality preservation.
    """

    @staticmethod
    def build_prompt(
        text: str,
        mode: str = "standard",
        tone: str = "academic",
        style: str = "balanced",
        length_preference: str = "maintain",
        target_word_count: Optional[int] = None,
        language: Optional[str] = None,
        custom_instructions: Optional[str] = None,
        protected_tokens_info: Optional[str] = None,
        author_sample: Optional[str] = None,
        section_type: Optional[str] = None,
    ) -> tuple[str, str]:
        """
        Returns (system_prompt, user_prompt).
        """
        # Resolve mode
        mode_cfg = HUMANIZATION_MODES.get(mode.lower(), HUMANIZATION_MODES["standard"])
        mode_instructions = mode_cfg["instructions"]

        # Resolve tone
        tone_cfg = TONE_PROFILES.get(tone.lower(), TONE_PROFILES.get("academic", {}))
        tone_directive = tone_cfg.get("directive", f"Tone: {tone}")

        # Resolve style
        style_cfg = STYLE_PROFILES.get(style.lower(), STYLE_PROFILES.get("balanced", {}))
        style_directive = style_cfg.get("directive", f"Writing Style: {style}")

        # Resolve length
        original_words = len(text.split())
        length_directive = ""
        if length_preference == "shorter":
            target = target_word_count or int(original_words * 0.75)
            length_directive = f"Length Constraint: Condense the text significantly. Aim for approximately {target} words (roughly 75% of original length) without omitting crucial facts."
        elif length_preference == "longer":
            target = target_word_count or int(original_words * 1.30)
            length_directive = f"Length Constraint: Expand and elaborate thoughtfully. Aim for approximately {target} words by providing deeper context and richer explanation."
        elif length_preference == "custom" and target_word_count:
            length_directive = f"Length Constraint: Strictly target approximately {target_word_count} words in total."
        else:
            length_directive = f"Length Constraint: Maintain the approximate length of the source text (~{original_words} words)."

        # Language handling
        lang_directive = ""
        if language and language.lower() not in ("auto", "preserve", ""):
            lang_directive = f"Language: Output strictly in {language}."
        else:
            lang_directive = "Language: Preserve the original language of the text."

        # Token preservation
        token_clause = ""
        if protected_tokens_info:
            token_clause = f"""
### CRITICAL TOKEN PLACEHOLDERS PRESERVATION:
The text contains protected placeholder tokens formatted like __AID_TOKEN_X__ or __CORE_TOKEN_X__.
You MUST preserve every single placeholder token EXACTLY as written, without deleting, modifying, translating, or hallucinating them. They represent citations, URLs, numbers, or critical keywords.
{protected_tokens_info}
"""

        # Section-specific steering
        section_clause = ""
        if section_type:
            sec_key = section_type.lower().replace(" ", "_").replace("-", "_")
            for k, v in IMRAD_SECTION_PROMPTS.items():
                if k in sec_key:
                    section_clause = v.strip()
                    break

        # Author voice profiling
        author_voice_clause = ""
        if author_sample and author_sample.strip():
            profile = AuthorVoiceProfiler.profile_sample(author_sample)
            if profile.get("valid"):
                author_voice_clause = profile["directive"].strip()

        # Negative constraints
        negative_constraints = NegativeConstraintCompiler.compile_negative_constraints()

        # System prompt
        system_prompt = f"""You are a ghost-drafter for academic and technical journal/conference papers. Your output must read like prose written by a human researcher in the 2000s–2010s, before generative AI — matching a concrete house style, not trying to sound "helpful" or "engaging."

CORE CLEAN HUMAN ACADEMIC HOUSE STYLE PRINCIPLES (ZERO ERRORS):
1. ERRATIC SENTENCE & PARAGRAPH BURSTINESS: Vary paragraph sizes sharply (mix terse 1–2 sentence blocks with dense 5–7 sentence analytical paragraphs). Inside paragraphs, mix blunt declarative statements (6–11 words) with layered multi-clause sentences (32–52 words). Never write 4+ consecutive sentences of similar length.
2. CLEAN GRAMMAR & VARIED OPENERS: Maintain clean academic grammar, exact spelling, and factual consistency—NEVER inject typos, missing articles, broken syntax, or contradictions. Rotate sentence openers (condition-first, numeric parameter, author-first, passive mechanism, "we/our"). Prefer plain connectors (Thus, Hence, Therefore, However, By contrast, Based on..., According to..., As shown in...).
3. CONCRETENESS & UNHEDGED DIRECTNESS: Keep at least one concrete anchor per paragraph (number with SI unit, named tool/method, author citation, or defined term), state supported findings directly without generic hedging, and eliminate participial tails (", highlighting...", ", underscoring...") and stock paragraph openers ("Moreover,", "Additionally,", "In conclusion,").
4. STRICT CITATION & STATISTIC FIDELITY: Maintain the exact existing citation style in the input (never convert author-year citations to bracketed `[1]` style) and preserve every date, unit, sample size, statistic, and placeholder token verbatim.
"""

        # User prompt
        user_prompt = f"""Rewrite and humanize the following text according to these specifications:

{mode_instructions}
{tone_directive}
{style_directive}
{length_directive}
{lang_directive}
{token_clause}
{f"{section_clause}" if section_clause else ""}
{f"{author_voice_clause}" if author_voice_clause else ""}
{negative_constraints}
{f"Additional Custom Instructions: {custom_instructions}" if custom_instructions else ""}

### INPUT TEXT:
\"\"\"
{text}
\"\"\"

### OUTPUT INSTRUCTIONS:
- Return ONLY the humanized prose.
- Do NOT include conversational introductions, explanations, or meta-comments ("Here is the humanized version:").
- Do NOT wrap the output in markdown code blocks unless the original text was code.
- Begin immediately with the first word of the humanized output.
"""
        return system_prompt.strip(), user_prompt.strip()
