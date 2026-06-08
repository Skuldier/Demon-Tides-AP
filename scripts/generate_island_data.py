"""Generate the island-mapping data used by the AP world + plugin.

Outputs `world/demontides/data/islands.json`:
  {
    "islands": ["Level_Ruins_1_GearserkerArena", ...]   # 45 AP-pool island ids
    "island_to_scene": { "Level_Ruins_9_JesterMinery": "Level_Ruins_12_Jester1", ... }
    "location_to_island": { "Beebz Head Witch": "Level_Ruins_11_JesterJuicery", ... }
  }
"""
from __future__ import annotations
import json, re
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]
DUMP = ROOT / "dumps" / "v1"
LOCS = ROOT / "world" / "demontides" / "data" / "locations.json"
OUT  = ROOT / "world" / "demontides" / "data" / "islands.json"

placements = json.loads((DUMP / "placements_with_levels.json").read_text(encoding="utf-8"))
locations  = json.loads(LOCS.read_text(encoding="utf-8"))

GEAR_RE  = re.compile(r"^(Level_(?:Ruins|Frigid|Golden)_\d+_\w+?)_GoldenGear1$")
# Scene names can be Level_*, Micro_*, or Narrative_* — anything under a region folder
# in Assets/Scenes/Worlds (e.g. "Worlds/Ruins/Micro_Ruins_1_InvisibleTower.unity").
SCENE_RE = re.compile(r"/Worlds/[^/]+/((?:Level|Micro|Narrative)_(?:Ruins|Frigid|Golden)_\d+_\w+?)(?:\.unity|$)")

# Canonical island ids come from the 45 GoldenGear locations (one per level).
pool_islands = sorted({m.group(1) for loc in locations["locations"] if (m := GEAR_RE.match(loc["name"]))})
print(f"AP-pool islands: {len(pool_islands)}")
assert len(pool_islands) == 45, f"expected 45, got {len(pool_islands)}"

# Learn pool-island -> scene from each gear-chest placement
gear_to_scene = {}
for p in placements:
    name  = p.get("target_m_Name") or ""
    label = p.get("bundle_label") or ""
    m_pool, m_scene = GEAR_RE.match(name), SCENE_RE.search(label)
    if m_pool and m_scene:
        gear_to_scene[m_pool.group(1)] = m_scene.group(1)
print(f"Pool-island -> scene mapping resolved: {len(gear_to_scene)}/{len(pool_islands)}")

missing = sorted(set(pool_islands) - set(gear_to_scene))
if missing:
    print("Unresolved scenes:", missing)

scene_to_pool = {v: k for k, v in gear_to_scene.items()}

# For each chest/challenge placement, infer which pool-island the location is on
loc_to_island = {}
conflicts = defaultdict(set)
for p in placements:
    if p.get("category") not in ("CHEST", "CHALLENGE"):
        continue
    name  = p.get("target_m_Name") or ""
    label = p.get("bundle_label") or ""
    m_scene = SCENE_RE.search(label)
    if not name or not m_scene:
        continue
    island = scene_to_pool.get(m_scene.group(1))
    if not island:
        continue
    if name in loc_to_island and loc_to_island[name] != island:
        conflicts[name].update({loc_to_island[name], island})
    else:
        loc_to_island[name] = island

# Also: every Level_X_GoldenGear1 location is trivially its own island
for loc in locations["locations"]:
    m = GEAR_RE.match(loc["name"])
    if m:
        loc_to_island[loc["name"]] = m.group(1)

print(f"Locations mapped to an island: {len(loc_to_island)}")
if conflicts:
    print(f"  (conflicts where one location appears in multiple scenes: {len(conflicts)})")

# Also map boss-reward locations to the boss-arena island so they're gated by
# the prereq composite rule (we'll wire that in rules.py).
out = {
    "islands": pool_islands,
    "island_to_scene": dict(sorted(gear_to_scene.items())),
    "location_to_island": dict(sorted(loc_to_island.items())),
}
OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
print(f"Wrote {OUT}")
