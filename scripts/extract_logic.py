"""Pull logic / gating data from the catalog:
  - Resolve ItemData.associatedTheme -> WorldTheme name (canonical region per item)
  - Resolve TalismanItemData.ShopProgressionEvent -> GameProgressionEvent name
  - Enumerate all WorldTheme assets
  - Enumerate all GameProgressionEvent assets
  - Look for any other gating fields by typetree-scan
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
MASTER_BUNDLE = "b9f816c1937bd9f29bb909e0b19058a4.bundle"
MASTER_CAB = "CAB-9a7476970aac865f598c0c617ea6bf88"

# Step 1: walk the master bundle, harvest every ScriptableObject's typetree.
# Each MonoBehaviour has m_Script PPtr; we already have the script_ref -> class
# mapping but it's bundle-local. Re-derive per master bundle.
env = UnityPy.load(str(GAME_AA / MASTER_BUNDLE))

# Build local: (file_id, path_id) -> class name, from MonoScripts visible from
# the master bundle (in-bundle + via externals).
asset = env.assets[0]
script_class = {}
# In-bundle MonoScripts (m_FileID == 0)
for obj in asset.get_objects():
    if obj.type.name == "MonoScript":
        try:
            d = obj.read_typetree()
            ns = (d.get("m_Namespace") or "").strip()
            cn = (d.get("m_ClassName") or "").strip()
            cls = f"{ns}.{cn}".strip(".")
            script_class[(0, obj.path_id)] = cls
        except Exception:
            pass

# Externals: for each external dep, load the bundle and find its MonoScripts.
# That's expensive but only for assets the master bundle externally references.
externals = asset.externals
print(f"Master bundle externals: {len(externals)}")
ext_envs = []
ext_classes = {}
# Map cab basename -> bundle filename
all_bundles = list(GAME_AA.glob("*.bundle"))
import time
t0 = time.time()
for idx, ext in enumerate(externals, start=1):
    cab_name = Path(ext.path).name  # e.g., 'CAB-xxxx'
    # Find a bundle that contains this CAB
    target_bundle = None
    for b in all_bundles:
        try:
            e2 = UnityPy.load(str(b))
            if any(cab_name.lower() in c.lower() for c in e2.cabs):
                target_bundle = b
                break
        except Exception:
            continue
    if target_bundle is None:
        continue
    # Harvest MonoScripts from that bundle
    try:
        e2 = UnityPy.load(str(target_bundle))
        for o in e2.objects:
            if o.type.name == "MonoScript":
                try:
                    d = o.read_typetree()
                    ns = (d.get("m_Namespace") or "").strip()
                    cn = (d.get("m_ClassName") or "").strip()
                    cls = f"{ns}.{cn}".strip(".")
                    ext_classes[(idx, o.path_id)] = cls
                except Exception:
                    pass
    except Exception:
        continue

elapsed = time.time() - t0
print(f"Resolved {len(ext_classes)} external MonoScripts in {elapsed:.1f}s")
script_class.update(ext_classes)

# Step 2: now walk master bundle ScriptableObjects, group by class
print()
print("Master bundle ScriptableObject contents (by class):")
by_class = defaultdict(list)
for obj in asset.get_objects():
    if obj.type.name != "MonoBehaviour":
        continue
    try:
        tree = obj.read_typetree()
    except Exception:
        continue
    if not isinstance(tree, dict):
        continue
    sref = tree.get("m_Script")
    if not isinstance(sref, dict):
        continue
    cls = script_class.get((sref.get("m_FileID"), sref.get("m_PathID")), "UNKNOWN")
    by_class[cls].append((obj.path_id, tree))

for cls, items in sorted(by_class.items(), key=lambda kv: -len(kv[1])):
    print(f"  {cls:50s} {len(items):4d}")

# Step 3: focus on the classes we care about
def name_of(tree):
    return tree.get("m_Name") or tree.get("nameContent") or ""

# WorldTheme
print("\n=== WorldTheme assets ===")
for pid, tree in by_class.get("Fabraz.WorldTheme", []):
    print(f"  path_id={pid:25d}  m_Name={tree.get('m_Name')!r}  themeName={tree.get('themeName')!r}")
# fall back: check for "Lokitana" / "Shiverbeaks" / "Thuintir" matches in any class
print()
for cls, items in by_class.items():
    for pid, tree in items:
        n = name_of(tree)
        if n in ("Lokitana", "Shiverbeaks", "Thuintir") or "Lokitana" in str(tree) or "Shiverbeaks" in str(tree):
            print(f"  {cls}: pid={pid} name={n!r}")
            break

# GameProgressionEvent
print("\n=== GameProgressionEvent assets ===")
pevents = by_class.get("Fabraz.GameProgressionEvent", [])
print(f"  total: {len(pevents)}")
for pid, tree in pevents[:30]:
    print(f"    pid={pid:25d}  m_Name={tree.get('m_Name')!r}")

# Step 4: build path_id -> (class, name) for everything in master bundle
pid_to_info = {}
for cls, items in by_class.items():
    for pid, tree in items:
        pid_to_info[pid] = {"class": cls, "name": name_of(tree)}

(DUMPS / "master_bundle_index.json").write_text(json.dumps(pid_to_info, indent=2), encoding="utf-8")
print(f"\nWrote {DUMPS / 'master_bundle_index.json'}")

# Step 5: now resolve associatedTheme and ShopProgressionEvent for each ItemData
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))
# We need the original raw catalog for the PPtr fields. The "final" catalog already
# dropped those - re-read from itemdata_catalog.json (the raw scan output).
raw = json.loads((DUMPS / "itemdata_catalog.json").read_text(encoding="utf-8"))
raw_by_id = {r["internalId"]: r for r in raw}

resolved = []
for r in catalog:
    raw_r = raw_by_id.get(r["internalId"], {})
    theme_ref = raw_r.get("associatedTheme")
    theme_pid = theme_ref.get("m_PathID") if isinstance(theme_ref, dict) else None
    shop_ref = raw_r.get("shopProgressionEvent")
    shop_pid = shop_ref.get("m_PathID") if isinstance(shop_ref, dict) else None
    theme_info = pid_to_info.get(theme_pid) if theme_pid else None
    shop_info = pid_to_info.get(shop_pid) if shop_pid else None
    resolved.append({
        **r,
        "associatedTheme_pid": theme_pid,
        "associatedTheme": theme_info,
        "shopProgressionEvent_pid": shop_pid,
        "shopProgressionEvent": shop_info,
    })

(DUMPS / "items_with_logic.json").write_text(json.dumps(resolved, indent=2), encoding="utf-8")
print(f"Wrote {DUMPS / 'items_with_logic.json'}")

# Summarize: items by associatedTheme
print("\nItem distribution by associatedTheme:")
theme_counts = Counter()
for r in resolved:
    t = (r["associatedTheme"] or {}).get("name") or "(none)"
    theme_counts[t] += 1
for t, n in theme_counts.most_common():
    print(f"  {t}: {n}")

# Summarize: talismans by ShopProgressionEvent
print("\nTalismans by ShopProgressionEvent:")
spe_counts = Counter()
for r in resolved:
    if r["class"] != "TalismanItemData":
        continue
    spe = (r["shopProgressionEvent"] or {}).get("name") or "(none)"
    spe_counts[spe] += 1
for spe, n in spe_counts.most_common(30):
    print(f"  {spe}: {n}")
