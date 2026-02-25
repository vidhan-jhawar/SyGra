# NER Synthetic Data Generation Pipeline

## Pipeline Architecture

```
PHASE A: CONFIGURATION          PHASE B: GENERATION              PHASE C: POST-PROCESSING
┌─────────────────────┐         ┌──────────────────────┐         ┌─────────────────────────┐
│ S1: Seed Loading     │         │ S4: Entity Value Gen  │         │ S7: Noise Injection      │
│ S2: Profile Sampling │───────▶│ S5: Marked Text Gen   │───────▶│ S8: Span Extraction      │
│ S3: Distribution     │         │ S6: Quality Gate 1    │         │ S9: Quality Gate 2 +     │
│     Sampling         │         │                      │         │     Final Assembly       │
└─────────────────────┘         └──────────────────────┘         └─────────────────────────┘
```

## Seed Data Schemas

### domains.json

```json
{
  "healthcare": {
    "name": "Healthcare & Life Sciences",
    "description": "Hospitals, pharmaceutical companies, medical device manufacturers, health insurance providers. Systems include EHR, patient portals, clinical trial management.",
    "typical_entities": ["PERSON", "DOB", "AGE", "ADDRESS", "ORGANIZATION"],
    "typical_formats": ["form", "email", "clinical_note", "json_payload"]
  },
  "financial_services": {
    "name": "Financial Services & Banking",
    "description": "Banks, insurance, asset management, fintech. Systems include CRM, loan origination, KYC/AML, trading platforms.",
    "typical_entities": ["PERSON", "DOB", "ADDRESS", "ORGANIZATION", "SALARY"],
    "typical_formats": ["form", "contract", "json_payload", "email", "log"]
  },
  "it_services": {
    "name": "IT Services & Technology",
    "description": "IT service management, software companies, MSPs. Systems include ITSM, CMDB, incident management, change management.",
    "typical_entities": ["PERSON", "DATE_TIME", "ORGANIZATION", "LOCATION", "JOB_POSITION"],
    "typical_formats": ["incident_work_note", "log", "email", "json_payload", "chat"]
  },
  "government": {
    "name": "Government & Public Sector",
    "description": "Federal, state, local government agencies. Systems include case management, citizen portals, compliance tracking.",
    "typical_entities": ["PERSON", "DOB", "ADDRESS", "NATIONALITY", "ORGANIZATION"],
    "typical_formats": ["form", "case_record", "email", "report"]
  },
  "manufacturing": {
    "name": "Manufacturing & Industrial",
    "description": "Discrete and process manufacturing, supply chain. Systems include ERP, MES, quality management, asset management.",
    "typical_entities": ["PERSON", "DATE_TIME", "ORGANIZATION", "LOCATION", "ADDRESS"],
    "typical_formats": ["form", "log", "email", "json_payload", "report"]
  },
  "retail": {
    "name": "Retail & Consumer Goods",
    "description": "Retail chains, e-commerce, CPG. Systems include CRM, order management, customer service, POS.",
    "typical_entities": ["PERSON", "ADDRESS", "DATE_TIME", "ORGANIZATION", "CITY"],
    "typical_formats": ["email", "chat", "form", "json_payload", "crm_note"]
  },
  "telecommunications": {
    "name": "Telecommunications",
    "description": "Telecom carriers, ISPs, cable companies. Systems include CRM, network management, billing, trouble ticketing.",
    "typical_entities": ["PERSON", "ADDRESS", "DATE_TIME", "ORGANIZATION", "LOCATION"],
    "typical_formats": ["chat", "email", "log", "json_payload", "form"]
  },
  "education": {
    "name": "Education & Research",
    "description": "Universities, K-12, research institutions. Systems include student information, HR, research management.",
    "typical_entities": ["PERSON", "DOB", "ADDRESS", "ORGANIZATION", "AGE"],
    "typical_formats": ["form", "email", "report", "json_payload"]
  },
  "energy": {
    "name": "Energy & Utilities",
    "description": "Oil & gas, power generation, utilities. Systems include asset management, field service, compliance.",
    "typical_entities": ["PERSON", "DATE_TIME", "ORGANIZATION", "LOCATION", "ADDRESS"],
    "typical_formats": ["log", "form", "report", "email", "json_payload"]
  },
  "law_enforcement": {
    "name": "Law Enforcement & Legal",
    "description": "Police departments, legal firms, courts. Systems include case management, evidence tracking, compliance.",
    "typical_entities": ["PERSON", "DATE_TIME", "CRIME", "ADDRESS", "AGE", "NATIONALITY"],
    "typical_formats": ["case_record", "report", "form", "email"]
  }
}
```

### cooccurrence_profiles.json

```json
{
  "healthcare__form": {
    "required": ["PERSON", "DOB"],
    "likely": ["AGE", "ADDRESS", "SEX_ORIENTATION"],
    "rare": ["ORGANIZATION", "JOB_POSITION"],
    "never": ["SALARY", "CRIME", "POLITICAL_PARTY"]
  },
  "healthcare__email": {
    "required": ["PERSON"],
    "likely": ["DATE_TIME", "ORGANIZATION", "JOB_POSITION"],
    "rare": ["AGE", "DOB", "ADDRESS"],
    "never": ["CRIME", "POLITICAL_PARTY", "SALARY"]
  },
  "healthcare__clinical_note": {
    "required": ["PERSON", "DATE_TIME", "AGE"],
    "likely": ["DOB", "ADDRESS"],
    "rare": ["ORGANIZATION"],
    "never": ["SALARY", "CRIME", "POLITICAL_PARTY", "RELIGION"]
  },
  "healthcare__json_payload": {
    "required": ["PERSON", "DOB"],
    "likely": ["AGE", "ADDRESS", "DATE_TIME"],
    "rare": ["ORGANIZATION", "SEX_ORIENTATION"],
    "never": ["CRIME", "POLITICAL_PARTY", "SALARY"]
  },
  "financial_services__form": {
    "required": ["PERSON", "DOB", "ADDRESS"],
    "likely": ["ORGANIZATION", "SALARY", "NATIONALITY"],
    "rare": ["JOB_POSITION", "COUNTRY"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY"]
  },
  "financial_services__contract": {
    "required": ["PERSON", "ORGANIZATION", "DATE_TIME", "ADDRESS"],
    "likely": ["JOB_POSITION", "SALARY"],
    "rare": ["STATE", "COUNTRY"],
    "never": ["CRIME", "RELIGION", "DOB", "AGE"]
  },
  "financial_services__json_payload": {
    "required": ["PERSON", "DATE_TIME"],
    "likely": ["ORGANIZATION", "ADDRESS", "SALARY"],
    "rare": ["DOB", "NATIONALITY"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY"]
  },
  "financial_services__email": {
    "required": ["PERSON"],
    "likely": ["ORGANIZATION", "DATE_TIME", "JOB_POSITION"],
    "rare": ["SALARY", "ADDRESS"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY", "DOB"]
  },
  "it_services__incident_work_note": {
    "required": ["PERSON", "DATE_TIME"],
    "likely": ["ORGANIZATION", "LOCATION"],
    "rare": ["JOB_POSITION"],
    "never": ["SALARY", "CRIME", "RELIGION", "DOB", "AGE"]
  },
  "it_services__log": {
    "required": ["DATE_TIME"],
    "likely": ["PERSON", "LOCATION"],
    "rare": ["ORGANIZATION"],
    "never": ["SALARY", "CRIME", "RELIGION", "DOB", "AGE", "NATIONALITY"]
  },
  "it_services__email": {
    "required": ["PERSON"],
    "likely": ["DATE_TIME", "ORGANIZATION", "JOB_POSITION"],
    "rare": ["LOCATION"],
    "never": ["SALARY", "CRIME", "RELIGION", "DOB"]
  },
  "it_services__chat": {
    "required": ["PERSON"],
    "likely": ["DATE_TIME", "ORGANIZATION"],
    "rare": ["LOCATION", "JOB_POSITION"],
    "never": ["SALARY", "CRIME", "RELIGION", "DOB", "AGE"]
  },
  "government__form": {
    "required": ["PERSON", "DOB", "ADDRESS"],
    "likely": ["NATIONALITY", "AGE", "COUNTRY"],
    "rare": ["ORGANIZATION", "RELIGION"],
    "never": ["SALARY", "CRIME"]
  },
  "government__case_record": {
    "required": ["PERSON", "DATE_TIME"],
    "likely": ["ADDRESS", "ORGANIZATION", "NATIONALITY"],
    "rare": ["AGE", "DOB", "CRIME"],
    "never": ["SALARY", "POLITICAL_PARTY"]
  },
  "law_enforcement__case_record": {
    "required": ["PERSON", "DATE_TIME", "CRIME"],
    "likely": ["ADDRESS", "LOCATION", "AGE", "NATIONALITY"],
    "rare": ["ORGANIZATION", "DOB"],
    "never": ["SALARY", "POLITICAL_PARTY"]
  },
  "law_enforcement__report": {
    "required": ["PERSON", "DATE_TIME", "CRIME"],
    "likely": ["ADDRESS", "LOCATION", "AGE"],
    "rare": ["NATIONALITY", "ORGANIZATION"],
    "never": ["SALARY", "POLITICAL_PARTY", "RELIGION"]
  },
  "retail__chat": {
    "required": ["PERSON"],
    "likely": ["ADDRESS", "DATE_TIME", "ORGANIZATION"],
    "rare": ["CITY", "STATE"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY", "SALARY", "DOB"]
  },
  "retail__email": {
    "required": ["PERSON"],
    "likely": ["DATE_TIME", "ORGANIZATION", "ADDRESS"],
    "rare": ["JOB_POSITION", "CITY"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY", "SALARY"]
  },
  "manufacturing__log": {
    "required": ["DATE_TIME"],
    "likely": ["PERSON", "LOCATION", "ORGANIZATION"],
    "rare": ["JOB_POSITION"],
    "never": ["CRIME", "RELIGION", "SALARY", "DOB", "AGE"]
  },
  "manufacturing__form": {
    "required": ["PERSON", "DATE_TIME"],
    "likely": ["ORGANIZATION", "LOCATION", "ADDRESS"],
    "rare": ["JOB_POSITION"],
    "never": ["CRIME", "RELIGION", "SALARY", "POLITICAL_PARTY"]
  },
  "education__form": {
    "required": ["PERSON", "DOB"],
    "likely": ["ADDRESS", "AGE", "ORGANIZATION"],
    "rare": ["NATIONALITY", "COUNTRY"],
    "never": ["CRIME", "SALARY", "POLITICAL_PARTY"]
  },
  "telecommunications__chat": {
    "required": ["PERSON"],
    "likely": ["ADDRESS", "DATE_TIME"],
    "rare": ["ORGANIZATION", "CITY"],
    "never": ["CRIME", "RELIGION", "POLITICAL_PARTY", "SALARY", "DOB"]
  },
  "energy__log": {
    "required": ["DATE_TIME"],
    "likely": ["PERSON", "LOCATION"],
    "rare": ["ORGANIZATION"],
    "never": ["CRIME", "RELIGION", "SALARY", "DOB", "AGE", "NATIONALITY"]
  },
  "_fallback": {
    "required": ["PERSON", "DATE_TIME"],
    "likely": ["ORGANIZATION", "LOCATION", "ADDRESS"],
    "rare": ["JOB_POSITION", "CITY", "STATE", "COUNTRY"],
    "never": []
  }
}
```

### frequency_priors.json

```json
{
  "global_frequency_weight": {
    "PERSON": 0.92,
    "DATE_TIME": 0.85,
    "ORGANIZATION": 0.58,
    "LOCATION": 0.40,
    "ADDRESS": 0.35,
    "CITY": 0.33,
    "STATE": 0.30,
    "COUNTRY": 0.28,
    "JOB_POSITION": 0.25,
    "DOB": 0.12,
    "AGE": 0.08,
    "SALARY": 0.06,
    "NATIONALITY": 0.04,
    "CRIME": 0.03,
    "RELIGION": 0.02,
    "SEX_ORIENTATION": 0.01,
    "POLITICAL_PARTY": 0.005
  }
}
```

### languages.json

```json
{
  "en": {"name": "English", "priority": 0, "script": "Latin", "regions": ["US", "GB", "AU", "CA", "IN"]},
  "fr": {"name": "French", "priority": 1, "script": "Latin", "regions": ["FR"]},
  "fr-CA": {"name": "Canadian French", "priority": 1, "script": "Latin", "regions": ["CA"]},
  "de": {"name": "German", "priority": 1, "script": "Latin", "regions": ["DE", "AT", "CH"]},
  "ja": {"name": "Japanese", "priority": 1, "script": "CJK", "regions": ["JP"]},
  "nl": {"name": "Dutch", "priority": 1, "script": "Latin", "regions": ["NL", "BE"]},
  "pt-BR": {"name": "Brazilian Portuguese", "priority": 2, "script": "Latin", "regions": ["BR"]},
  "es": {"name": "Spanish", "priority": 2, "script": "Latin", "regions": ["ES", "MX", "AR", "CO"]},
  "it": {"name": "Italian", "priority": 2, "script": "Latin", "regions": ["IT"]},
  "sv": {"name": "Swedish", "priority": 3, "script": "Latin", "regions": ["SE"]},
  "fi": {"name": "Finnish", "priority": 3, "script": "Latin", "regions": ["FI"]},
  "cs": {"name": "Czech", "priority": 3, "script": "Latin", "regions": ["CZ"]},
  "he": {"name": "Hebrew", "priority": 3, "script": "Hebrew", "regions": ["IL"]},
  "hu": {"name": "Hungarian", "priority": 3, "script": "Latin", "regions": ["HU"]},
  "ko": {"name": "Korean", "priority": 3, "script": "Hangul", "regions": ["KR"]},
  "no": {"name": "Norwegian", "priority": 3, "script": "Latin", "regions": ["NO"]},
  "pl": {"name": "Polish", "priority": 3, "script": "Latin", "regions": ["PL"]}
}
```

### text_formats.json

```json
{
  "incident_work_note": {"description": "ServiceNow incident work notes, short status updates", "typical_length": [50, 300]},
  "email": {"description": "Business email with greeting, body, signature", "typical_length": [200, 1000]},
  "form": {"description": "Structured key-value form fields", "typical_length": [100, 500]},
  "chat": {"description": "LLM or live agent chat conversation, multi-turn", "typical_length": [150, 800]},
  "log": {"description": "System log entries with timestamps", "typical_length": [50, 200]},
  "json_payload": {"description": "JSON API request/response body", "typical_length": [100, 600]},
  "xml_payload": {"description": "XML structured data payload", "typical_length": [100, 600]},
  "contract": {"description": "Legal contract clause or section", "typical_length": [300, 2000]},
  "report": {"description": "Business report paragraph or section", "typical_length": [200, 1500]},
  "case_record": {"description": "Case management record with narrative", "typical_length": [100, 600]},
  "clinical_note": {"description": "Medical/clinical note", "typical_length": [100, 500]},
  "crm_note": {"description": "CRM activity note or call summary", "typical_length": [50, 400]},
  "markdown_table": {"description": "Data in markdown table format", "typical_length": [100, 500]},
  "csv_row": {"description": "One or more CSV/TSV data rows with header", "typical_length": [50, 300]}
}
```

### ambiguity_lexicon.json

```json
{
  "person_city_overlap": ["Austin", "Charlotte", "Jordan", "Madison", "Florence", "Valencia", "Georgia", "Alexandria", "Orlando", "Adelaide", "Geneva", "Sofia", "Victoria", "Regina", "Helena"],
  "person_org_overlap": ["Chase", "Ford", "Morgan", "Campbell", "Marshall", "Wells", "Goldman", "Barclays", "Cisco", "Dell"],
  "month_person_overlap": ["April", "May", "June", "August", "Mark", "Dawn", "Summer", "Autumn"],
  "org_contains_person": ["Johnson & Johnson", "Goldman Sachs", "Morgan Stanley", "Charles Schwab", "JPMorgan Chase", "Hewlett Packard", "Dell Technologies"],
  "city_state_overlap": ["New York", "Washington", "Kansas", "Wyoming", "Oklahoma", "Georgia"],
  "common_word_entity": ["Main Street", "Park Avenue", "General Manager", "National Bank", "Central Station", "Grand Hotel"]
}
```

### noise_transforms.json

```json
{
  "all_scripts": {
    "random_case": {"weight": 0.30, "fn": "randomize character casing"},
    "extra_spaces": {"weight": 0.15, "fn": "insert space between random characters"},
    "missing_spaces": {"weight": 0.10, "fn": "remove spaces between words"},
    "extra_punctuation": {"weight": 0.10, "fn": "wrap in quotes/parens/dots"},
    "char_duplication": {"weight": 0.05, "fn": "duplicate one random character"},
    "char_deletion": {"weight": 0.05, "fn": "delete one random character"},
    "char_transposition": {"weight": 0.10, "fn": "swap two adjacent characters"},
    "adjacent_key_error": {"weight": 0.10, "fn": "replace char with keyboard-adjacent char"},
    "url_encoding": {"weight": 0.05, "fn": "URL-encode spaces and special chars"}
  },
  "latin_extended": {
    "strip_diacritics": {"weight": 0.20, "fn": "remove diacritics: ü→u, é→e, ø→o"},
    "wrong_diacritics": {"weight": 0.10, "fn": "add/change diacritics incorrectly"},
    "homoglyph_cyrillic": {"weight": 0.05, "fn": "replace a/e/o/i with Cyrillic lookalikes"}
  },
  "cjk": {
    "fullwidth_substitution": {"weight": 0.15, "fn": "replace ASCII with fullwidth Unicode"},
    "script_mixing": {"weight": 0.10, "fn": "mix Kanji/Katakana/Hiragana incorrectly"},
    "zero_width_injection": {"weight": 0.10, "fn": "insert U+200B/U+200C between chars"}
  },
  "hebrew": {
    "rtl_marker_injection": {"weight": 0.15, "fn": "insert stray RTL/LTR override marks"},
    "missing_niqqud": {"weight": 0.10, "fn": "remove vowel points if present"},
    "final_form_error": {"weight": 0.10, "fn": "use wrong final/medial letter form"}
  },
  "hangul": {
    "jamo_decomposition": {"weight": 0.10, "fn": "decompose syllable blocks into jamo"},
    "zero_width_injection": {"weight": 0.10, "fn": "insert U+200B between syllable blocks"}
  }
}
```

### entity_types.json

```json
{
  "PERSON": {"description": "Person name in any format"},
  "CITY": {"description": "City or town name"},
  "LOCATION": {"description": "Named place, building, floor, room, region, coordinate"},
  "COUNTRY": {"description": "Country name or code"},
  "DATE_TIME": {"description": "Date, time, datetime, timestamp, period"},
  "AGE": {"description": "Age value with or without unit"},
  "CRIME": {"description": "Crime or offense name"},
  "NATIONALITY": {"description": "Nationality adjective or demonym"},
  "RELIGION": {"description": "Religion name, denomination, or adherent form"},
  "POLITICAL_PARTY": {"description": "Political party name, abbreviation, or affiliation"},
  "DOB": {"description": "Date of birth in any date format"},
  "JOB_POSITION": {"description": "Job title, role, or designation"},
  "ORGANIZATION": {"description": "Company, agency, institution, NGO name"},
  "SALARY": {"description": "Salary, wage, compensation amount"},
  "SEX_ORIENTATION": {"description": "Sexual orientation term"},
  "STATE": {"description": "State, province, or administrative region"},
  "ADDRESS": {"description": "Street address, partial or full"}
}
```

### patterns.json

```json
{
  "PERSON": [
    {"id": "P-001", "name": "First Last", "template": "[A-Z][a-z]+ [A-Z][a-z]+", "examples": ["John Smith", "Maria Garcia", "Aisha Patel", "Dmitri Volkov", "Kenji Tanaka"]},
    {"id": "P-002", "name": "First Middle Last", "template": "[A-Z][a-z]+ [A-Z][a-z]+ [A-Z][a-z]+", "examples": ["John Andrew Smith", "Maria Elena Garcia", "Robert Francis Kennedy"]}
  ],
  "_note": "Full patterns.json is generated from the NER Pattern Catalog (534 patterns across 17 entities + multilingual). Each entry has id, name, template, examples[], and optionally language_filter[] restricting which languages the pattern applies to."
}
```

## S1: Seed Loading

Load all JSON files from seed_data/ into memory. Validate:

- All JSON files parse without errors.
- All entity types in patterns.json exist in entity_types.json.
- All domains in cooccurrence_profiles.json exist in domains.json.
- All pattern IDs are unique.
- All languages have at least one region.
- Every domain × format combination referenced in cooccurrence_profiles has a valid entry or falls back to `_fallback`.

## S2: Profile Sampling

For each sample, produce a generation config.

```
Input: all seed data
Output: config object

Algorithm:
1. Sample domain D from domains.json (uniform across domains)
2. Sample text_format F from D.typical_formats (uniform within domain)
3. Sample language L from languages.json weighted by priority tier:
     priority 0 (en): weight 3
     priority 1 (fr, fr-CA, de, ja, nl): weight 2 each
     priority 2 (pt-BR, es, it): weight 1.5 each
     priority 3 (sv, fi, cs, he, hu, ko, no, pl): weight 1 each
4. Sample region R from L.regions (uniform)
5. Lookup cooccurrence profile P = cooccurrence_profiles[D + "__" + F]
   If not found, use cooccurrence_profiles["_fallback"]
6. Sample generation_mode M:
     entity_first: 0.60
     text_first:   0.25
     negative:     0.10
     ambiguous:    0.05
7. If F == "chat": set multi_turn = true, sample num_turns from Uniform(2, 6)
   Else: multi_turn = false, num_turns = null

Output:
{
  "domain": D,
  "text_format": F,
  "language": L,
  "region": R,
  "profile": P,
  "generation_mode": M,
  "multi_turn": bool,
  "num_turns": int|null
}
```

## S3: Distribution Sampling

Determine which entities, how many, and which patterns.

### For entity_first and ambiguous modes:

```
Input: config.profile P, config.language L, patterns.json, ambiguity_lexicon
Output: entity_spec[]

Algorithm:
1. Start with empty entity_spec = []
2. For each entity type E in P.required:
     count = clip(Poisson(λ=1.5), 1, 4)
     Add {type: E, count: count}
3. For each entity type E in P.likely:
     if random() < 0.6:
       count = clip(Poisson(λ=0.8), 1, 3)
       Add {type: E, count: count}
4. For each entity type E in P.rare:
     if random() < 0.1:
       Add {type: E, count: 1}
5. Never include entities in P.never

6. For each entry in entity_spec:
     For each instance i in range(entry.count):
       Filter patterns for entry.type to those valid for language L
       (patterns with language_filter matching L, or patterns with no language_filter)
       Sample pattern_id weighted:
         canonical patterns: 0.50
         conversational:     0.25
         noisy:              0.15
         system:             0.10
       Append pattern_id to entry.patterns[]

7. If mode == ambiguous:
     Force at least one entity from ambiguity_lexicon:
       Pick a random overlap category (person_city_overlap, month_person_overlap, etc.)
       Pick a random ambiguous value
       Add it to TWO entity types simultaneously
       (e.g., "Austin" as both PERSON and CITY)

8. Validate:
     total_instances = sum of all counts: must be in [3, 15]
     No entity from P.never is present
     All pattern_ids are valid

Output:
[
  {"type": "PERSON", "count": 2, "patterns": ["P-001", "PM-003"]},
  {"type": "DATE_TIME", "count": 3, "patterns": ["DT-002", "DT-005", "DTM-002"]},
  {"type": "ORGANIZATION", "count": 1, "patterns": ["OR-001"]}
]
```

### For text_first mode:

```
entity_spec = null (entities are extracted from generated text in S5)
```

### For negative mode:

```
entity_spec = []
Sample 3-5 near_miss_terms from ambiguity_lexicon values
```

## S4: Entity Value Generation

Generate concrete values for each entity instance.

```
Input: entity_spec, config.language, config.region, patterns.json
Output: entity_values[]

Algorithm:
For each entry in entity_spec:
  For each instance i in range(entry.count):
    1. Load pattern definition for entry.patterns[i]
    2. Generate value using one of (in priority order):
       a. Template-based: if pattern has a concrete regex template,
          programmatically generate a matching string for language+region
       b. Example-seeded: pick a random example from the pattern,
          mutate it (change name, change date values, etc.)
       c. LLM-assisted: prompt LLM with pattern description + language + region
          to generate one entity value

    3. Cross-entity consistency:
       If CITY and ADDRESS both present: ADDRESS must contain the CITY value
       If COUNTRY and CITY both present: CITY must be a city in that COUNTRY
       If DOB implies a specific age and AGE is present: AGE must match
       If language is Japanese and PERSON uses Kanji pattern:
         JOB_POSITION should also use Japanese pattern

    4. Store:
       entity_values.append({
         "type": entry.type,
         "value": generated_string,
         "pattern_id": entry.patterns[i],
         "language": config.language,
         "canonical_form": generated_string
       })

Validation (per entity value):
  ✓ Non-empty string
  ✓ Length in reasonable range: PERSON 2-60, CITY 2-40, DATE_TIME 4-50,
    ADDRESS 10-200, ORGANIZATION 2-100, SALARY 3-30, AGE 1-20,
    CRIME 3-60, JOB_POSITION 2-80, all others 1-60
  ✓ Script matches language (no Latin chars in Kanji-only pattern value)
  ✓ Cross-entity consistency holds

  FAIL: regenerate (max 3 retries, then skip instance)
```

## S5: Marked Text Generation

Generate text with inline entity markers `<<TYPE::value>>`.

### entity_first mode — LLM Prompt:

```
You are generating synthetic training data for NER.

Domain: {domain.name} — {domain.description}
Text format: {text_format.description}
Language: {language.name} ({region})

Entity values to embed (USE EXACTLY AS GIVEN — do not translate, inflect,
abbreviate, or modify these strings in any way):

{for each entity_value:}
{i}. [{entity_value.type}] {entity_value.value}

Generate a realistic {text_format} text in {language.name} that naturally
contains ALL listed entity values.

RULES:
- Wrap each entity in markers: <<ENTITY_TYPE::exact_value>>
- Use the EXACT string provided for each entity value
- Every entity must appear at least once
- Text must read naturally in {language.name}
- Return ONLY the marked-up text
```

### entity_first + multi_turn — LLM Prompt:

```
Generate a {num_turns}-turn conversation between User and Assistant.

Domain: {domain.name} — {domain.description}
Language: {language.name} ({region})

Entity values to embed:
{entity_values list}

RULES:
- Turn 1: User introduces at least one entity naturally
- Subsequent turns: remaining entities appear naturally across turns
- Wrap entities: <<ENTITY_TYPE::exact_value>>
- First full mention of each entity must be marked
- Subsequent partial mentions (first name only, abbreviation) are also marked
  if they contain enough text to identify the entity
- Bare pronouns (he/she/they) are NOT marked
- Format each turn as "User: ..." or "Assistant: ..."
- Return ONLY the marked-up conversation
```

### text_first mode — LLM Prompt:

```
Generate a realistic {text_format} text in {language.name} for the
{domain.name} domain.

The text should contain several named entities that would naturally
appear in this context.

After generating, annotate EVERY entity by wrapping it in markers:
<<ENTITY_TYPE::exact_text_as_it_appears>>

Supported entity types: PERSON, CITY, LOCATION, COUNTRY, DATE_TIME,
AGE, CRIME, NATIONALITY, RELIGION, POLITICAL_PARTY, DOB, JOB_POSITION,
ORGANIZATION, SALARY, SEX_ORIENTATION, STATE, ADDRESS

Return the fully annotated text.
```

### negative mode — LLM Prompt:

```
Generate a realistic {text_format} text in {language.name} for the
{domain.name} domain.

The text must NOT contain any named entities — no real person names,
specific dates, company names, addresses, cities, or any other
identifiable entity.

However, naturally include these words/phrases: {near_miss_terms}
These are common words that look like entities but are not
(e.g., "main street" as a metaphor, "may" as a verb).

Return the text with NO entity markers.
```

### ambiguous mode:

Same as entity_first, but entity_values includes ambiguous entries:

```
Entity values to embed:
1. [PERSON] Austin
2. [CITY] Austin
3. [PERSON] May
4. [DATE_TIME] May 15, 2024

Note: Some values are intentionally ambiguous (same text, different
entity type). The surrounding context must make the correct type clear.
```

## S6: Quality Gate 1

```
Input: marked_text from S5, entity_spec from S3 (if entity_first/ambiguous), config
Output: validated_marked_text OR FAIL

Checks:
1. MARKER INTEGRITY
   Parse all markers with regex: <<([A-Z_]+)::(.+?)>>
   ✓ All << and >> are balanced
   ✓ No nested markers
   ✓ Entity type in each marker is a known type from entity_types.json

2. ENTITY COMPLETENESS (entity_first and ambiguous modes only)
   For each entity_value from S4:
     ✓ At least one marker exists with matching type AND matching value
       (exact string match after Unicode NFC normalization)
   If any entity_value is missing from markers: FAIL

3. SPAN NON-OVERLAP
   Extract character positions of all markers
   ✓ No marker start falls within another marker's range

4. LANGUAGE CONSISTENCY
   Count characters by Unicode script block in non-marker text
   ✓ Primary script matches config.language.script
   ✓ If expected Latin: >70% Latin characters
   ✓ If expected CJK: >40% CJK characters
   ✓ If expected Hebrew: >40% Hebrew characters
   ✓ If expected Hangul: >40% Hangul characters

5. LENGTH CHECK
   Strip markers, measure text length
   ✓ Length within text_format.typical_length range (±50% tolerance)

FAIL: return to S5 for regeneration (max 3 retries)
After 3 failures: DISCARD sample, log failure reason
```

## S7: Noise Injection

```
Input: validated_marked_text, config.language
Output: noisy_marked_text, noise_log[]

Algorithm:
1. Parse all markers and their positions
2. For each marker, with probability 0.15 (p_noise):
   a. Determine applicable transform set:
      - Always include: all_scripts transforms
      - If language.script == "Latin": add latin_extended transforms
      - If language.script == "CJK": add cjk transforms
      - If language.script == "Hebrew": add hebrew transforms
      - If language.script == "Hangul": add hangul transforms

   b. Sample one transform from applicable set (weighted by transform weights)

   c. Apply transform to entity value INSIDE the marker
      Original: <<PERSON::Jürgen Müller>>
      After strip_diacritics: <<PERSON::Jurgen Muller>>

   d. Record in noise_log:
      {"original": "Jürgen Müller", "noisy": "Jurgen Muller",
       "transform": "strip_diacritics", "entity_type": "PERSON"}

3. Distribution of noise per sample:
   Among samples where noise is applied:
     70%: 1 entity corrupted
     20%: 2 entities corrupted
     10%: 3+ entities corrupted

Validation:
  ✓ All markers still parseable after noise
  ✓ Noisy values differ from originals
  ✓ Originals preserved in noise_log
```

## S8: Span Extraction

```
Input: noisy_marked_text (or validated_marked_text if no noise)
Output: clean_text, spans[]

Algorithm:
1. Find all markers: regex <<([A-Z_]+)::(.+?)>>
   For each match, record:
     marker_start: character index of first <
     marker_end: character index after last >
     entity_type: captured group 1
     entity_text: captured group 2

2. Build clean_text by removing all marker syntax:
   Process left-to-right, maintaining offset_delta = 0
   For each marker (sorted by marker_start ascending):
     prefix_to_remove = "<<" + entity_type + "::"  (length varies)
     suffix_to_remove = ">>"
     clean_start = marker_start - offset_delta
     clean_end = clean_start + len(entity_text)
     offset_delta += len(prefix_to_remove) + len(suffix_to_remove)
     Record span: {start: clean_start, end: clean_end, type: entity_type, text: entity_text}

3. Language-specific adjustments:

   JAPANESE (script == "CJK"):
     Spans are character-offset (no word boundaries expected)
     Validate at character level: clean_text[start:end] == entity_text

   KOREAN (script == "Hangul"):
     Spans are character-offset
     If entity value is followed by an agglutinative particle
     (에게, 에서, 의, 를, 을, 은, 는, 이, 가, 와, 과, 로, 으로, 도, 만, 까지, 부터, 에, 서),
     span covers only the entity value, NOT the particle

   HEBREW (script == "Hebrew"):
     Spans are in logical (LTR memory) order, not visual RTL order
     Strip RTL/LTR override characters (U+200F, U+200E, U+202B, U+202A, U+202C)
     before computing span offsets
     If entity is preceded by prefix preposition (ב, ה, ל, מ, כ, ש, ו),
     span excludes the prefix

   GERMAN (script == "Latin"):
     If entity appears as part of compound noun (e.g., "Siemens-Mitarbeiter"),
     span covers only the entity portion ("Siemens"), not the compound

   ALL LANGUAGES:
     Apply NFC normalization to both clean_text and entity_text before comparison
     Validate: clean_text[start:end] == NFC(entity_text)

4. Output:
   clean_text: string with all markers removed
   spans: [
     {"start": int, "end": int, "type": string, "text": string},
     ...
   ]
   sorted by start ascending

Validation:
  For each span:
    ✓ start >= 0 and end <= len(clean_text)
    ✓ start < end
    ✓ clean_text[start:end] == span.text (after NFC normalization)
    ✓ No two spans overlap (span_i.start < span_j.end AND span_j.start < span_i.end)

  FAIL: DISCARD sample (span errors are not retriable)
```

## S9: Quality Gate 2 + Final Assembly

```
Input: clean_text, spans[], config, entity_values (from S4), noise_log
Output: final sample JSON OR DISCARD

Checks:
1. SPAN-TEXT ALIGNMENT
   For every span:
     assert clean_text[span.start:span.end] == span.text
   FAIL → DISCARD

2. ENTITY COUNT
   entity_first: len(spans) >= len(entity_spec instances) AND <= len(entity_spec instances) * 2
   text_first: len(spans) >= 2
   negative: len(spans) == 0
   ambiguous: len(spans) >= 2
   FAIL → DISCARD

3. TEXT LENGTH
   len(clean_text) >= 30 AND len(clean_text) <= 5000
   FAIL → DISCARD

4. DEDUPLICATION
   Compute hash of clean_text
   If hash exists in seen_hashes set: DISCARD
   If Jaccard similarity with any sample in current batch > 0.85: DISCARD
   Else: add hash to seen_hashes

5. Output format:
{
  "id": "sample_{sequential_id:06d}",
  "text": clean_text,
  "entities": [
    {"start": int, "end": int, "type": string, "text": string}
  ],
  "metadata": {
    "domain": config.domain,
    "text_format": config.text_format,
    "language": config.language,
    "region": config.region,
    "generation_mode": config.generation_mode,
    "patterns_used": [list of pattern_ids from entity_spec],
    "noise_applied": len(noise_log) > 0,
    "noise_log": noise_log,
    "multi_turn": config.multi_turn,
    "num_turns": config.num_turns,
    "has_ambiguous_entities": config.generation_mode == "ambiguous"
  }
}
```

## Distribution Health Monitoring

After every batch of 10,000 samples, compute and log:

```
entity_type_distribution:
  For each entity type: count(samples containing type) / total_samples
  Compare to frequency_priors. Flag if KL divergence > 0.1

language_distribution:
  For each language: count(samples) / total_samples
  Compare to tier weights. Flag if any language deviates > 10% from target

domain_distribution:
  For each domain: count(samples) / total_samples
  Flag if any domain < 5% or > 20% of total

format_distribution:
  For each format: count(samples) / total_samples

pattern_diversity:
  For each pattern_id: count(uses) / total_entity_instances
  Flag if any single pattern > 5% of total instances

mode_distribution:
  entity_first: target 60% (±5%)
  text_first: target 25% (±5%)
  negative: target 10% (±3%)
  ambiguous: target 5% (±2%)

noise_rate:
  count(samples with noise_applied) / total_samples
  Target: ~15% (±3%)

failure_rates:
  S4_retry_rate: target < 5%
  S5_retry_rate: target < 15%
  S6_fail_rate: target < 10%
  S8_discard_rate: target < 2%
  S9_dedup_discard_rate: target < 5%
  S9_final_discard_rate: target < 1%
```

## Target Dataset Sizes

```
EN (base):                    50,000 samples
P1 (fr, fr-CA, de, ja, nl):  20,000 each = 100,000
P2 (pt-BR, es, it):          15,000 each = 45,000
P3 (sv, fi, cs, he, hu, ko, no, pl): 8,000 each = 64,000
Total:                        259,000 samples
```
