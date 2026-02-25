"""
S2: Profile Sampling + S3: Distribution Sampling
Handles all random sampling for the NER pipeline.
"""

import math
import random
from typing import Any, Optional


# Generation mode probabilities
_MODE_WEIGHTS = {
    "entity_first": 0.60,
    "text_first": 0.25,
    "negative": 0.10,
    "ambiguous": 0.05,
}


def sample_profile(seed_data: dict[str, Any]) -> dict[str, Any]:
    """
    S2: Sample a complete generation profile for one sample.
    Returns config dict with domain, format, language, region, mode, etc.
    """
    domains = seed_data["domains"]
    languages = seed_data["languages"]
    text_formats = seed_data["text_formats"]
    cooccurrence = seed_data["cooccurrence_profiles"]

    # 1. Sample domain (uniform)
    domain_key = random.choice(list(domains.keys()))
    domain = domains[domain_key]

    # 2. Sample text_format from domain's typical_formats (uniform)
    fmt_key = random.choice(domain["typical_formats"])
    fmt_info = text_formats.get(fmt_key, text_formats.get("email"))

    # 3. Sample language (weighted by explicit weight)
    lang_codes = list(languages.keys())
    lang_weights = [languages[lc].get("weight", 1) for lc in lang_codes]
    lang_key = random.choices(lang_codes, weights=lang_weights, k=1)[0]
    lang = languages[lang_key]

    # 4. Sample region (uniform within language)
    region = random.choice(lang["regions"])

    # 5. Lookup cooccurrence profile
    profile_key = f"{domain_key}__{fmt_key}"
    profile = cooccurrence.get(profile_key, cooccurrence["_fallback"])

    # 6. Sample generation mode
    modes = list(_MODE_WEIGHTS.keys())
    mode_weights = list(_MODE_WEIGHTS.values())
    gen_mode = random.choices(modes, weights=mode_weights, k=1)[0]

    # 7. Multi-turn for chat format
    multi_turn = fmt_key == "chat"
    num_turns = random.randint(2, 6) if multi_turn else None

    return {
        "domain": domain_key,
        "domain_name": domain["name"],
        "domain_description": domain["description"],
        "text_format": fmt_key,
        "text_format_description": fmt_info["description"],
        "typical_length": fmt_info["typical_length"],
        "language": lang_key,
        "language_name": lang["name"],
        "region": region,
        "script": lang["script"],
        "profile": profile,
        "generation_mode": gen_mode,
        "multi_turn": multi_turn,
        "num_turns": num_turns,
    }


def _clipped_poisson(lam: float, lo: int, hi: int) -> int:
    """Sample from Poisson(lam) clipped to [lo, hi]."""
    # Use inverse CDF sampling for small lambda
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while True:
        k += 1
        p *= random.random()
        if p < L:
            break
    return max(lo, min(hi, k - 1))


def sample_entity_spec(
    profile: dict[str, Any],
    language: str,
    generation_mode: str,
    seed_data: dict[str, Any],
) -> tuple[Optional[list[dict]], Optional[list[str]]]:
    """
    S3: Determine which entities, how many, and which patterns.

    Returns:
        (entity_spec, near_miss_terms)
        - entity_first/ambiguous: (list of entity dicts, None)
        - text_first: (None, None)
        - negative: ([], list of near-miss terms)
    """
    patterns = seed_data["patterns"]
    ambiguity_lexicon = seed_data["ambiguity_lexicon"]

    if generation_mode == "text_first":
        return None, None

    if generation_mode == "negative":
        # Sample 3-5 near_miss_terms from ambiguity_lexicon values
        all_ambiguous = []
        for category_values in ambiguity_lexicon.values():
            all_ambiguous.extend(category_values)
        k = random.randint(3, 5)
        near_miss = random.sample(all_ambiguous, min(k, len(all_ambiguous)))
        return [], near_miss

    # entity_first or ambiguous mode
    entity_spec = []

    # Required entities
    for etype in profile.get("required", []):
        count = _clipped_poisson(1.5, 1, 4)
        entity_spec.append({"type": etype, "count": count, "patterns": []})

    # Likely entities (60% chance each)
    for etype in profile.get("likely", []):
        if random.random() < 0.6:
            count = _clipped_poisson(0.8, 1, 3)
            entity_spec.append({"type": etype, "count": count, "patterns": []})

    # Rare entities (10% chance each)
    for etype in profile.get("rare", []):
        if random.random() < 0.1:
            entity_spec.append({"type": etype, "count": 1, "patterns": []})

    # Never include entities in profile.never
    never_set = set(profile.get("never", []))
    entity_spec = [e for e in entity_spec if e["type"] not in never_set]

    # Assign patterns for each entity instance
    for entry in entity_spec:
        etype = entry["type"]
        available_patterns = _get_patterns_for_language(patterns, etype, language)
        if not available_patterns:
            # Fallback: use any pattern for this entity type
            available_patterns = patterns.get(etype, [])
        if not available_patterns:
            continue

        for _ in range(entry["count"]):
            # Weight patterns by category (based on ID prefix heuristic)
            pattern = _weighted_pattern_sample(available_patterns)
            entry["patterns"].append(pattern["id"])

    # Ambiguous mode: force at least one ambiguous entity
    if generation_mode == "ambiguous":
        _inject_ambiguity(entity_spec, ambiguity_lexicon, patterns, language)

    # Validate total instances in [3, 15]
    total = sum(e["count"] for e in entity_spec)
    if total < 3:
        # Add more from required entities
        for entry in entity_spec:
            if total >= 3:
                break
            add = min(3 - total, 2)
            available = _get_patterns_for_language(patterns, entry["type"], language)
            if not available:
                available = patterns.get(entry["type"], [])
            for _ in range(add):
                if available:
                    entry["patterns"].append(_weighted_pattern_sample(available)["id"])
            entry["count"] += add
            total += add
    elif total > 15:
        # Trim excess
        while total > 15 and entity_spec:
            # Remove from the last entry
            last = entity_spec[-1]
            if last["count"] > 1:
                last["count"] -= 1
                last["patterns"].pop()
                total -= 1
            else:
                entity_spec.pop()
                total -= 1

    return entity_spec, None


def _get_patterns_for_language(
    all_patterns: dict, entity_type: str, language: str
) -> list[dict]:
    """Filter patterns valid for a given language."""
    type_patterns = all_patterns.get(entity_type, [])
    valid = []
    for p in type_patterns:
        lang_filter = p.get("language_filter")
        if lang_filter is None or language in lang_filter:
            valid.append(p)
    return valid


def _weighted_pattern_sample(available: list[dict]) -> dict:
    """
    Sample a pattern weighted by category:
    canonical (P-*): 0.50, multilingual (PM-*): 0.25, system (CI-*/CM-*/etc): 0.15, noisy: 0.10
    """
    weights = []
    for p in available:
        pid = p["id"]
        if pid.startswith("PM-"):
            weights.append(0.25)
        elif pid.startswith("P-") and int(pid.split("-")[1]) <= 20:
            weights.append(0.50)
        elif pid.startswith("P-") and int(pid.split("-")[1]) > 20:
            # Noisy/adversarial patterns
            weights.append(0.10)
        else:
            # System patterns (CI-, CM-, DT-, etc.)
            weights.append(0.15)
    return random.choices(available, weights=weights, k=1)[0]


def _inject_ambiguity(
    entity_spec: list[dict],
    ambiguity_lexicon: dict,
    patterns: dict,
    language: str,
) -> None:
    """Force at least one ambiguous entity pair for ambiguous mode."""
    # Map overlap categories to entity type pairs
    overlap_map = {
        "person_city_overlap": ("PERSON", "CITY"),
        "month_person_overlap": ("PERSON", "DATE_TIME"),
        "person_org_overlap": ("PERSON", "ORGANIZATION"),
        "city_state_overlap": ("CITY", "STATE"),
    }

    category = random.choice(list(overlap_map.keys()))
    type1, type2 = overlap_map[category]
    ambiguous_value = random.choice(ambiguity_lexicon[category])

    # Ensure both types are in entity_spec
    existing_types = {e["type"] for e in entity_spec}

    for etype in [type1, type2]:
        if etype not in existing_types:
            available = _get_patterns_for_language(patterns, etype, language)
            if not available:
                available = patterns.get(etype, [])
            pid = available[0]["id"] if available else "P-001"
            entity_spec.append({"type": etype, "count": 1, "patterns": [pid]})

    # Store the ambiguous value for prompt construction
    # We attach it to the spec as metadata
    for entry in entity_spec:
        if entry["type"] in (type1, type2):
            if "forced_values" not in entry:
                entry["forced_values"] = []
            entry["forced_values"].append(ambiguous_value)
            break
