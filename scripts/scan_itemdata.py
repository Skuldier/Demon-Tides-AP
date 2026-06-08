"""
Phase 2: full scan of all addressable bundles for ItemData ScriptableObjects.

Strategy:
  - For each MonoBehaviour, peek at the *typetree shape* (the root's direct child
    field names) without decoding values. If the field set includes both
    `internalId` and `nameContent`, it is an ItemData (or subclass).
  - For hits, read_typetree() and extract the fields we care about.

Output:
  dumps/v1/itemdata_catalog.json  (full extracted records)
  dumps/v1/itemdata_summary.txt   (human-readable summary)
"""
import json
import sys
import time
from pathlib import Path
from collections import Counter, defaultdict

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
OUT_DIR = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Markers that identify an ItemData (or subclass).
# Base ItemData has: nameContent, flavorContent, baseRewardForRandomizer, ...
# ScriptableObjectWithId has: internalId
ITEMDATA_REQUIRED = {"internalId", "nameContent", "baseRewardForRandomizer"}


def root_field_names(serialized_type) -> set:
    """Return the set of direct-child field names on the typetree root."""
    if serialized_type is None:
        return set()
    n = serialized_type.nodes
    if n is None:
        return set()
    return {c.m_Name for c in (n.m_Children or [])}


def script_ref(tree):
    s = tree.get("m_Script")
    if isinstance(s, dict):
        return (s.get("m_FileID"), s.get("m_PathID"))
    return None


def extract(tree):
    # Pull every field we might care about. None if missing.
    return {
        "internalId": tree.get("internalId"),
        "name": tree.get("nameContent"),
        "flavor": tree.get("flavorContent"),
        "locationDesc": tree.get("locationDescriptionContent"),
        "price": tree.get("price"),
        "baseRewardForRandomizer": tree.get("baseRewardForRandomizer"),
        "m_Name": tree.get("m_Name"),
        "associatedTheme": tree.get("associatedTheme"),
        "rarity": tree.get("Rarity"),
        "category": tree.get("category"),
        "showInput": tree.get("showInput"),
        "shopProgressionEvent": tree.get("ShopProgressionEvent"),
        # Talisman-specific (TalismanItemData has talismanData)
        "has_talismanData": "talismanData" in tree,
        # script ref tells us the C# class (TalismanItemData / OutfitItemData / etc.)
        "script_ref": script_ref(tree),
    }


def main():
    bundles = sorted(GAME_AA.glob("*.bundle"))
    print(f"Total bundles: {len(bundles)}", flush=True)

    catalog = []         # list of records
    script_class_counts = Counter()  # script_ref -> count (helps us label classes)
    bundle_with_hits = 0
    started = time.time()
    errors = []

    for i, b in enumerate(bundles):
        if i % 50 == 0:
            elapsed = time.time() - started
            print(f"  [{i:4d}/{len(bundles)}] hits so far: {len(catalog)} "
                  f"({elapsed:.1f}s)", flush=True)
        try:
            env = UnityPy.load(str(b))
        except Exception as e:
            errors.append((b.name, repr(e)))
            continue
        any_hit = False
        for obj in env.objects:
            if obj.type.name != "MonoBehaviour":
                continue
            fields = root_field_names(obj.serialized_type)
            if not (ITEMDATA_REQUIRED <= fields):
                continue
            try:
                tree = obj.read_typetree()
            except Exception as e:
                errors.append((b.name, f"path_id={obj.path_id}: {e!r}"))
                continue
            rec = extract(tree)
            rec["bundle"] = b.name
            rec["path_id"] = obj.path_id
            catalog.append(rec)
            script_class_counts[rec["script_ref"]] += 1
            any_hit = True
        if any_hit:
            bundle_with_hits += 1

    elapsed = time.time() - started
    print(f"\nDone. {len(catalog)} ItemData records across {bundle_with_hits} bundles "
          f"in {elapsed:.1f}s. errors: {len(errors)}", flush=True)

    # Dump catalog
    out_json = OUT_DIR / "itemdata_catalog.json"
    out_json.write_text(json.dumps(catalog, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {out_json}  ({out_json.stat().st_size:,} bytes)", flush=True)

    # Summary
    by_script = defaultdict(list)
    for r in catalog:
        by_script[r["script_ref"]].append(r)

    lines = []
    lines.append(f"Total ItemData records: {len(catalog)}")
    lines.append(f"Distinct script_refs (= distinct C# classes): {len(by_script)}")
    lines.append("")
    for ref, recs in sorted(by_script.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"  script_ref={ref}  count={len(recs)}")
        # show a couple of sample names
        for r in recs[:3]:
            lines.append(f"      e.g. {r['internalId']}  {r['name']!r}")
    lines.append("")

    # baseRewardForRandomizer summary
    base_true = sum(1 for r in catalog if r.get("baseRewardForRandomizer") is True)
    base_false = sum(1 for r in catalog if r.get("baseRewardForRandomizer") is False)
    lines.append(f"baseRewardForRandomizer = True  : {base_true}")
    lines.append(f"baseRewardForRandomizer = False : {base_false}")

    # known GUIDs from Player.log we expect to find
    sentinel_guids = {
        "d238061e-7778-40b6-b983-2ddd6d15edf2": "Level_Ruins_4_Windmills_GoldenGear1",
        "5e8bc06f-7d90-422e-8ab0-3e6477aaaa02": "Level_Golden_11_BirdGaol_GoldenGear1",
        "318d1cb6-d12f-4d25-bb26-81f774db1f77": "Talisman - Jump - High Bounce",
        "a031acec-0dab-46e3-9145-3058b4f09e80": "Beebz Head Summer Fit",
    }
    lines.append("")
    lines.append("Sentinel lookups (from Player.log):")
    by_id = {r["internalId"]: r for r in catalog if r.get("internalId")}
    for guid, expected in sentinel_guids.items():
        rec = by_id.get(guid)
        if rec is None:
            lines.append(f"  {guid}  MISSING  (expected {expected!r})")
        else:
            ok = rec.get("name") == expected
            lines.append(f"  {guid}  {'OK ' if ok else 'WARN'}  found name={rec.get('name')!r}  "
                         f"(expected {expected!r})  bundle={rec['bundle']}")

    out_txt = OUT_DIR / "itemdata_summary.txt"
    out_txt.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out_txt}")
    print("\n--- summary ---")
    print("\n".join(lines))

    if errors:
        out_err = OUT_DIR / "itemdata_scan_errors.txt"
        out_err.write_text("\n".join(f"{b}\t{e}" for b, e in errors), encoding="utf-8")
        print(f"\n{len(errors)} errors logged to {out_err}")


if __name__ == "__main__":
    main()
