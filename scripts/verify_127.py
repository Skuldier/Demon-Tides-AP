"""Verify: do the 127 baseRewardForRandomizer items map exactly to the 126
items that have a real placement? Where's the off-by-one?"""
import json
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))
placements = json.loads((DUMPS / "placements_classified.json").read_text(encoding="utf-8"))

REAL = {"CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"}
real_guids = {p["target_internalId"] for p in placements if p["category"] in REAL}
base_guids = {r["internalId"] for r in catalog if r["baseRewardForRandomizer"]}

print(f"real-placement items   : {len(real_guids)}")
print(f"baseReward items       : {len(base_guids)}")
print(f"intersection           : {len(real_guids & base_guids)}")
print(f"in real but NOT baseReward : {len(real_guids - base_guids)}")
print(f"in baseReward but NOT real : {len(base_guids - real_guids)}")

print("\nIn real-placement but NOT baseReward:")
for g in real_guids - base_guids:
    r = next(x for x in catalog if x["internalId"] == g)
    cats = sorted({p["category"] for p in placements if p["target_internalId"] == g and p["category"] in REAL})
    print(f"  {r['class']:25s}  {r['m_Name']!r:50s}  categories={cats}")

print("\nIn baseReward but NOT real-placement:")
for g in base_guids - real_guids:
    r = next(x for x in catalog if x["internalId"] == g)
    refs = [p for p in placements if p["target_internalId"] == g]
    cats = sorted({p["category"] for p in refs})
    print(f"  {r['class']:25s}  {r['m_Name']!r:50s}  refs={len(refs)} categories={cats}")
