"""Find the ProgressionMonitorManager singleton + RegionRewardInfo struct +
PhoneCall dictionary. This is the master gating config."""
import json
import time
from pathlib import Path
from collections import defaultdict
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")

TARGETS = {
    "Fabraz.ProgressionMonitorManager",
    "Fabraz.ProgressionMonitorManager+PhoneCall",  # nested type
    "Fabraz.ProgressionMonitorManager+RegionRewardInfo",
}

# Walk every bundle
hits = defaultdict(list)
t0 = time.time()
bundles = sorted(GAME_AA.glob("*.bundle"))
print(f"scanning {len(bundles)} bundles for {TARGETS} (and any other relevant class)")

# Also harvest any MonoBehaviour where the SCRIPT class contains "ProgressionMonitor"
for i, b in enumerate(bundles):
    if i % 100 == 0:
        print(f"  [{i:4d}/{len(bundles)}] hits={sum(len(v) for v in hits.values())} elapsed={time.time()-t0:.1f}s")
    try:
        env = UnityPy.load(str(b))
    except Exception:
        continue
    scripts = {}
    for o in env.objects:
        if o.type.name == "MonoScript":
            try:
                d = o.read_typetree()
                cls = f"{(d.get('m_Namespace') or '').strip()}.{(d.get('m_ClassName') or '').strip()}".strip(".")
                scripts[o.path_id] = cls
            except Exception:
                pass
    # Find target script pids
    target_pids = {}
    for pid, cls in scripts.items():
        if "ProgressionMonitor" in cls:
            target_pids[pid] = cls
    if not target_pids:
        continue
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
            cls = target_pids[sref["m_PathID"]]
            hits[cls].append({
                "bundle": b.name,
                "path_id": o.path_id,
                "tree": d,
            })

elapsed = time.time() - t0
print(f"\nScan done in {elapsed:.1f}s")
for cls, items in hits.items():
    print(f"  {cls}: {len(items)} found")

# Now examine ProgressionMonitorManager
for cls, items in hits.items():
    if not items:
        continue
    print(f"\n=== {cls} ===")
    for h in items[:3]:
        tree = h["tree"]
        print(f"  bundle={h['bundle']}  path_id={h['path_id']}  m_Name={tree.get('m_Name')!r}")
        keys = list(tree.keys())
        # Show useful keys
        for k in keys:
            if k in ("m_GameObject", "m_Enabled", "m_Script", "m_Name"):
                continue
            v = tree[k]
            sv = str(v)
            if len(sv) < 400:
                print(f"    {k}: {sv}")
            elif isinstance(v, list):
                print(f"    {k}: list[{len(v)}]")
                if len(v) <= 10:
                    for vv in v:
                        print(f"      - {str(vv)[:200]}")
            elif isinstance(v, dict):
                print(f"    {k}: dict[{len(v)}]")
            else:
                print(f"    {k}: ({type(v).__name__}, {len(sv)} chars)")

(DUMPS / "progression_monitor_raw.json").write_text(json.dumps(dict(hits), indent=2, default=str), encoding="utf-8")
print(f"\nWrote {DUMPS / 'progression_monitor_raw.json'}")
