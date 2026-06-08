"""
Phase 2 step 1: open a SINGLE bundle and survey what MonoBehaviour shapes exist.
We're looking for ScriptableObjects whose typetree contains both `internalId` and
`nameContent` (= ItemData or subclass).

Pick a bundle that, by name length / size, is likely to contain ScriptableObjects
rather than meshes/textures. We'll just iterate the first bundle that has a hit.
"""
import sys, json, os
from pathlib import Path
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")

def fields_of(obj):
    """Return top-level field names from the typetree of a MonoBehaviour."""
    try:
        tree = obj.read_typetree()
        if isinstance(tree, dict):
            return set(tree.keys()), tree
    except Exception:
        pass
    return set(), None

ITEMDATA_MARKERS = {"internalId", "nameContent", "baseRewardForRandomizer"}

def scan_bundle(path):
    env = UnityPy.load(str(path))
    hits = []
    mb_total = 0
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        mb_total += 1
        names, tree = fields_of(obj)
        if ITEMDATA_MARKERS <= names:
            hits.append({
                "path_id": obj.path_id,
                "tree_top_keys": sorted(names),
                "internalId": tree.get("internalId"),
                "nameContent": tree.get("nameContent"),
                "baseRewardForRandomizer": tree.get("baseRewardForRandomizer"),
                # MonoBehaviour m_Script ref tells us the class:
                "m_Script": tree.get("m_Script"),
                "m_Name": tree.get("m_Name"),
            })
    return mb_total, hits

def main():
    bundles = sorted(GAME_AA.glob("*.bundle"))
    print(f"Total bundles: {len(bundles)}", flush=True)
    # Try the first 25 bundles, stop after we see ≥1 hit so we know the technique works.
    for i, b in enumerate(bundles[:25]):
        try:
            mb_total, hits = scan_bundle(b)
        except Exception as e:
            print(f"[{i:03d}] {b.name}: ERR {e}", flush=True)
            continue
        if hits:
            print(f"[{i:03d}] {b.name}: {mb_total} MonoBehaviours, {len(hits)} ItemData-shaped:", flush=True)
            for h in hits[:5]:
                print("    ", json.dumps(h, default=str), flush=True)
            return
        elif mb_total:
            print(f"[{i:03d}] {b.name}: {mb_total} MonoBehaviours, 0 hits", flush=True)
    print("No hits in first 25 bundles. Will need broader scan.", flush=True)

if __name__ == "__main__":
    main()
