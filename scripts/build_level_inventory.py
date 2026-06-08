"""Build the canonical per-level inventory: each SubSceneData with resolved
WorldTheme, totals, and cross-reference back to our placements."""
import json
from collections import defaultdict, Counter
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
raw = json.loads((DUMPS / "world_map_raw.json").read_text(encoding="utf-8"))
subscenes = raw["Fabraz.SubSceneData"]
print(f"SubSceneData: {len(subscenes)}")

# The theme PPtrs in SubSceneData have m_FileID=4 and m_PathID matching WorldTheme assets.
# We already know the 3 WorldThemes (from extract_logic_v2):
THEME_BY_PID = {
    6716157347830913475: "Frigid",
    8264487106697944434: "Golden",
    8784633108868774920: "Ruins",
}

# Build per-level records
levels = []
for h in subscenes:
    t = h["tree"]
    name = t.get("m_Name") or ""
    theme_pid = (t.get("theme") or {}).get("m_PathID")
    theme = THEME_BY_PID.get(theme_pid)
    # Detect type by prefix
    if name.startswith("Level_"):
        kind = "Level"
    elif name.startswith("Narrative_"):
        kind = "Narrative"
    elif name.startswith("Micro_"):
        kind = "Micro"
    elif name == "World":
        kind = "WorldMap"
    else:
        kind = "Other"
    levels.append({
        "name": name,
        "kind": kind,
        "theme": theme,
        "GoldenGearCount": t.get("GoldenGearCount", 0),
        "EyetemCount": t.get("EyetemCount", 0),
        "ChestCount": t.get("ChestCount", 0),
        "ChallengeCount": t.get("ChallengeCount", 0),
        "GraffitiRequestCount": t.get("GraffitiRequestCount", 0),
        "isLeaderboardLevel": t.get("isLeaderboardLevel", False),
        "subSceneName": t.get("SubSceneName", ""),
        "levelTitle": t.get("levelTitle", ""),
        "goldenGears_count": len(t.get("goldenGears", [])),
        "chests_count": len(t.get("chests", [])),
        "challenges_count": len(t.get("challenges", [])),
    })

# Region totals
print("\nPer-region totals:")
themes = ["Ruins", "Frigid", "Golden", None]
header = ["theme", "kind", "n", "gears", "chests", "challenges", "eyetems"]
print("  " + " | ".join(f"{h:12s}" for h in header))
for theme in themes:
    for kind in ["Level", "Narrative", "Micro", "WorldMap", "Other"]:
        subset = [l for l in levels if l["theme"] == theme and l["kind"] == kind]
        if not subset:
            continue
        gears = sum(l["GoldenGearCount"] for l in subset)
        chests = sum(l["ChestCount"] for l in subset)
        challenges = sum(l["ChallengeCount"] for l in subset)
        eyetems = sum(l["EyetemCount"] for l in subset)
        print(f"  {str(theme):12s} | {kind:12s} | {len(subset):12d} | {gears:12d} | {chests:12d} | {challenges:12d} | {eyetems:12d}")

# Show all main levels per region
print("\nAll main 'Level_*' entries (with counts):")
for theme in ("Ruins", "Frigid", "Golden"):
    rs = [l for l in levels if l["theme"] == theme and l["kind"] == "Level"]
    rs.sort(key=lambda l: l["name"])
    print(f"\n  {theme} ({len(rs)} levels):")
    for l in rs:
        print(f"    {l['name']:45s}  gears={l['GoldenGearCount']}  chests={l['ChestCount']}  challenges={l['ChallengeCount']}  eyetems={l['EyetemCount']}")

# Save
(DUMPS / "level_inventory.json").write_text(json.dumps(levels, indent=2), encoding="utf-8")
print(f"\nWrote {DUMPS / 'level_inventory.json'}")

# Now: cross-reference with locations.json (Phase 4 placement-tagged data)
# Each placement has bundle_label like "Assets/Scenes/Worlds/Ruins/Level_Ruins_4_Outpost.unity"
# We can match by extracting the level name from the path.
locations = json.loads((DUMPS / "locations.json").read_text(encoding="utf-8"))
# Build counts per inferred level from placements
import re
LEVEL_RE = re.compile(r"((Level|Narrative|Micro)_[A-Za-z]+_\d+_[A-Za-z0-9]+)")
def level_of(label):
    if not label:
        return None
    m = LEVEL_RE.search(label)
    return m.group(1) if m else None

pl_by_level = defaultdict(lambda: {"CHEST": 0, "CHALLENGE": 0, "SHOP": 0, "BOSS_REWARD": 0})
for p in locations:
    lv = level_of(p.get("bundle_label"))
    if lv:
        pl_by_level[lv][p["category"]] += 1

# Compare to expected counts
print("\nValidation: declared vs placements found")
print("  level                                          chest(D/F)  challenge(D/F)  gear(D)")
matches = 0
for l in sorted(levels, key=lambda l: (l["theme"] or "", l["kind"], l["name"])):
    if l["kind"] not in ("Level", "Narrative", "Micro"):
        continue
    pl = pl_by_level.get(l["name"], {})
    cd_chest = l["ChestCount"]; cf_chest = pl.get("CHEST", 0)
    cd_chal = l["ChallengeCount"]; cf_chal = pl.get("CHALLENGE", 0)
    chest_ok = cd_chest == cf_chest
    chal_ok = cd_chal == cf_chal
    if chest_ok and chal_ok and cd_chest + cd_chal > 0:
        matches += 1
    if cd_chest + cd_chal > 0 or cf_chest + cf_chal > 0:
        flag = "OK" if (chest_ok and chal_ok) else "!!"
        print(f"  {l['name']:45s}  {cd_chest}/{cf_chest:3d}      {cd_chal}/{cf_chal:3d}        {l['GoldenGearCount']:2d}  {flag}")
