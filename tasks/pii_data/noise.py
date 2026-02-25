"""
S7: Noise Injection — apply script-aware noise transforms to entity values within markers.
"""

import random
import unicodedata
import urllib.parse
from typing import Any

from tasks.pii_data.validators import MARKER_PATTERN

# Keyboard adjacency map for adjacent_key_error
_ADJACENT_KEYS = {
    "a": "sqwz", "b": "vghn", "c": "xdfv", "d": "sfcer", "e": "wrd",
    "f": "dgcvr", "g": "fhtbv", "h": "gjynb", "i": "uojk", "j": "hknum",
    "k": "jlim", "l": "kop", "m": "njk", "n": "bhjm", "o": "iplk",
    "p": "ol", "q": "wa", "r": "etdf", "s": "adwxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}


def inject_noise(
    marked_text: str,
    language_script: str,
    noise_transforms: dict[str, Any],
    p_noise: float = 0.15,
) -> tuple[str, list[dict]]:
    """
    S7: Apply noise transforms to entity values within markers.

    Returns:
        (noisy_marked_text, noise_log)
    """
    noise_log = []
    matches = list(MARKER_PATTERN.finditer(marked_text))

    if not matches:
        return marked_text, noise_log

    # Determine how many entities to corrupt
    # Among samples where noise is applied: 70% one, 20% two, 10% three+
    if random.random() > p_noise * len(matches):
        # No noise for this sample
        return marked_text, noise_log

    num_to_corrupt_weights = [0.70, 0.20, 0.10]
    num_to_corrupt = random.choices([1, 2, 3], weights=num_to_corrupt_weights, k=1)[0]
    num_to_corrupt = min(num_to_corrupt, len(matches))

    # Select which markers to corrupt
    targets = random.sample(range(len(matches)), num_to_corrupt)

    # Build applicable transform set
    applicable = dict(noise_transforms.get("all_scripts", {}))
    if language_script == "Latin":
        applicable.update(noise_transforms.get("latin_extended", {}))
    elif language_script == "CJK":
        applicable.update(noise_transforms.get("cjk", {}))
    elif language_script == "Hebrew":
        applicable.update(noise_transforms.get("hebrew", {}))
    elif language_script == "Hangul":
        applicable.update(noise_transforms.get("hangul", {}))

    if not applicable:
        return marked_text, noise_log

    transform_names = list(applicable.keys())
    transform_weights = [applicable[t]["weight"] for t in transform_names]

    # Apply transforms in reverse order to preserve positions
    result = marked_text
    for idx in sorted(targets, reverse=True):
        match = matches[idx]
        entity_type = match.group(1)
        original_value = match.group(2)

        # Sample a transform
        transform_name = random.choices(
            transform_names, weights=transform_weights, k=1
        )[0]

        # Apply the transform
        noisy_value = _apply_transform(transform_name, original_value)

        if noisy_value != original_value:
            # Replace in text
            new_marker = f"<<{entity_type}::{noisy_value}>>"
            result = result[: match.start()] + new_marker + result[match.end() :]

            noise_log.append(
                {
                    "original": original_value,
                    "noisy": noisy_value,
                    "transform": transform_name,
                    "entity_type": entity_type,
                }
            )

    return result, noise_log


def _apply_transform(transform_name: str, value: str) -> str:
    """Apply a single noise transform to a value."""
    if not value:
        return value

    transforms = {
        "random_case": _random_case,
        "extra_spaces": _extra_spaces,
        "missing_spaces": _missing_spaces,
        "extra_punctuation": _extra_punctuation,
        "char_duplication": _char_duplication,
        "char_deletion": _char_deletion,
        "char_transposition": _char_transposition,
        "adjacent_key_error": _adjacent_key_error,
        "url_encoding": _url_encoding,
        "strip_diacritics": _strip_diacritics,
        "wrong_diacritics": _wrong_diacritics,
        "homoglyph_cyrillic": _homoglyph_cyrillic,
        "fullwidth_substitution": _fullwidth_substitution,
        "script_mixing": _script_mixing,
        "zero_width_injection": _zero_width_injection,
        "rtl_marker_injection": _rtl_marker_injection,
        "missing_niqqud": _missing_niqqud,
        "final_form_error": _final_form_error,
        "jamo_decomposition": _jamo_decomposition,
    }

    fn = transforms.get(transform_name)
    if fn:
        return fn(value)
    return value


def _random_case(value: str) -> str:
    return "".join(
        ch.upper() if random.random() > 0.5 else ch.lower() for ch in value
    )


def _extra_spaces(value: str) -> str:
    if len(value) < 2:
        return value
    pos = random.randint(1, len(value) - 1)
    return value[:pos] + " " + value[pos:]


def _missing_spaces(value: str) -> str:
    return value.replace(" ", "", 1) if " " in value else value


def _extra_punctuation(value: str) -> str:
    wraps = [('\"', '\"'), ("'", "'"), ("(", ")"), ("[", "]"), (".", ".")]
    left, right = random.choice(wraps)
    return f"{left}{value}{right}"


def _char_duplication(value: str) -> str:
    if not value:
        return value
    pos = random.randint(0, len(value) - 1)
    return value[:pos] + value[pos] + value[pos:]


def _char_deletion(value: str) -> str:
    if len(value) <= 2:
        return value
    pos = random.randint(0, len(value) - 1)
    return value[:pos] + value[pos + 1 :]


def _char_transposition(value: str) -> str:
    if len(value) < 2:
        return value
    pos = random.randint(0, len(value) - 2)
    chars = list(value)
    chars[pos], chars[pos + 1] = chars[pos + 1], chars[pos]
    return "".join(chars)


def _adjacent_key_error(value: str) -> str:
    alpha_indices = [i for i, ch in enumerate(value) if ch.lower() in _ADJACENT_KEYS]
    if not alpha_indices:
        return value
    pos = random.choice(alpha_indices)
    ch = value[pos]
    adjacent = _ADJACENT_KEYS.get(ch.lower(), "")
    if not adjacent:
        return value
    replacement = random.choice(adjacent)
    if ch.isupper():
        replacement = replacement.upper()
    return value[:pos] + replacement + value[pos + 1 :]


def _url_encoding(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def _strip_diacritics(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _wrong_diacritics(value: str) -> str:
    # Add random combining diacritical marks
    diacritics = ["\u0301", "\u0300", "\u0302", "\u0308", "\u0327"]
    alpha_indices = [i for i, ch in enumerate(value) if ch.isalpha()]
    if not alpha_indices:
        return value
    pos = random.choice(alpha_indices)
    mark = random.choice(diacritics)
    return value[: pos + 1] + mark + value[pos + 1 :]


_CYRILLIC_HOMOGLYPHS = {"a": "а", "e": "е", "o": "о", "i": "і", "c": "с", "p": "р"}


def _homoglyph_cyrillic(value: str) -> str:
    replaceable = [
        i
        for i, ch in enumerate(value)
        if ch.lower() in _CYRILLIC_HOMOGLYPHS
    ]
    if not replaceable:
        return value
    pos = random.choice(replaceable)
    ch = value[pos]
    replacement = _CYRILLIC_HOMOGLYPHS[ch.lower()]
    return value[:pos] + replacement + value[pos + 1 :]


def _fullwidth_substitution(value: str) -> str:
    result = []
    for ch in value:
        if 0x21 <= ord(ch) <= 0x7E:
            result.append(chr(ord(ch) + 0xFEE0))
        elif ch == " ":
            result.append("\u3000")
        else:
            result.append(ch)
    return "".join(result)


def _script_mixing(value: str) -> str:
    # For CJK: randomly replace one character position with a fullwidth variant
    if not value:
        return value
    pos = random.randint(0, len(value) - 1)
    ch = value[pos]
    if 0x21 <= ord(ch) <= 0x7E:
        return value[:pos] + chr(ord(ch) + 0xFEE0) + value[pos + 1 :]
    return value


def _zero_width_injection(value: str) -> str:
    zwsp = "\u200B"
    if len(value) < 2:
        return value
    pos = random.randint(1, len(value) - 1)
    return value[:pos] + zwsp + value[pos:]


def _rtl_marker_injection(value: str) -> str:
    markers = ["\u200F", "\u200E", "\u202B", "\u202A"]
    pos = random.randint(0, len(value))
    mark = random.choice(markers)
    return value[:pos] + mark + value[pos:]


def _missing_niqqud(value: str) -> str:
    # Remove Hebrew vowel points (niqqud range: U+05B0-U+05BD, U+05BF, U+05C1-U+05C2, U+05C4-U+05C5, U+05C7)
    return "".join(
        ch
        for ch in value
        if not (0x05B0 <= ord(ch) <= 0x05BD or ord(ch) in (0x05BF, 0x05C1, 0x05C2, 0x05C4, 0x05C5, 0x05C7))
    )


def _final_form_error(value: str) -> str:
    # Hebrew final/medial form swaps
    final_to_medial = {
        "\u05DA": "\u05DB",  # final kaf → medial kaf
        "\u05DD": "\u05DE",  # final mem → medial mem
        "\u05DF": "\u05E0",  # final nun → medial nun
        "\u05E3": "\u05E4",  # final pe → medial pe
        "\u05E5": "\u05E6",  # final tsadi → medial tsadi
    }
    chars = list(value)
    for i, ch in enumerate(chars):
        if ch in final_to_medial:
            chars[i] = final_to_medial[ch]
            break
    return "".join(chars)


def _jamo_decomposition(value: str) -> str:
    # Decompose one Hangul syllable into jamo
    for i, ch in enumerate(value):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7AF:
            # Decompose: offset = code - 0xAC00
            offset = code - 0xAC00
            lead = 0x1100 + offset // (21 * 28)
            vowel = 0x1161 + (offset % (21 * 28)) // 28
            tail_idx = offset % 28
            decomposed = chr(lead) + chr(vowel)
            if tail_idx > 0:
                decomposed += chr(0x11A7 + tail_idx)
            return value[:i] + decomposed + value[i + 1 :]
    return value
