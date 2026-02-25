"""
Unit tests for span_utils.extract_spans — verifying correctness across
all supported languages, Unicode edge cases, and language-specific adjustments.
"""

import unicodedata
from tasks.pii_data.span_utils import extract_spans


def _assert_spans_valid(clean_text, spans, success):
    """Helper: verify every span aligns with the clean text."""
    assert success, f"extract_spans returned success=False"
    for span in spans:
        extracted = clean_text[span["start"]:span["end"]]
        assert extracted == span["text"], (
            f"Span mismatch: clean_text[{span['start']}:{span['end']}] = "
            f"'{extracted}' != '{span['text']}'"
        )


# =========================================================================
# 1. BASIC ENGLISH — simple Latin, no combining characters
# =========================================================================
class TestBasicEnglish:
    def test_single_entity(self):
        text = "Hello <<PERSON::John Smith>> today"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert clean == "Hello John Smith today"
        assert len(spans) == 1
        assert spans[0] == {"start": 6, "end": 16, "type": "PERSON", "text": "John Smith"}

    def test_multiple_entities(self):
        text = "From <<PERSON::Alice>> to <<PERSON::Bob>> at <<CITY::NYC>>"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert clean == "From Alice to Bob at NYC"
        assert len(spans) == 3
        assert spans[0]["text"] == "Alice"
        assert spans[1]["text"] == "Bob"
        assert spans[2]["text"] == "NYC"

    def test_no_markers(self):
        text = "Just plain text with no entities"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        assert ok is True
        assert clean == text
        assert spans == []

    def test_entity_at_start(self):
        text = "<<PERSON::Jane>> went home"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["start"] == 0
        assert spans[0]["text"] == "Jane"

    def test_entity_at_end(self):
        text = "Lives in <<CITY::Boston>>"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert clean == "Lives in Boston"
        assert spans[0]["end"] == len(clean)

    def test_adjacent_entities(self):
        text = "<<PERSON::John>><<ORGANIZATION::Acme>>"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert clean == "JohnAcme"
        assert spans[0] == {"start": 0, "end": 4, "type": "PERSON", "text": "John"}
        assert spans[1] == {"start": 4, "end": 8, "type": "ORGANIZATION", "text": "Acme"}


# =========================================================================
# 2. FRENCH — combining characters (NFD → NFC drift)
# =========================================================================
class TestFrench:
    def test_nfc_accented_inter_text(self):
        """NFC accented characters between markers should not drift offsets."""
        text = "Le résumé de <<PERSON::Jean Dupont>> est prêt"
        clean, spans, ok = extract_spans(text, "fr", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "Jean Dupont"

    def test_nfd_accented_inter_text(self):
        """NFD combining characters between markers — the critical bug case."""
        # Build NFD version: e + combining acute accent
        nfd_e_acute = "e\u0301"  # é in NFD
        text = f"Le r{nfd_e_acute}sum{nfd_e_acute} de <<PERSON::Jean Dupont>> est pr{nfd_e_acute}t"
        clean, spans, ok = extract_spans(text, "fr", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "Jean Dupont"
        # Verify the inter-text was NFC-normalized
        assert "é" in clean  # NFC form

    def test_nfd_entity_value(self):
        """NFD combining characters inside the entity value."""
        nfd_e_acute = "e\u0301"
        text = f"Bonjour <<PERSON::Ren{nfd_e_acute}e>> ici"
        clean, spans, ok = extract_spans(text, "fr", "Latin")
        _assert_spans_valid(clean, spans, ok)
        # Entity text should be NFC-normalized
        assert spans[0]["text"] == "René" or spans[0]["text"] == "Renée"

    def test_multiple_accents_between_markers(self):
        """Multiple accented chars between two markers — offset should still be correct."""
        nfd_e_acute = "e\u0301"
        text = (
            f"R{nfd_e_acute}f{nfd_e_acute}rence <<PERSON::Marie>> "
            f"r{nfd_e_acute}sum{nfd_e_acute} <<CITY::Paris>>"
        )
        clean, spans, ok = extract_spans(text, "fr", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "Marie"
        assert spans[1]["text"] == "Paris"
        # Verify both spans extract correctly from clean_text
        assert clean[spans[1]["start"]:spans[1]["end"]] == "Paris"


# =========================================================================
# 3. GERMAN — umlauts, ß, compound words
# =========================================================================
class TestGerman:
    def test_umlauts_inter_text(self):
        text = "Die Straße nach <<CITY::München>> ist lang"
        clean, spans, ok = extract_spans(text, "de", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "München"

    def test_nfd_umlauts(self):
        """German umlauts in NFD (o + combining diaeresis)."""
        nfd_o_umlaut = "o\u0308"  # ö in NFD
        text = f"B{nfd_o_umlaut}rse in <<CITY::K{nfd_o_umlaut}ln>> heute"
        clean, spans, ok = extract_spans(text, "de", "Latin")
        _assert_spans_valid(clean, spans, ok)
        # Both should be NFC
        assert "Köln" in clean or spans[0]["text"] == unicodedata.normalize("NFC", f"K{nfd_o_umlaut}ln")


# =========================================================================
# 4. KOREAN — particle stripping + offset delta
# =========================================================================
class TestKorean:
    def test_particle_stripping(self):
        """Korean particle should be stripped from entity, offset adjusted."""
        # 서울에서 = Seoul + particle 에서
        text = "저는 <<CITY::서울에서>> 왔습니다"
        clean, spans, ok = extract_spans(text, "ko", "Hangul")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "서울"  # particle stripped
        assert clean[spans[0]["start"]:spans[0]["end"]] == "서울"

    def test_no_particle(self):
        """Korean entity without particle should be unchanged."""
        text = "저는 <<PERSON::김철수>> 입니다"
        clean, spans, ok = extract_spans(text, "ko", "Hangul")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "김철수"

    def test_particle_after_multiple_entities(self):
        """Multiple Korean entities with particles — all offsets must be correct."""
        text = "<<PERSON::김철수는>> <<CITY::서울에서>> 일합니다"
        clean, spans, ok = extract_spans(text, "ko", "Hangul")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "김철수"  # 는 stripped
        assert spans[1]["text"] == "서울"    # 에서 stripped
        # Verify second span offset accounts for first entity's length change
        assert clean[spans[1]["start"]:spans[1]["end"]] == "서울"


# =========================================================================
# 5. HEBREW — prefix stripping + RTL marks
# =========================================================================
class TestHebrew:
    def test_prefix_stripping(self):
        """Hebrew prefix preposition should be stripped."""
        # בירושלים = ב + ירושלים (in Jerusalem)
        text = "נסעתי <<CITY::בירושלים>> אתמול"
        clean, spans, ok = extract_spans(text, "he", "Hebrew")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "ירושלים"  # ב prefix stripped

    def test_rtl_marks_stripped(self):
        """RTL override characters should be stripped before processing."""
        text = "שלום \u200F<<PERSON::דוד>> \u200Fהיום"
        clean, spans, ok = extract_spans(text, "he", "Hebrew")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "דוד"
        assert "\u200F" not in clean

    def test_no_prefix_strip_short(self):
        """Single-char Hebrew entity should NOT have prefix stripped."""
        text = "<<PERSON::ב>>"
        clean, spans, ok = extract_spans(text, "he", "Hebrew")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "ב"  # Not stripped (would leave empty)


# =========================================================================
# 6. JAPANESE (CJK) — multi-byte characters
# =========================================================================
class TestJapanese:
    def test_basic_japanese(self):
        text = "東京の<<PERSON::田中太郎>>さんに連絡してください"
        clean, spans, ok = extract_spans(text, "ja", "CJK")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "田中太郎"

    def test_mixed_script(self):
        """Japanese text with mixed katakana/kanji entities."""
        text = "<<ORGANIZATION::ソニー>>の<<PERSON::山田>>です"
        clean, spans, ok = extract_spans(text, "ja", "CJK")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "ソニー"
        assert spans[1]["text"] == "山田"
        assert clean[spans[1]["start"]:spans[1]["end"]] == "山田"


# =========================================================================
# 7. INVISIBLE CHARACTERS — universally stripped
# =========================================================================
class TestInvisibleChars:
    def test_zero_width_space(self):
        """Zero-width space between markers should be stripped."""
        text = "Hello\u200B <<PERSON::John>> world"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert "\u200B" not in clean

    def test_bom_in_text(self):
        """BOM character should be stripped."""
        text = "\uFEFFDear <<PERSON::Alice>>"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert "\uFEFF" not in clean
        assert spans[0]["text"] == "Alice"

    def test_zwj_in_entity(self):
        """Zero-width joiner inside entity should be stripped."""
        text = "Hi <<PERSON::Jo\u200Dhn>> bye"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert "\u200D" not in spans[0]["text"]

    def test_rtl_marks_stripped_for_non_hebrew(self):
        """RTL marks should be stripped even for non-Hebrew text."""
        text = "See \u200F<<PERSON::Ahmed>> here"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert "\u200F" not in clean


# =========================================================================
# 8. SPANISH, PORTUGUESE, CZECH — diacritics
# =========================================================================
class TestDiacritics:
    def test_spanish_tilde(self):
        nfd_n_tilde = "n\u0303"  # ñ in NFD
        text = f"Se{nfd_n_tilde}or <<PERSON::José García>> de Espa{nfd_n_tilde}a"
        clean, spans, ok = extract_spans(text, "es", "Latin")
        _assert_spans_valid(clean, spans, ok)
        nfc_name = unicodedata.normalize("NFC", "José García")
        assert spans[0]["text"] == nfc_name

    def test_czech_hacek(self):
        nfd_c_hacek = "c\u030C"  # č in NFD
        text = f"Pan <<PERSON::Dvor\u030Ca\u0301k>> z {nfd_c_hacek}eska"
        clean, spans, ok = extract_spans(text, "cs", "Latin")
        _assert_spans_valid(clean, spans, ok)

    def test_portuguese_cedilla(self):
        nfd_c_cedilla = "c\u0327"  # ç in NFD
        text = f"A fun{nfd_c_cedilla}a\u0303o de <<ORGANIZATION::Petrobra\u0301s>> no Brasil"
        clean, spans, ok = extract_spans(text, "pt-BR", "Latin")
        _assert_spans_valid(clean, spans, ok)


# =========================================================================
# 9. EDGE CASES
# =========================================================================
class TestEdgeCases:
    def test_empty_text(self):
        clean, spans, ok = extract_spans("", "en", "Latin")
        assert ok is True
        assert clean == ""
        assert spans == []

    def test_long_entity_type(self):
        text = "<<SEX_ORIENTATION::heterosexual>> person"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["type"] == "SEX_ORIENTATION"

    def test_entity_with_special_chars(self):
        text = "Email: <<ADDRESS::123 Main St., Apt #4B>>"
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert spans[0]["text"] == "123 Main St., Apt #4B"

    def test_many_entities_offset_accumulation(self):
        """Test that offset_delta accumulates correctly across many entities."""
        text = (
            "A <<PERSON::B>> C <<PERSON::D>> E <<PERSON::F>> "
            "G <<PERSON::H>> I <<PERSON::J>> K"
        )
        clean, spans, ok = extract_spans(text, "en", "Latin")
        _assert_spans_valid(clean, spans, ok)
        assert len(spans) == 5
        assert clean == "A B C D E F G H I J K"
        for span in spans:
            assert clean[span["start"]:span["end"]] == span["text"]


# =========================================================================
# 10. REGRESSION: the original bug scenario
# =========================================================================
class TestRegressionOriginalBug:
    def test_nfd_before_marker_shifts_offset(self):
        """
        THE critical bug: NFD combining chars before a marker caused
        the old code to compute wrong span offsets after final NFC
        normalization of clean_text.
        """
        # "résumé" in NFD has 8 chars; in NFC has 6 chars → 2 char drift
        nfd_resume = "r\u00e9sum\u00e9"  # Actually this is NFC already
        # Use actual NFD:
        nfd_resume = "re\u0301sume\u0301"  # r e ́ s u m e ́ = 8 chars in NFD
        text = f"Le {nfd_resume} de <<PERSON::Jean>> est bon"

        clean, spans, ok = extract_spans(text, "fr", "Latin")
        _assert_spans_valid(clean, spans, ok)

        # The span must point to "Jean" in the clean text
        assert spans[0]["text"] == "Jean"
        assert clean[spans[0]["start"]:spans[0]["end"]] == "Jean"

        # Verify the clean text has NFC form
        assert unicodedata.is_normalized("NFC", clean)

    def test_korean_particle_offset_drift(self):
        """
        Korean particle stripping shortened entity text but old code
        didn't update offset_delta → second entity would be misaligned.
        """
        text = "<<PERSON::김철수는>> 씨가 <<CITY::서울에서>> 일합니다"
        clean, spans, ok = extract_spans(text, "ko", "Hangul")
        _assert_spans_valid(clean, spans, ok)

        assert spans[0]["text"] == "김철수"  # 는 stripped (1 char shorter)
        assert spans[1]["text"] == "서울"    # 에서 stripped (2 chars shorter)

        # Both must align
        assert clean[spans[0]["start"]:spans[0]["end"]] == "김철수"
        assert clean[spans[1]["start"]:spans[1]["end"]] == "서울"


if __name__ == "__main__":
    import sys
    import traceback

    # Collect all test classes and methods
    test_classes = [
        TestBasicEnglish, TestFrench, TestGerman, TestKorean,
        TestHebrew, TestJapanese, TestInvisibleChars, TestDiacritics,
        TestEdgeCases, TestRegressionOriginalBug,
    ]

    passed = 0
    failed = 0
    errors = []

    for cls in test_classes:
        instance = cls()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method_name in methods:
            test_id = f"{cls.__name__}.{method_name}"
            try:
                getattr(instance, method_name)()
                passed += 1
                print(f"  PASS  {test_id}")
            except Exception as e:
                failed += 1
                tb = traceback.format_exc()
                errors.append((test_id, tb))
                print(f"  FAIL  {test_id}: {e}")

    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed, {passed + failed} total")

    if errors:
        print(f"\n{'='*60}")
        print("FAILURES:\n")
        for test_id, tb in errors:
            print(f"--- {test_id} ---")
            print(tb)

    sys.exit(1 if failed else 0)
