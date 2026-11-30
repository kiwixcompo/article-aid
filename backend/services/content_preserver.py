"""
services/content_preserver.py — Token Placeholder Protection and Smart Chunking
for the Multi-Provider Humanization Engine.

Protects:
- URLs and Emails
- Academic in-text citations (Author-Year, Narrative, Bracketed numeric)
- Empirical metrics, statistical values, percentages, currencies, units
- Code blocks (fenced and inline)
- HTML tags
- User-specified custom keywords & domain terms
- Smart paragraph and sentence-aware chunking for long articles
"""

import re
from typing import Dict, List, Tuple, Optional
from services.table_utils import protect_markdown_tables, repair_markdown_tables


# Regex patterns for high-priority protected elements
URL_REGEX = re.compile(r"https?://(?:www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b(?:[-a-zA-Z0-9()@:%_\+.~#?&//=]*)")
EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")

# Citation regexes (Unicode-aware for accented author names and en/non-breaking hyphens)
CITATION_REGEXES = [
    # Author-year parenthetical: (Smith, 2021) or (Mendoza-Ramírez et al., 2023)
    re.compile(r"\([A-Z][^\d\n\(\);,]{1,80}(?:et al\.)?,\s*\d{4}[a-z]?(?:;[^\)]+)?\)"),
    # Narrative: Smith et al. (2021) or Smith and Doe (2019)
    re.compile(r"\b[A-Z][^\W\d_]+(?:[\-\u2010-\u2015][^\W\d_]+)*(?:\s+(?:et al\.|and\s+[A-Z][^\W\d_]+(?:[\-\u2010-\u2015][^\W\d_]+)*))?\s+\(\d{4}[a-z]?\)"),
    # Numeric bracketed: [1], [1, 2], [1-4]
    re.compile(r"\[\d+(?:[\-,\s]*\d+)*\]"),
]

# Code blocks
CODE_FENCE_REGEX = re.compile(r"```[a-zA-Z0-9_]*\n[\s\S]*?\n```")
INLINE_CODE_REGEX = re.compile(r"`[^`\n]+`")

# HTML tags
HTML_TAG_REGEX = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s+[^>]*)?>")

# Statistical and empirical values
STATS_REGEX = re.compile(r"\b(?:p\s*[<>=]\s*0?\.\d+|r\s*=\s*-?0?\.\d+|N\s*=\s*\d+)\b|\b\d+(?:\.\d+)?%", re.IGNORECASE)
CURRENCY_REGEX = re.compile(r"(?:[\$\€\£\¥]\s*\d+(?:[,\.]\d+)?|\b\d+(?:[,\.]\d+)?\s*(?:USD|EUR|GBP|JPY)\b)")


class ContentPreserver:
    """
    Manages masking of protected tokens before LLM humanization
    and safe reconstruction afterwards.
    """

    @classmethod
    def protect(
        cls,
        text: str,
        custom_keywords: Optional[List[str]] = None,
        protect_citations: bool = True,
        protect_urls: bool = True,
        protect_code: bool = True,
        protect_stats: bool = True,
    ) -> Tuple[str, Dict[str, str]]:
        """
        Masks protected elements with unique tokens like __AID_TOKEN_0__.
        Returns (masked_text, token_map).
        """
        token_map: Dict[str, str] = {}
        token_counter = 0

        masked_text, tbl_map = protect_markdown_tables(text)
        token_map.update(tbl_map)

        def _sub_token(match: re.Match) -> str:
            nonlocal token_counter
            matched_str = match.group(0)
            token = f"__AID_TOKEN_{token_counter}__"
            token_map[token] = matched_str
            token_counter += 1
            return token

        # 1. Protect Code blocks first so regexes don't touch code
        if protect_code:
            masked_text = CODE_FENCE_REGEX.sub(_sub_token, masked_text)
            masked_text = INLINE_CODE_REGEX.sub(_sub_token, masked_text)

        # 2. Protect HTML tags
        masked_text = HTML_TAG_REGEX.sub(_sub_token, masked_text)

        # 3. Protect URLs and Emails
        if protect_urls:
            masked_text = URL_REGEX.sub(_sub_token, masked_text)
            masked_text = EMAIL_REGEX.sub(_sub_token, masked_text)

        # 4. Protect Citations
        if protect_citations:
            for cit_re in CITATION_REGEXES:
                masked_text = cit_re.sub(_sub_token, masked_text)

        # 5. Protect Statistical notations & currencies
        if protect_stats:
            masked_text = STATS_REGEX.sub(_sub_token, masked_text)
            masked_text = CURRENCY_REGEX.sub(_sub_token, masked_text)

        # 6. Protect Custom Keywords
        if custom_keywords:
            # Sort by length descending so longer phrases match first
            sorted_kw = sorted(set(k.strip() for k in custom_keywords if k.strip()), key=len, reverse=True)
            for kw in sorted_kw:
                # Word boundary match if alphanumeric
                if re.match(r"^\w+$", kw):
                    kw_re = re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE)
                else:
                    kw_re = re.compile(re.escape(kw), re.IGNORECASE)
                masked_text = kw_re.sub(_sub_token, masked_text)

        return masked_text, token_map

    @classmethod
    def restore(
        cls,
        text: str,
        token_map: Dict[str, str],
    ) -> Tuple[str, List[str]]:
        """
        Replaces token placeholders back with their original content.
        Returns (restored_text, list_of_missing_tokens).
        """
        restored = text
        missing_tokens: List[str] = []

        # Fix any slight whitespace corruptions like "__AID_TOKEN_0 __" or "__ AID_TOKEN_0__"
        restored = re.sub(r"__\s*AID_TOKEN_(\d+)\s*__", r"__AID_TOKEN_\1__", restored)

        for token, original_val in token_map.items():
            if token in restored:
                restored = restored.replace(token, original_val)
            else:
                missing_tokens.append(token)

        # Clean up any leftover unmatched token patterns
        restored = re.sub(r"__AID_TOKEN_\d+__", "", restored)
        restored = repair_markdown_tables(restored)

        return restored, missing_tokens

    @classmethod
    def chunk_document(cls, text: str, max_words: int = 700) -> List[str]:
        """
        Splits a document into coherent paragraph chunks respecting word limits.
        Ensures long articles can be processed without exceeding provider token limits.
        """
        raw_paras = text.split("\n\n")
        chunks: List[str] = []
        current_chunk: List[str] = []
        current_words = 0

        for para in raw_paras:
            para_str = para.strip()
            if not para_str:
                continue
            words_in_para = len(para_str.split())

            # If a single paragraph exceeds max_words, split by sentences
            if words_in_para > max_words:
                if current_chunk:
                    chunks.append("\n\n".join(current_chunk))
                    current_chunk = []
                    current_words = 0

                sentences = re.split(r"(?<=[.!?])\s+", para_str)
                s_chunk: List[str] = []
                s_words = 0
                for s in sentences:
                    s_len = len(s.split())
                    if s_words + s_len > max_words and s_chunk:
                        chunks.append(" ".join(s_chunk))
                        s_chunk = [s]
                        s_words = s_len
                    else:
                        s_chunk.append(s)
                        s_words += s_len
                if s_chunk:
                    chunks.append(" ".join(s_chunk))
                continue

            if current_words + words_in_para > max_words and current_chunk:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = [para_str]
                current_words = words_in_para
            else:
                current_chunk.append(para_str)
                current_words += words_in_para

        if current_chunk:
            chunks.append("\n\n".join(current_chunk))

        return chunks if chunks else [text]
