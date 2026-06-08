"""Extract MintLevelData + GearData + ItemCategory + OutfitItemType from the
master bundle - these encode the gear thresholds, level progressions, and
talisman category info."""
import json
from pathlib import Path
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")

# Reuse the master_bundle_index from extract_logic_v2 if available
MASTER = "b9f816c1937bd9f29bb909e0b19058a4.bundle"
env = UnityPy.load(str(GAME_AA / MASTER))

# Build script_id -> class name
scripts = {}
for o in env.objects:
    if o.type.name == "MonoScript":
        try:
            d = o.read_typetree()
            ns = (d.get("m_Namespace") or "").strip()
            cn = (d.get("m_ClassName") or "").strip()
            scripts[o.path_id] = f"{ns}.{cn}".strip(".")
        except Exception:
            pass

INTERESTING_CLASSES = {
    "Fabraz.MintLevelData",
    "Fabraz.GearData",
    "Fabraz.ItemCategory",
    "Fabraz.Clothing.OutfitItemType",
    "Fabraz.Clothing.WardrobeCollection",
}

results = {cls: [] for cls in INTERESTING_CLASSES}
for o in env.objects:
    if o.type.name != "MonoBehaviour":
        continue
    try:
        d = o.read_typetree()
    except Exception:
        continue
    if not isinstance(d, dict):
        continue
    sref = d.get("m_Script") or {}
    cls = scripts.get(sref.get("m_PathID"))
    if cls in INTERESTING_CLASSES:
        results[cls].append({"path_id": o.path_id, "tree": d})

# Print and dump each
for cls in INTERESTING_CLASSES:
    items = results[cls]
    print(f"\n=== {cls}: {len(items)} ===")
    if items:
        # Show keys of first item
        keys = list(items[0]["tree"].keys())
        print(f"  keys: {keys}")
        # Show ALL of the small ones
        if len(items) <= 20:
            for it in items:
                tree = it["tree"]
                short = {k: v for k, v in tree.items() if k not in ("m_GameObject", "m_Script", "m_Enabled", "createdAtTicks", "internalId")}
                name = tree.get("m_Name")
                print(f"  {name!r:50s}")
                for k, v in short.items():
                    if k == "m_Name":
                        continue
                    s = str(v)
                    if len(s) < 200:
                        print(f"      {k}: {s}")
                    else:
                        print(f"      {k}: ({type(v).__name__}, len={len(v) if hasattr(v, '__len__') else '?'})")

# Save the lot
out = {cls: [{"path_id": it["path_id"], "tree": it["tree"]} for it in items] for cls, items in results.items()}
(DUMPS / "gear_thresholds_raw.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
print(f"\nWrote {DUMPS / 'gear_thresholds_raw.json'}")
