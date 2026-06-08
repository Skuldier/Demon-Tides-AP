"""Resolve associatedTheme / ShopProgressionEvent PPtrs by also indexing the
ScriptableObjects in the master bundle's 10 external bundles."""
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
MASTER_BUNDLE = "b9f816c1937bd9f29bb909e0b19058a4.bundle"


def cab_to_bundle_map():
    """Scan every bundle once, build: CAB-basename (lowercase) -> bundle filename."""
    cab_map = {}
    for b in GAME_AA.glob("*.bundle"):
        try:
            env = UnityPy.load(str(b))
        except Exception:
            continue
        for c in env.cabs:
            # cab key is "cab-xxxx" or "CAB-xxxx" (lowercase variants)
            cab_map[c.lower()] = b.name
    return cab_map


def index_bundle(bpath):
    """Return:
        scripts:    {(fid=0, path_id): "Namespace.ClassName"}
        scriptable: {path_id: {"class": str, "name": str, "tree": dict}}
    """
    env = UnityPy.load(str(bpath))
    scripts = {}
    scriptable = {}
    for asset in env.assets:
        for obj in asset.get_objects():
            try:
                if obj.type.name == "MonoScript":
                    d = obj.read_typetree()
                    ns = (d.get("m_Namespace") or "").strip()
                    cn = (d.get("m_ClassName") or "").strip()
                    cls = f"{ns}.{cn}".strip(".")
                    scripts[obj.path_id] = cls
                elif obj.type.name == "MonoBehaviour":
                    d = obj.read_typetree()
                    if isinstance(d, dict):
                        scriptable[obj.path_id] = {
                            "tree": d,
                            "name": d.get("m_Name") or d.get("themeName") or "",
                        }
            except Exception:
                pass
    return scripts, scriptable, env


def main():
    print("Building CAB -> bundle map (one pass)...")
    t0 = time.time()
    cab_map = cab_to_bundle_map()
    print(f"  done in {time.time() - t0:.1f}s, {len(cab_map)} cabs indexed")

    # Load master bundle, get its 10 externals
    master_path = GAME_AA / MASTER_BUNDLE
    print(f"\nLoading master bundle: {MASTER_BUNDLE}")
    master_scripts, master_scriptable, master_env = index_bundle(master_path)
    print(f"  in-bundle: {len(master_scripts)} MonoScripts, {len(master_scriptable)} ScriptableObjects")

    asset = master_env.assets[0]
    externals = asset.externals
    print(f"  externals: {len(externals)}")

    # For each external, find the actual bundle and index it
    fid_to_scripts = {0: master_scripts}
    fid_to_scriptable = {0: master_scriptable}
    fid_to_bundle_name = {0: MASTER_BUNDLE}
    for idx, ext in enumerate(externals, start=1):
        cab_name = Path(ext.path).name.lower()
        bundle_name = cab_map.get(cab_name)
        if not bundle_name:
            print(f"  [{idx}] {cab_name} -> NOT FOUND")
            continue
        print(f"  [{idx}] {cab_name} -> {bundle_name}")
        ext_scripts, ext_scriptable, _ = index_bundle(GAME_AA / bundle_name)
        fid_to_scripts[idx] = ext_scripts
        fid_to_scriptable[idx] = ext_scriptable
        fid_to_bundle_name[idx] = bundle_name

    # Build class map: (fid, path_id) -> class
    pid_to_class = {}
    for fid, scripts in fid_to_scripts.items():
        for pid, cls in scripts.items():
            pid_to_class[(fid, pid)] = cls

    # Resolve all scriptable objects with class names
    pid_to_info = {}
    for fid, sos in fid_to_scriptable.items():
        for pid, info in sos.items():
            sref = info["tree"].get("m_Script")
            if not isinstance(sref, dict):
                continue
            cls_key = (sref.get("m_FileID"), sref.get("m_PathID"))
            # If the script reference is to an external relative to THIS asset file,
            # we need to map it. For now, look up under the same fid context.
            # When fid > 0, that asset is OUR external bundle and ITS m_Script PPtrs
            # are internal (m_FileID == 0).
            local_fid = cls_key[0] if cls_key[0] == 0 else None
            local_pid = cls_key[1]
            # Resolution: first try lookup within fid (intra-bundle script),
            # then fall back to lookup as-if globally.
            cls = None
            if cls_key[0] == 0:
                # Intra-asset script
                cls = fid_to_scripts.get(fid, {}).get(local_pid)
            if cls is None:
                # Maybe a "manual" lookup ignoring fid
                for f in fid_to_scripts:
                    cls = fid_to_scripts[f].get(local_pid)
                    if cls:
                        break
            pid_to_info[(fid, pid)] = {
                "class": cls or "UNKNOWN",
                "name": info["name"],
            }

    # Now load each item's associatedTheme + ShopProgressionEvent and resolve via
    # fid 1 (since item PPtrs had m_FileID=1 pointing into the externals chain).
    # Verify by inspecting a few raw items.
    raw = json.loads((DUMPS / "itemdata_catalog.json").read_text(encoding="utf-8"))
    # Check the fid distribution
    theme_fids = Counter()
    shop_fids = Counter()
    for r in raw:
        at = r.get("associatedTheme")
        if isinstance(at, dict):
            theme_fids[at.get("m_FileID")] += 1
        sp = r.get("shopProgressionEvent")
        if isinstance(sp, dict):
            shop_fids[sp.get("m_FileID")] += 1
    print(f"\nassociatedTheme m_FileID distribution: {theme_fids}")
    print(f"shopProgressionEvent m_FileID distribution: {shop_fids}")

    # Tabulate by class found in external #1
    print("\nExternals breakdown by class (top 20):")
    for fid in sorted(fid_to_scriptable):
        c = Counter()
        for pid, info in pid_to_info.items():
            if pid[0] == fid:
                c[info["class"]] += 1
        if not c:
            continue
        print(f"  fid={fid} (bundle={fid_to_bundle_name.get(fid)}):")
        for cls, n in c.most_common(15):
            print(f"    {cls:50s} {n}")

    # Find WorldTheme and GameProgressionEvent assets
    world_themes = {pid: info for pid, info in pid_to_info.items() if info["class"] == "Fabraz.WorldTheme"}
    progression_events = {pid: info for pid, info in pid_to_info.items() if info["class"] == "Fabraz.GameProgressionEvent"}
    print(f"\nWorldTheme assets: {len(world_themes)}")
    for k, v in world_themes.items():
        print(f"  fid={k[0]} pid={k[1]}  name={v['name']!r}")
    print(f"\nGameProgressionEvent assets (first 30): {len(progression_events)}")
    for k, v in list(progression_events.items())[:30]:
        print(f"  fid={k[0]} pid={k[1]}  name={v['name']!r}")

    # Now resolve every ItemData's associatedTheme and ShopProgressionEvent
    resolved = []
    for r in raw:
        out = {"internalId": r["internalId"], "m_Name": r["m_Name"]}
        for key, src_field in [("theme", "associatedTheme"), ("shopEvent", "shopProgressionEvent")]:
            ref = r.get(src_field)
            if isinstance(ref, dict):
                k = (ref.get("m_FileID"), ref.get("m_PathID"))
                info = pid_to_info.get(k)
                if info:
                    out[key] = info["name"]
                    out[f"{key}_class"] = info["class"]
                else:
                    out[key] = None
                    out[f"{key}_class"] = None
            else:
                out[key] = None
        resolved.append(out)

    (DUMPS / "items_logic_resolved.json").write_text(json.dumps(resolved, indent=2), encoding="utf-8")
    print(f"\nWrote {DUMPS / 'items_logic_resolved.json'}")

    # Summary tables
    print("\nItems by associatedTheme:")
    theme_count = Counter(r["theme"] for r in resolved)
    for t, n in theme_count.most_common():
        print(f"  {t!r}: {n}")

    print("\nItems by shopEvent (top 30):")
    shop_count = Counter(r["shopEvent"] for r in resolved)
    for s, n in shop_count.most_common(30):
        print(f"  {s!r}: {n}")


if __name__ == "__main__":
    main()
