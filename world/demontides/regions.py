"""Demon Tides AP world — region graph.

4 main regions: Menu -> Lokitana -> Shiverbeaks -> Thuintir -> Special.
Each holds its own locations from LOCATIONS_BY_REGION.
"""
from __future__ import annotations

from BaseClasses import MultiWorld, Region

from .locations import DemonTidesLocation, LOCATIONS_BY_REGION
from .rules import (
    can_leave_lokitana,
    can_leave_shiverbeaks,
    can_enter_special,
)


REGION_NAMES = ("Menu", "Lokitana", "Shiverbeaks", "Thuintir", "Special")


def create_regions(multiworld: MultiWorld, player: int) -> None:
    """Build the region graph for one player slot."""
    regions = {
        name: Region(name, player, multiworld) for name in REGION_NAMES
    }

    # Attach locations to their region (Menu has none; Special holds the goal event).
    for region_name in ("Lokitana", "Shiverbeaks", "Thuintir", "Special"):
        bucket = LOCATIONS_BY_REGION.get(region_name, [])
        region = regions[region_name]
        for rec in bucket:
            loc = DemonTidesLocation(player, rec.name, rec.code, region)
            region.locations.append(loc)

    # Connect Menu -> Lokitana (free).
    regions["Menu"].connect(regions["Lokitana"])

    # Lokitana -> Shiverbeaks (Jester slot + 10 gears).
    regions["Lokitana"].connect(
        regions["Shiverbeaks"],
        rule=lambda state: can_leave_lokitana(state, player),
    )

    # Shiverbeaks -> Thuintir (Tridentarius slot + 20 gears).
    regions["Shiverbeaks"].connect(
        regions["Thuintir"],
        rule=lambda state: can_leave_shiverbeaks(state, player),
    )

    # Thuintir -> Special (Roc slot + 35 gears).
    regions["Thuintir"].connect(
        regions["Special"],
        rule=lambda state: can_enter_special(state, player),
    )

    for region in regions.values():
        multiworld.regions.append(region)
