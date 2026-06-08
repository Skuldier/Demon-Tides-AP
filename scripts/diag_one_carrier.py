"""Inspect what field_path inside a 'weird' carrier holds the master-bundle PPtr."""
import json
from pathlib import Path
from collections import Counter

p = json.loads(Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1\placements_v2.json").read_text(encoding="utf-8"))

# Group placements by (carrier_class) and show their field_paths
from collections import defaultdict
by_carrier = defaultdict(list)
for r in p:
    by_carrier[r["carrier_class"]].append(r)

# Take a few interesting ones
interesting = [
    "Fabraz.UnlockItem",
    "Fabraz.DroneObstacleCourse",
    "Fabraz.SaveData.InitializeSaveData",
    "Fabraz.UI.ShopMenuTalismans",
    "Fabraz.UI.ShopMenuCosmetics",
    "Fabraz.Clothing.Wardrobe",
    "DyeWardrobe",
    "Cinemachine.CinemachineTransposer",
    "UnityEngine.UI.ScrollRect",
    "Fabraz.DEV_SoloIslandScene",
    "Fabraz.BossFightController",
    "Fabraz.MultiItemStateChecker",
]
for c in interesting:
    rs = by_carrier.get(c, [])
    print(f"\n=== {c!r}: {len(rs)} placements ===")
    # field path distribution
    fp_counts = Counter(r["field_path"] for r in rs)
    for fp, n in fp_counts.most_common(8):
        print(f"  {n:4d}  {fp}")
    # sample first 3 with full info
    print("  sample records:")
    for r in rs[:3]:
        print(f"    bundle={r['bundle']}  target={r['target_class']} {r['target_m_Name']!r}  field={r['field_path']}")
