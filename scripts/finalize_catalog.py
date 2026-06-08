"""Produce the final, labelled ItemData catalog and a comprehensive summary."""
import json
from collections import Counter, defaultdict
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
catalog = json.loads((DUMPS / "itemdata_catalog.json").read_text(encoding="utf-8"))

# script_ref -> ("Fabraz", "ClassName") map, established by validate_catalog.py
script_class = {
    (0, -8702841884095501105): "GearItemData",
    (0, -4537331662783213596): "OutfitItemData",
    (0,  4118822247435708457): "GraffitiTagSetData",
    (0,  5199310606215662523): "TalismanItemData",
    (0,  5667326704934857198): "DyeItemData",
    (0,  7783620171503539456): "TalismanItemSlotData",
}

def truthy(v):
    if isinstance(v, bool): return v
    if isinstance(v, int): return v != 0
    return False

# Build final flat records
final = []
for r in catalog:
    sr = tuple(r["script_ref"]) if isinstance(r["script_ref"], list) else r["script_ref"]
    final.append({
        "internalId":               r["internalId"],
        "class":                    script_class.get(sr, f"UNKNOWN_{sr}"),
        "m_Name":                   r["m_Name"],
        "displayName":              r.get("name"),
        "flavor":                   r.get("flavor"),
        "locationDescription":      r.get("locationDesc"),
        "price":                    r.get("price"),
        "rarity":                   r.get("rarity"),
        "baseRewardForRandomizer":  bool(truthy(r.get("baseRewardForRandomizer"))),
        "showInput":                bool(truthy(r.get("showInput"))),
        "hasTalismanData":          r.get("has_talismanData", False),
        "bundle":                   r["bundle"],
        "path_id":                  r["path_id"],
    })

# Sort: class, then m_Name
final.sort(key=lambda r: (r["class"], r["m_Name"] or ""))

# Write final catalog
out_json = DUMPS / "itemdata_catalog_final.json"
out_json.write_text(json.dumps(final, indent=2), encoding="utf-8")
print(f"Wrote {out_json}  ({out_json.stat().st_size:,} bytes)")

# Write summary
lines = []
lines.append(f"# Demon Tides ItemData Catalog")
lines.append("")
lines.append(f"Source bundle: `{catalog[0]['bundle']}`")
lines.append(f"Total ItemData records: **{len(final)}**")
lines.append("")
lines.append("## Counts by C# class")
lines.append("")
by_class = defaultdict(list)
for r in final:
    by_class[r["class"]].append(r)
for cls in sorted(by_class, key=lambda c: -len(by_class[c])):
    rs = by_class[cls]
    br = sum(1 for r in rs if r["baseRewardForRandomizer"])
    lines.append(f"- **{cls}**: {len(rs)} total, {br} with `baseRewardForRandomizer=True`")
lines.append("")
br_total = sum(1 for r in final if r["baseRewardForRandomizer"])
lines.append(f"**Total `baseRewardForRandomizer=True`: {br_total}**")
lines.append("")
lines.append("## Per-class detail")
for cls, rs in sorted(by_class.items(), key=lambda kv: -len(kv[1])):
    lines.append("")
    lines.append(f"### {cls} ({len(rs)})")
    lines.append("")
    lines.append("| m_Name | displayName | baseRewardForRandomizer | rarity | price | internalId |")
    lines.append("|---|---|---|---|---|---|")
    for r in rs:
        lines.append(f"| `{r['m_Name']}` | {r['displayName'] or ''} | {r['baseRewardForRandomizer']} | {r['rarity'] or ''} | {r['price'] or ''} | `{r['internalId']}` |")

out_md = DUMPS / "itemdata_summary.md"
out_md.write_text("\n".join(lines), encoding="utf-8")
print(f"Wrote {out_md}  ({out_md.stat().st_size:,} bytes)")

# Quick view
print()
print("Counts by class:")
for cls in sorted(by_class, key=lambda c: -len(by_class[c])):
    rs = by_class[cls]
    br = sum(1 for r in rs if r["baseRewardForRandomizer"])
    print(f"  {cls:25s}  total={len(rs):4d}  basereward={br:4d}")
print(f"\nTotal records              : {len(final)}")
print(f"Total baseRewardForRandomizer: {br_total}")

# Cross-check: in Player.log we saw randomizer "Distributing talisman slots! Base Items Count: 201"
# Our 127 baseRewards is smaller than 201 → so the pool fills from MORE than just the
# baseRewardForRandomizer items. Likely: ALL non-starter items go into the pool, and
# baseRewardForRandomizer is a *minimum guarantee* flag.
