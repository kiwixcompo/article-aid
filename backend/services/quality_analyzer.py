"""
services/quality_analyzer.py — Writing Quality & AI-Style Review Analyzer.

Performs a rigorous 10-dimensional linguistic and stylistic evaluation of text:
1. Sentence Rhythm & Burstiness (variance of sentence lengths)
2. Perplexity & Vocabulary Richness (Type-Token Ratio)
3. AI Cliché & Marker Density (identifying formulaic AI buzzwords)
4. Transition Diversity (checking for repetitive transitional adverbs)
5. Passive vs. Active Voice Balance
6. Readability & Fluency (Flesch-Kincaid Reading Ease approximation)
7. Structural Asymmetry & Repetition (avoiding robotic consecutive patterns)
8. Conciseness & Directness (detecting wordy fillers)
9. Cadence & Authenticity Index
10. Semantic Integrity & Keyword Retention

Includes transparent disclaimer: Writing Quality & AI-Style Review evaluates
stylistic craft and cadence; it is not a guarantee against commercial statistical classifiers.
"""

import math
import re
from typing import Dict, List, Any, Optional

AI_CLICHE_WORDS = [
    "delve", "tapestry", "testament", "pivotal", "beacon", "landscape",
    "paramount", "furthermore", "moreover", "multifaceted", "in conclusion",
    "ultimately", "it is worth noting that", "it is important to remember",
    "plays a crucial role", "serves as a testament", "unveiling", "revolutionize",
    "game-changer", "plethora", "myriad", "foster", "underscore", "harness",
    "realm", "embark", "spearhead", "burgeoning", "synergy"
]

PREDICTABLE_TRANSITIONS = [
    "furthermore", "moreover", "additionally", "in addition", "consequently",
    "therefore", "thus", "hence", "interestingly", "notably", "importantly",
    "as a matter of fact", "it is evident that"
]

WORDY_FILLERS = [
    "in order to", "due to the fact that", "at the present time", "for the purpose of",
    "in the event that", "with regard to", "with reference to", "it goes without saying"
]


class WritingQualityAnalyzer:
    """
    Evaluates writing quality, natural cadence, and stylistic craft across 10 dimensions.
    """

    @classmethod
    def analyze(cls, text: str, original_text: Optional[str] = None) -> Dict[str, Any]:
        cleaned = text.strip()
        if not cleaned:
            return cls._empty_report()

        words = re.findall(r"\b\w+\b", cleaned.lower())
        total_words = len(words)
        if total_words == 0:
            return cls._empty_report()

        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
        total_sentences = max(len(sentences), 1)

        sentence_lengths = [len(re.findall(r"\b\w+\b", s)) for s in sentences]
        avg_sentence_len = total_words / total_sentences

        # 1. Sentence Rhythm & Burstiness (variance of sentence lengths)
        variance = sum((l - avg_sentence_len) ** 2 for l in sentence_lengths) / total_sentences
        std_dev = math.sqrt(variance)
        # Optimal burstiness has standard deviation between 6 and 14 words
        burstiness_score = min(100.0, max(20.0, (std_dev / 8.0) * 85.0))
        burstiness_score = round(burstiness_score, 1)

        # 2. Vocabulary Richness (Type-Token Ratio)
        unique_words = len(set(words))
        ttr = unique_words / total_words
        # Normal human writing has TTR ~ 0.5 - 0.7 depending on length
        vocab_score = min(100.0, max(30.0, (ttr * 1.4) * 100.0))
        vocab_score = round(vocab_score, 1)

        # 3. AI Cliché & Marker Density
        found_cliches: List[str] = []
        lower_text = cleaned.lower()
        for cliche in AI_CLICHE_WORDS:
            if re.search(rf"\b{re.escape(cliche)}\b", lower_text):
                found_cliches.append(cliche)
        cliche_penalty = min(60.0, len(found_cliches) * 12.0)
        cliche_score = round(max(10.0, 100.0 - cliche_penalty), 1)

        # 4. Transition Diversity
        formulaic_starts = 0
        for s in sentences:
            s_low = s.lower().strip()
            for trans in PREDICTABLE_TRANSITIONS:
                if s_low.startswith(trans):
                    formulaic_starts += 1
                    break
        trans_ratio = formulaic_starts / total_sentences
        trans_score = round(max(20.0, 100.0 - (trans_ratio * 150.0)), 1)

        # 5. Passive Voice Balance
        passive_matches = len(re.findall(r"\b(?:is|are|was|were|been|being)\s+\w+(?:ed|en)\b", lower_text))
        passive_ratio = passive_matches / total_sentences
        # Prefer moderate passive (< 0.25 in casual, < 0.35 in academic)
        passive_score = round(max(30.0, 100.0 - (max(0.0, passive_ratio - 0.25) * 120.0)), 1)

        # 6. Readability (Flesch Reading Ease Approximation)
        # Flesch formula: 206.835 - 1.015 * (words/sentence) - 84.6 * (syllables/word)
        syllable_count = sum(cls._estimate_syllables(w) for w in words)
        avg_syllables_per_word = syllable_count / total_words
        flesch = 206.835 - (1.015 * avg_sentence_len) - (84.6 * avg_syllables_per_word)
        flesch = max(0.0, min(100.0, flesch))
        readability_score = round(flesch, 1)

        # 7. Structural Asymmetry & Repetition
        repetition_penalties = 0
        for i in range(len(sentence_lengths) - 1):
            diff = abs(sentence_lengths[i] - sentence_lengths[i + 1])
            if diff <= 2 and sentence_lengths[i] > 5:
                repetition_penalties += 1
        symmetry_score = round(max(30.0, 100.0 - (repetition_penalties * 10.0)), 1)

        # 8. Conciseness & Directness (Wordy Fillers)
        found_fillers = [f for f in WORDY_FILLERS if f in lower_text]
        filler_penalty = len(found_fillers) * 15.0
        conciseness_score = round(max(20.0, 100.0 - filler_penalty), 1)

        # 9. Authenticity & Cadence Index (Composite of burstiness, vocab, low cliches)
        cadence_score = round((burstiness_score * 0.35) + (cliche_score * 0.35) + (trans_score * 0.30), 1)

        # 10. Semantic Integrity & Retention (if original_text is provided)
        if original_text and original_text.strip():
            orig_words = set(re.findall(r"\b\w+\b", original_text.lower()))
            overlap = len(set(words) & orig_words)
            retention_ratio = overlap / max(len(orig_words), 1)
            meaning_score = round(min(100.0, max(40.0, (retention_ratio * 1.2) * 100.0)), 1)
        else:
            meaning_score = 95.0

        # Overall composite quality score
        overall_score = round(
            (burstiness_score * 0.15)
            + (vocab_score * 0.10)
            + (cliche_score * 0.15)
            + (trans_score * 0.10)
            + (passive_score * 0.10)
            + (readability_score * 0.10)
            + (symmetry_score * 0.10)
            + (conciseness_score * 0.10)
            + (meaning_score * 0.10),
            1,
        )

        # Generate Actionable Recommendations
        recommendations: List[str] = []
        if burstiness_score < 65:
            recommendations.append("Increase sentence length variety: weave crisp short sentences (5-9 words) with longer compound sentences.")
        if found_cliches:
            recommendations.append(f"Remove common AI markers: replace '{', '.join(found_cliches[:3])}' with natural, concrete human verbs.")
        if formulaic_starts > 1:
            recommendations.append("Eliminate repetitive transitional openers like 'Furthermore' or 'Moreover'. Begin sentences directly with the subject.")
        if found_fillers:
            recommendations.append(f"Trim wordy filler phrases like '{', '.join(found_fillers[:2])}' for crisper delivery.")
        if symmetry_score < 70:
            recommendations.append("Avoid consecutive sentences of identical length to improve natural cadence.")
        if readability_score < 40:
            recommendations.append("Text has high syntactic complexity; consider simplifying clauses to improve clarity.")

        if not recommendations:
            recommendations.append("Excellent natural flow and cadence. High stylistic variability with zero obvious AI markers.")

        return {
            "overall_score": overall_score,
            "dimensions": {
                "burstiness": {"score": burstiness_score, "label": "Sentence Burstiness & Rhythm", "std_dev_words": round(std_dev, 1)},
                "vocabulary_richness": {"score": vocab_score, "label": "Vocabulary Diversity (TTR)", "unique_words": unique_words},
                "cliche_density": {"score": cliche_score, "label": "Freedom from AI Clichés", "detected": found_cliches},
                "transition_diversity": {"score": trans_score, "label": "Transition Variety", "formulaic_count": formulaic_starts},
                "passive_voice": {"score": passive_score, "label": "Active Voice Balance", "passive_count": passive_matches},
                "readability": {"score": readability_score, "label": "Flesch Reading Ease", "avg_sentence_len": round(avg_sentence_len, 1)},
                "structural_asymmetry": {"score": symmetry_score, "label": "Structural Asymmetry", "repetition_count": repetition_penalties},
                "conciseness": {"score": conciseness_score, "label": "Conciseness & Directness", "fillers": found_fillers},
                "cadence_authenticity": {"score": cadence_score, "label": "Cadence & Authenticity Index"},
                "meaning_preservation": {"score": meaning_score, "label": "Fact & Meaning Retention"},
            },
            "summary_stats": {
                "word_count": total_words,
                "sentence_count": total_sentences,
                "avg_sentence_length": round(avg_sentence_len, 1),
            },
            "recommendations": recommendations,
            "disclaimer": (
                "Writing Quality & AI-Style Review provides heuristic stylistic analysis of human-like "
                "burstiness, lexical variation, and cadence. It is an editorial enhancement tool, "
                "not a guarantee against third-party probabilistic classifiers."
            ),
        }

    @staticmethod
    def _estimate_syllables(word: str) -> int:
        w = word.lower()
        if len(w) <= 3:
            return 1
        w = re.sub(r"(?:[^laeiouy]|ed|es|e)$", "", w)
        w = re.sub(r"^y", "", w)
        syllables = len(re.findall(r"[aeiouy]{1,2}", w))
        return max(1, syllables)

    @classmethod
    def _empty_report(cls) -> Dict[str, Any]:
        return {
            "overall_score": 0.0,
            "dimensions": {},
            "summary_stats": {"word_count": 0, "sentence_count": 0, "avg_sentence_length": 0},
            "recommendations": ["No text provided for analysis."],
            "disclaimer": "Analysis requires non-empty text input.",
        }
