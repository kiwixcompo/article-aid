"""Tone presets. A tone changes (1) which rules fire, (2) what the LLM is told,
and (3) the target profile the tone detector scores the text against."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class ToneProfile:
    id: str
    label: str
    description: str
    # Target profile, each 0..1
    formality: float
    confidence: float
    warmth: float
    # Rule switches
    allow_contractions: bool
    allow_exclamations: bool
    flag_passive: bool
    flag_hedging: bool
    flag_informal: bool
    flag_wordiness: bool
    max_sentence_words: int
    fre_range: tuple            # target Flesch Reading Ease (min, max)
    llm_guidance: str


TONES: Dict[str, ToneProfile] = {t.id: t for t in [
    ToneProfile(
        "academic", "Academic", "Scholarly writing: precise, impersonal, calibrated claims.",
        0.90, 0.60, 0.15, False, False, False, False, True, True, 50, (10, 50),
        "Scholarly register. No contractions, colloquialisms or exclamations. Hedging that calibrates "
        "a claim is acceptable. Passive voice is acceptable when the agent is unimportant. Prefer precise "
        "terminology and cohesive, well-punctuated long sentences."),
    ToneProfile(
        "formal", "Formal", "Professional documents, reports, official correspondence.",
        0.85, 0.65, 0.25, False, False, True, False, True, True, 40, (30, 60),
        "Formal register. No contractions or slang. Prefer active voice and complete sentences. "
        "Replace casual phrasing with standard formal equivalents."),
    ToneProfile(
        "business", "Business / Professional", "Clear, direct workplace communication.",
        0.70, 0.75, 0.50, True, False, True, True, True, True, 32, (45, 70),
        "Professional but approachable. Contractions are fine. Be direct and concise; use active voice; "
        "remove filler and hedging that weakens requests or recommendations."),
    ToneProfile(
        "neutral", "Neutral", "General-purpose writing with no strong stylistic push.",
        0.50, 0.55, 0.40, True, True, False, False, False, True, 40, (50, 80),
        "Neutral, clear register. Fix real errors and obvious wordiness; do not impose a style."),
    ToneProfile(
        "friendly", "Friendly", "Warm, personable, conversational.",
        0.35, 0.55, 0.85, True, True, True, False, False, False, 28, (60, 90),
        "Warm and conversational. Contractions and exclamations are welcome. Prefer short, active "
        "sentences and a human voice; do not make the text stiffer."),
    ToneProfile(
        "informal", "Informal / Casual", "Relaxed, everyday writing.",
        0.15, 0.50, 0.70, True, True, False, False, False, False, 30, (65, 100),
        "Casual and relaxed. Contractions, fragments and colloquial phrasing are acceptable. "
        "Only fix errors that hurt clarity."),
    ToneProfile(
        "confident", "Confident / Assertive", "Direct, decisive, persuasive.",
        0.60, 0.95, 0.45, True, False, True, True, True, True, 30, (50, 80),
        "Confident and assertive. Remove hedges ('I think', 'maybe', 'just', 'sort of'), prefer active "
        "voice and strong, specific verbs, and state claims directly."),
]}


def get_tone(tone_id: str) -> ToneProfile:
    key = (tone_id or "neutral").lower().strip().replace("-", "_").replace(" ", "_")
    aliases = {"professional": "business", "casual": "informal", "assertive": "confident",
               "scholarly": "academic", "journal_ready": "academic", "simple_english": "friendly"}
    key = aliases.get(key, key)
    if key not in TONES:
        raise KeyError(f"Unknown tone '{tone_id}'. Available: {', '.join(TONES)}")
    return TONES[key]


def list_tones() -> List[dict]:
    return [{"id": t.id, "label": t.label, "description": t.description,
             "target": {"formality": t.formality, "confidence": t.confidence, "warmth": t.warmth}}
            for t in TONES.values()]
