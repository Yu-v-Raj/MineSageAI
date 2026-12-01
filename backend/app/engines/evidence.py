"""Evidence verification: a quote only counts as evidence if it can be found in the cited source text."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w%.₹$/]+", re.UNICODE)
# Rupee amounts appear as "₹12", "Rs. 12", "INR 12", or — when a PDF font lacks the glyph — "I12.00". Unify them.
_GARBLED_RUPEE = re.compile(r"(?<![A-Za-z0-9])I(?=\d)")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_RUPEE_WORDS = re.compile(r"(?<![A-Za-z])(?:rs\.?|inr)\s*(?=\d)", re.IGNORECASE)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _RUPEE_WORDS.sub("₹", _GARBLED_RUPEE.sub("₹", text)).lower()
    text = re.sub(r"₹\s+", "₹", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def verify_quote(quote: str | None, source_text: str | None, min_ratio: float = 0.88) -> bool:
    """True if `quote` appears (exactly after normalisation, or near-exactly) in `source_text`.

    Near-exact matching tolerates OCR noise and line-break hyphenation, but a paraphrase will not pass.
    """
    if not quote or not source_text:
        return False
    q = normalize_text(quote)
    s = normalize_text(source_text)
    # Fuzzy matching tolerates OCR/line-break noise in words, never in figures: every number must appear exactly.
    source_numbers = set(_NUMBER.findall(s))
    if any(n not in source_numbers for n in _NUMBER.findall(q)):
        return False
    if len(q) < 8:
        return q in s.split() or f" {q} " in f" {s} "
    if q in s:
        return True
    # sliding-window fuzzy match on similar-length windows
    window = len(q)
    if window > len(s):
        return SequenceMatcher(None, q, s).ratio() >= min_ratio
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(q)
    step = max(1, window // 6)
    best = 0.0
    for start in range(0, len(s) - window + 1, step):
        matcher.set_seq1(s[start : start + window + window // 10])
        if matcher.real_quick_ratio() < min_ratio:
            continue
        if matcher.quick_ratio() < min_ratio:
            continue
        best = max(best, matcher.ratio())
        if best >= min_ratio:
            return True
    return False


def find_page_for_quote(quote: str, pages: dict[int, str]) -> int | None:
    """Locate the page containing a quote when the LLM cited the wrong page."""
    for page_no, text in pages.items():
        if verify_quote(quote, text):
            return page_no
    return None
