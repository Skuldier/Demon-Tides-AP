"""Demon Tides AP world — per-player options.

These appear in the player's YAML config and on the Archipelago setup form.
"""
from __future__ import annotations

from dataclasses import dataclass

from Options import Choice, DeathLink, PerGameCommonOptions, Range, Toggle


class DemonTidesDeathLink(DeathLink):
    """When you die, everyone who enabled Death Link dies. The reverse is also true.

    NOT IMPLEMENTED YET: the Demon Tides client does not currently send or
    receive Death Links, so enabling this option has no effect for now. Leave it
    off until a future release wires it up.
    """


class Goal(Choice):
    """How the seed is won.

    - ragnar_kill (default): reach Special and defeat Ragnar. Whatever gear
      count the vanilla progression requires to get there is implicit — there
      is no additional gear-count gate beyond it.
    - gear_hunt: collect a configurable number of Golden Gears (set via the
      gear_hunt_count option). Ragnar is NOT required.
    """
    display_name = "Goal"
    option_ragnar_kill = 0
    option_gear_hunt = 1
    default = 0


class GearHuntCount(Range):
    """Golden Gears required to win when goal = gear_hunt. Ignored otherwise.

    Demon Tides has 45 Golden Gears total, so any value from 1 to 45 is valid.
    """
    display_name = "Gear Hunt Count"
    range_start = 1
    range_end = 45
    default = 30


class RandomStartingOutfit(Toggle):
    """Pick a random Body + Head outfit at seed-generation time and equip them
    on a brand-new save. Existing saves are not modified. Default on — purely
    cosmetic, doesn't affect logic or item pool."""
    display_name = "Random Starting Outfit"
    default = 1


class StartingIslands(Range):
    """How many islands begin unlocked at save-creation time.

    Each region has 15 levels (= 45 total); we randomly pre-unlock this many
    so sphere 0 isn't empty. Remaining islands have an `Island Unlock: X`
    progression item placed in the AP pool. Set to 45 to disable the lock
    system entirely (all islands open from the start).
    """
    display_name = "Starting Islands"
    range_start = 0
    range_end = 45
    default = 3


@dataclass
class DemonTidesOptions(PerGameCommonOptions):
    goal: Goal
    gear_hunt_count: GearHuntCount
    random_starting_outfit: RandomStartingOutfit
    starting_islands: StartingIslands
    death_link: DemonTidesDeathLink
