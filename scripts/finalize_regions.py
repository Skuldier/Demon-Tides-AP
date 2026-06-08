"""Build the final region-tagged placement list. Reads bundle_labels_v2.json
+ placements_classified.json and derives a region for every placement."""
import json
import re
from collections import defaultdict, Counter
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
bundle_assets = json.loads((DUMPS / "bundle_labels_v2.json").read_text(encoding="utf-8"))
placements = json.loads((DUMPS / "placements_classified.json").read_text(encoding="utf-8"))

REAL = {"CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"}

REGION_MAP = [
    # (substring tests, region)
    (("/Ruins/", "Level_Ruins_", "Narrative_Ruins_", "Micro_Ruins_"),     "Lokitana"),
    (("/Frigid", "Level_Frigid_", "Narrative_Frigid_", "Micro_Frigid_"),  "Shiverbeaks"),
    (("/Golden",  "Level_Golden_",  "Narrative_Golden_", "Micro_Golden_"), "Thuintir"),
    (("RagnarCastle", "Level_Special_"),                                  "Special"),
    (("Floating Fashionista", "FF Floating", "FloatingFashionista"),      "Vendor"),
    (("Shop/", "/Shop "),                                                 "Vendor"),
    (("Cutscene", "/Cutscenes/"),                                         "Cutscene"),
    (("AutoGraphics",),                                                   "System"),
    (("/UI/",),                                                           "UI"),
    (("/Interactables/Interactions/Menus/",),                             "UI"),
    (("/DEV/", "DEV_",),                                                  "Dev"),
    (("/World.unity",),                                                   "WorldMap"),
]

# Level-name extractor: pull out e.g. "Ruins_4_Windmills" from full path
LEVEL_RE = re.compile(r"(Level|Narrative|Micro)_(Ruins|Frigid|Golden|Special)_(\w+)")


def label_for(keys):
    if not keys:
        return None
    for k in keys:
        if isinstance(k, str) and "/Level_" in k:
            return k
    for k in keys:
        if isinstance(k, str) and "/Scenes/" in k:
            return k
    for k in keys:
        if isinstance(k, str) and ".prefab" in k:
            return k
    return keys[0] if isinstance(keys[0], str) else None


def region_of(label):
    if not label:
        return None
    for substrs, region in REGION_MAP:
        for s in substrs:
            if s in label:
                return region
    return None


def level_of(label):
    if not label:
        return None
    m = LEVEL_RE.search(label)
    if m:
        kind, region_key, rest = m.group(1), m.group(2), m.group(3)
        return f"{kind}_{region_key}_{rest}"
    return None


# Tag every placement
real_placements = [p for p in placements if p["category"] in REAL]
out = []
for p in real_placements:
    info = bundle_assets.get(p["bundle"], {})
    label = label_for(info.get("container_keys", []))
    region = region_of(label)
    level = level_of(label)
    out.append({
        **p,
        "bundle_label": label,
        "region": region,
        "level": level,
    })

# Stats
region_counts = Counter(x["region"] for x in out)
level_counts = Counter(x["level"] for x in out if x["level"])
unlabeled = [x for x in out if not x["region"]]

# Write structured output
OUT = DUMPS / "locations.json"
OUT.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
print(f"Wrote {OUT}  ({OUT.stat().st_size:,} bytes)")

# Build a region/level table
table = defaultdict(lambda: defaultdict(list))
for x in out:
    r = x["region"] or "UNKNOWN"
    lv = x["level"] or x["bundle_label"] or "?"
    table[r][lv].append(x)

# Write a markdown summary
lines = []
lines.append("# Demon Tides locations - region-tagged")
lines.append("")
lines.append(f"Total real placements: {len(out)}")
lines.append(f"Placements by region:")
lines.append("")
lines.append("| Region | Placements | Distinct levels |")
lines.append("|---|---|---|")
for r, n in region_counts.most_common():
    levels_in_region = {x["level"] or x["bundle_label"] for x in out if x["region"] == r}
    lines.append(f"| **{r or 'UNKNOWN'}** | {n} | {len(levels_in_region)} |")
lines.append("")

# Per region, list levels and their item count
for region_name in ("Lokitana", "Shiverbeaks", "Thuintir", "Special", "Vendor", "Cutscene", "UI", "System", "Dev", "WorldMap", None):
    if region_name not in table:
        continue
    sub = table[region_name]
    if not sub:
        continue
    lines.append(f"## {region_name or 'UNKNOWN'}")
    lines.append("")
    for level, items in sorted(sub.items()):
        lines.append(f"### {level} - {len(items)} placement(s)")
        lines.append("")
        lines.append("| Category | Target class | Target m_Name | Field |")
        lines.append("|---|---|---|---|")
        for x in items:
            lines.append(f"| {x['category']} | {x['target_class']} | `{x['target_m_Name']}` | `{x['field_path']}` |")
        lines.append("")

(DUMPS / "locations_summary.md").write_text("\n".join(lines), encoding="utf-8")
print(f"Wrote {DUMPS / 'locations_summary.md'}")

print(f"\nPlacements by region:")
for r, n in region_counts.most_common():
    print(f"  {r}: {n}")
print(f"\nDistinct levels found: {len(level_counts)}")
print(f"Unlabeled placements: {len(unlabeled)}")
if unlabeled:
    print("First 5 unlabeled bundle labels:")
    for x in unlabeled[:5]:
        print(f"  {x['bundle']}  label={x['bundle_label']}")
