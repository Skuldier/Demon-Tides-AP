"""
Classify each placement reference by field-path to separate REAL gameplay
placements from configuration/UI references. The carrier_class resolution was
unreliable (cross-bundle MonoScript path_id collisions), but field_path is
extracted directly from the carrier's own typetree and is reliable.

Categories:
  CHEST       - UnlockItem.data (in-world pickup chests)
  CHALLENGE   - completionRewardData (challenge completion rewards)
  SHOP        - completionRewards[N] (vendor shop offerings)
  STARTER     - ownedAtStart[N], standardHead/Body/Dye (InitializeSaveData)
  CONFIG      - slots[N].fallback, defaultDyeItem, dyeItem (wardrobe/UI defaults)
  PROGRESSION - goldenGears[N] (progression-tracking display lists)
  OTHER       - anything we haven't categorized yet
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
placements = json.loads((DUMPS / "placements_v2.json").read_text(encoding="utf-8"))
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))

def classify(field_path: str) -> str:
    fp = field_path
    if fp == "data" or fp == "gearItemData":
        return "CHEST"
    if fp == "completionRewardData":
        return "CHALLENGE"
    if fp.startswith("completionRewards["):
        return "SHOP"
    if fp.startswith("ownedAtStart[") or fp in ("standardHead", "standardBody", "standardDye"):
        return "STARTER"
    if fp.startswith("slots[") and fp.endswith(".fallback"):
        return "CONFIG"
    if fp in ("defaultDyeItem", "dyeItem"):
        return "CONFIG"
    if fp.startswith("goldenGears["):
        return "PROGRESSION"
    if fp == "rewardItemData":
        return "BOSS_REWARD"
    return "OTHER"

for p in placements:
    p["category"] = classify(p["field_path"])

# Counts
by_cat = Counter(p["category"] for p in placements)
print("Category counts:", by_cat)

# Coverage by category (= which target ItemData show up in which category)
cov = defaultdict(set)
for p in placements:
    cov[p["category"]].add(p["target_internalId"])
for c, s in cov.items():
    print(f"  {c}: {len(s)} distinct ItemData targeted")

# Write classified placements
OUT = DUMPS / "placements_classified.json"
OUT.write_text(json.dumps(placements, indent=2, default=str), encoding="utf-8")
print(f"Wrote {OUT}  ({OUT.stat().st_size:,} bytes)")

# Real-placement subset for Phase 3 final answer
REAL_CATS = {"CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"}
real = [p for p in placements if p["category"] in REAL_CATS]
real_guids = {p["target_internalId"] for p in real}
print(f"\nReal placements: {len(real)}")
print(f"Distinct ItemData with at least one real placement: {len(real_guids)}")

# Group by category
for cat in ["CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"]:
    items = [p for p in placements if p["category"] == cat]
    targets = {p["target_internalId"] for p in items}
    print(f"\n=== {cat}: {len(items)} placements covering {len(targets)} distinct items ===")
    # By target_class
    by_tc = Counter(p["target_class"] for p in items)
    for tc, n in by_tc.most_common():
        print(f"    target_class={tc}: {n}")
    # First few samples
    for p in items[:5]:
        print(f"    {p['bundle'][:30]:30s}  {p['target_class']:25s}  {p['target_m_Name']!r}")

# Build final phase 3 summary
lines = []
lines.append("# Demon Tides Placement Map - FINAL")
lines.append("")
lines.append("Placements categorized by serialized field name on the carrier MonoBehaviour.")
lines.append("Only `CHEST`, `CHALLENGE`, `SHOP`, and `BOSS_REWARD` are *gameplay locations*.")
lines.append("The rest are configuration/UI defaults that reference ItemData but don't grant it.")
lines.append("")
lines.append("## Placement category counts")
lines.append("")
lines.append("| Category | Placements | Distinct ItemData |")
lines.append("|---|---|---|")
for cat, n in by_cat.most_common():
    lines.append(f"| **{cat}** | {n} | {len(cov[cat])} |")
lines.append("")
lines.append("## Real gameplay locations (CHEST + CHALLENGE + SHOP + BOSS_REWARD)")
lines.append("")
lines.append(f"- Total real placements: **{len(real)}**")
lines.append(f"- Distinct ItemData with at least one real placement: **{len(real_guids)}**")
lines.append("")

# Per category breakdown by target class
for cat in ["CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"]:
    items = [p for p in placements if p["category"] == cat]
    if not items:
        continue
    targets = {p["target_internalId"] for p in items}
    by_tc = Counter(p["target_class"] for p in items)
    lines.append(f"### {cat} - {len(items)} placements, {len(targets)} distinct items")
    lines.append("")
    lines.append("| target_class | count |")
    lines.append("|---|---|")
    for tc, n in by_tc.most_common():
        lines.append(f"| {tc} | {n} |")
    lines.append("")

# CHEST details - the most important category. List each chest with its bundle.
chests = [p for p in placements if p["category"] == "CHEST"]
lines.append(f"## All 42 chests (UnlockItem.data)")
lines.append("")
lines.append("| Bundle | Target class | Target m_Name |")
lines.append("|---|---|---|")
for p in sorted(chests, key=lambda r: (r["target_class"], r["target_m_Name"])):
    lines.append(f"| `{p['bundle']}` | {p['target_class']} | `{p['target_m_Name']}` |")
lines.append("")

# SHOP details
shops = [p for p in placements if p["category"] == "SHOP"]
shop_bundles = sorted({p["bundle"] for p in shops})
lines.append(f"## Vendor shop offerings - {len(shops)} placements across {len(shop_bundles)} bundles")
lines.append("")
for b in shop_bundles:
    items = [p for p in shops if p["bundle"] == b]
    lines.append(f"### Bundle `{b}` - {len(items)} offerings")
    lines.append("")
    lines.append("| Target class | Target m_Name |")
    lines.append("|---|---|")
    for p in items:
        lines.append(f"| {p['target_class']} | `{p['target_m_Name']}` |")
    lines.append("")

# STARTER items
starters = [p for p in placements if p["category"] == "STARTER"]
lines.append(f"## Starter items (InitializeSaveData) - {len(starters)} items")
lines.append("")
lines.append("| Field | Target class | Target m_Name |")
lines.append("|---|---|---|")
for p in starters:
    lines.append(f"| `{p['field_path']}` | {p['target_class']} | `{p['target_m_Name']}` |")
lines.append("")

# CHALLENGE details
challenges = [p for p in placements if p["category"] == "CHALLENGE"]
lines.append(f"## Challenge rewards (completionRewardData) - {len(challenges)} items")
lines.append("")
lines.append("| Bundle | Target class | Target m_Name |")
lines.append("|---|---|---|")
for p in sorted(challenges, key=lambda r: r["bundle"]):
    lines.append(f"| `{p['bundle']}` | {p['target_class']} | `{p['target_m_Name']}` |")
lines.append("")

# Final coverage
lines.append("## Coverage of the 276 ItemData by real placements")
lines.append("")
real_by_class = defaultdict(set)
for p in real:
    real_by_class[p["target_class"]].add(p["target_internalId"])
total_by_class = Counter(r["class"] for r in catalog)
lines.append("| Class | With real placement | Total | % |")
lines.append("|---|---|---|---|")
for cls, total in total_by_class.most_common():
    placed = len(real_by_class.get(cls, set()))
    pct = 100*placed/total if total else 0
    lines.append(f"| {cls} | {placed} | {total} | {pct:.1f}% |")

OUT_FINAL = DUMPS / "placements_summary.md"
OUT_FINAL.write_text("\n".join(lines), encoding="utf-8")
print(f"\nWrote {OUT_FINAL}")
