"""Consolidate everything we know about logic into one summary file."""
import json
from collections import Counter, defaultdict
from pathlib import Path

DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")

items_logic = json.loads((DUMPS / "items_logic_resolved.json").read_text(encoding="utf-8"))
events = json.loads((DUMPS / "events_resolved.json").read_text(encoding="utf-8"))
gating = json.loads((DUMPS / "chest_gating.json").read_text(encoding="utf-8"))
talismans = json.loads((DUMPS / "talisman_abilities.json").read_text(encoding="utf-8"))
catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))
locations = json.loads((DUMPS / "locations.json").read_text(encoding="utf-8"))

# Merge into one unified per-item record
items_by_id = {r["internalId"]: r for r in catalog}
logic_by_id = {r["internalId"]: r for r in items_logic}
talisman_by_id = {r["internalId"]: r for r in talismans}

# Build placements lookup
placements_by_id = defaultdict(list)
for p in locations:
    placements_by_id[p["target_internalId"]].append(p)

# Final unified record
unified = []
for r in catalog:
    iid = r["internalId"]
    logic = logic_by_id.get(iid, {})
    tal = talisman_by_id.get(iid, {})
    placements_here = placements_by_id.get(iid, [])
    unified.append({
        "internalId": iid,
        "m_Name": r["m_Name"],
        "displayName": r.get("displayName"),
        "class": r["class"],
        "baseRewardForRandomizer": r["baseRewardForRandomizer"],
        # Logic
        "associatedTheme": logic.get("theme"),                 # 'Ruins'/'Frigid'/'Golden'/None
        "shopProgressionEvent": logic.get("shopEvent"),        # gates vendor offering
        # Talisman-specific
        "talismanDataName": tal.get("talismanData_name"),
        "talismanCategory": tal.get("category_hint"),
        # Placements (where it appears in the world)
        "placements": [
            {
                "category": p["category"],         # CHEST/CHALLENGE/SHOP/BOSS_REWARD
                "region": p.get("region"),         # Lokitana/Shiverbeaks/Thuintir/Special/Vendor/...
                "level": p.get("level"),
                "bundle_label": p.get("bundle_label"),
                "field_path": p.get("field_path"),
            }
            for p in placements_here
        ],
    })

(DUMPS / "items_unified.json").write_text(json.dumps(unified, indent=2, default=str), encoding="utf-8")
print(f"Wrote {DUMPS / 'items_unified.json'} ({(DUMPS / 'items_unified.json').stat().st_size:,} bytes)")

# Cross-tab: items by class x associatedTheme x baseReward
print("\nItems by class x associatedTheme x baseReward:")
xt = defaultdict(int)
for r in unified:
    key = (r["class"], r["associatedTheme"], r["baseRewardForRandomizer"])
    xt[key] += 1
for k in sorted(xt, key=lambda kk: (kk[0] or "", kk[1] or "", kk[2])):
    print(f"  class={k[0]:25s}  theme={str(k[1]):8s}  baseR={k[2]}  count={xt[k]}")

# Show talisman by theme x category (movement form vs region)
print("\nTalisman matrix: associatedTheme × category:")
mat = defaultdict(lambda: defaultdict(int))
for r in unified:
    if r["class"] != "TalismanItemData":
        continue
    mat[r["associatedTheme"]][r["talismanCategory"]] += 1
themes = sorted({k for k in mat})
cats = sorted({c for v in mat.values() for c in v})
header = "theme \\ cat | " + " | ".join(cats) + " | total"
print(header)
print("---")
for t in themes:
    row = [str(t)]
    total = 0
    for c in cats:
        v = mat[t].get(c, 0)
        total += v
        row.append(str(v))
    row.append(str(total))
    print(" | ".join(row))

# Events that ARE fired by chests/challenges (= progression signal)
print("\nEvents fired by chests/challenges on completion (top 20):")
event_fired = Counter()
for g in gating:
    for r in g.get("events_referenced", []):
        if "onChallengeCompleted" in r["field"] or "onClear" in r["field"] or "onUnlock" in r["field"]:
            event_fired[r["name"]] += 1
for ev, n in event_fired.most_common(20):
    print(f"  {n:3d}  {ev}")

# Events used as fight gating (= boss prerequisites)
print("\nEvents used as fight gating (fightAvailableEvent/etc):")
fight_evs = Counter()
for g in gating:
    for r in g.get("events_referenced", []):
        if r["field"] in ("fightAvailableEvent", "fightTriggeredEvent", "fightCompletedEvent"):
            fight_evs[(r["field"], r["name"])] += 1
for (fld, ev), n in fight_evs.most_common():
    print(f"  {fld:25s}  -> {ev}")

# Final markdown summary
md = []
md.append("# Demon Tides - Logic Extraction Summary")
md.append("")
md.append("## Sources")
md.append("")
md.append("- `items_unified.json` - one record per ItemData with class, region (associatedTheme), shop-event, talisman ability, and all placements")
md.append("- `events_resolved.json` - 126 GameProgressionEvent assets (markers; no internal prereq chain)")
md.append("- `chest_gating.json` - per-chest event references (events FIRED by completion)")
md.append("- `talisman_abilities.json` - 69 talismans -> 69 TalismanData assets, categorized by gameplay form (Bat/Snake/Spin/Jump/Attack/shared)")
md.append("- `items_logic_resolved.json` - per-item associatedTheme + shopProgressionEvent")
md.append("")
md.append("## Items × class × theme × baseReward")
md.append("")
md.append("| class | theme | baseR | count |")
md.append("|---|---|---|---|")
for k in sorted(xt, key=lambda kk: (kk[0] or "", kk[1] or "", kk[2])):
    md.append(f"| {k[0]} | {k[1] or '-'} | {k[2]} | {xt[k]} |")
md.append("")
md.append("## Talisman matrix: associatedTheme × category (= movement form)")
md.append("")
md.append("| theme | " + " | ".join(cats) + " | total |")
md.append("|---|" + "---|"*(len(cats)+1))
for t in themes:
    row = [str(t)]
    total = 0
    for c in cats:
        v = mat[t].get(c, 0)
        total += v
        row.append(str(v))
    row.append(f"**{total}**")
    md.append("| " + " | ".join(row) + " |")
md.append("")
md.append("## Events fired by challenge completion (= progression flags set by checks)")
md.append("")
md.append("Each line shows: '<count> challenges that fire <event> when cleared'.")
md.append("")
md.append("| Count | Event |")
md.append("|---|---|")
for ev, n in event_fired.most_common(30):
    md.append(f"| {n} | `{ev}` |")
md.append("")
md.append("## Boss-fight gating chain")
md.append("")
md.append("These three boss components reference 3 events each (`fightAvailable` -> `fightTriggered` -> `fightCompleted`).")
md.append("Inferred from chest_gating.json:")
md.append("")
md.append("- **Frigid boss (Tridentarius)**: 3-step chain of `Event_Frigid_Tridentarius_*`")
md.append("- **Ruins boss (Jester)**: chain around `Event_Ruins_JesterIsland_BossReady*` / `Boss_Beaten*`")
md.append("- **Golden boss (Roc)**: `Event_Golden_RocBoss_1_FightReady` -> `_2_IntroCutscene` -> `_3_Beaten`")
md.append("")
md.append("Plus a Final boss in `RagnarCastle` gated by `Event_Finale_Ragnar_LevelIntro`.")
md.append("")
md.append("## Vendor stock unlock (`ShopProgressionEvent` on TalismanItemData)")
md.append("")
md.append("| Event | Talismans gated |")
md.append("|---|---|")
spe = Counter(r["shopProgressionEvent"] for r in unified if r["shopProgressionEvent"])
for ev, n in spe.most_common():
    md.append(f"| `{ev}` | {n} |")

(DUMPS / "logic_summary.md").write_text("\n".join(md), encoding="utf-8")
print(f"\nWrote {DUMPS / 'logic_summary.md'}")
