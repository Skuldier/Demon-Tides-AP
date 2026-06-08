"""Demon Tides AP world — location table.

246 locations, 1:1 with the game's randomizer pool slots. Each location's name
is the vanilla ItemData's `m_Name` (unique, descriptive — e.g.,
'Level_Ruins_3_RadioTowers_GoldenGear1' or 'Talisman - Spin - Updraft').
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from BaseClasses import Location


GAME_NAME = "Demon Tides"

_DATA_DIR = Path(__file__).parent / "data"
_RAW = json.loads((_DATA_DIR / "locations.json").read_text(encoding="utf-8"))

LOCATION_BASE_ID: int = _RAW["base_id"]


@dataclass(frozen=True)
class LocationRecord:
    """One in-world slot where an item can be placed."""
    name: str
    code: int
    region: str | None
    guid: str
    original_class: str


LOCATION_TABLE: Dict[str, LocationRecord] = {
    raw["name"]: LocationRecord(
        name=raw["name"],
        code=raw["id"],
        region=raw["region"],
        guid=raw["guid"],
        original_class=raw["originalItemClass"],
    )
    for raw in _RAW["locations"]
}

LOCATION_NAME_TO_ID: Dict[str, int] = {r.name: r.code for r in LOCATION_TABLE.values()}

# Region -> list of LocationRecord, for region.create() use.
LOCATIONS_BY_REGION: Dict[str, List[LocationRecord]] = defaultdict(list)
for r in LOCATION_TABLE.values():
    LOCATIONS_BY_REGION[r.region or "Special"].append(r)


class DemonTidesLocation(Location):
    game = GAME_NAME
