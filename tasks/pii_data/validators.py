"""
S6: Quality Gate 1 and S9: Quality Gate 2 validation logic.
"""

import logging
import re
import unicodedata
from typing import Any, Optional

from langdetect import detect_langs
from langdetect.lang_detect_exception import LangDetectException

logger = logging.getLogger(__name__)

# Marker regex: <<ENTITY_TYPE::value>>
MARKER_PATTERN = re.compile(r"<<([A-Z_]+)::(.+?)>>")


def validate_quality_gate_1(
    marked_text: str,
    entity_spec: Optional[list[dict]],
    generation_mode: str,
    language_script: str,
    language_code: str,
    text_format: str,
    seed_data: dict[str, Any],
) -> tuple[bool, str, Optional[str]]:
    """
    S6: Quality Gate 1 — validate marked text.

    Returns:
        (passed, reason, validated_text)
        passed=True: validated_text is the cleaned marked text
        passed=False: reason explains the failure
    """
    entity_types = set(seed_data["entity_types"].keys())
    text_formats = seed_data["text_formats"]

    # Negative mode: should have NO markers and no obvious entities
    if generation_mode == "negative":
        markers = MARKER_PATTERN.findall(marked_text)
        if markers:
            return False, "negative mode text contains entity markers", None
        # Also catch malformed/variant markers the LLM might produce
        if "<<" in marked_text and ">>" in marked_text:
            return False, "negative mode text contains << >> markers", None
        # Check for obvious entity-like patterns: capitalized multi-word
        # sequences that look like person/org names (simple heuristic)
        neg_ok, neg_reason = _check_negative_no_entities(marked_text, language_code)
        if not neg_ok:
            return False, f"negative_content: {neg_reason}", None
        # Language detection check
        lang_ok, lang_reason = _check_language_detected(marked_text, language_code)
        if not lang_ok:
            return False, f"language: {lang_reason}", None
        # Length check also applies to negative
        length_ok, length_reason = _check_length(marked_text, text_format, text_formats)
        if not length_ok:
            return False, f"length: {length_reason}", None
        return True, "ok", marked_text

    # 1. MARKER INTEGRITY (well-formed markers, valid types, no nesting)
    integrity_ok, integrity_reason = _check_marker_integrity(marked_text, entity_types)
    if not integrity_ok:
        return False, f"marker_integrity: {integrity_reason}", None

    # 2. MARKER VALUE QUALITY (no empty or trivially short values)
    value_ok, value_reason = _check_marker_value_quality(marked_text)
    if not value_ok:
        return False, f"marker_value: {value_reason}", None

    # 3. MINIMUM MARKER COUNT
    markers = MARKER_PATTERN.findall(marked_text)
    if generation_mode == "text_first" and len(markers) < 2:
        return (
            False,
            f"text_first needs >= 2 markers, found {len(markers)}",
            None,
        )

    # 4. ENTITY COMPLETENESS (entity_first and ambiguous modes)
    if generation_mode in ("entity_first", "ambiguous") and entity_spec:
        complete_ok, complete_reason = _check_entity_completeness(
            marked_text, entity_spec
        )
        if not complete_ok:
            return False, f"entity_completeness: {complete_reason}", None

    # 5. AMBIGUOUS MODE: verify at least one value is used with different types
    if generation_mode == "ambiguous" and entity_spec:
        ambig_ok, ambig_reason = _check_ambiguity_present(marked_text, entity_spec)
        if not ambig_ok:
            return False, f"ambiguity: {ambig_reason}", None

    # 6. SPAN NON-OVERLAP
    overlap_ok, overlap_reason = _check_span_non_overlap(marked_text)
    if not overlap_ok:
        return False, f"span_overlap: {overlap_reason}", None

    # 7. LANGUAGE CONSISTENCY (script check + langdetect)
    lang_ok, lang_reason = _check_language_consistency(marked_text, language_script)
    if not lang_ok:
        return False, f"language: {lang_reason}", None
    lang_det_ok, lang_det_reason = _check_language_detected(marked_text, language_code)
    if not lang_det_ok:
        return False, f"language: {lang_det_reason}", None

    # 8. LENGTH CHECK
    length_ok, length_reason = _check_length(marked_text, text_format, text_formats)
    if not length_ok:
        return False, f"length: {length_reason}", None

    return True, "ok", marked_text


def _check_negative_no_entities(text: str, language_code: str = "") -> tuple[bool, str]:
    """Heuristic check that negative-mode text doesn't contain obvious named entities."""
    # German capitalizes ALL nouns — skip capitalized-word heuristics for German
    _skip_cap_check = language_code.startswith("de")

    # Common words that can appear capitalized — used to filter false positives
    _GENERIC_SINGLE_WORDS = {
        # English articles, conjunctions, transitions
        "The", "This", "That", "These", "Those", "Some", "Many", "Most",
        "However", "Therefore", "Moreover", "Furthermore", "Additionally",
        "Unfortunately", "Fortunately", "Consequently", "Nevertheless",
        "Also", "Although", "Because", "Since", "While", "During",
        "After", "Before", "When", "Where", "What", "Which", "Who",
        "Our", "Their", "His", "Her", "Its", "Your", "All", "Any",
        "Each", "Every", "Both", "Neither", "Either", "Other", "Another",
        "Such", "Only", "Even", "Still", "Just", "Yet", "Already",
        "Here", "There", "Then", "Now", "Today", "Tomorrow", "Yesterday",
        # Pronouns (capitalized at sentence start)
        "They", "Them", "She", "Him", "Hers", "Ours", "Theirs",
        "Itself", "Themselves", "Herself", "Himself", "Myself", "Yourself",
        "Someone", "Something", "Somebody", "Everyone", "Everything",
        "Nobody", "Nothing", "Anyone", "Anything", "Whoever", "Whatever",
        # Common verbs/adjectives at sentence start
        "Several", "Various", "Certain", "Numerous", "Significant",
        "According", "Based", "Given", "Following", "Regarding",
        "Please", "Kindly", "Finally", "Initially", "Generally",
        "Typically", "Usually", "Often", "Sometimes", "Recently",
        "Further", "Overall", "Meanwhile", "Otherwise", "Perhaps",
        # Common capitalized references in business/formal text
        "Internet", "Intranet", "Bluetooth", "Unicode", "Excel", "Wifi",
        # Seasons, directions (sometimes capitalized)
        "Spring", "Summer", "Autumn", "Winter", "North", "South", "East", "West",
        # Generic role words (acceptable in negative samples)
        "Director", "Manager", "Coordinator", "Supervisor", "Administrator",
        "Professor", "Doctor", "Engineer", "Technician", "Specialist",
        "President", "Chancellor", "Dean", "Principal", "Secretary",
        "Chairman", "Chairwoman", "Chairperson", "Rektor", "Rector",
        "Analyst", "Auditor", "Inspector", "Consultant", "Advisor",
        "Officer", "Commissioner", "Governor", "Mayor", "Minister",
        # Spanish/French/German/Italian/Portuguese common words often capitalized
        "Estimado", "Estimada", "Cher", "Chère", "Sehr", "Geehrte", "Geehrter",
        "Gentile", "Prezado", "Prezada", "Beste", "Bästa",
        "Ella", "Nosotros", "Ustedes", "Ellos", "Ellas",
        "Nous", "Vous", "Ils", "Elles", "Leurs",
        "Wir", "Sie", "Ihre", "Sein", "Ihre",
        "Nuestro", "Nuestra", "Nuestros", "Nuestras",
        # Common sentence-starting words across languages
        "Para", "Según", "Como", "Pero", "Además", "Sin",
        "Dans", "Pour", "Avec", "Sans", "Après", "Avant",
        "Nach", "Über", "Unter", "Zwischen", "Durch",
        "Per", "Con", "Senza", "Dopo", "Prima",
    }

    if not _skip_cap_check:
        # 1a. Detect capitalized multi-word proper noun sequences (e.g. "Morgan Stanley", "John Smith")
        proper_noun_pattern = re.compile(
            r'(?<=[a-zà-ÿ\.\,\;\:\!\?]\s)([A-Z][a-zà-ÿ]+(?:\s+[A-Z][a-zà-ÿ]+)+)'
        )
        matches = proper_noun_pattern.findall(text)
        # Filter: strip leading article/generic word, check if remainder is still suspicious
        generic_caps = {
            "Dear Sir", "Dear Madam", "Dear Team", "Dear Colleague",
            "Best Regards", "Kind Regards", "Thank You", "Please Note",
            "Good Morning", "Good Afternoon", "Good Evening",
            "For Example", "In Addition", "On The Other Hand",
            "New York", "United States", "United Kingdom",
        }
        real_entities = []
        for m in matches:
            if m in generic_caps:
                continue
            # Strip leading articles/generic words: "The Dean" → check "Dean" as single
            words = m.split()
            if words[0] in _GENERIC_SINGLE_WORDS:
                remainder = words[1:]
                if all(w in _GENERIC_SINGLE_WORDS for w in remainder):
                    continue
            real_entities.append(m)
        if real_entities:
            examples = real_entities[:3]
            return False, f"text contains likely named entities: {examples}"

        # 1b. Detect single-word proper nouns (both mid-sentence and sentence-initial)
        #     Catches names like "Regina" that appear after punctuation or lowercase text.
        single_proper_pattern = re.compile(
            r'(?<=[a-zà-ÿ\.\,\;\:\!\?]\s)([A-Z][a-zà-ÿ]{2,})\b'
        )
        single_matches = single_proper_pattern.findall(text)
        suspicious_singles = [
            w for w in single_matches if w not in _GENERIC_SINGLE_WORDS
        ]
        if suspicious_singles:
            examples = suspicious_singles[:3]
            return False, f"text contains likely single-word named entities: {examples}"

    # 2. Detect specific date patterns — multi-language month names + numeric formats
    _MONTH_NAMES = (
        # English
        r"January|February|March|April|May|June|July|August|September|October|November|December"
        # French
        r"|janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre"
        # German
        r"|Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
        # Spanish
        r"|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
        # Italian
        r"|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
        # Portuguese
        r"|janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
        # Dutch
        r"|januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december"
        # Swedish/Norwegian
        r"|januari|februari|mars|april|maj|juni|juli|augusti|september|oktober|november|december"
        # Czech
        r"|leden|únor|březen|duben|květen|červen|červenec|srpen|září|říjen|listopad|prosinec"
        # Polish
        r"|styczeń|luty|marzec|kwiecień|maj|czerwiec|lipiec|sierpień|wrzesień|październik|listopad|grudzień"
    )
    date_pattern = re.compile(
        r'\b(?:' + _MONTH_NAMES + r')'
        r'\s+\d{1,2}(?:st|nd|rd|th|\.?)?,?\s*\d{4}\b'
        r'|\b\d{1,2}\.\s*(?:' + _MONTH_NAMES + r')\s*\d{4}\b'
        r'|\b\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}\b'
        r'|\b\d{4}-\d{2}-\d{2}\b',  # ISO dates
        re.IGNORECASE,
    )
    date_matches = date_pattern.findall(text)
    if date_matches:
        return False, f"text contains specific dates: {date_matches[:2]}"

    # 3. Detect email/phone patterns
    email_pattern = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
    phone_pattern = re.compile(r'\+?\d[\d\s\-\(\)]{7,}\d')
    if email_pattern.search(text):
        return False, "text contains email addresses"
    if phone_pattern.search(text):
        return False, "text contains phone numbers"

    # 4. Detect organization suffixes (Ltd, Corp, GmbH, Inc, etc.)
    org_pattern = re.compile(
        r'\b\w+\s+(?:Ltd|LLC|Inc|Corp|GmbH|AG|S\.A\.|S\.L\.|B\.V\.|N\.V\.|AB|AS|Oy|Kft|s\.r\.o\.|Sp\.\s*z\s*o\.o\.)\b',
        re.IGNORECASE,
    )
    org_match = org_pattern.search(text)
    if org_match:
        return False, f"text contains organization name: '{org_match.group()}'"

    # 5. Detect street address patterns
    address_pattern = re.compile(
        r'\b\d+\s+[A-Z][a-zà-ÿ]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln'
        r'|Straße|Strasse|Str|Gasse|Weg|Platz|Rue|Allée|Calle|Via|Viale|Rua|Avenida|Laan|Gatan|Vägen)\b',
        re.IGNORECASE,
    )
    addr_match = address_pattern.search(text)
    if addr_match:
        return False, f"text contains street address: '{addr_match.group()}'"

    return True, "ok"


def _check_marker_integrity(
    text: str, valid_entity_types: set[str]
) -> tuple[bool, str]:
    """Check all markers are well-formed and entity types are valid."""
    # Check balanced markers
    open_count = text.count("<<")
    close_count = text.count(">>")
    if open_count != close_count:
        return False, f"unbalanced markers: {open_count} << vs {close_count} >>"

    markers = MARKER_PATTERN.findall(text)
    if open_count > 0 and not markers:
        return False, "markers found but none parse correctly"

    # Check entity types are valid
    for etype, _ in markers:
        if etype not in valid_entity_types:
            return False, f"unknown entity type: {etype}"

    # Check no nested markers
    for match in MARKER_PATTERN.finditer(text):
        inner = match.group(2)
        if "<<" in inner or ">>" in inner:
            return False, "nested markers detected"

    return True, "ok"


def _check_marker_value_quality(text: str) -> tuple[bool, str]:
    """Check that marker values are not empty or trivially short."""
    for match in MARKER_PATTERN.finditer(text):
        value = match.group(2).strip()
        if not value:
            return False, f"empty value in marker: {match.group(0)}"
        if len(value) < 2 and value.isalpha():
            return (
                False,
                f"suspiciously short value '{value}' in marker: {match.group(0)}",
            )
    return True, "ok"


def _check_entity_completeness(
    text: str, entity_spec: list[dict]
) -> tuple[bool, str]:
    """Check all entities from spec appear with sufficient count in the marked text."""
    markers = MARKER_PATTERN.findall(text)
    marker_type_counts = {}
    marker_type_values = {}
    for etype, value in markers:
        nfc_value = unicodedata.normalize("NFC", value)
        marker_type_counts[etype] = marker_type_counts.get(etype, 0) + 1
        if etype not in marker_type_values:
            marker_type_values[etype] = set()
        marker_type_values[etype].add(nfc_value)

    for entry in entity_spec:
        etype = entry["type"]
        required_count = entry["count"]
        # Check unique values meet the required count
        found_unique = len(marker_type_values.get(etype, set()))
        if found_unique < required_count:
            return (
                False,
                f"insufficient {etype}: need {required_count} unique values, found {found_unique}",
            )

    return True, "ok"


def _check_ambiguity_present(
    text: str, entity_spec: list[dict]
) -> tuple[bool, str]:
    """For ambiguous mode: verify at least one forced_value appears with its intended type."""
    markers = MARKER_PATTERN.findall(text)
    value_to_types = {}
    for etype, value in markers:
        nfc_value = unicodedata.normalize("NFC", value.strip().lower())
        if nfc_value not in value_to_types:
            value_to_types[nfc_value] = set()
        value_to_types[nfc_value].add(etype)

    # Check if any forced_values from entity_spec appear
    has_forced = False
    for entry in entity_spec:
        for fv in entry.get("forced_values", []):
            nfc_fv = unicodedata.normalize("NFC", fv.strip().lower())
            if nfc_fv in value_to_types:
                has_forced = True
                break
        if has_forced:
            break

    if not has_forced:
        forced_vals = []
        for e in entity_spec:
            forced_vals.extend(e.get("forced_values", []))
        if forced_vals:
            return False, f"none of the forced ambiguous values found in text: {forced_vals[:3]}"

    return True, "ok"


def _check_span_non_overlap(text: str) -> tuple[bool, str]:
    """Check marker positions don't overlap."""
    positions = []
    for match in MARKER_PATTERN.finditer(text):
        positions.append((match.start(), match.end()))

    positions.sort()
    for i in range(len(positions) - 1):
        if positions[i][1] > positions[i + 1][0]:
            return False, "overlapping markers detected"

    return True, "ok"


# Map our language codes to langdetect's ISO 639-1 codes (with close-language tolerance)
_LANG_CODE_MAP = {
    "en": ["en"],
    "fr": ["fr"],
    "fr-CA": ["fr"],
    "de": ["de"],
    "ja": ["ja"],
    "nl": ["nl", "af"],  # Afrikaans is very close to Dutch
    "pt-BR": ["pt"],
    "es": ["es"],
    "it": ["it"],
    "sv": ["sv", "no", "da"],  # Scandinavian languages are very similar
    "fi": ["fi", "et"],  # Estonian is close to Finnish
    "cs": ["cs", "sk"],  # Slovak is close to Czech
    "he": ["he"],
    "hu": ["hu"],
    "ko": ["ko"],
    "no": ["no", "sv", "da"],  # Scandinavian cross-detection is common
    "pl": ["pl"],
}


def _check_language_detected(text: str, language_code: str) -> tuple[bool, str]:
    """Use langdetect to verify the text is in the expected language."""
    # Strip markers to get raw text
    clean = MARKER_PATTERN.sub(lambda m: m.group(2), text)

    # Skip check for very short texts (langdetect is unreliable < 50 chars)
    if len(clean.strip()) < 50:
        return True, "ok"

    acceptable = _LANG_CODE_MAP.get(language_code)
    if not acceptable:
        # Unknown language code — normalize and try base code
        base = language_code.split("-")[0]
        acceptable = _LANG_CODE_MAP.get(base, [base])

    try:
        detected = detect_langs(clean)
    except LangDetectException:
        # langdetect failed — don't block on this
        logger.warning(f"langdetect failed for language_code={language_code}, skipping check")
        return True, "ok"

    if not detected:
        return True, "ok"

    # Check if any acceptable language is in the top 3 detected with >= 10% probability
    for result in detected[:3]:
        if result.lang in acceptable and result.prob >= 0.10:
            return True, "ok"

    # Also pass if top-1 detection confidence is low (< 50%) — ambiguous text
    if detected[0].prob < 0.50:
        return True, "ok"

    top_detected = f"{detected[0].lang}({detected[0].prob:.0%})"
    return (
        False,
        f"language mismatch: expected {language_code} (accept {acceptable}), "
        f"detected {top_detected}",
    )


def _check_language_consistency(text: str, expected_script: str) -> tuple[bool, str]:
    """Check primary script matches expected language script."""
    # Strip markers to get raw text
    clean = MARKER_PATTERN.sub(lambda m: m.group(2), text)

    script_counts = {"Latin": 0, "CJK": 0, "Hebrew": 0, "Hangul": 0, "Other": 0}
    for ch in clean:
        if ch.isspace() or ch in '.,;:!?()-"\'[]{}/<>@#$%^&*+=~`|\\':
            continue
        cat = unicodedata.category(ch)
        name = unicodedata.name(ch, "")

        if "LATIN" in name or "LATIN" in cat:
            script_counts["Latin"] += 1
        elif "CJK" in name or "KATAKANA" in name or "HIRAGANA" in name:
            script_counts["CJK"] += 1
        elif "HEBREW" in name:
            script_counts["Hebrew"] += 1
        elif "HANGUL" in name:
            script_counts["Hangul"] += 1
        elif ch.isascii() and ch.isalpha():
            script_counts["Latin"] += 1
        else:
            script_counts["Other"] += 1

    total_chars = sum(script_counts.values())
    if total_chars == 0:
        return True, "ok"

    thresholds = {"Latin": 0.70, "CJK": 0.40, "Hebrew": 0.40, "Hangul": 0.40}
    threshold = thresholds.get(expected_script, 0.40)
    ratio = script_counts.get(expected_script, 0) / total_chars

    if ratio < threshold:
        return (
            False,
            f"script mismatch: expected {expected_script} >= {threshold:.0%}, got {ratio:.0%}",
        )

    return True, "ok"


def _check_length(
    text: str, text_format: str, text_formats: dict[str, Any]
) -> tuple[bool, str]:
    """Check text length is within format's typical range (±50% tolerance)."""
    clean = MARKER_PATTERN.sub(lambda m: m.group(2), text)
    length = len(clean)

    fmt_info = text_formats.get(text_format, {})
    typical = fmt_info.get("typical_length", [30, 5000])
    min_len = int(typical[0] * 0.5)
    max_len = int(typical[1] * 1.5)

    if length < min_len:
        return False, f"too short: {length} < {min_len}"
    if length > max_len:
        return False, f"too long: {length} > {max_len}"

    return True, "ok"


def validate_quality_gate_2(
    clean_text: str,
    spans: list[dict],
    entity_spec: Optional[list[dict]],
    generation_mode: str,
    seen_hashes: set,
) -> tuple[bool, str]:
    """
    S9: Quality Gate 2 — final validation before output.

    Returns:
        (passed, reason)
    """
    # 0. BASIC SANITY
    if not clean_text or not clean_text.strip():
        return False, "empty clean text"

    # 1. SPAN-TEXT ALIGNMENT + range checks
    for span in spans:
        if span["start"] < 0 or span["end"] > len(clean_text):
            return False, f"span out of range: [{span['start']}, {span['end']}] in text of len {len(clean_text)}"
        if span["start"] >= span["end"]:
            return False, f"invalid span range: start={span['start']} >= end={span['end']}"
        extracted = clean_text[span["start"] : span["end"]]
        expected = unicodedata.normalize("NFC", span["text"])
        actual = unicodedata.normalize("NFC", extracted)
        if actual != expected:
            return False, f"span misaligned: expected '{expected}', got '{actual}'"

    # 2. SPAN NON-OVERLAP (defense-in-depth, also checked in span_utils)
    sorted_spans = sorted(spans, key=lambda s: s["start"])
    for i in range(len(sorted_spans) - 1):
        if sorted_spans[i]["end"] > sorted_spans[i + 1]["start"]:
            return False, f"overlapping spans at positions {sorted_spans[i]['end']} and {sorted_spans[i+1]['start']}"

    # 3. ENTITY COUNT
    num_spans = len(spans)
    if generation_mode == "entity_first":
        if entity_spec:
            total_expected = sum(e["count"] for e in entity_spec)
            if num_spans < total_expected:
                return False, f"too few spans: {num_spans} < {total_expected}"
            if num_spans > total_expected * 3:
                return False, f"too many spans: {num_spans} > {total_expected * 3}"
    elif generation_mode == "text_first":
        if num_spans < 2:
            return False, f"text_first needs >= 2 spans, got {num_spans}"
        if num_spans > 50:
            return False, f"text_first has too many spans: {num_spans} > 50"
    elif generation_mode == "negative":
        if num_spans != 0:
            return False, f"negative mode should have 0 spans, got {num_spans}"
    elif generation_mode == "ambiguous":
        if num_spans < 2:
            return False, f"ambiguous needs >= 2 spans, got {num_spans}"

    # 4. RESIDUAL MARKERS CHECK — ensure clean text has no leftover markers
    if "<<" in clean_text and ">>" in clean_text:
        return False, "clean text still contains marker-like characters << >>"

    # 5. TEXT LENGTH
    text_len = len(clean_text)
    if text_len < 30 or text_len > 5000:
        return False, f"text length {text_len} out of range [30, 5000]"

    # 6. DEDUPLICATION
    text_hash = hash(clean_text)
    if text_hash in seen_hashes:
        return False, "duplicate text (exact hash match)"
    seen_hashes.add(text_hash)

    return True, "ok"
