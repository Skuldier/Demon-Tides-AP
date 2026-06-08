"""Label each placement-holding bundle by reading the AssetBundle object's
m_Container (which lists every asset path packaged in that bundle).
"""
import json
import time
from collections import defaultdict
from pathlib import Path

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
placements = json.loads((DUMPS / "placements_classified.json").read_text(encoding="utf-8"))

REAL = {"CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"}
real_bundles = sorted({p["bundle"] for p in placements if p["category"] in REAL})
print(f"real-placement bundles: {len(real_bundles)}")

t0 = time.time()
bundle_assets = {}
for i, bname in enumerate(real_bundles):
    bpath = GAME_AA / bname
    try:
        env = UnityPy.load(str(bpath))
    except Exception as e:
        bundle_assets[bname] = {"error": repr(e)}
        continue
    info = {"asset_paths": [], "asset_bundle_name": None, "container_keys": [], "scene_objects": []}
    for obj in env.objects:
        tname = obj.type.name
        if tname == "AssetBundle":
            try:
                tree = obj.read_typetree()
                info["asset_bundle_name"] = tree.get("m_AssetBundleName")
                container = tree.get("m_Container") or []
                # m_Container is a list of [key, AssetInfo]; keys are asset paths
                for entry in container:
                    if isinstance(entry, (list, tuple)) and entry:
                        info["container_keys"].append(entry[0])
                    elif isinstance(entry, dict):
                        info["container_keys"].append(entry.get("first") or entry.get("Key") or entry.get("first_0"))
            except Exception as e:
                info["abundle_err"] = repr(e)
        elif tname == "Scene":
            try:
                tree = obj.read_typetree()
                info["scene_objects"].append(tree.get("m_Name"))
            except Exception:
                pass
    bundle_assets[bname] = info

elapsed = time.time() - t0
print(f"scanned {len(real_bundles)} bundles in {elapsed:.1f}s")

# Derive label per bundle: prefer Level_* path; else top-level container key
def label_for(info):
    keys = info.get("container_keys", [])
    if not keys:
        return None
    # Best: any key with /Level_* (= a level scene/prefab)
    for k in keys:
        if isinstance(k, str) and "/Level_" in k:
            return k
    for k in keys:
        if isinstance(k, str) and "/Scenes/" in k:
            return k
    # Otherwise the first key (probably a single-prefab bundle)
    return keys[0] if isinstance(keys[0], str) else None

# Build placement-region table
placement_levels = []
for p in placements:
    if p["category"] not in REAL:
        continue
    info = bundle_assets.get(p["bundle"], {})
    label = label_for(info)
    # Derive region from label
    region = None
    if label:
        if "/Ruins" in label or "Level_Ruins_" in label:
            region = "Lokitana"  # Ruins / Turf 1
        elif "/Frigid" in label or "Level_Frigid_" in label:
            region = "Shiverbeaks"  # Frigid Peaks / Turf 2
        elif "/Golden" in label or "Level_Golden_" in label:
            region = "Thuintir"  # Golden / Turf 3
        elif "Hub" in label:
            region = "Hub"
    placement_levels.append({
        **p,
        "bundle_label": label,
        "region": region,
    })

# Save
(DUMPS / "bundle_labels_v2.json").write_text(json.dumps(bundle_assets, indent=2, default=str), encoding="utf-8")
(DUMPS / "placements_with_levels.json").write_text(json.dumps(placement_levels, indent=2, default=str), encoding="utf-8")

# Summarize
from collections import Counter
labelled_count = sum(1 for x in placement_levels if x["bundle_label"])
print(f"placements with derived label: {labelled_count}/{len(placement_levels)}")

print("\nUnique bundle labels (first 50):")
for label in sorted({x["bundle_label"] for x in placement_levels if x["bundle_label"]})[:50]:
    print(f"  {label}")

print("\nPlacements per region:")
region_counts = Counter(x["region"] for x in placement_levels)
for r, n in region_counts.most_common():
    print(f"  {r}: {n}")

print("\nPlacements per bundle_label:")
label_counts = Counter(x["bundle_label"] for x in placement_levels)
for label, n in label_counts.most_common(40):
    print(f"  {n:3d}  {label}")
