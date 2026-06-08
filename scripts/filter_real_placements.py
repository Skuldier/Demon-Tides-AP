"""
Filter placements.json down to *real* cross-bundle references.

A genuine reference to a ScriptableObject in the master ItemData bundle must use
m_FileID > 0 (external reference). m_FileID == 0 means "object in this same bundle"
- which only happens for the master bundle itself (already excluded), or for
PathID coincidences.
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
SRC = DUMPS / "placements_with_classes.json"
OUT = DUMPS / "placements_real.json"
OUT_SUMMARY = DUMPS / "placements_summary.md"

placements = json.loads(SRC.read_text(encoding="utf-8"))
print(f"raw placement refs: {len(placements)}")

# m_FileID distribution overall
file_id_dist = Counter(p["m_FileID"] for p in placements)
print(f"m_FileID distribution: {file_id_dist.most_common(10)}")

# m_FileID distribution per carrier_class (to confirm: real reward components have
# m_FileID > 0; false positives have m_FileID == 0)
by_cls_fid = defaultdict(Counter)
for p in placements:
    by_cls_fid[p["carrier_class"]][p["m_FileID"]] += 1
print("\nSample (top 10 by total): carrier_class -> {m_FileID: count}")
for cls, _ in Counter({k: sum(v.values()) for k, v in by_cls_fid.items()}).most_common(10):
    print(f"  {cls!r}: {dict(by_cls_fid[cls])}")

real = [p for p in placements if p["m_FileID"] > 0]
print(f"\nReal cross-bundle refs (m_FileID > 0): {len(real)}")

OUT.write_text(json.dumps(real, indent=2, default=str), encoding="utf-8")
print(f"Wrote {OUT}  ({OUT.stat().st_size:,} bytes)")

# Rewrite summary based on real placements only
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))
placed_guids = {p["target_internalId"] for p in real}

lines = []
lines.append("# Demon Tides Placement Map (real cross-bundle references only)")
lines.append("")
lines.append(f"- Total ItemData: {len(catalog)}")
lines.append(f"- Raw placement refs: {len(placements)}")
lines.append(f"- **Real placement refs (m_FileID > 0): {len(real)}**")
lines.append(f"- ItemData with at least one real placement: {len(placed_guids)}")
lines.append(f"- ItemData with NO real placement (filler/vendor/starter/code-only): {len(catalog) - len(placed_guids)}")
lines.append("")

by_carrier = Counter(p.get("carrier_class") or "UNRESOLVED" for p in real)
lines.append("## Placements per carrier component type (real refs only)")
lines.append("")
lines.append("| Carrier class | Count |")
lines.append("|---|---|")
for cls, n in by_carrier.most_common():
    lines.append(f"| `{cls}` | {n} |")
lines.append("")

cross = defaultdict(Counter)
for p in real:
    cross[p.get("carrier_class") or "UNRESOLVED"][p["target_class"]] += 1
target_classes = sorted({p["target_class"] for p in real})
lines.append("## Carrier x target class matrix")
lines.append("")
lines.append("| Carrier | " + " | ".join(target_classes) + " | total |")
lines.append("|" + ("---|" * (len(target_classes) + 2)))
for cls, _ in by_carrier.most_common():
    row = [f"`{cls}`"]
    total = 0
    for tc in target_classes:
        v = cross[cls].get(tc, 0)
        total += v
        row.append(str(v) if v else "")
    row.append(f"**{total}**")
    lines.append("| " + " | ".join(row) + " |")
lines.append("")

placed_by_class = defaultdict(int)
for r in catalog:
    if r["internalId"] in placed_guids:
        placed_by_class[r["class"]] += 1
total_by_class = Counter(r["class"] for r in catalog)
lines.append("## Coverage by target ItemData class (real refs)")
lines.append("")
lines.append("| Class | Placed | Total | % |")
lines.append("|---|---|---|---|")
for cls, total in total_by_class.most_common():
    placed = placed_by_class.get(cls, 0)
    pct = 100*placed/total if total else 0
    lines.append(f"| {cls} | {placed} | {total} | {pct:.1f}% |")
lines.append("")

# How many DISTINCT (carrier, GameObject) placements per class? This is what counts
# as actual "checks". Dedup by (bundle, carrier_path_id) to count unique objects
# in the world.
unique_objs = set((p["bundle"], p["carrier_path_id"]) for p in real)
lines.append(f"## Distinct in-world objects holding any ItemData ref: {len(unique_objs)}")
lines.append("")

# Bundles with at least one real placement (= scene/level bundles)
real_bundles = Counter(p["bundle"] for p in real)
lines.append(f"## Bundles containing real placements: {len(real_bundles)}")
lines.append("")
lines.append("Top 30 by placement count:")
lines.append("")
lines.append("| Bundle | Real placements |")
lines.append("|---|---|")
for b, n in real_bundles.most_common(30):
    lines.append(f"| `{b}` | {n} |")

OUT_SUMMARY.write_text("\n".join(lines), encoding="utf-8")
print(f"Wrote {OUT_SUMMARY}")

# Missing list (also recompute)
missing = [r for r in catalog if r["internalId"] not in placed_guids]
(DUMPS / "placements_missing.txt").write_text(
    "\n".join(f"{r['class']:25s}  {r['internalId']}  {r['m_Name']}"
             for r in sorted(missing, key=lambda r: (r["class"], r["m_Name"]))),
    encoding="utf-8")
print(f"missing items: {len(missing)}")
