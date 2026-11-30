from __future__ import annotations
import os
from dataclasses import dataclass


@dataclass
class HumanizerConfig:
    model: str = os.getenv("HUMANIZER_MODEL", "claude-sonnet-5-5")
    temperature: float = 0.9
    seed: int | None = None

    # deterministic rule layer
    expand_contractions: bool = True
    british_english: bool = True
    digits_for_numbers: bool = True
    strip_markdown: bool = True
    connector_rate: float = 0.5        # chance a paragraph gets an injected connector
    endash_rate: float = 0.7           # em dash -> " – " (else a comma)

    # rewrite guards
    min_length_ratio: float = 0.75
    max_length_ratio: float = 1.05

    # verification loop
    max_passes: int = 3
    max_tells_per_100_words: float = 0.4
    target_ai_score: float = 0.10      # only used when a detector is supplied
