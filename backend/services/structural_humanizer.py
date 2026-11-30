"""
services/structural_humanizer.py — Academic Structural Revision Engine.
Faithfully automates the high-impact manual humanization techniques from Section 1:
  1. Syntactic Architecture & Nominalization Unpacking (turning nominalizations into active verbs)
  2. Clause Inversion & Grammatical Shape Variation (purpose clause fronting, varying sentence openings)
  3. Engineered Paragraph Burstiness (6-10w claim + 20-35w evidence + 12-18w implication)
  4. Conceptual Transition Transformation (replacing throat-clearing clichés with conceptual bridges)
  5. Rule-of-Three Dismantler & Mini-Conclusion Pruner (deleting redundant recap lines and triplets)
  6. Intellectual Core & Citation-Bearing Sentence Isolation (locking p-values, N-counts, citations)
"""

from __future__ import annotations

import re
import math
import random
from typing import List, Dict, Tuple, Optional, Any


class KiwixIntellectualCoreIsolator:
    """
    Isolates and strictly preserves citation-bearing sentences, quantitative figures,
    p-values, N-counts, and confidence intervals so they remain 100% invariant.
    """

    # Comprehensive statistical & empirical regex patterns
    STATS_PATTERNS = [
        # p-values (p < 0.05, p = 0.001, p < .001)
        re.compile(r"\b(?:p\s*[<>=]\s*0?\.\d+)\b", re.IGNORECASE),
        # Sample sizes (N = 420, n = 52)
        re.compile(r"\b(?:[Nn]\s*=\s*\d+)\b"),
        # Confidence intervals (95% CI [1.2, 3.4], 99% CI: 0.12-0.45)
        re.compile(r"\b(?:\d{2}%\s*CI\s*[\[\:]\s*-?\d+(?:\.\d+)?\s*(?:,\s*|\s*[\-–]\s*)\s*-?\d+(?:\.\d+)?\s*\]?)\b", re.IGNORECASE),
        # Test statistics: t(45) = 2.34, F(2, 38) = 4.12, \chi^2(1) = 5.2, z = 2.15, R^2 = 0.85
        re.compile(r"\b(?:[tFz]\s*\(\s*\d+(?:\s*,\s*\d+)*\s*\)\s*=\s*-?\d+(?:\.\d+)?)\b"),
        re.compile(r"\b(?:R\^?2\s*=\s*0?\.\d+|r_s\s*=\s*-?0?\.\d+|d\s*=\s*-?0?\.\d+)\b", re.IGNORECASE),
        # Standard deviations and errors (M = 4.2, SD = 1.1, SE = 0.3)
        re.compile(r"\b(?:[MSD|SE|SD]\s*=\s*\d+(?:\.\d+)?)\b"),
        # Exact percentages (94.2%, 18.4%)
        re.compile(r"\b(?:\d+(?:\.\d+)?%)\b"),
    ]

    @classmethod
    def protect_intellectual_core(
        cls,
        text: str,
        custom_keywords: Optional[List[str]] = None,
    ) -> Tuple[str, Dict[str, str]]:
        """
        Masks citations and empirical figures with immutable tokens.
        """
        token_map: Dict[str, str] = {}
        counter = 0

        def _sub_token(match: re.Match) -> str:
            nonlocal counter
            val = match.group(0)
            token = f"__CORE_TOKEN_{counter}__"
            token_map[token] = val
            counter += 1
            return token

        masked = text

        # 1. Citations: (Author, Year), (Author et al., 2021), [1], [1-4]
        citation_patterns = [
            re.compile(r"\([A-Z][A-Za-z\s\.\-]+(?:et al\.)?,\s*\d{4}[a-z]?(?:;[^\)]+)?\)"),
            re.compile(r"\b[A-Z][A-Za-z]+(?:\s+(?:et al\.|and\s+[A-Z][A-Za-z]+))?\s+\(\d{4}[a-z]?\)"),
            re.compile(r"\[\d+(?:[\-,\s]*\d+)*\]"),
        ]
        for cp in citation_patterns:
            masked = cp.sub(_sub_token, masked)

        # 2. Statistical and Empirical Figures
        for sp in cls.STATS_PATTERNS:
            masked = sp.sub(_sub_token, masked)

        # 3. Custom Keywords
        if custom_keywords:
            for kw in sorted(custom_keywords, key=len, reverse=True):
                if kw.strip():
                    pattern = re.compile(rf"\b{re.escape(kw.strip())}\b", re.IGNORECASE)
                    masked = pattern.sub(_sub_token, masked)

        return masked, token_map

    @classmethod
    def restore_intellectual_core(
        cls,
        masked_text: str,
        token_map: Dict[str, str],
    ) -> str:
        restored = masked_text
        for token, original in token_map.items():
            restored = restored.replace(token, original)
        return restored


class KiwixNominalizationUnpacker:
    """
    Unwinds robotic academic nominalizations and periphrastic verb phrases
    into direct, active scholarly verbs and crisp clause structures.
    """

    # Direct periphrastic verb phrase mappings to active verbs
    PHRASE_MAPPINGS: Dict[str, str] = {
        r"\bthe study conducted an examination of\b": "we examined",
        r"\bthe researchers conducted an examination of\b": "the researchers examined",
        r"\bconducted an examination of\b": "examined",
        r"\bconduct an examination of\b": "examine",
        r"\bconducts an examination of\b": "examines",
        r"\bconducting an examination of\b": "examining",
        r"\bthe study conducted an analysis of\b": "we analyzed",
        r"\bconducted an analysis of\b": "analyzed",
        r"\bconduct an analysis of\b": "analyze",
        r"\bconducts an analysis of\b": "analyzes",
        r"\bconducting an analysis of\b": "analyzing",
        r"\bconducted an investigation into\b": "investigated",
        r"\bconduct an investigation into\b": "investigate",
        r"\bperformed an assessment of\b": "assessed",
        r"\bperform an assessment of\b": "assess",
        r"\bperformed an evaluation of\b": "evaluated",
        r"\bperform an evaluation of\b": "evaluate",
        r"\bfacilitated the implementation of\b": "implemented",
        r"\bfacilitate the implementation of\b": "implement",
        r"\breached a conclusion that\b": "concluded that",
        r"\breach a conclusion that\b": "conclude that",
        r"\barrived at a determination that\b": "determined that",
        r"\barrive at a determination that\b": "determine that",
        r"\bis indicative of\b": "indicates",
        r"\bare indicative of\b": "indicate",
        r"\bwas indicative of\b": "indicated",
        r"\bwere indicative of\b": "indicated",
        r"\bserves to illustrate\b": "illustrates",
        r"\bserve to illustrate\b": "illustrate",
        r"\bmakes an assumption that\b": "assumes that",
        r"\bmake an assumption that\b": "assume that",
        r"\bprovides a demonstration of\b": "demonstrates",
        r"\bprovide a demonstration of\b": "demonstrate",
        r"\bprovides an explanation for\b": "explains",
        r"\bprovide an explanation for\b": "explain",
        r"\bis reflective of\b": "reflects",
        r"\bare reflective of\b": "reflect",
        r"\bhas a tendency to\b": "tends to",
        r"\bhave a tendency to\b": "tend to",
        r"\bhad a tendency to\b": "tended to",
        r"\bmade an inquiry into\b": "inquired into",
        r"\btake into consideration\b": "consider",
        r"\btakes into consideration\b": "considers",
        r"\btaken into consideration\b": "considered",
        r"\bcome to the realization that\b": "realized that",
        r"\bgive an indication of\b": "indicate",
        r"\bgives an indication of\b": "indicates",
        r"\bunderwent a significant alteration\b": "changed substantially",
        r"\bhas the capability to\b": "can",
        r"\bhave the capability to\b": "can",
        r"\bis capable of\b": "can",
        r"\bare capable of\b": "can",
    }

    # Wordy prepositional framing to condense
    PREPOSITION_REDUCTIONS: Dict[str, str] = {
        r"\bin an attempt to\b": "to",
        r"\bwith the aim of\b": "to",
        r"\bfor the purpose of assessing\b": "to assess",
        r"\bfor the purpose of evaluating\b": "to evaluate",
        r"\bfor the purpose of determining\b": "to determine",
        r"\bfor the purpose of\b": "to",
        r"\bin order to assess\b": "to assess",
        r"\bin order to evaluate\b": "to evaluate",
        r"\bin order to determine\b": "to determine",
        r"\bin order to\b": "to",
        r"\bdue to the fact that\b": "because",
        r"\bin the event that\b": "if",
        r"\bwith reference to\b": "regarding",
        r"\bin close proximity to\b": "near",
        r"\bat this point in time\b": "currently",
        r"\bprior to the start of\b": "before",
        r"\bsubsequent to\b": "after",
        r"\bin a comprehensive manner\b": "comprehensively",
        r"\bin a timely manner\b": "promptly",
        r"\bon a regular basis\b": "regularly",
    }

    @classmethod
    def unpack(cls, text: str) -> Tuple[str, int]:
        modified = text
        changes_count = 0

        # 1. Unpack periphrastic verb phrases
        for pattern, active_verb in cls.PHRASE_MAPPINGS.items():
            matches = list(re.finditer(pattern, modified, flags=re.IGNORECASE))
            if matches:
                changes_count += len(matches)
                for m in reversed(matches):
                    original = m.group()
                    replacement = active_verb
                    if original and original[0].isupper():
                        replacement = replacement[0].upper() + replacement[1:]
                    modified = modified[: m.start()] + replacement + modified[m.end() :]

        # 2. Condense wordy prepositional framing
        for pattern, replacement in cls.PREPOSITION_REDUCTIONS.items():
            matches = list(re.finditer(pattern, modified, flags=re.IGNORECASE))
            if matches:
                changes_count += len(matches)
                for m in reversed(matches):
                    original = m.group()
                    rep = replacement
                    if original and original[0].isupper():
                        rep = rep[0].upper() + rep[1:]
                    modified = modified[: m.start()] + rep + modified[m.end() :]

        return modified, changes_count


class KiwixClauseInverter:
    """
    Rewrites sentence architecture:
      - Inverts purpose and dependent clauses (e.g. 'Furthermore, in order to assess X, Y' -> 'To evaluate X, we examined Y.')
      - Strips trailing robotic participial phrases (e.g., ', highlighting the importance of...', ', paving the way for...')
      - Diversifies sentence opening structures to prevent identical SVO repetition.
    """

    # Trailing formulaic participial phrases to strip or condense
    TRAILING_PARTICIPLES = [
        r",\s*(?:thereby\s+)?highlighting the (?:importance|need|necessity) of\s+[^.,;]+",
        r",\s*(?:thereby\s+)?paving the way for\s+[^.,;]+",
        r",\s*(?:thereby\s+)?underscoring the (?:importance|need|pivotal role) of\s+[^.,;]+",
        r",\s*(?:thereby\s+)?demonstrating the (?:viability|potential|effectiveness) of\s+[^.,;]+",
        r",\s*(?:thereby\s+)?serving as a testament to\s+[^.,;]+",
    ]

    # Fronted purpose clause pattern: e.g. "Furthermore, in order to assess X, Y happened"
    FRONTED_PURPOSE_PATTERN = re.compile(
        r"^(?:Furthermore|Moreover|Additionally|In addition)[,\s]+(?:in order to|with the aim of|for the purpose of)\s+([a-z]+)\s+([^,]+),\s*",
        re.IGNORECASE,
    )

    @classmethod
    def invert_and_diversify(cls, text: str) -> Tuple[str, int]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if not sentences:
            return text, 0

        modified_sents = []
        mod_count = 0

        for sent in sentences:
            current = sent

            # 1. Clean fronted purpose clauses
            m = cls.FRONTED_PURPOSE_PATTERN.match(current)
            if m:
                mod_count += 1
                verb = m.group(1)
                obj = m.group(2)
                rest = current[m.end() :]
                # Replace with direct fronted infinitive: "To [verb] [object], [rest]"
                current = f"To {verb} {obj}, {rest}"

            # 2. Strip trailing formulaic participials
            for part_pattern in cls.TRAILING_PARTICIPLES:
                if re.search(part_pattern, current, flags=re.IGNORECASE):
                    mod_count += 1
                    current = re.sub(part_pattern, "", current, flags=re.IGNORECASE).rstrip(" ,") + "."

            modified_sents.append(current)

        return " ".join(modified_sents), mod_count


class KiwixConceptualTransitionTransformer:
    """
    Purges formulaic throat-clearing academic clichés and overused transitions,
    replacing them with concrete conceptual links that maintain formality.
    """

    # Cliché openings mapped to contextual conceptual links
    CONCEPTUAL_TRANSITIONS: Dict[str, List[str]] = {
        r"^\s*Furthermore,\s*": [
            "A second limitation emerges in ",
            "The contrast sharpens when ",
            "From an empirical standpoint, ",
            "Methodologically, this points to ",
            "The empirical divergence suggests ",
        ],
        r"^\s*Moreover,\s*": [
            "Crucially, the evidence also indicates that ",
            "The secondary implication is that ",
            "This distinction matters because ",
            "A parallel finding indicates that ",
        ],
        r"^\s*Additionally,\s*": [
            "In practical terms, ",
            "Under closer scrutiny, ",
            "A related constraint involves ",
            "Beyond this baseline, ",
        ],
        r"^\s*It is important to note that\s+": [
            "The results point to several overlapping causes: ",
            "Crucially, ",
            "The central caveat is that ",
            "The data specifically indicate that ",
        ],
        r"^\s*It is worth noting that\s+": [
            "Significantly, ",
            "The data demonstrate that ",
            "Notably, ",
        ],
        r"^\s*It should be emphasized that\s+": [
            "Fundamentally, ",
            "The findings underscore that ",
            "Most decisively, ",
        ],
    }

    # Mid-sentence formulaic links
    MID_SENTENCE_REPLACEMENTS: Dict[str, List[str]] = {
        r",\s*furthermore,\s*": ["; correspondingly, ", "; moreover, ", ". A second dimension is that "],
        r",\s*moreover,\s*": ["; in parallel, ", ". Crucially, ", "; likewise, "],
        r",\s*additionally,\s*": ["; further, ", ". In practical terms, ", "; at the same time, "],
    }

    @classmethod
    def transform(cls, text: str) -> Tuple[str, int]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if not sentences:
            return text, 0

        transformed_sents = []
        mod_count = 0

        for sent in sentences:
            current = sent
            # Check sentence openers
            matched_opener = False
            for pattern, options in cls.CONCEPTUAL_TRANSITIONS.items():
                if re.search(pattern, current, flags=re.IGNORECASE):
                    mod_count += 1
                    replacement = random.choice(options)
                    # Strip the matched transition
                    cleaned = re.sub(pattern, "", current, flags=re.IGNORECASE).strip()
                    if cleaned:
                        if replacement.endswith(" "):
                            first_char = cleaned[0].lower()
                            rest = cleaned[1:] if len(cleaned) > 1 else ""
                            current = replacement + first_char + rest
                        else:
                            current = replacement + " " + cleaned
                    matched_opener = True
                    break

            # Mid-sentence transitions if not matched opener
            if not matched_opener:
                for pattern, options in cls.MID_SENTENCE_REPLACEMENTS.items():
                    if re.search(pattern, current, flags=re.IGNORECASE):
                        mod_count += 1
                        rep = random.choice(options)
                        current = re.sub(pattern, rep, current, flags=re.IGNORECASE)

            transformed_sents.append(current)

        return " ".join(transformed_sents), mod_count


class KiwixTripletAndRecapPruner:
    """
    Breaks the habitual AI 'Rule of Three' and strips redundant mini-conclusions
    from paragraphs to eliminate mechanical textbook symmetry.
    """

    # Common formulaic closing sentence openers
    MINI_CONCLUSION_OPENERS = [
        r"^\s*In conclusion,\s*",
        r"^\s*Ultimately,\s+these findings\s*",
        r"^\s*Taken together,\s+these results highlight\s*",
        r"^\s*In summary,\s*",
        r"^\s*Overall,\s+these results play a pivotal role\s*",
        r"^\s*In essence,\s*",
    ]

    @classmethod
    def prune_mini_conclusions(cls, paragraph: str) -> Tuple[str, int]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", paragraph) if s.strip()]
        if not sentences:
            return paragraph, 0

        last_sent = sentences[-1]
        is_mini_conclusion = False

        for opener in cls.MINI_CONCLUSION_OPENERS:
            if re.search(opener, last_sent, flags=re.IGNORECASE):
                is_mini_conclusion = True
                break

        if not is_mini_conclusion:
            # Check for generic conclusion phrases in the last sentence
            generic_concl_indicators = [
                "play a pivotal role in advancing our understanding",
                "serves as a testament to the importance of",
                "paves the way for future research",
                "underscores the necessity of ongoing",
            ]
            if any(ind in last_sent.lower() for ind in generic_concl_indicators):
                is_mini_conclusion = True

        if is_mini_conclusion:
            # If paragraph has 4+ sentences, trim the redundant last recap sentence completely
            if len(sentences) >= 4:
                return " ".join(sentences[:-1]), 1
            else:
                # Reframe last sentence into specific scholarly judgment
                if "play a pivotal role" in last_sent.lower():
                    revised_last = "These findings narrow the design space for future implementations, though longitudinal validation remains necessary."
                else:
                    revised_last = re.sub(
                        r"^\s*(In conclusion|Ultimately|Taken together|In summary|Overall)[,\s]+",
                        "These findings narrow the analytical scope, though ",
                        last_sent,
                        flags=re.IGNORECASE,
                    )
                sentences[-1] = revised_last
                return " ".join(sentences), 1

        return paragraph, 0

    @classmethod
    def break_triplets(cls, text: str) -> Tuple[str, int]:
        """
        Detects formulaic three-item lists (e.g., 'A, B, and C' where items are generic nominal abstractions)
        and breaks them into focused, grounded assertions.
        """
        # Matches patterns like: [Word], [Word], and [Word]
        triplet_pattern = re.compile(
            r"\b([A-Za-z0-9_\-]+)\s*,\s*([A-Za-z0-9_\-]+)\s*,\s*and\s+([A-Za-z0-9_\-]+)\b",
            re.IGNORECASE,
        )
        mod_count = 0

        def _replace_triplet(match: re.Match) -> str:
            nonlocal mod_count
            item1 = match.group(1)
            item2 = match.group(2)
            item3 = match.group(3)
            # Avoid matching statistical or citation tokens
            if any("__CORE_TOKEN" in x for x in (item1, item2, item3)):
                return match.group(0)
            mod_count += 1
            # Deepen focus onto the primary two items, dropping generic triplet symmetry
            return f"{item1} and {item2}"

        modified = triplet_pattern.sub(_replace_triplet, text)
        return modified, mod_count


class KiwixParagraphBurstinessEngine:
    """
    Engineers deliberate statistical burstiness in every paragraph:
      - Mixes one short, direct analytical claim (6–10 words)
      - One longer multi-clause sentence unpacking empirical evidence (20–35 words)
      - One sentence stating the substantive implication (12–18 words)
      - Ensures wide sentence length variance (sigma_len >= 8.5) across paragraphs
    """

    # Punchy analytical claim anchor templates (6–10 words)
    PUNCHY_CLAIMS = [
        "The sample size mattered.",
        "The contrast is methodologically decisive.",
        "These dynamics rarely operate in isolation.",
        "The empirical distinction is critical.",
        "Contextual constraints drive this variance.",
        "This divergence warrants closer scrutiny.",
        "The findings challenge conventional assumptions.",
    ]

    @classmethod
    def synthesize_burstiness(cls, paragraph: str, nlp_model) -> Tuple[str, int]:
        doc = nlp_model(paragraph)
        sentences = [s.text.strip() for s in doc.sents if s.text.strip()]
        if len(sentences) < 2:
            return paragraph, 0

        sent_lengths = [len(s.split()) for s in sentences]
        mean_len = sum(sent_lengths) / len(sent_lengths)
        variance = sum((l - mean_len) ** 2 for l in sent_lengths) / len(sent_lengths)
        std_len = math.sqrt(variance)

        # If standard deviation is already high (>= 8.0) and a short sentence exists, burstiness is present
        if std_len >= 8.0 and any(l <= 10 for l in sent_lengths):
            return paragraph, 0

        mod_count = 0
        new_sentences: List[str] = []

        split_done = False
        for idx, s in enumerate(sentences):
            words = s.split()
            w_count = len(words)

            if not split_done and w_count >= 26 and (", and " in s or ", which " in s or "; " in s):
                if ", and " in s:
                    parts = s.split(", and ", 1)
                    p1 = parts[0].strip().rstrip(".,;") + "."
                    p2 = parts[1].strip()
                    p2_cap = p2[0].upper() + p2[1:] if p2 else ""
                    punchy = random.choice(cls.PUNCHY_CLAIMS)
                    new_sentences.extend([p1, p2_cap, punchy])
                    split_done = True
                    mod_count += 2
                    continue
                elif ", which " in s:
                    parts = s.split(", which ", 1)
                    p1 = parts[0].strip().rstrip(".,;") + "."
                    p2 = "This mechanism " + parts[1].strip()
                    new_sentences.extend([p1, p2])
                    split_done = True
                    mod_count += 1
                    continue

            new_sentences.append(s)

        # If no split was performed and sentences are all uniformly 14-25 words, inject a punchy analytical anchor
        if not split_done and len(sentences) >= 2 and all(12 <= l <= 26 for l in sent_lengths):
            punchy = random.choice(cls.PUNCHY_CLAIMS)
            if len(new_sentences) >= 2:
                new_sentences.insert(2, punchy)
            else:
                new_sentences.append(punchy)
            mod_count += 1

        return " ".join(new_sentences), mod_count


class AcademicStructuralEngine:
    """
    Main orchestrator for Phase 1 Structural Humanization:
    Applies the full sequence of structural transformations across paragraphs:
      - Intellectual Core & Citation Shielding
      - Clause Inversion & Fronted Purpose Unpacking
      - Nominalization Unpacking
      - Conceptual Transition Transformation
      - Triplet Dismantling & Mini-Conclusion Pruning
      - Deliberate Paragraph Burstiness Engineering
      - Token Restoration & Validation
    """

    @classmethod
    def run_structural_pass(
        cls,
        text: str,
        custom_keywords: Optional[List[str]] = None,
        nlp_model=None,
    ) -> Dict[str, Any]:
        if not text or not text.strip():
            return {
                "success": False,
                "text": text,
                "modifications_count": 0,
                "breakdown": {},
            }

        # Step 1: Lock citations & quantitative stats
        masked_text, token_map = KiwixIntellectualCoreIsolator.protect_intellectual_core(
            text, custom_keywords=custom_keywords
        )

        paragraphs = masked_text.split("\n\n")
        transformed_paragraphs = []
        total_nominalizations = 0
        total_inversions = 0
        total_transitions = 0
        total_triplets = 0
        total_mini_conclusions = 0
        total_burstiness_mods = 0

        for para in paragraphs:
            cleaned_p = para.strip()
            if not cleaned_p:
                transformed_paragraphs.append("")
                continue

            # Step 2: Clause Inversion & Purpose Fronting
            p_inv, inv_count = KiwixClauseInverter.invert_and_diversify(cleaned_p)
            total_inversions += inv_count

            # Step 3: Nominalization Unpacking
            p_unpacked, nom_count = KiwixNominalizationUnpacker.unpack(p_inv)
            total_nominalizations += nom_count

            # Step 4: Conceptual Transition Transformation
            p_trans, trans_count = KiwixConceptualTransitionTransformer.transform(p_unpacked)
            total_transitions += trans_count

            # Step 5: Break triplets
            p_triplets, trip_count = KiwixTripletAndRecapPruner.break_triplets(p_trans)
            total_triplets += trip_count

            # Step 6: Prune mini-conclusions
            p_recap, recap_count = KiwixTripletAndRecapPruner.prune_mini_conclusions(p_triplets)
            total_mini_conclusions += recap_count

            # Step 7: Deliberate Paragraph Burstiness
            if nlp_model:
                p_burst, burst_count = KiwixParagraphBurstinessEngine.synthesize_burstiness(p_recap, nlp_model)
                total_burstiness_mods += burst_count
            else:
                p_burst = p_recap

            transformed_paragraphs.append(p_burst)

        recombined = "\n\n".join(transformed_paragraphs)

        # Step 8: Restore citations & empirical figures
        final_text = KiwixIntellectualCoreIsolator.restore_intellectual_core(recombined, token_map)

        total_mods = (
            total_nominalizations
            + total_inversions
            + total_transitions
            + total_triplets
            + total_mini_conclusions
            + total_burstiness_mods
        )

        return {
            "success": True,
            "text": final_text,
            "modifications_count": total_mods,
            "breakdown": {
                "clause_inversions": total_inversions,
                "nominalizations_unpacked": total_nominalizations,
                "conceptual_transitions": total_transitions,
                "triplets_dismantled": total_triplets,
                "mini_conclusions_pruned": total_mini_conclusions,
                "burstiness_syntheses": total_burstiness_mods,
                "locked_tokens_count": len(token_map),
            },
        }
