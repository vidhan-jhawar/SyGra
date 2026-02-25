"""
Seed data loader with module-level caching.
Loads all JSON seed files once and provides them to pipeline steps.
"""

import json
from pathlib import Path
from typing import Any, List, Optional

_SEED_DATA_CACHE: dict[str, Any] = {}
_SEED_DIR = Path(__file__).parent / "seed_data"
_TASK_DIR = Path(__file__).parent


def _load_json(filename: str, search_dirs: Optional[List[Path]] = None) -> Any:
    """Load a JSON file, searching in seed_data/ first, then the task root."""
    dirs = search_dirs or [_SEED_DIR, _TASK_DIR]
    for d in dirs:
        filepath = d / filename
        if filepath.exists():
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError(
        f"Seed file not found: {filename} (searched {[str(d) for d in dirs]})"
    )


def get_seed_data() -> dict[str, Any]:
    """Load and cache all seed data files. Returns validated seed data dict."""
    global _SEED_DATA_CACHE
    if _SEED_DATA_CACHE:
        return _SEED_DATA_CACHE

    seed_files = {
        "domains": "domains.json",
        "cooccurrence_profiles": "cooccurrence_profiles.json",
        "frequency_priors": "frequency_priors.json",
        "languages": "languages.json",
        "text_formats": "text_formats.json",
        "ambiguity_lexicon": "ambiguity_lexicon.json",
        "noise_transforms": "noise_transforms.json",
        "entity_types": "entity_types.json",
        "patterns": "patterns.json",
    }

    for key, filename in seed_files.items():
        _SEED_DATA_CACHE[key] = _load_json(filename)

    _validate_seed_data(_SEED_DATA_CACHE)
    return _SEED_DATA_CACHE


def _validate_seed_data(data: dict[str, Any]) -> None:
    """S1: Validate cross-references across all seed data files."""
    entity_types = set(data["entity_types"].keys())
    domains = set(data["domains"].keys())
    patterns = data["patterns"]

    # All entity types in patterns.json exist in entity_types.json
    for etype in patterns:
        if etype not in entity_types:
            raise ValueError(f"Pattern entity type '{etype}' not in entity_types.json")

    # All pattern IDs are unique
    all_ids = []
    for etype, plist in patterns.items():
        for p in plist:
            all_ids.append(p["id"])
    if len(all_ids) != len(set(all_ids)):
        dupes = [pid for pid in all_ids if all_ids.count(pid) > 1]
        raise ValueError(f"Duplicate pattern IDs: {set(dupes)}")

    # All domains in cooccurrence_profiles exist in domains.json
    for profile_key in data["cooccurrence_profiles"]:
        if profile_key == "_fallback":
            continue
        domain_part = profile_key.split("__")[0]
        if domain_part not in domains:
            raise ValueError(
                f"Cooccurrence profile domain '{domain_part}' not in domains.json"
            )

    # All languages have at least one region
    for lang_code, lang_info in data["languages"].items():
        if not lang_info.get("regions"):
            raise ValueError(f"Language '{lang_code}' has no regions")
