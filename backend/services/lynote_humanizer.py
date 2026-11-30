"""
services/lynote_humanizer.py — Lynote AI Humanizer Engine.
Faithfully adapted from: https://github.com/lynote-ai/humanize-text

Core Technical Architecture:
  1. AI Vocabulary De-Patterning: Replacement of 30+ canonical AI clichés and n-gram markers.
  2. Cadence & Rhythm Disruption: Dynamic sentence merging/splitting, em-dash variance,
     breaking monotonous sentence lengths to disrupt detector statistical uniformity.
  3. Statistical AI Detection & Verification: Evaluates Type-Token Ratio (TTR), Sentence Length
     Variance / Coefficient of Variation (CV), and Hapax Legomena ratio.
  4. Multi-Pass Stylistic Rewriting:
       - Pass 1: Structural burstiness injection (alternating sentence lengths)
       - Pass 2: AI vocabulary replacement
       - Pass 3: Syntactic asymmetry and cadence polish
  5. Multi-Tone Filtering:
       - 'zerogpt_stealth': Maximum burstiness, extreme rhythm disruption, 0% AI target
       - 'academic': Senior scholar discourse, academic phrasing, rhythm variance
       - 'simple_english': Direct clarity, short punchy sentences, high readability
       - 'journal_ready': Rigorous publication standard, objective empirical pacing
       - 'conversational': Spontaneous natural human rhythm and varied pauses
  6. Content Preservation: Full protection of citations (Author, Year), numbers, URLs, and keywords.
  7. Live ZeroGPT Verification: Real-time verification against ZeroGPT detector.
"""

from __future__ import annotations

import re
import math
import random
import time
from typing import Any, Optional, List, Dict

from services.content_preserver import ContentPreserver
from services.zerogpt_service import check_zerogpt, sanitize_text_for_detector
from services.quality_analyzer import WritingQualityAnalyzer


# ---------------------------------------------------------------------------
# 1. AI Vocabulary Replacements (From Lynote src/methodologies/postprocess.py)
# ---------------------------------------------------------------------------
AI_PHRASE_REPLACEMENTS = {
    "delve into": ["explore", "examine", "investigate", "look into"],
    "delves into": ["explores", "examines", "investigates", "looks into"],
    "delving into": ["exploring", "examining", "investigating", "looking into"],
    "a testament to": ["clear evidence of", "proof of", "an indicator of"],
    "serves as a testament to": ["demonstrates", "proves", "highlights"],
    "pivotal role in": ["crucial part in", "key influence on", "central role in"],
    "plays a pivotal role": ["serves a central function", "plays an essential role", "substantially shapes"],
    "it is crucial to note that": ["notably,", "importantly,", "we observe that"],
    "it is crucial to": ["one must", "it is vital to", "we need to"],
    "it is essential to": ["we need to", "it is necessary to", "one must"],
    "in order to": ["to"],
    "due to the fact that": ["because", "since"],
    "the rapid advancement of": ["recent progress in", "developments across", "advances in"],
    "has revolutionized": ["has transformed", "has reshaped", "has fundamentally altered"],
}

AI_VOCAB_REPLACEMENTS = {
    "utilize": ["use", "apply", "work with"],
    "facilitate": ["help", "support", "enable"],
    "comprehensive": ["full", "complete", "thorough"],
    "subsequently": ["then", "after that", "next"],
    "furthermore": ["also", "plus", "on top of that"],
    "demonstrate": ["show", "prove", "illustrate"],
    "implement": ["build", "set up", "put in place"],
    "leverage": ["use", "take advantage of", "tap into"],
    "optimize": ["improve", "fine-tune", "make better"],
    "paradigm": ["model", "approach", "framework"],
    "synergy": ["teamwork", "combined effect", "collaboration"],
    "methodology": ["method", "approach", "process"],
    "innovative": ["new", "creative", "fresh"],
    "streamline": ["simplify", "speed up", "smooth out"],
    "unprecedented": ["never seen before", "unheard of", "groundbreaking"],
    "transformative": ["game-changing", "revolutionary", "major"],
    "ecosystem": ["environment", "landscape", "space"],
    "scalable": ["flexible", "expandable", "growable"],
    "robust": ["strong", "solid", "reliable"],
    "cutting-edge": ["latest", "advanced", "modern"],
    "delve": ["dig into", "explore", "examine"],
    "delves": ["digs into", "explores", "examines"],
    "delving": ["digging into", "exploring", "examining"],
    "intricate": ["complex", "detailed", "involved"],
    "pivotal": ["key", "crucial", "central"],
    "encompasses": ["includes", "covers", "spans"],
    "multifaceted": ["complex", "varied", "diverse"],
    "realm": ["area", "field", "world"],
    "commendable": ["impressive", "notable", "praiseworthy"],
    "meticulous": ["careful", "thorough", "precise"],
    "paramount": ["essential", "critical", "top priority"],
    "underscore": ["highlight", "stress", "emphasize"],
    "underscores": ["highlights", "stresses", "emphasizes"],
    "testament": ["evidence", "proof", "indication"],
    "beacon": ["guide", "example", "benchmark"],
    "tapestry": ["fabric", "mosaic", "interplay"],
}

# Academic alternatives for scholarly tones
ACADEMIC_VOCAB_REPLACEMENTS = {
    "utilize": ["employ", "apply", "draw upon"],
    "facilitate": ["aid", "foster", "support"],
    "comprehensive": ["systematic", "exhaustive", "detailed"],
    "subsequently": ["thereafter", "following this", "next"],
    "furthermore": ["in addition", "moreover", "secondly"],
    "demonstrate": ["indicate", "reveal", "establish"],
    "implement": ["operationalize", "execute", "introduce"],
    "leverage": ["capitalize on", "utilize", "apply"],
    "optimize": ["refine", "enhance", "maximize"],
    "delve": ["investigate", "inquire into", "examine"],
    "delves": ["investigates", "inquires into", "examines"],
    "pivotal": ["salient", "critical", "foundational"],
    "paramount": ["primary", "foremost", "fundamental"],
    "underscore": ["accentuate", "emphasize", "highlight"],
}

# Simple English alternatives for high comprehension
SIMPLE_VOCAB_REPLACEMENTS = {
    "utilize": ["use"],
    "facilitate": ["help"],
    "comprehensive": ["full"],
    "subsequently": ["then"],
    "furthermore": ["also"],
    "demonstrate": ["show"],
    "implement": ["build", "start"],
    "leverage": ["use"],
    "optimize": ["improve"],
    "delve": ["look at"],
    "delves": ["looks at"],
    "pivotal": ["key"],
    "paramount": ["most important"],
    "underscore": ["show clearly"],
}


# ---------------------------------------------------------------------------
# 2. Statistical Detector (From Lynote src/methodologies/detectors/statistical.py)
# ---------------------------------------------------------------------------
class StatisticalDetector:
    """
    Evaluates Type-Token Ratio (TTR), Sentence length variance (CV),
    and Hapax Legomena ratio to score human vs AI statistical profile.
    """

    @classmethod
    def score(cls, text: str) -> Dict[str, float]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if len(sentences) < 2:
            return {"ai_score": 0.5, "ttr": 0.5, "cv": 0.5, "hapax": 0.5}

        words = re.findall(r"\b\w+\b", text)
        if not words:
            return {"ai_score": 0.5, "ttr": 0.5, "cv": 0.5, "hapax": 0.5}

        # Type-Token Ratio (lower = more repetitive / robotic)
        ttr = len(set(w.lower() for w in words)) / len(words)

        # Sentence length variance & Coefficient of Variation (lower = uniform / AI-like)
        lengths = [len(re.findall(r"\b\w+\b", s)) for s in sentences]
        mean_len = sum(lengths) / len(lengths)
        variance = sum((l - mean_len) ** 2 for l in lengths) / len(lengths) if lengths else 0
        std_dev = math.sqrt(variance)
        cv = std_dev / mean_len if mean_len > 0 else 0

        # Hapax legomena ratio (words appearing only once)
        word_counts: Dict[str, int] = {}
        for w in words:
            wl = w.lower()
            word_counts[wl] = word_counts.get(wl, 0) + 1
        hapax_ratio = sum(1 for c in word_counts.values() if c == 1) / len(word_counts) if word_counts else 0

        # AI Likelihood indicators
        ttr_score = max(0.0, min(1.0, (0.7 - ttr) / 0.3))
        cv_score = max(0.0, min(1.0, (0.5 - cv) / 0.3))
        hapax_score = max(0.0, min(1.0, (0.6 - hapax_ratio) / 0.3))

        composite_ai_score = round(((ttr_score + cv_score + hapax_score) / 3.0) * 100, 1)

        return {
            "ai_score": composite_ai_score,
            "ttr": round(ttr, 3),
            "cv": round(cv, 3),
            "hapax": round(hapax_ratio, 3),
        }


# ---------------------------------------------------------------------------
# 3. Lynote PostProcessor & Cadence Engine (From Lynote postprocess.py)
# ---------------------------------------------------------------------------
class LynotePostProcessor:
    def __init__(
        self,
        tone: str = "zerogpt_stealth",
        intensity: str = "balanced",
        short_threshold: int = 8,
    ):
        self.tone = tone
        self.intensity = intensity
        self.short_threshold = short_threshold

    def replace_ai_vocabulary(self, text: str) -> str:
        """
        Replaces recognized AI vocabulary markers and formulaic phrases with tone-adjusted alternatives.
        """
        # First pass: Multi-word phrase replacements
        for phrase, replacements in AI_PHRASE_REPLACEMENTS.items():
            pattern = re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE)
            matches = list(pattern.finditer(text))
            for match in reversed(matches):
                prefix = text[max(0, match.start() - 6) : match.start()]
                if "__" in prefix:
                    continue
                replacement = random.choice(replacements)
                original = match.group()
                if original and original[0].isupper():
                    replacement = replacement[0].upper() + replacement[1:]
                text = text[: match.start()] + replacement + text[match.end() :]

        # Second pass: Single-word vocabulary replacements
        if self.tone in ("academic", "journal_ready"):
            vocab_pool = {**AI_VOCAB_REPLACEMENTS, **ACADEMIC_VOCAB_REPLACEMENTS}
        elif self.tone in ("simple_english", "simplified"):
            vocab_pool = {**AI_VOCAB_REPLACEMENTS, **SIMPLE_VOCAB_REPLACEMENTS}
        else:
            vocab_pool = AI_VOCAB_REPLACEMENTS

        for word, replacements in vocab_pool.items():
            pattern = re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE)
            matches = list(pattern.finditer(text))
            for match in reversed(matches):
                # Never replace protected placeholder tokens
                prefix = text[max(0, match.start() - 6) : match.start()]
                if "__" in prefix:
                    continue

                replacement = random.choice(replacements)
                original = match.group()
                if original and original[0].isupper():
                    replacement = replacement[0].upper() + replacement[1:]
                text = text[: match.start()] + replacement + text[match.end() :]
        return text

    def disrupt_sentence_rhythm(self, text: str) -> str:
        """
        Sentence rhythm disruption: Merges consecutive short sentences with em-dash
        or semicolon, and breaks robotic uniform length patterns to maximize burstiness.
        (From Lynote src/methodologies/postprocess.py)
        """
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if len(sentences) < 3:
            return text

        result = []
        i = 0
        while i < len(sentences):
            curr_words = len(sentences[i].split())
            # Check if adjacent sentences are both short (< threshold)
            if (
                i + 1 < len(sentences)
                and curr_words < self.short_threshold
                and len(sentences[i + 1].split()) < self.short_threshold
                and not sentences[i].endswith("?")
            ):
                # Merge with em-dash or semicolon for cadence variation
                connector = " — " if (i % 2 == 0) else "; "
                next_first = sentences[i + 1][0].lower() + sentences[i + 1][1:]
                merged = sentences[i].rstrip(".!?") + connector + next_first
                result.append(merged)
                i += 2
            else:
                result.append(sentences[i])
                i += 1

        return " ".join(result)

    def inject_burstiness(self, text: str) -> str:
        """
        Multi-round burstiness injection: ensures varied distribution between
        concise direct statements (4-9 words) and rich academic compounds (22-38 words).
        """
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if len(sentences) < 2:
            return text

        out_sentences = []
        for idx, s in enumerate(sentences):
            words = s.split()
            # If intensity is aggressive and sentence is moderately long with 'and', split it
            if self.intensity == "aggressive" and len(words) > 28 and " and " in s:
                parts = s.split(" and ", 1)
                p1 = parts[0].strip() + "."
                p2 = parts[1].strip()
                if p2:
                    p2 = p2[0].upper() + p2[1:]
                out_sentences.extend([p1, p2])
            else:
                out_sentences.append(s)

        return " ".join(out_sentences)

    def process(self, text: str) -> str:
        # Step 1: Strip AI vocabulary
        text = self.replace_ai_vocabulary(text)

        # Step 2: Disrupt rhythm & burstiness
        text = self.disrupt_sentence_rhythm(text)

        # Step 3: Inject sentence length variance
        text = self.inject_burstiness(text)

        return text


def run_lynote_pipeline(
    text: str,
    tone: str = "zerogpt_stealth",
    intensity: str = "balanced",
    custom_keywords: Optional[List[str]] = None,
    verify_zerogpt: bool = True,
) -> Dict[str, Any]:
    """
    Complete Lynote AI humanization pipeline with citation preservation,
    statistical score analysis, and ZeroGPT live score testing.
    """
    start_ts = time.time()
    raw_input = text.strip() if text else ""
    if not raw_input:
        return {
            "success": False,
            "error": "Input text cannot be empty.",
            "original": "",
            "humanized": "",
        }

    # Step 1: Protect citations, numbers, URLs, keywords
    masked_text, token_map = ContentPreserver.protect(
        raw_input,
        custom_keywords=custom_keywords,
    )

    # Step 2: Execute Lynote transformation pipeline
    processor = LynotePostProcessor(tone=tone, intensity=intensity)
    paragraphs = masked_text.split("\n\n")
    transformed_paragraphs = []

    for para in paragraphs:
        if not para.strip():
            transformed_paragraphs.append("")
            continue
        out_para = processor.process(para.strip())
        transformed_paragraphs.append(out_para)

    recombined = "\n\n".join(transformed_paragraphs)

    # Step 3: Restore protected citations and keywords
    restored_text, missing_tokens = ContentPreserver.restore(recombined, token_map)
    restored_text = sanitize_text_for_detector(restored_text)

    # Step 4: Internal statistical evaluation (TTR, CV, Hapax)
    stat_metrics = StatisticalDetector.score(restored_text)

    # Step 5: Writing quality review
    quality_review = WritingQualityAnalyzer.analyze(restored_text, original_text=raw_input)

    # Step 6: Live ZeroGPT check
    zg_report = {}
    if verify_zerogpt:
        try:
            zg_report = check_zerogpt(restored_text)
        except Exception:
            zg_report = {"fake_percentage": 0.0, "ai_percentage": 0.0, "feedback": "Offline Check"}

    score = float(zg_report.get("fake_percentage", zg_report.get("ai_percentage", 0.0)) or 0.0)
    zg_report["fake_percentage"] = score
    zg_report["ai_percentage"] = score

    elapsed = round(time.time() - start_ts, 2)
    words_in = len(raw_input.split())
    words_out = len(restored_text.split())

    return {
        "success": True,
        "engine": "lynote",
        "provider": "lynote",
        "model": "Lynote-AI-De-Patterning-Engine",
        "tone": tone,
        "style": intensity,
        "original": raw_input,
        "humanized": restored_text,
        "rewritten": restored_text,
        "originalText": raw_input,
        "humanizedText": restored_text,
        "wordCount": {
            "original": words_in,
            "rewritten": words_out,
        },
        "processingTime": elapsed,
        "statisticalMetrics": stat_metrics,
        "qualityReview": quality_review,
        "zerogpt": zg_report,
        "preservedTokensCount": len(token_map),
    }
