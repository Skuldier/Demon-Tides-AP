"""Generate stable JSON data files for the Demon Tides Archipelago world.

Inputs:
  dumps/v1/items_unified.json   - master per-item record (with associatedTheme, class, etc.)
  dumps/v1/vanilla_dump.json    - the live game's 246 randomizer pool

Outputs:
  world/demontides/data/items.json     - AP item catalog with stable int IDs
  world/demontides/data/locations.json - AP location catalog with stable int IDs
  world/demontides/data/guid_to_id.json - convenience: GUID -> int id maps (for plugin)
"""
import json
from pathlib import Path

ROOT = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP")
DUMPS = ROOT / "dumps" / "v1"
VANILLA_DUMP = Path(r"c:\Program Files (x86)\Steam\steamapps\common\Demon Tides\BepInEx\config\DemonTidesAP\vanilla_dump.json")
OUT = ROOT / "world" / "demontides" / "data"
OUT.mkdir(parents=True, exist_ok=True)

# AP int-ID base offsets. Stable; never change after the first release.
ITEM_BASE = 12700000
LOCATION_BASE = 12701000

# Region naming for AP (matches the in-game theme name)
REGION_MAP = {
    "Ruins": "Lokitana",
    "Frigid": "Shiverbeaks",
    "Golden": "Thuintir",
    None: "Special",  # cross-region / special items go here
}

# Item classifications based on category + baseReward
def classify(item):
    """Return ('progression' | 'useful' | 'filler' | 'trap', display_name).

    AP classification semantics:
      - progression: gates other locations; must be reachable for the seed to be beatable
      - useful: not gating but valuable
      - filler: pure fluff
      - trap: actively negative (we don't ship any)
    """
    cls = item["class"]
    base = item["baseRewardForRandomizer"]

    if cls == "GearItemData":
        # All 45 gears are progression (gear thresholds at 10/20/35/45)
        return "progression", "Golden Gear"
    if cls == "TalismanItemSlotData":
        # The 3 boss-reward talisman slots
        return "progression", item["m_Name"]
    if cls == "TalismanItemData":
        if base:
            return "progression", item["m_Name"]
        # Non-base talismans are utility/joke (Pixel Art, No Jump, etc.)
        return "useful", item["m_Name"]
    if cls == "OutfitItemData":
        if base:
            return "useful", item["m_Name"]
        return "filler", item["m_Name"]
    # Should not occur with our 246 pool but be defensive
    return "filler", item.get("m_Name") or item["internalId"]


def main():
    items_unified = json.loads((DUMPS / "items_unified.json").read_text(encoding="utf-8"))
    by_guid = {r["internalId"]: r for r in items_unified}

    # Get the 246 GUIDs in the actual randomizer pool from the live dump.
    vanilla = json.loads(VANILLA_DUMP.read_text(encoding="utf-8"))
    pool_guids = sorted(vanilla["mapping"].keys())  # sort for deterministic IDs
    assert len(pool_guids) == 246, f"Expected 246, got {len(pool_guids)}"

    # Filter to items we have catalog records for
    missing = [g for g in pool_guids if g not in by_guid]
    if missing:
        raise SystemExit(f"GUIDs in pool but not in catalog: {missing[:5]}...")

    # ITEMS table — one entry per UNIQUE name (AP requires unique item names).
    # Items that share a name (e.g., all 45 gears -> "Golden Gear") collapse into
    # one entry with quantity=N and a guids[] list of all source GUIDs.
    from collections import OrderedDict
    name_to_entry = OrderedDict()
    for guid in pool_guids:
        rec = by_guid[guid]
        classification, name = classify(rec)
        if name not in name_to_entry:
            region = REGION_MAP.get(rec.get("associatedTheme"))
            name_to_entry[name] = {
                "name": name,
                "classification": classification,
                "region": region,
                "class": rec["class"],
                "talismanCategory": rec.get("talismanCategory"),
                "baseRewardForRandomizer": rec["baseRewardForRandomizer"],
                "guids": [],
            }
        name_to_entry[name]["guids"].append(guid)

    # Assign deterministic int IDs in sorted order by name
    items_table = []
    for idx, (name, entry) in enumerate(sorted(name_to_entry.items())):
        entry["id"] = ITEM_BASE + idx
        entry["quantity"] = len(entry["guids"])
        items_table.append(entry)

    (OUT / "items.json").write_text(
        json.dumps({"base_id": ITEM_BASE, "items": items_table}, indent=2),
        encoding="utf-8")
    print(f"Wrote {OUT / 'items.json'} ({len(items_table)} unique items, {sum(it['quantity'] for it in items_table)} total in pool)")

    # LOCATIONS table — 1:1 with items in vanilla. Location at GUID X originally held the
    # item at GUID X. AP shuffles, but the location's identity stays its original item's m_Name.
    locations_table = []
    for idx, guid in enumerate(pool_guids):
        rec = by_guid[guid]
        region = REGION_MAP.get(rec.get("associatedTheme"))
        locations_table.append({
            "id": LOCATION_BASE + idx,
            "guid": guid,
            "name": rec["m_Name"],  # location names are the m_Name (unique, descriptive)
            "region": region,
            "originalItemClass": rec["class"],
        })

    (OUT / "locations.json").write_text(
        json.dumps({"base_id": LOCATION_BASE, "locations": locations_table}, indent=2),
        encoding="utf-8")
    print(f"Wrote {OUT / 'locations.json'} ({len(locations_table)} entries)")

    # Convenience maps for the plugin.
    # guid_to_location_id: when a chest opens, plugin knows the location's GUID
    #   from `unlockItem.data.InternalID` and needs the AP location id to send.
    # item_id_to_guids: when AP sends ReceivedItem(item_id), plugin picks one
    #   GUID from this list (for non-unique items like Golden Gear, any of the 45 works).
    # guid_to_item_id: reverse lookup for when we need to translate vanilla mapping
    #   to AP item ids (e.g., for scout/slot data debugging).
    guid_to_location_id = {lo["guid"]: lo["id"] for lo in locations_table}
    item_id_to_guids = {it["id"]: it["guids"] for it in items_table}
    guid_to_item_id = {}
    for it in items_table:
        for guid in it["guids"]:
            guid_to_item_id[guid] = it["id"]
    (OUT / "guid_to_id.json").write_text(json.dumps({
        "guid_to_item_id": guid_to_item_id,
        "guid_to_location_id": guid_to_location_id,
        "item_id_to_guids": {str(k): v for k, v in item_id_to_guids.items()},
    }, indent=2), encoding="utf-8")
    print(f"Wrote {OUT / 'guid_to_id.json'} (guid->item: {len(guid_to_item_id)}, guid->location: {len(guid_to_location_id)})")

    # Summary
    from collections import Counter
    print("\nItems by classification (unique names | pool copies):")
    name_cls = Counter(it["classification"] for it in items_table)
    pool_cls = Counter()
    for it in items_table:
        pool_cls[it["classification"]] += it["quantity"]
    for c, n in name_cls.most_common():
        print(f"  {c:12s}  unique={n:3d}  pool_total={pool_cls[c]:3d}")
    print("\nLocations by region:")
    for r, n in Counter(lo["region"] for lo in locations_table).most_common():
        print(f"  {r:12s} {n}")


if __name__ == "__main__":
    main()
