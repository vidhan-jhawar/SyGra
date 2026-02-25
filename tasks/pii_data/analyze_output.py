#!/usr/bin/env python3
"""
Distribution analysis for NER synthetic data pipeline output.

Usage:
    python analyze_output.py <output_json_file>
    python analyze_output.py output_2026-02-25_10-23-09.json

Prints a comprehensive breakdown of:
  - Record counts by generation mode
  - Entity type distribution (total + per mode)
  - Pattern ID distribution (assigned vs null, top patterns)
  - Language & region distribution
  - Text format distribution
  - Domain distribution
  - Noise analysis (applied %, transform types)
  - Text length statistics
  - Entity count per record statistics
  - Multi-turn breakdown
  - Ambiguous entity stats
  - Span alignment sanity check
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def load_data(filepath: str) -> list[dict]:
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def section(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def pct(count: int, total: int) -> str:
    return f"{count:>5}  ({count*100/total:5.1f}%)" if total > 0 else f"{count:>5}  (  N/A)"


def print_counter(counter: Counter, total: int, top_n: int = 0):
    items = counter.most_common(top_n if top_n > 0 else None)
    max_key_len = max((len(str(k)) for k, _ in items), default=10)
    for key, count in items:
        print(f"    {str(key):<{max_key_len}}  {pct(count, total)}")


def analyze(data: list[dict]):
    total_records = len(data)
    print(f"\nFile contains {total_records} records.\n")

    # ── 1. Generation Mode ──────────────────────────────────────
    section("Generation Mode Distribution")
    mode_counter = Counter(r["metadata"]["generation_mode"] for r in data)
    print_counter(mode_counter, total_records)

    # ── 2. Entity Type Distribution ─────────────────────────────
    section("Entity Type Distribution (all records)")
    all_entities = [e for r in data for e in r["entities"]]
    total_entities = len(all_entities)
    print(f"  Total entities: {total_entities}")
    print(f"  Avg per record: {total_entities/total_records:.1f}\n")

    etype_counter = Counter(e["type"] for e in all_entities)
    print_counter(etype_counter, total_entities)

    # Per-mode entity type breakdown
    section("Entity Type by Generation Mode")
    mode_etype: dict[str, Counter] = defaultdict(Counter)
    mode_entity_totals: dict[str, int] = defaultdict(int)
    for r in data:
        mode = r["metadata"]["generation_mode"]
        for e in r["entities"]:
            mode_etype[mode][e["type"]] += 1
            mode_entity_totals[mode] += 1

    for mode in sorted(mode_etype):
        mt = mode_entity_totals[mode]
        print(f"\n  [{mode}] — {mt} entities across {mode_counter[mode]} records")
        print_counter(mode_etype[mode], mt)

    # ── 3. Pattern ID Distribution ──────────────────────────────
    section("Pattern ID Distribution")
    pid_counter = Counter()
    null_pids = 0
    assigned_pids = 0
    for e in all_entities:
        pid = e.get("pattern_id")
        if pid is None:
            null_pids += 1
        else:
            assigned_pids += 1
            pid_counter[pid] += 1

    print(f"  Assigned:  {pct(assigned_pids, total_entities)}")
    print(f"  Null:      {pct(null_pids, total_entities)}")

    if pid_counter:
        print(f"\n  Top 15 patterns:")
        print_counter(pid_counter, assigned_pids, top_n=15)

    # Null pattern_id by entity type
    null_by_type = Counter(
        e["type"] for e in all_entities if e.get("pattern_id") is None
    )
    if null_by_type:
        print(f"\n  Null pattern_id by entity type:")
        print_counter(null_by_type, null_pids)

    # ── 4. Language Distribution ────────────────────────────────
    section("Language Distribution")
    lang_counter = Counter(r["metadata"]["language"] for r in data)
    print_counter(lang_counter, total_records)

    # ── 5. Region Distribution ──────────────────────────────────
    section("Region Distribution")
    region_counter = Counter(r["metadata"]["region"] for r in data)
    print_counter(region_counter, total_records)

    # ── 6. Language + Region Pairs ──────────────────────────────
    section("Language + Region Pairs")
    lang_region = Counter(
        f"{r['metadata']['language']} / {r['metadata']['region']}" for r in data
    )
    print_counter(lang_region, total_records)

    # ── 7. Text Format Distribution ─────────────────────────────
    section("Text Format Distribution")
    fmt_counter = Counter(r["metadata"]["text_format"] for r in data)
    print_counter(fmt_counter, total_records)

    # ── 8. Domain Distribution ──────────────────────────────────
    section("Domain Distribution")
    domain_counter = Counter(r["metadata"]["domain"] for r in data)
    print_counter(domain_counter, total_records)

    # ── 9. Domain × Text Format ─────────────────────────────────
    section("Domain × Text Format")
    domain_fmt = Counter(
        f"{r['metadata']['domain']} / {r['metadata']['text_format']}" for r in data
    )
    print_counter(domain_fmt, total_records)

    # ── 10. Noise Analysis ──────────────────────────────────────
    section("Noise Analysis")
    noisy_count = sum(1 for r in data if r["metadata"].get("noise_applied"))
    clean_count = total_records - noisy_count
    print(f"  Noise applied:  {pct(noisy_count, total_records)}")
    print(f"  No noise:       {pct(clean_count, total_records)}")

    transform_counter = Counter()
    total_transforms = 0
    for r in data:
        for entry in r["metadata"].get("noise_log", []):
            t = entry.get("transform", "unknown")
            transform_counter[t] += 1
            total_transforms += 1

    if transform_counter:
        print(f"\n  Noise transform types ({total_transforms} total applications):")
        print_counter(transform_counter, total_transforms)

    # ── 11. Text Length Stats ───────────────────────────────────
    section("Text Length Statistics")
    lengths = [len(r["text"]) for r in data]
    if lengths:
        lengths_sorted = sorted(lengths)
        n = len(lengths_sorted)
        print(f"  Min:    {min(lengths):>6} chars")
        print(f"  P25:    {lengths_sorted[n//4]:>6} chars")
        print(f"  Median: {lengths_sorted[n//2]:>6} chars")
        print(f"  P75:    {lengths_sorted[3*n//4]:>6} chars")
        print(f"  Max:    {max(lengths):>6} chars")
        print(f"  Mean:   {sum(lengths)/n:>6.0f} chars")

    # Per-mode text length
    for mode in sorted(mode_counter):
        mode_lengths = [len(r["text"]) for r in data if r["metadata"]["generation_mode"] == mode]
        if mode_lengths:
            ml = sorted(mode_lengths)
            mn = len(ml)
            print(f"\n  [{mode}] min={min(ml)}, median={ml[mn//2]}, max={max(ml)}, mean={sum(ml)/mn:.0f}")

    # ── 12. Entity Count Per Record ─────────────────────────────
    section("Entity Count Per Record")
    ent_counts = [len(r["entities"]) for r in data]
    ec_counter = Counter(ent_counts)
    print(f"  Min: {min(ent_counts)}, Max: {max(ent_counts)}, Mean: {sum(ent_counts)/len(ent_counts):.1f}")
    print(f"\n  Distribution:")
    for count in sorted(ec_counter):
        print(f"    {count:>3} entities: {ec_counter[count]:>3} records")

    # ── 13. Multi-turn Breakdown ────────────────────────────────
    section("Multi-turn Breakdown")
    mt_count = sum(1 for r in data if r["metadata"].get("multi_turn"))
    st_count = total_records - mt_count
    print(f"  Single-turn: {pct(st_count, total_records)}")
    print(f"  Multi-turn:  {pct(mt_count, total_records)}")

    if mt_count > 0:
        turn_counts = Counter(
            r["metadata"].get("num_turns", 0)
            for r in data if r["metadata"].get("multi_turn")
        )
        print(f"\n  Turn count distribution:")
        for tc in sorted(turn_counts):
            print(f"    {tc} turns: {turn_counts[tc]} records")

    # ── 14. Ambiguous Entity Stats ──────────────────────────────
    section("Ambiguous Entity Stats")
    ambig_count = sum(1 for r in data if r["metadata"].get("has_ambiguous_entities"))
    print(f"  Records with ambiguous entities: {pct(ambig_count, total_records)}")

    # ── 15. Patterns Used (metadata level) ──────────────────────
    section("Patterns Used (from metadata)")
    all_patterns_used = []
    records_with_patterns = 0
    for r in data:
        pats = r["metadata"].get("patterns_used", [])
        if pats:
            records_with_patterns += 1
        all_patterns_used.extend(pats)

    print(f"  Records with patterns_used: {pct(records_with_patterns, total_records)}")
    print(f"  Total pattern assignments: {len(all_patterns_used)}")

    if all_patterns_used:
        pat_prefix_counter = Counter(p.split("-")[0] for p in all_patterns_used)
        print(f"\n  Pattern prefix distribution:")
        print_counter(pat_prefix_counter, len(all_patterns_used))

    # ── 16. Span Alignment Sanity Check ─────────────────────────
    section("Span Alignment Sanity Check")
    misaligned = 0
    out_of_range = 0
    for r in data:
        text = r["text"]
        for e in r["entities"]:
            s, end = e["start"], e["end"]
            if s < 0 or end > len(text) or s >= end:
                out_of_range += 1
            elif text[s:end] != e["text"]:
                misaligned += 1

    print(f"  Total entities checked: {total_entities}")
    print(f"  Misaligned spans:       {misaligned}")
    print(f"  Out-of-range spans:     {out_of_range}")
    if misaligned == 0 and out_of_range == 0:
        print(f"  ✓ All spans correctly aligned")

    # ── 17. Unique Entity Values ────────────────────────────────
    section("Entity Value Uniqueness")
    value_type_pairs = Counter((e["type"], e["text"]) for e in all_entities)
    unique_values = len(value_type_pairs)
    repeated = sum(1 for _, c in value_type_pairs.items() if c > 1)
    print(f"  Unique (type, value) pairs: {unique_values}")
    print(f"  Repeated across records:    {repeated}")

    if repeated > 0:
        print(f"\n  Top repeated values:")
        for (etype, val), count in value_type_pairs.most_common(10):
            if count > 1:
                display = val[:40] + "..." if len(val) > 40 else val
                print(f"    {etype:<16} \"{display}\" × {count}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python analyze_output.py <output_json_file>")
        sys.exit(1)

    filepath = sys.argv[1]
    if not Path(filepath).exists():
        print(f"Error: File not found: {filepath}")
        sys.exit(1)

    data = load_data(filepath)
    analyze(data)
    print(f"\n{'='*60}")
    print(f"  Analysis complete — {len(data)} records processed")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
