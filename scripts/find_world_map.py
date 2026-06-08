"""Find WorldMapData and all SubSceneData assets across all bundles."""
import json
import time
from collections import defaultdict
from pathlib import Path
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")

TARGETS = {"Fabraz.SubSceneData", "Fabraz.WorldMapData"}

# Walk every bundle, harvest MonoScripts to know which script_refs match TARGETS,
# then read MonoBehaviours with matching m_Script.
hits = defaultdict(list)
t0 = time.time()
bundles = sorted(GAME_AA.glob("*.bundle"))
print(f"scanning {len(bundles)} bundles for {TARGETS}")

for i, b in enumerate(bundles):
    if i % 100 == 0:
        print(f"  [{i:4d}/{len(bundles)}] hits={sum(len(v) for v in hits.values())} elapsed={time.time()-t0:.1f}s")
    try:
        env = UnityPy.load(str(b))
    except Exception:
        continue
    # Find target MonoScript path_ids in THIS bundle
    scripts = {}
    for o in env.objects:
        if o.type.name == "MonoScript":
            try:
                d = o.read_typetree()
                cls = f"{(d.get('m_Namespace') or '').strip()}.{(d.get('m_ClassName') or '').strip()}".strip(".")
                scripts[o.path_id] = cls
            except Exception:
                pass
    target_pids = {pid for pid, cls in scripts.items() if cls in TARGETS}
    if not target_pids and not any(cls in TARGETS for cls in scripts.values()):
        # also: this bundle may have MonoBehaviours whose script lives EXTERNALLY.
        # We don't handle that here - SubSceneData is local to wherever it lives.
        pass
    # Find MBs whose m_Script m_PathID is in target_pids (and m_FileID == 0)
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
        if sref.get("m_FileID") == 0 and sref.get("m_PathID") in target_pids:
            cls = scripts[sref["m_PathID"]]
            hits[cls].append({
                "bundle": b.name,
                "path_id": o.path_id,
                "tree": d,
            })

elapsed = time.time() - t0
print(f"\nScan done in {elapsed:.1f}s")
for cls, items in hits.items():
    print(f"  {cls}: {len(items)} found")

# Show details
print("\n=== WorldMapData ===")
for h in hits.get("Fabraz.WorldMapData", []):
    t = h["tree"]
    print(f"  bundle={h['bundle']}  path_id={h['path_id']}  m_Name={t.get('m_Name')!r}")
    subs = t.get("subScenes", [])
    print(f"  subScenes: {len(subs)} entries")
    for s in subs[:5]:
        print(f"    -> {s}")

print("\n=== SubSceneData (first 30) ===")
for h in hits.get("Fabraz.SubSceneData", [])[:30]:
    t = h["tree"]
    print(f"  m_Name={t.get('m_Name')!r}  theme={t.get('theme')}  GoldenGearCount={t.get('GoldenGearCount')}  ChestCount={t.get('ChestCount')}  ChallengeCount={t.get('ChallengeCount')}")

# Save raw
out = {cls: [{"bundle": h["bundle"], "path_id": h["path_id"], "tree": h["tree"]}
              for h in items] for cls, items in hits.items()}
(DUMPS / "world_map_raw.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
print(f"\nWrote {DUMPS / 'world_map_raw.json'}")
