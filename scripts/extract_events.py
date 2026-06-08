"""Dump every GameProgressionEvent's full typetree to find prerequisite chains."""
import json
import time
from pathlib import Path
import UnityPy
from collections import Counter

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
EVENTS_BUNDLE = "6759356fdb8df7091b820628aa5c51f9.bundle"

env = UnityPy.load(str(GAME_AA / EVENTS_BUNDLE))
events = []
# First pass: identify which path_ids are GameProgressionEvent by matching script_ref
# The MonoScript class for GameProgressionEvent is inside this bundle (fid=0).
scripts = {}
for o in env.objects:
    if o.type.name == "MonoScript":
        try:
            d = o.read_typetree()
            ns, cn = (d.get("m_Namespace") or "").strip(), (d.get("m_ClassName") or "").strip()
            scripts[o.path_id] = f"{ns}.{cn}".strip(".")
        except Exception:
            pass
gpe_script_pids = [pid for pid, cls in scripts.items() if cls == "Fabraz.GameProgressionEvent"]
print(f"GameProgressionEvent MonoScript path_ids: {gpe_script_pids}")

# Pass 2: read every MonoBehaviour, keep those whose m_Script matches GPE
all_events = []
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
    if sref.get("m_FileID") == 0 and sref.get("m_PathID") in gpe_script_pids:
        all_events.append({"path_id": o.path_id, "tree": d})

print(f"GameProgressionEvent assets: {len(all_events)}")

# Build pid -> name map for resolving PPtr references between events
pid_to_name = {e["path_id"]: e["tree"].get("m_Name") for e in all_events}

# Look at the field structure of the first one
if all_events:
    print("\nField keys on first event:", list(all_events[0]["tree"].keys()))
    print("First event tree:")
    print(json.dumps(all_events[0]["tree"], indent=2, default=str)[:2000])

# Generic prerequisite extractor: walk each event's tree looking for nested PPtrs
# whose m_PathID is in pid_to_name (a sibling event).
def find_event_refs(tree, pid_to_name, found=None, path=""):
    if found is None:
        found = []
    if isinstance(tree, dict):
        if len(tree) == 2 and "m_FileID" in tree and "m_PathID" in tree:
            if tree["m_FileID"] == 0 and tree["m_PathID"] in pid_to_name:
                found.append((path, tree["m_PathID"], pid_to_name[tree["m_PathID"]]))
            return found
        for k, v in tree.items():
            if k == "m_Script":
                continue
            find_event_refs(v, pid_to_name, found, f"{path}.{k}" if path else k)
    elif isinstance(tree, list):
        for i, v in enumerate(tree):
            find_event_refs(v, pid_to_name, found, f"{path}[{i}]")
    return found

out = []
prereq_fields = Counter()
for e in all_events:
    refs = find_event_refs(e["tree"], pid_to_name)
    for fp, _, _ in refs:
        prereq_fields[fp] += 1
    out.append({
        "path_id": e["path_id"],
        "name": e["tree"].get("m_Name"),
        "refs": [{"field": fp, "to_name": name} for fp, _, name in refs],
        "full_tree": e["tree"],
    })

print(f"\nField paths where events reference other events:")
for fp, n in prereq_fields.most_common(20):
    print(f"  {n:4d}  {fp}")

# How many events reference at least one other event?
refless = [e for e in out if not e["refs"]]
refful = [e for e in out if e["refs"]]
print(f"\nEvents with NO inter-event references: {len(refless)}")
print(f"Events with at least one ref: {len(refful)}")

# Show some sample references
print("\nSample event prerequisites:")
for e in refful[:5]:
    print(f"  {e['name']!r}:")
    for r in e["refs"][:5]:
        print(f"    {r['field']:60s} -> {r['to_name']!r}")

(DUMPS / "events_resolved.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
print(f"\nWrote {DUMPS / 'events_resolved.json'}")
