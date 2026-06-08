"""For each chest/challenge MonoBehaviour in level bundles, find what GameProgressionEvent
PPtrs it references. These are the chest's gating prerequisites."""
import json
import time
from pathlib import Path
from collections import defaultdict, Counter
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
EVENTS_BUNDLE_CAB = "cab-24915740730af5ac42ca0dad2248410a"  # fid=6 of master

# Load placements - only chest/challenge carriers matter
placements = json.loads((DUMPS / "placements_classified.json").read_text(encoding="utf-8"))
CHEST_CATS = {"CHEST", "CHALLENGE", "BOSS_REWARD"}
chest_placements = [p for p in placements if p["category"] in CHEST_CATS]

# Group by bundle so we open each bundle once
by_bundle = defaultdict(list)
for p in chest_placements:
    by_bundle[p["bundle"]].append(p)
print(f"chest/challenge bundles to scan: {len(by_bundle)}")

# We need a map: (bundle's fid_to_events_bundle, path_id) -> event name. Each level
# bundle has its OWN external list. For each level bundle:
#   1. Identify which of its externals points at the events CAB
#   2. Walk the carrier's typetree looking for PPtrs whose (m_FileID, m_PathID) matches
#      an event in the events bundle
# We need event names by their path_id (which is bundle-internal to the events bundle).

# First load the events bundle and harvest event path_id -> name
ev_bundle_name = "6759356fdb8df7091b820628aa5c51f9.bundle"
ev_env = UnityPy.load(str(GAME_AA / ev_bundle_name))
ev_scripts = {}
for o in ev_env.objects:
    if o.type.name == "MonoScript":
        try:
            d = o.read_typetree()
            ns, cn = (d.get("m_Namespace") or "").strip(), (d.get("m_ClassName") or "").strip()
            ev_scripts[o.path_id] = f"{ns}.{cn}".strip(".")
        except Exception:
            pass
gpe_script_pids = {pid for pid, cls in ev_scripts.items() if cls == "Fabraz.GameProgressionEvent"}
event_pid_to_name = {}
for o in ev_env.objects:
    if o.type.name != "MonoBehaviour":
        continue
    try:
        d = o.read_typetree()
    except Exception:
        continue
    if not isinstance(d, dict):
        continue
    sref = d.get("m_Script") or {}
    if sref.get("m_FileID") == 0 and sref.get("m_PathID") in gpe_script_pids:
        event_pid_to_name[o.path_id] = d.get("m_Name")
print(f"events resolved: {len(event_pid_to_name)}")

# Walk each placement bundle, find each carrier MB, look for PPtrs that resolve to events.
def walk_pptrs(tree, found, fid_target_to_evname, path=""):
    if isinstance(tree, dict):
        if len(tree) == 2 and "m_FileID" in tree and "m_PathID" in tree:
            key = (tree["m_FileID"], tree["m_PathID"])
            if key in fid_target_to_evname:
                found.append((path, fid_target_to_evname[key]))
            return
        for k, v in tree.items():
            if k == "m_Script":
                continue
            walk_pptrs(v, found, fid_target_to_evname, f"{path}.{k}" if path else k)
    elif isinstance(tree, list):
        for i, v in enumerate(tree):
            walk_pptrs(v, found, fid_target_to_evname, f"{path}[{i}]")


# For each level bundle, build a "target keys" set: (fid, pid) for every event.
gating = []
t0 = time.time()
for i, (bname, ps) in enumerate(by_bundle.items()):
    if (i+1) % 10 == 0:
        print(f"  [{i+1}/{len(by_bundle)}] elapsed={time.time()-t0:.1f}s gating_found={len(gating)}")
    try:
        env = UnityPy.load(str(GAME_AA / bname))
    except Exception as e:
        print(f"load fail: {bname}: {e}")
        continue
    # find which external slot resolves to the events bundle
    for asset in env.assets:
        events_fid = None
        for idx, ext in enumerate(asset.externals, start=1):
            if EVENTS_BUNDLE_CAB in ext.path.lower():
                events_fid = idx
                break
        if events_fid is None:
            continue
        target_set = {(events_fid, pid): name for pid, name in event_pid_to_name.items()}
        # Find each carrier MB
        carrier_pids = {p["carrier_path_id"] for p in ps if p["bundle"] == bname}
        for obj in asset.get_objects():
            if obj.path_id not in carrier_pids:
                continue
            if obj.type.name != "MonoBehaviour":
                continue
            try:
                tree = obj.read_typetree()
            except Exception:
                continue
            if not isinstance(tree, dict):
                continue
            refs = []
            walk_pptrs(tree, refs, target_set)
            # Match each placement that uses this carrier
            placements_here = [p for p in ps if p["carrier_path_id"] == obj.path_id]
            for p in placements_here:
                gating.append({
                    **p,
                    "events_referenced": [{"field": f, "name": n} for f, n in refs],
                })

elapsed = time.time() - t0
print(f"\nScanned {len(by_bundle)} bundles in {elapsed:.1f}s. Placements with event refs: {sum(1 for g in gating if g['events_referenced'])}/{len(gating)}")

(DUMPS / "chest_gating.json").write_text(json.dumps(gating, indent=2, default=str), encoding="utf-8")
print(f"Wrote {DUMPS / 'chest_gating.json'}")

# Stats
field_counts = Counter()
event_counts = Counter()
for g in gating:
    for r in g["events_referenced"]:
        field_counts[r["field"]] += 1
        event_counts[r["name"]] += 1

print(f"\nTop fields referencing events from chest/challenge carriers:")
for f, n in field_counts.most_common(15):
    print(f"  {n:4d}  {f}")

print(f"\nTop events referenced (top 20):")
for ev, n in event_counts.most_common(20):
    print(f"  {n:4d}  {ev}")
