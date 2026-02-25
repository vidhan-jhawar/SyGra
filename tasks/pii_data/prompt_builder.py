"""
Builds dynamic LLM prompts for S4+S5 based on generation mode.
Combines entity value generation and marked text generation into a single prompt.
"""

from typing import Any, Optional


def build_generation_prompt(
    config: dict[str, Any],
    entity_spec: Optional[list[dict]],
    near_miss_terms: Optional[list[str]],
    seed_data: dict[str, Any],
) -> str:
    """Build the LLM prompt based on generation mode."""
    mode = config["generation_mode"]

    if mode == "entity_first":
        if config["multi_turn"]:
            return _build_entity_first_multiturn_prompt(config, entity_spec, seed_data)
        return _build_entity_first_prompt(config, entity_spec, seed_data)
    elif mode == "text_first":
        return _build_text_first_prompt(config)
    elif mode == "negative":
        return _build_negative_prompt(config, near_miss_terms)
    elif mode == "ambiguous":
        return _build_ambiguous_prompt(config, entity_spec, seed_data)
    else:
        raise ValueError(f"Unknown generation mode: {mode}")


def _format_entity_list(entity_spec: list[dict], seed_data: dict[str, Any]) -> str:
    """Format entity spec into numbered list with pattern examples for the LLM."""
    patterns = seed_data["patterns"]
    lines = []
    idx = 1
    for entry in entity_spec:
        etype = entry["type"]
        for i, pid in enumerate(entry["patterns"]):
            # Find pattern definition
            pattern_def = _find_pattern(patterns, etype, pid)
            examples_str = ""
            if pattern_def and pattern_def.get("examples"):
                examples_str = f" (format like: {pattern_def['examples'][0]})"
            # Check for forced ambiguous values
            forced = entry.get("forced_values", [])
            if forced and i < len(forced):
                lines.append(f"{idx}. [{etype}] Generate a value like: {forced[i]}")
            else:
                lines.append(
                    f"{idx}. [{etype}] Generate a realistic value{examples_str}"
                )
            idx += 1
    return "\n".join(lines)


def _find_pattern(
    patterns: dict, entity_type: str, pattern_id: str
) -> Optional[dict]:
    """Find a pattern definition by ID."""
    for p in patterns.get(entity_type, []):
        if p["id"] == pattern_id:
            return p
    return None


def _build_entity_first_prompt(
    config: dict[str, Any], entity_spec: list[dict], seed_data: dict[str, Any]
) -> str:
    entity_list = _format_entity_list(entity_spec, seed_data)
    return f"""You are generating synthetic training data for Named Entity Recognition (NER).

TASK: Generate realistic entity values AND embed them in a natural text.

Domain: {config['domain_name']} — {config['domain_description']}
Text format: {config['text_format_description']}
Language: {config['language_name']} ({config['region']})

STEP 1: For each entity below, generate a realistic, culturally appropriate value for the specified language and region. Output them in a numbered list.

{entity_list}

STEP 2: Write a realistic {config['text_format']} text in {config['language_name']} that naturally contains ALL the entity values you generated.

Supported entity types: PERSON, CITY, LOCATION, COUNTRY, DATE_TIME, AGE, CRIME, NATIONALITY, RELIGION, POLITICAL_PARTY, DOB, JOB_POSITION, ORGANIZATION, SALARY, SEX_ORIENTATION, STATE, ADDRESS

RULES:
- Wrap each entity in markers: <<ENTITY_TYPE::exact_value>>
- Use the EXACT string you generated for each entity value — do not translate, inflect, abbreviate, or modify
- Every entity must appear at least once in the text
- Text must read naturally in {config['language_name']}
- Entity values must be culturally appropriate for {config['language_name']} ({config['region']})
- IMPORTANT: In addition to the provided entities, mark ALL other entity mentions you introduce in the text using the same <<TYPE::value>> marker format. For example, if you write a job title like "Principal" or "Director", mark it as <<JOB_POSITION::Principal>>. If you mention a city, mark it as <<CITY::city_name>>. Every identifiable entity of the supported types must be marked.

OUTPUT FORMAT:
ENTITIES:
1. [TYPE] value
2. [TYPE] value
...

TEXT:
<your marked-up text here>"""


def _build_entity_first_multiturn_prompt(
    config: dict[str, Any], entity_spec: list[dict], seed_data: dict[str, Any]
) -> str:
    entity_list = _format_entity_list(entity_spec, seed_data)
    return f"""You are generating synthetic training data for Named Entity Recognition (NER).

TASK: Generate realistic entity values AND embed them in a multi-turn conversation.

Domain: {config['domain_name']} — {config['domain_description']}
Language: {config['language_name']} ({config['region']})
Number of turns: {config['num_turns']}

STEP 1: For each entity below, generate a realistic, culturally appropriate value for the specified language and region.

{entity_list}

STEP 2: Write a {config['num_turns']}-turn conversation between User and Assistant.

Supported entity types: PERSON, CITY, LOCATION, COUNTRY, DATE_TIME, AGE, CRIME, NATIONALITY, RELIGION, POLITICAL_PARTY, DOB, JOB_POSITION, ORGANIZATION, SALARY, SEX_ORIENTATION, STATE, ADDRESS

RULES:
- Turn 1: User introduces at least one entity naturally
- Subsequent turns: remaining entities appear naturally across turns
- Wrap entities: <<ENTITY_TYPE::exact_value>>
- First full mention of each entity must be marked
- Subsequent partial mentions (first name only, abbreviation) are also marked if they contain enough text to identify the entity
- Bare pronouns (he/she/they) are NOT marked
- Format each turn as "User: ..." or "Assistant: ..."
- Entity values must be culturally appropriate for {config['language_name']} ({config['region']})
- IMPORTANT: In addition to the provided entities, mark ALL other entity mentions you introduce in the conversation using the same <<TYPE::value>> marker format. Every identifiable entity of the supported types must be marked.

OUTPUT FORMAT:
ENTITIES:
1. [TYPE] value
2. [TYPE] value
...

TEXT:
User: ...
Assistant: ...
..."""


def _build_text_first_prompt(config: dict[str, Any]) -> str:
    return f"""You are generating synthetic training data for Named Entity Recognition (NER).

TASK: Generate a realistic text and annotate all entities within it.

Domain: {config['domain_name']} — {config['domain_description']}
Text format: {config['text_format_description']}
Language: {config['language_name']} ({config['region']})

Generate a realistic {config['text_format']} text in {config['language_name']} for the {config['domain_name']} domain. The text should contain several named entities that would naturally appear in this context.

After generating, annotate EVERY entity by wrapping it in markers: <<ENTITY_TYPE::exact_text_as_it_appears>>

Supported entity types: PERSON, CITY, LOCATION, COUNTRY, DATE_TIME, AGE, CRIME, NATIONALITY, RELIGION, POLITICAL_PARTY, DOB, JOB_POSITION, ORGANIZATION, SALARY, SEX_ORIENTATION, STATE, ADDRESS

RULES:
- Every identifiable entity must be marked
- Use the exact text as it appears in the generated text
- Text must be realistic and natural for the domain and format

OUTPUT FORMAT:
TEXT:
<your fully annotated text here>"""


def _build_negative_prompt(
    config: dict[str, Any], near_miss_terms: list[str]
) -> str:
    terms_str = ", ".join(f'"{t}"' for t in near_miss_terms)
    return f"""You are generating synthetic training data for Named Entity Recognition (NER).

TASK: Generate a realistic text that contains ABSOLUTELY NO named entities of any kind.

Domain: {config['domain_name']} — {config['domain_description']}
Text format: {config['text_format_description']}
Language: {config['language_name']} ({config['region']})

The text must contain ZERO instances of ANY of these entity types:
- PERSON: No person names, first names, last names, nicknames, or initials (e.g., no "John", "Maria", "Dr. Smith", "Regina", "Carlos")
- ORGANIZATION: No company, institution, or organization names (e.g., no "Google", "WHO", "Harvard", "NATO")
- CITY: No city names (e.g., no "Paris", "Tokyo", "Córdoba")
- COUNTRY: No country names (e.g., no "Japan", "Brazil", "Germany")
- STATE: No state/province names (e.g., no "California", "Bavaria", "Ontario")
- LOCATION: No specific location names (e.g., no "Main Street", "Central Park", "the Alps")
- ADDRESS: No street addresses, postal codes, or building names
- DATE_TIME: No specific dates, times, years, or months (e.g., no "January 5th", "2024", "3:00 PM", "March")
- DOB: No dates of birth
- AGE: No specific ages (e.g., no "25 years old", "aged 6 to 12")
- JOB_POSITION: No specific job titles used as names/identifiers (e.g., no "Rektor Lindström", "Director Garcia"). Generic role references like "the manager" or "a supervisor" ARE allowed.
- SALARY: No specific salary or compensation amounts
- CRIME: No specific crime descriptions
- NATIONALITY: No nationality references (e.g., no "American", "French", "Japanese")
- RELIGION: No religion names
- POLITICAL_PARTY: No political party names
- SEX_ORIENTATION: No sexual orientation references

Instead, use ONLY generic references: "the company", "the department", "the employee", "last quarter", "the city", "a senior manager", "the team lead", "the regional office", etc.

Additionally, naturally include these near-miss words/phrases: {terms_str}
These must be used ONLY in their common/generic sense — NOT as references to real entities:
- "ford" = to cross a river, NOT the car company
- "may" = possibility/permission, NOT the month or a person's name
- "main street" = a generic concept, NOT a specific street name
- "chase" = to pursue, NOT the bank

RULES:
- Zero named entities of ANY of the above types anywhere in the text
- Zero entity markers (no << >> or similar)
- Near-miss terms must appear in non-entity context only
- Text must read naturally in {config['language_name']}
- Use generic descriptions instead of specific names for EVERYTHING
- Do NOT invent character names, place names, or organization names — keep everything anonymous and generic

OUTPUT FORMAT:
TEXT:
<your text here — absolutely no named entities>"""


def build_validation_prompt(
    validated_text: str,
    generation_mode: str,
    entity_spec: Optional[list[dict]],
    language_name: str,
    domain_name: str,
    text_format: str,
    supported_entity_types: Optional[dict] = None,
) -> str:
    """Build a mode-specific LLM validation prompt for semantic quality checking."""
    if supported_entity_types:
        types_list = ", ".join(sorted(supported_entity_types.keys()))
    else:
        types_list = ("PERSON, CITY, LOCATION, COUNTRY, DATE_TIME, AGE, CRIME, "
                      "NATIONALITY, RELIGION, POLITICAL_PARTY, DOB, JOB_POSITION, "
                      "ORGANIZATION, SALARY, SEX_ORIENTATION, STATE, ADDRESS")

    if generation_mode == "negative":
        return _build_negative_validation_prompt(
            validated_text, language_name, domain_name, text_format, types_list
        )
    else:
        return _build_entity_validation_prompt(
            validated_text, generation_mode, entity_spec,
            language_name, domain_name, text_format, types_list
        )


def _build_negative_validation_prompt(
    text: str, language_name: str, domain_name: str, text_format: str,
    types_list: str,
) -> str:
    return f"""You are a ZERO-TOLERANCE quality auditor for NER negative training samples.

TASK: This text MUST contain ZERO named entities. Find ANY entity of the supported types. If even ONE exists, the text FAILS.

SUPPORTED ENTITY TYPES:
{types_list}

TEXT TO AUDIT:
\"\"\"
{text}
\"\"\"

Context: NEGATIVE sample for {domain_name} domain, {text_format} format, in {language_name}. Must be completely entity-free.

Scan the ENTIRE text carefully. FAIL if you find ANY of these:
- ANY person name, first name, last name, nickname, or initial (even single names like "Regina", "Carlos", "Ahmed") → PERSON
- ANY company, institution, university, hospital, or organization name → ORGANIZATION
- ANY city, town, village, country, state, province, or region name → CITY, COUNTRY, STATE, LOCATION
- ANY specific date, time, year, month name, or time expression → DATE_TIME, DOB
- ANY street address, building name, or postal code → ADDRESS
- ANY specific job title used as an identifier (note: generic "the manager" is OK, but "Director Garcia" is NOT) → JOB_POSITION
- ANY specific age or age range → AGE
- ANY salary or compensation amount → SALARY
- ANY nationality, religion, or political party name → NATIONALITY, RELIGION, POLITICAL_PARTY

ACCEPTABLE (do NOT flag these):
- Generic role references: "the manager", "a supervisor", "the team lead", "the department head"
- Generic place references: "the office", "the city", "the region", "the headquarters"
- Generic time references: "last quarter", "next week", "recently", "in the past"
- Near-miss words used generically: "ford" (to cross), "may" (permission), "chase" (to pursue)

Be AGGRESSIVE — when in doubt, FAIL. False passes are worse than false rejections for negative samples.

Respond with ONLY this JSON (no other text):
{{"pass": true/false, "issues": ["issue1", "issue2"]}}

If the text is completely clean, respond: {{"pass": true, "issues": []}}"""


def _build_entity_validation_prompt(
    text: str,
    generation_mode: str,
    entity_spec: Optional[list[dict]],
    language_name: str,
    domain_name: str,
    text_format: str,
    types_list: str,
) -> str:
    # Build entity spec summary
    spec_summary = "Not specified (text_first mode)"
    if entity_spec:
        spec_lines = []
        for entry in entity_spec:
            spec_lines.append(f"  - {entry['type']}: {entry['count']} instance(s)")
        spec_summary = "\n".join(spec_lines)

    mode_note = ""
    if generation_mode == "ambiguous":
        forced = []
        for e in (entity_spec or []):
            forced.extend(e.get("forced_values", []))
        if forced:
            vals = ", ".join(f'"{v}"' for v in forced)
            mode_note = f"\nAMBIGUITY CHECK: Values {vals} should appear as entities with context making their type clear."

    return f"""You are a strict quality auditor for NER training data.

TASK: Validate the quality of this NER-annotated text.

SUPPORTED ENTITY TYPES (the ONLY types allowed):
{types_list}

ANNOTATED TEXT (entities marked as <<TYPE::value>>):
\"\"\"
{text}
\"\"\"

Context: {domain_name} domain, {text_format} format, {language_name}, mode={generation_mode}

Expected entities:
{spec_summary}
{mode_note}

Check these 4 things:
1. TEXT NATURALNESS — Does the text read naturally and coherently for a {domain_name} {text_format} in {language_name}? Only fail if the text is garbled, incoherent, or clearly machine-generated nonsense.
2. ENTITY TYPE CORRECTNESS — Is each marked entity labeled with a WRONG type? (e.g. a city name marked as PERSON → FAIL, a person name marked as ORGANIZATION → FAIL). Only fail on clear type mismatches.
3. ENTITY VALUE REALISM — Is any marked entity value pure gibberish with no connection to any real-world entity? (e.g. "Xyzabc123" as PERSON → FAIL). Only fail on truly meaningless values.
4. UNMARKED ENTITIES — Scan the text OUTSIDE of markers for obvious entity mentions that should be annotated but aren't. Examples: person names ("Dr. Smith"), job titles ("Director", "Principal", "Manager"), organization names ("Google", "NATO"), city/country names ("Paris", "Japan"), specific dates ("March 2024"). Only flag clear, unambiguous entity mentions — do NOT flag generic references like "the company", "the manager", "last quarter", "the city".

DO NOT CHECK (these are handled separately):
- Entity counts or completeness of REQUIRED entities — NOT your concern
- Entity format or shape (usernames, emails, initials, timestamps, codes, abbreviations are ALL valid entity formats in NER training data) — NOT your concern
- Whether entity types are in the supported list — NOT your concern

RULES:
- For checks 1-3: when in doubt, PASS. Only fail on clear, unambiguous issues.
- For check 4: only flag entity mentions that are OBVIOUSLY identifiable named entities. Generic descriptions are fine.
- Err on the side of passing — false rejections are costly.

Respond with ONLY this JSON (no other text):
{{"pass": true/false, "issues": ["issue1", "issue2"]}}

If everything is correct, respond: {{"pass": true, "issues": []}}"""


def _build_ambiguous_prompt(
    config: dict[str, Any], entity_spec: list[dict], seed_data: dict[str, Any]
) -> str:
    entity_list = _format_entity_list(entity_spec, seed_data)

    # Build the ambiguity note
    ambig_note = ""
    ambig_values = set()
    for entry in entity_spec:
        for v in entry.get("forced_values", []):
            ambig_values.add(v)
    if ambig_values:
        vals = ", ".join(f'"{v}"' for v in ambig_values)
        ambig_note = f"""
Note: Some values are intentionally ambiguous (same text, different entity type).
Ambiguous values: {vals}
The surrounding context must make the correct type unambiguously clear for each occurrence."""

    prompt_base = _build_entity_first_prompt(config, entity_spec, seed_data)
    return prompt_base + "\n" + ambig_note
