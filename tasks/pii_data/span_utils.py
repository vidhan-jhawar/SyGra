"""
S8: Span Extraction — strip markers and compute character offsets.

Language-aware processing:
- NFC-normalizes the full text BEFORE offset computation to avoid combining-character drift.
- Strips RTL/LTR override characters universally.
- Korean: strips agglutinative trailing particles from entity values.
- Hebrew: strips leading prefix prepositions from entity values.
- Japanese/CJK: no special adjustment needed (NFC handles full-width normalization).
- Strips boundary punctuation/whitespace from entity spans (noise artifacts stay in text but outside span).
"""

import unicodedata

from tasks.pii_data.validators import MARKER_PATTERN

# Matching wrapper pairs to strip from entity spans (noise artifacts from extra_punctuation).
# Only strip when both leading and trailing characters form a recognized pair.
_WRAPPER_PAIRS = [
    ('"', '"'),
    ("'", "'"),
    ("(", ")"),
    ("[", "]"),
    (".", "."),
]

# Korean agglutinative particles to exclude from spans
_KOREAN_PARTICLES = [
    "에게", "에서", "으로", "부터", "까지",
    "는", "은", "이", "가", "를", "을",
    "의", "와", "과", "로", "도", "만",
    "에", "서",
]

# Hebrew prefix prepositions to exclude
_HEBREW_PREFIXES = set("בהלמכשו")

# Unicode control characters that can silently shift offsets
_INVISIBLE_CHARS = {
    "\u200F",  # RIGHT-TO-LEFT MARK
    "\u200E",  # LEFT-TO-RIGHT MARK
    "\u202B",  # RIGHT-TO-LEFT EMBEDDING
    "\u202A",  # LEFT-TO-RIGHT EMBEDDING
    "\u202C",  # POP DIRECTIONAL FORMATTING
    "\u200B",  # ZERO WIDTH SPACE
    "\u200C",  # ZERO WIDTH NON-JOINER
    "\u200D",  # ZERO WIDTH JOINER
    "\uFEFF",  # BYTE ORDER MARK / ZERO WIDTH NO-BREAK SPACE
}


def extract_spans(
    marked_text: str,
    language: str,
    language_script: str,
) -> tuple[str, list[dict], bool]:
    """
    S8: Parse markers, build clean text, compute character spans.

    Returns:
        (clean_text, spans, success)
        success=False if span validation fails (not retriable → discard)
    """
    # ---- STEP 0: Normalize the ENTIRE marked text to NFC FIRST ----
    # This ensures all regex positions, string lengths, and offsets
    # are computed on a consistent character representation.
    # Without this, combining characters (é = e+\u0301 in NFD vs é in NFC)
    # cause span offset drift for French, German, Spanish, Czech, etc.
    marked_text = unicodedata.normalize("NFC", marked_text)

    # Strip invisible Unicode control characters that can silently shift offsets
    marked_text = _strip_invisible_chars(marked_text)

    # ---- STEP 1: Find all markers ----
    markers = []
    for match in MARKER_PATTERN.finditer(marked_text):
        markers.append(
            {
                "marker_start": match.start(),
                "marker_end": match.end(),
                "entity_type": match.group(1),
                "entity_text": match.group(2),
                "full_match": match.group(0),
            }
        )

    markers.sort(key=lambda m: m["marker_start"])

    # ---- STEP 2: Build clean text and compute spans ----
    clean_text = ""
    spans = []
    offset_delta = 0
    last_end = 0

    for m in markers:
        # Append inter-marker text (already NFC from step 0)
        clean_text += marked_text[last_end : m["marker_start"]]

        # Position in clean text
        clean_start = m["marker_start"] - offset_delta

        # Original entity text length (for offset delta)
        original_entity_text = m["entity_text"]
        original_entity_len = len(original_entity_text)

        # NFC normalize entity text (should be no-op after step 0, but be safe)
        entity_text = unicodedata.normalize("NFC", original_entity_text)

        # Language-specific span adjustments (may shorten text)
        entity_text = _adjust_span_for_language(
            entity_text, language, language_script
        )

        # Strip boundary punctuation/whitespace from noise (e.g. extra_punctuation
        # wraps value in quotes/parens). The stripped chars stay in clean_text
        # but the span excludes them.
        full_entity_text = entity_text
        entity_text, lstrip_n, rstrip_n = _strip_boundary_noise(entity_text)
        clean_start_adj = clean_start + lstrip_n
        clean_end = clean_start_adj + len(entity_text)
        clean_text += full_entity_text

        # Calculate offset delta: accounts for marker syntax AND any entity text
        # length change from normalization/language adjustment.
        # Use full_entity_text length since that's what goes into clean_text.
        marker_syntax_len = len(f"<<{m['entity_type']}::") + len(">>")
        entity_len_change = original_entity_len - len(full_entity_text)
        offset_delta += marker_syntax_len + entity_len_change

        spans.append(
            {
                "start": clean_start_adj,
                "end": clean_end,
                "type": m["entity_type"],
                "text": entity_text,
            }
        )

        last_end = m["marker_end"]

    # Append remaining text after last marker
    clean_text += marked_text[last_end:]

    # NO final NFC normalization needed — marked_text was pre-normalized in step 0
    # and all entity texts were individually normalized.

    # ---- STEP 3: Validate all spans ----
    valid = _validate_spans(clean_text, spans)

    return clean_text, spans, valid


def _strip_invisible_chars(text: str) -> str:
    """Remove invisible Unicode control characters that can shift offsets."""
    return "".join(ch for ch in text if ch not in _INVISIBLE_CHARS)


def _adjust_span_for_language(
    entity_text: str, language: str, script: str
) -> str:
    """Apply language-specific adjustments to entity text."""
    # Korean: strip trailing agglutinative particles
    if script == "Hangul":
        for particle in sorted(_KOREAN_PARTICLES, key=len, reverse=True):
            if entity_text.endswith(particle) and len(entity_text) > len(particle):
                entity_text = entity_text[: -len(particle)]
                break

    # Hebrew: strip leading prefix prepositions (ב, ה, ל, מ, כ, ש, ו)
    if script == "Hebrew":
        if entity_text and entity_text[0] in _HEBREW_PREFIXES and len(entity_text) > 1:
            entity_text = entity_text[1:]

    return entity_text


def _strip_boundary_noise(entity_text: str) -> tuple[str, int, int]:
    """
    Strip matched wrapper pairs from entity text (noise from extra_punctuation).
    Only strips when leading+trailing chars form a recognized pair (e.g. "..." or (...)).
    Returns (stripped_text, num_chars_stripped_left, num_chars_stripped_right).
    """
    if len(entity_text) < 3:
        return entity_text, 0, 0

    lstrip_n = 0
    rstrip_n = 0

    # Strip one matched wrapper pair (extra_punctuation only adds one layer)
    for left, right in _WRAPPER_PAIRS:
        if entity_text[lstrip_n] == left and entity_text[-(rstrip_n + 1)] == right:
            lstrip_n += 1
            rstrip_n += 1
            break

    if lstrip_n == 0:
        return entity_text, 0, 0

    # Also strip any leading/trailing whitespace that sits just inside the wrapper
    inner = entity_text[lstrip_n : len(entity_text) - rstrip_n]
    space_left = len(inner) - len(inner.lstrip())
    space_right = len(inner) - len(inner.rstrip())
    # Only strip spaces if they don't consume the whole inner text
    if space_left + space_right < len(inner):
        lstrip_n += space_left
        rstrip_n += space_right

    stripped = entity_text[lstrip_n : len(entity_text) - rstrip_n] if rstrip_n > 0 else entity_text[lstrip_n:]
    return stripped, lstrip_n, rstrip_n


def _validate_spans(clean_text: str, spans: list[dict]) -> bool:
    """Validate all spans against clean text — the final safety net."""
    for span in spans:
        start = span["start"]
        end = span["end"]

        # Basic range checks
        if start < 0 or end > len(clean_text):
            return False
        if start >= end:
            return False

        # Text alignment check — both sides already NFC, direct comparison
        extracted = clean_text[start:end]
        expected = span["text"]
        if extracted != expected:
            return False

    # No overlaps
    sorted_spans = sorted(spans, key=lambda s: s["start"])
    for i in range(len(sorted_spans) - 1):
        if sorted_spans[i]["end"] > sorted_spans[i + 1]["start"]:
            return False

    return True
