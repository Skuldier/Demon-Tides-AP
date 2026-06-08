"""Build a 246-entry passthrough seed from the vanilla dump, and report what's
in the actual randomizer pool vs our Phase 2 catalog."""
import json
from collections import Counter
from pathlib import Path

DUMP_PATH = Path(r"c:\Program Files (x86)\Steam\steamapps\common\Demon Tides\BepInEx\config\DemonTidesAP\vanilla_dump.json")
SEED_PATH = Path(r"c:\Program Files (x86)\Steam\steamapps\common\Demon Tides\BepInEx\config\DemonTidesAP\seed.json")
CATALOG = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1\itemdata_catalog_final.json")

dump = json.loads(DUMP_PATH.read_text(encoding="utf-8"))
vanilla_map = dump["mapping"]
print(f"vanilla dump: {len(vanilla_map)} entries")

# Build passthrough seed using the EXACT location GUIDs from vanilla
mapping = {k: k for k in vanilla_map.keys()}
seed = {
    "seedId": "test-passthrough-246",
    "version": 1,
    "mapping": mapping,
}
SEED_PATH.write_text(json.dumps(seed, indent=2), encoding="utf-8")
print(f"Wrote strict passthrough seed: {SEED_PATH} ({SEED_PATH.stat().st_size:,} bytes)")

# Analyze: what's in the 246 location pool?
catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
by_id = {r["internalId"]: r for r in catalog}

# Location set (keys)
loc_guids = set(vanilla_map.keys())
# Item set (values)
item_guids = set(vanilla_map.values())

print(f"\n--- Location pool (246 keys) ---")
print(f"Unique locations: {len(loc_guids)}")
loc_in_catalog = [by_id[g] for g in loc_guids if g in by_id]
loc_missing = [g for g in loc_guids if g not in by_id]
print(f"In our 276-catalog: {len(loc_in_catalog)}")
print(f"Not in catalog (?): {len(loc_missing)}")

print("\nLocation class breakdown:")
for c, n in Counter(r["class"] for r in loc_in_catalog).most_common():
    print(f"  {c}: {n}")

print("\nLocation baseReward breakdown:")
base_t = sum(1 for r in loc_in_catalog if r["baseRewardForRandomizer"])
base_f = sum(1 for r in loc_in_catalog if not r["baseRewardForRandomizer"])
print(f"  baseRewardForRandomizer=True : {base_t}")
print(f"  baseRewardForRandomizer=False: {base_f}")

print(f"\n--- Item pool (246 values) ---")
print(f"Unique items: {len(item_guids)}")
print(f"Locations same as items? {loc_guids == item_guids}")

# Difference (just in case): items in location pool but not item pool
only_loc = loc_guids - item_guids
only_item = item_guids - loc_guids
print(f"  only in locations: {len(only_loc)}")
print(f"  only in items: {len(only_item)}")

# 30 not in vanilla pool — what are they?
catalog_guids = set(by_id.keys())
not_in_pool = catalog_guids - loc_guids
print(f"\nItems in our 276-catalog NOT in vanilla pool ({len(not_in_pool)}):")
for r in sorted([by_id[g] for g in not_in_pool], key=lambda r: (r["class"], r["m_Name"])):
    print(f"  {r['class']:25s}  baseR={r['baseRewardForRandomizer']:1}  {r['m_Name']!r}")
