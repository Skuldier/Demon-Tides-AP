"""Generate a passthrough seed.json (each randomizable item -> itself).
The game will look randomized in the save UI but actually give vanilla items.
The BepInEx log will show '[Hook] AP seed test-passthrough applied' which is
our proof the injection works."""
import json
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))

# 127 baseRewardForRandomizer=True items + 5 vendor outfits + 2 special = covers the 134
# items that have a real placement. Better safe than crash.
items = [r for r in catalog if r["baseRewardForRandomizer"]]
print(f"baseReward items: {len(items)}")

mapping = {r["internalId"]: r["internalId"] for r in items}
print(f"mapping size: {len(mapping)}")

seed = {
    "seedId": "test-passthrough-v1",
    "version": 1,
    "mapping": mapping,
}

# Write to game's BepInEx/config/DemonTidesAP/seed.json
target = Path(r"c:\Program Files (x86)\Steam\steamapps\common\Demon Tides\BepInEx\config\DemonTidesAP\seed.json")
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(seed, indent=2), encoding="utf-8")
print(f"Wrote {target}  ({target.stat().st_size:,} bytes)")
print(f"Run the game to test. Look for '[Hook] AP seed test-passthrough-v1 applied' in BepInEx/LogOutput.log.")
