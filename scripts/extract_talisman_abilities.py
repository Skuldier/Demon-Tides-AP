"""Resolve TalismanItemData.talismanData PPtr -> TalismanData asset, then walk
TalismanData's feature actions to label each talisman with its gameplay ability."""
import json
import time
from pathlib import Path
from collections import defaultdict
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
MASTER_BUNDLE = "b9f816c1937bd9f29bb909e0b19058a4.bundle"

# 6 bundles that hold TalismanData ScriptableObjects (per fid mapping from extract_logic_v2)
TALISMAN_BUNDLES = {
    "Snake":  "1614831517b3292875e20a5cf1ba4823.bundle",
    "Spin":   "efa49620ff1bdca57de05c61af1f1214.bundle",
    "Bat":    "9994ff137cbe9325ac75b6bb95fb37c5.bundle",
    "shared": "8fcf67eb0ca201bda988bf2846b55157.bundle",
    "Jump":   "49eb10097ad8a10014f02c9e05cfdaf1.bundle",
    "Attack": "61108d69cd213286023b519f1cbf3ca7.bundle",
}

# Build path_id -> talisman info for each talisman bundle
talisman_data = {}  # (bundle_name, path_id) -> {"name": ..., "category_guess": ..., "feature_classes": [...]}
for cat, bname in TALISMAN_BUNDLES.items():
    env = UnityPy.load(str(GAME_AA / bname))
    scripts = {}
    for o in env.objects:
        if o.type.name == "MonoScript":
            try:
                d = o.read_typetree()
                ns, cn = (d.get("m_Namespace") or "").strip(), (d.get("m_ClassName") or "").strip()
                scripts[o.path_id] = f"{ns}.{cn}".strip(".")
            except Exception:
                pass
    td_script_pids = {pid for pid, cls in scripts.items() if cls == "Fabraz.CharacterController.TalismanData"}
    feature_classes = {pid: cls for pid, cls in scripts.items()
                       if "Feature" in cls or "Talisman" in cls or "FeatureAction" in cls}
    # Find TalismanData objects, harvest their references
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
        if sref.get("m_FileID") == 0 and sref.get("m_PathID") in td_script_pids:
            # Walk PPtrs to feature classes within this bundle
            feature_refs = []
            def walk(t, path=""):
                if isinstance(t, dict):
                    if len(t) == 2 and "m_FileID" in t and "m_PathID" in t:
                        if t["m_FileID"] == 0 and t["m_PathID"] in feature_classes:
                            # this might be a script ref - skip those
                            return
                        # check if path_id points to a Talisman*Feature MonoBehaviour
                        return
                    for k, v in t.items():
                        if k == "m_Script":
                            continue
                        walk(v, f"{path}.{k}" if path else k)
                elif isinstance(t, list):
                    for i, v in enumerate(t):
                        walk(v, f"{path}[{i}]")
            walk(d)
            # Also collect direct references this TalismanData makes to its features
            # Find PPtrs to any same-bundle MonoBehaviour that's a Feature class
            mb_to_class = {}
            for o2 in env.objects:
                if o2.type.name != "MonoBehaviour":
                    continue
                try:
                    d2 = o2.read_typetree()
                    sref2 = d2.get("m_Script") or {}
                    if sref2.get("m_FileID") == 0:
                        cls = scripts.get(sref2.get("m_PathID"))
                        mb_to_class[o2.path_id] = cls
                except Exception:
                    pass
            feature_pids = []
            def walk2(t):
                if isinstance(t, dict):
                    if len(t) == 2 and "m_FileID" in t and "m_PathID" in t:
                        if t["m_FileID"] == 0 and t["m_PathID"] in mb_to_class:
                            cls = mb_to_class[t["m_PathID"]]
                            if cls and ("Feature" in cls or "Override" in cls):
                                feature_pids.append(cls)
                        return
                    for k, v in t.items():
                        if k == "m_Script":
                            continue
                        walk2(v)
                elif isinstance(t, list):
                    for v in t:
                        walk2(v)
            walk2(d)
            talisman_data[(bname, o.path_id)] = {
                "name": d.get("m_Name"),
                "category_hint": cat,
                "feature_classes": list(set(feature_pids)),
                "all_keys": list(d.keys()),
            }

print(f"Resolved {len(talisman_data)} TalismanData assets across {len(TALISMAN_BUNDLES)} bundles")
for k, v in list(talisman_data.items())[:10]:
    print(f"  {v['name']!r:50s}  cat={v['category_hint']:8s}  features={v['feature_classes']}")

# Now load master bundle and resolve each TalismanItemData.talismanData PPtr
master_env = UnityPy.load(str(GAME_AA / MASTER_BUNDLE))
master_asset = master_env.assets[0]
master_externals = master_asset.externals
# fid -> bundle filename
ext_fid_to_bundle = {}
all_bundles = list(GAME_AA.glob("*.bundle"))
# We have the bundle mapping from extract_logic_v2 - reuse via cab_map
cab_to_bundle = {}
for b in all_bundles:
    try:
        env = UnityPy.load(str(b))
        for c in env.cabs:
            cab_to_bundle[c.lower()] = b.name
    except Exception:
        pass
for idx, ext in enumerate(master_externals, start=1):
    cab = Path(ext.path).name.lower()
    if cab in cab_to_bundle:
        ext_fid_to_bundle[idx] = cab_to_bundle[cab]

# Now resolve each TalismanItemData
raw = json.loads((DUMPS / "itemdata_catalog.json").read_text(encoding="utf-8"))
tal_records = []
for r in raw:
    sr = tuple(r["script_ref"]) if isinstance(r["script_ref"], list) else r["script_ref"]
    # TalismanItemData script_ref from validate_catalog: (0, 5199310606215662523)
    if sr != (0, 5199310606215662523):
        continue
    # The talismanData field is on the typetree; we captured it indirectly. Let's
    # re-open the master bundle and re-read the typetree for this object.
    for obj in master_asset.get_objects():
        if obj.path_id == r["path_id"]:
            d = obj.read_typetree()
            td_ref = d.get("talismanData")
            if isinstance(td_ref, dict):
                fid = td_ref.get("m_FileID")
                pid = td_ref.get("m_PathID")
                bundle = ext_fid_to_bundle.get(fid)
                key = (bundle, pid) if bundle else None
                td_info = talisman_data.get(key) if key else None
                tal_records.append({
                    "internalId": r["internalId"],
                    "m_Name": r["m_Name"],
                    "talismanData_fid": fid,
                    "talismanData_bundle": bundle,
                    "talismanData_pid": pid,
                    "talismanData_name": td_info["name"] if td_info else None,
                    "category_hint": td_info["category_hint"] if td_info else None,
                    "features": td_info["feature_classes"] if td_info else None,
                })
            break

(DUMPS / "talisman_abilities.json").write_text(json.dumps(tal_records, indent=2, default=str), encoding="utf-8")
print(f"\nWrote {DUMPS / 'talisman_abilities.json'}")

# Summary
print(f"\nTalismanItemData with resolved abilities: {sum(1 for x in tal_records if x['talismanData_name'])}/{len(tal_records)}")
from collections import Counter
by_cat = Counter(x["category_hint"] for x in tal_records)
print(f"By category bundle: {dict(by_cat)}")
print("\nSample resolved talismans:")
for x in tal_records[:15]:
    print(f"  {x['m_Name']!r:55s}  ability={x['talismanData_name']!r:30s}  cat={x['category_hint']}  features={x['features']}")
