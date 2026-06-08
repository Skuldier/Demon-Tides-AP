"""Regenerate guid_to_id.json including synthetic items.

The original generator (generate_ap_world_data.py) builds the file from
vanilla DT items only. We add three classes of synthetic items at runtime
in items.py:
  * Classic outfit duplicates (Beebz Head/Body Default)
  * Eyetem Bundles (10/25/50)
  * 45 Island Unlocks

The plugin's DataPackage embeds this file at build time, so the plugin's
PickNextTarget can only resolve item ids that are present here. Run this
script whenever the synthetic item set changes, then rebuild the plugin
so the new resource is bundled.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "world" / "demontides" / "data"

items_json = json.loads((DATA / "items.json").read_text(encoding="utf-8"))
locs_json  = json.loads((DATA / "locations.json").read_text(encoding="utf-8"))
islands_json = json.loads((DATA / "islands.json").read_text(encoding="utf-8"))

items_table = list(items_json["items"])

# --- Synthetic additions (must mirror items.py) ---
CLASSIC_HEAD_GUID = "1cb56e49-96e5-4e9b-a055-f17f74c9906a"
CLASSIC_BODY_GUID = "21f7e630-f58d-4888-9ae9-7fa135f717c9"

extras = [
    {"id": 12700202, "name": "Beebz Head Default",       "guids": [CLASSIC_HEAD_GUID]},
    {"id": 12700203, "name": "Beebz Body Default",       "guids": [CLASSIC_BODY_GUID]},
    {"id": 12700204, "name": "Eyetem Bundle (10)",       "guids": ["ap-eyetem-bundle-10"]},
    {"id": 12700205, "name": "Eyetem Bundle (25)",       "guids": ["ap-eyetem-bundle-25"]},
    {"id": 12700206, "name": "Eyetem Bundle (50)",       "guids": ["ap-eyetem-bundle-50"]},
]

ISLAND_UNLOCK_BASE_ID = 12700300
for i, island_id in enumerate(islands_json["islands"]):
    extras.append({
        "id":    ISLAND_UNLOCK_BASE_ID + i,
        "name":  f"Island Unlock: {island_id.split('_', 3)[-1]}",
        "guids": [f"ap-island-unlock-{island_id}"],
    })

# Kappernian Baby Token — one progression item with 9 copies. Each copy gets a
# unique synthetic GUID so guid_to_item_id stays one-to-one.
BABY_TOKEN_ID = 12700345
extras.append({
    "id":    BABY_TOKEN_ID,
    "name":  "Kappernian Baby Token",
    "guids": [f"ap-baby-token-{i}" for i in range(9)],
})

# Kappernian Baby Token — single item, qty 9 (one synthetic GUID per copy).
BABY_TOKEN_ID = 12700345
extras.append({
    "id":    BABY_TOKEN_ID,
    "name":  "Kappernian Baby Token",
    "guids": [f"ap-baby-token-{i}" for i in range(9)],
})

items_table.extend(extras)

# Rebuild the convenience maps.
guid_to_location_id = {lo["guid"]: lo["id"] for lo in locs_json["locations"]}
item_id_to_guids    = {it["id"]: it["guids"] for it in items_table}
guid_to_item_id     = {}
for it in items_table:
    for guid in it["guids"]:
        guid_to_item_id[guid] = it["id"]

out_path = DATA / "guid_to_id.json"
out_path.write_text(json.dumps({
    "guid_to_item_id":     guid_to_item_id,
    "guid_to_location_id": guid_to_location_id,
    "item_id_to_guids":    {str(k): v for k, v in item_id_to_guids.items()},
}, indent=2), encoding="utf-8")
print(f"Wrote {out_path}")
print(f"  items in pool: {len(items_table)} (synthetics added: {len(extras)})")
print(f"  guid_to_item_id entries: {len(guid_to_item_id)}")
print(f"  item_id_to_guids entries: {len(item_id_to_guids)}")
