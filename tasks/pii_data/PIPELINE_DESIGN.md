# NER Synthetic Data Pipeline — Design Document

## Pipeline Flow

```
S1+S2+S3 → S4+S5 → S6 (QG1) → S6b (LLM Judge) → S7 (Noise) → S8 (Spans) → S9 (QG2 + Assembly) → Output
  config    LLM gen   heuristic   semantic        noise inject   extraction   final validation     JSON
            ↑           │ retry      │ retry
            └───────────┘            │
            └────────────────────────┘
```

**Retry budget**: 3 retries shared between QG1 and LLM Judge. After 3 failures → discard (record excluded from output).

---

## Validation Layers — What Each Checks

### S6: Quality Gate 1 (Heuristic — `validators.py`)

| Check | What | Applies to |
|-------|------|------------|
| Marker integrity | Well-formed `<<TYPE::value>>`, valid types, no nesting | entity_first, text_first, ambiguous |
| Marker value quality | No empty or trivially short values | entity_first, text_first, ambiguous |
| Minimum marker count | text_first needs ≥2 markers | text_first |
| Entity completeness | All required types from entity_spec present with sufficient count | entity_first, ambiguous |
| Ambiguity presence | At least one value used with different types | ambiguous |
| Span non-overlap | No overlapping markers in marked text | all entity modes |
| Script consistency | Unicode script ratio check (Latin ≥70%, CJK/Hebrew/Hangul ≥40%) | all modes |
| Language detection | `langdetect` verifies actual language (top-3, ≥10% prob, 50-char min) | all modes |
| Length check | Text length within format's typical range (±50% tolerance) | all modes |
| Negative content | Zero markers, no proper nouns, no multi-lang dates, no org suffixes, no addresses, no emails/phones | negative |

### S6b: LLM Judge (Semantic — `prompt_builder.py`)

**Model**: `gemini_2.5_proxy` (Gemini via proxy — cheaper/faster for pass/fail JSON responses).

**Entity modes** (entity_first, text_first, ambiguous) — 4 checks:

| Check | What it catches | What it ignores |
|-------|----------------|-----------------|
| Text naturalness | Garbled, incoherent, or machine-generated nonsense | Minor awkwardness |
| Entity type correctness | City labeled as PERSON, person labeled as ORGANIZATION | Format variations |
| Entity value realism | Pure gibberish values ("Xyzabc123") | Usernames, emails, timestamps, initials |
| Unmarked entities | Obvious entity mentions outside markers (person names, job titles, org names, cities, dates) | Generic references ("the company", "the manager") |

**Explicitly excluded from judge scope**: entity counts, entity format/shape, pattern compliance.

**Negative mode** — strict check for any entity of supported types in the text.

**Feedback loop**: On judge failure + retry, the specific issues are injected into the next generation prompt so the LLM knows what to fix. This is particularly important for unmarked entity detection — the LLM can add missing markers on retry.

### S8: Span Extraction (`span_utils.py`)

- NFC-normalizes full text before processing
- Strips invisible Unicode control chars (RTL/LTR marks, ZWS, BOM)
- Korean: strips trailing agglutinative particles from entity values
- Hebrew: strips leading prefix prepositions (ב, ה, ל, מ, כ, ש, ו)
- **Boundary noise stripping**: strips matched wrapper pairs from entity spans (e.g., `"John Smith"` → span is `John Smith`, quotes stay in text). Only strips recognized pairs: `""`, `''`, `()`, `[]`, `..`. Safe for entities like `J.S.` or `Dr. Smith` (no pair match → no stripping)
- Validates all spans against clean text (alignment, range, non-overlap)
- Discards on any span validation failure (not retriable)

### S9: Quality Gate 2 (Final — `validators.py`)

| Check | What |
|-------|------|
| Span-text alignment | Every span's start:end extracts to the expected text (NFC-normalized comparison) |
| Span range | No out-of-bounds, no zero-length spans |
| Span non-overlap | Defense-in-depth (also checked in S8) |
| Entity count | entity_first: ≥expected, ≤3×expected. text_first: 2–50. negative: exactly 0. ambiguous: ≥2 |
| Residual markers | Clean text has no leftover `<< >>` |
| Text length | 30–5000 chars |
| Deduplication | Exact hash-based dedup across the run |

### Output Generator (`task_executor.py`)

- Discarded records (final_text is None) → returns `None` → framework skips them entirely
- Valid records → JSON with `id`, `text`, `entities` (with `pattern_id`), `metadata`

---

## Generation Modes

| Mode | Entity source | Pattern assignment | Key behavior |
|------|--------------|-------------------|--------------|
| `entity_first` | Sampled from cooccurrence profiles + LLM-discovered bonus entities | Patterns assigned from patterns.json (bonus entities get `null`) | LLM told which entities to use AND instructed to mark ALL other entity mentions it introduces |
| `text_first` | LLM discovers entities in generated text | No patterns assigned | LLM generates text first, then marks entities it finds |
| `ambiguous` | Like entity_first + forced ambiguous values | Patterns assigned | At least one value must appear with multiple types |
| `negative` | None (zero entities) | N/A | Text must contain zero entities of supported types |

---

## Output Schema

```json
{
  "id": "sample_000001",
  "text": "clean text without markers",
  "entities": [
    {
      "start": 28,
      "end": 41,
      "type": "PERSON",
      "text": "John Smith",
      "pattern_id": "P-001"
    }
  ],
  "metadata": {
    "domain": "healthcare",
    "text_format": "email",
    "language": "en",
    "region": "US",
    "generation_mode": "entity_first",
    "patterns_used": ["P-001", "DT-005"],
    "noise_applied": true,
    "noise_log": [{"original": "...", "noisy": "...", "transform": "...", "entity_type": "..."}],
    "multi_turn": false,
    "num_turns": null,
    "has_ambiguous_entities": false
  }
}
```

---

## Known Shortcomings & Limitations

### 1. No pattern compliance validation
**Gap**: Patterns are assigned and shown to the LLM as examples, but nothing verifies the generated entity actually follows the assigned pattern format.
**Impact**: If the LLM ignores a pattern instruction (e.g., asked for email format P-016 but generates a full name), the output will have an incorrect `pattern_id` mapping.
**Mitigation**: The generation prompt includes format examples. The LLM generally follows them. Decided not to add post-hoc validation because the pattern space is too large (500+ patterns) for regex-based checking.

### 2. Negative sample heuristic is Latin-script biased
**Gap**: The proper noun detection regex (`[A-Z][a-zà-ÿ]+`) only catches Latin-script entity patterns. Entities in Korean, Hebrew, Japanese, or Chinese text are not detected by the heuristic.
**Impact**: Negative samples in CJK/Hebrew languages rely entirely on the LLM judge for entity detection. If the judge passes, entities may leak through.
**Mitigation**: The LLM judge prompt for negative mode is strict and language-aware. But it's an LLM — not deterministic.

### 3. langdetect is noisy for short/mixed-language text
**Gap**: `langdetect` has known issues with short texts (<50 chars, which we skip), code-mixed text, and structurally similar languages.
**Impact**: Some text in Scandinavian languages (no/sv/da) may be misclassified between each other. We mitigate with close-language tolerance groups, but false negatives are possible.
**Mitigation**: We accept top-3 detections with ≥10% probability and pass if confidence is <50%. Close-language groups (no↔sv↔da, nl↔af, cs↔sk, fi↔et) are defined. Skip check for text <50 chars.

### 4. LLM judge catches unmarked entities but is not exhaustive
**Gap**: The judge now includes a 4th check for obvious unmarked entity mentions (person names, job titles, org names, cities, dates). However, it only flags clear/unambiguous cases and may miss subtle ones.
**Impact**: Some contextual entity mentions may still slip through, particularly in non-Latin scripts where entity boundaries are harder to identify.
**Mitigation**: The generation prompt now explicitly instructs the LLM to mark ALL entity mentions of supported types. The judge provides a safety net. On failure, the feedback loop triggers retry with specific issues so the LLM can add missing markers.

### 5. text_first mode has weaker validation
**Gap**: In `text_first` mode, no entity_spec exists, so:
- No entity completeness check
- No pattern assignment or validation
- `pattern_id` in output will be `null` for all entities
- QG2 only checks count range (2–50 spans)
**Impact**: text_first samples have less controlled entity distribution. Entity types depend entirely on what the LLM decides to mark.
**Mitigation**: Acceptable for diversity. text_first is ~20% of the generation mix and provides organic entity distributions.

### 6. Feedback loop may cause prompt length issues
**Gap**: Validation feedback is appended to the generation prompt on retry. With long prompts + multiple retries, the prompt may grow significantly.
**Impact**: Could approach token limits on the 3rd retry for complex multi-entity prompts.
**Mitigation**: Feedback is capped to 3 issues. Validation feedback is cleared after injection. Max 3 retries total.

### 7. Korean/Hebrew span adjustments are heuristic
**Gap**: Korean particle stripping uses a fixed list of particles. Hebrew prefix stripping only removes single-character prefixes. Both may be incomplete.
**Impact**: Some entity spans may include trailing particles (Korean) or prefix prepositions (Hebrew) that should be excluded, or may over-strip legitimate characters.
**Mitigation**: Particles list covers the most common cases. Unit tests cover the known patterns. Edge cases may exist for rare grammatical forms.

### 8. Deduplication is hash-based (exact match only)
**Gap**: QG2 deduplication uses `hash(clean_text)` which only catches identical texts. Near-duplicates (e.g., same text with one word changed) pass through.
**Impact**: Output may contain semantically similar samples that differ only in entity values.
**Mitigation**: Acceptable for training data diversity. Near-duplicate detection would require embedding similarity, which is expensive at generation time.

### 9. Noise injection happens AFTER validation
**Gap**: Noise is injected in S7 (after QG1 + judge), then span extraction (S8) processes the noisy text. But QG2 validates the noisy output.
**Impact**: If noise transforms change text length or introduce unexpected characters, it could cause span misalignment. This would be caught by S8/QG2 validation and result in a discard.
**Mitigation**: S8 validates spans post-noise. QG2 double-checks alignment. Discarded noisy samples are excluded from output. Boundary punctuation from `extra_punctuation` noise is stripped from spans (matched wrapper pairs only) so entity spans remain clean while the noise stays in the surrounding text.

### 10. Language distribution is weight-based, not guaranteed
**Gap**: Language sampling uses explicit weights from `languages.json` (e.g., English 30%, French 8%). But with small batch sizes, actual distribution may deviate significantly from target weights.
**Impact**: Short runs may not reflect the configured language distribution.
**Mitigation**: Weights are relative and can be adjusted without code changes. Distribution converges at scale (1000+ samples).

### 11. No cross-record entity consistency
**Gap**: Each record is generated independently. The same entity value (e.g., "John Smith") might appear with different entity types across records.
**Impact**: Training data may have inconsistent annotations across samples.
**Mitigation**: Not addressed. Would require global state tracking across all records, which conflicts with parallel generation.
