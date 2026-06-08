"""Demon Tides AP world — access rules.

v1: region-only gating. Each region transition requires:
  1. The previous region's boss-reward talisman slot (= the boss being defeated)
  2. A gear count threshold (matches the vanilla `Event_*_GoldenGearsEnough` events)

v2+ design intent: capability-grouped predicates (e.g., `has_any_bat_form`) for
intra-region gating. See the auto-memory for `ap-logic-capability-grouping`.
"""
from __future__ import annotations

from BaseClasses import CollectionState

from .items import GEAR_ITEM_NAME, island_unlock_name


# Boss-reward composite prerequisites. Each tuple is the set of island ids
# whose unlocks must all be held before the boss-reward location is in logic.
# Sources: Demon Tides Walkthrough parts 2-4. King's Landing (Tridentarius)
# and Naval Conflict (Roc) are non-pool prereqs treated as always-accessible,
# so they aren't listed here.
BOSS_PREREQ_ISLANDS: dict[str, tuple[str, ...]] = {
    "TalismanItemSlotDataJester": (
        "Level_Ruins_9_JesterMinery",
        "Level_Ruins_11_JesterJuicery",
        "Level_Ruins_13_JesterLeviathan",
    ),
    "TalismanItemSlotDataTridentarius": (
        "Level_Frigid_3_Tundra1",       # Red Forest
        "Level_Frigid_13_Volcano2",     # Giant's Fire small switch island
    ),
    "TalismanItemSlotDataRoc": (
        "Level_Golden_14_MushroomVillage",  # Tartar Village
        "Level_Golden_11_BirdGaol",         # Avian Gaol
    ),
}


# Altar of Hands (Lokitana) — `Talisman - Human - BubbleWhite` lives in the
# `Micro_Ruins_5_HandAltar` scene; activating its 3 hands requires reaching
# specific Ruins islands. The hands set `Event_Ruins_RelicCrystal{Red,Green,Blue}`;
# once all 3 are set the altar unlocks the reward chest. We don't know which
# colour lives where, but having ALL 3 host islands unlocked guarantees the
# altar is solvable.
ALTAR_OF_HANDS_LOCATION = "Talisman - Human - BubbleWhite"
ALTAR_OF_HANDS_ISLANDS: tuple[str, ...] = (
    "Level_Ruins_2_Outpost",         # Stacked Outpost
    "Level_Ruins_9_JesterMinery",    # Jester's Minery
    "Level_Ruins_5_WarehouseIsland", # Smuggler's Den
)


# Kappernian babies — the all-9 turn-in reward (Dimension Hop) lives at the
# Narrative_Frigid_3_KappernianSprings hub scene and is the vanilla payout
# for collecting all 9 baby rescues. Gate it on holding all 9 baby tokens.
KAPPERNIAN_REWARD_LOCATION = "Talisman - Human - Dimension Hop"
KAPPERNIAN_BABY_TOKEN_NAME = "Kappernian Baby Token"
KAPPERNIAN_BABY_TOKEN_REQUIRED = 9


def has_all_baby_tokens(state: CollectionState, player: int) -> bool:
    return state.count(KAPPERNIAN_BABY_TOKEN_NAME, player) >= KAPPERNIAN_BABY_TOKEN_REQUIRED


def has_island(state: CollectionState, player: int, island_id: str) -> bool:
    """True if the player holds (or starts with) the unlock for the island."""
    return state.has(island_unlock_name(island_id), player)


def has_all_islands(state: CollectionState, player: int, islands: tuple[str, ...]) -> bool:
    return all(has_island(state, player, i) for i in islands)


# Boss-reward talisman slot items (the canonical proof a region's boss was beaten).
SLOT_JESTER       = "TalismanItemSlotDataJester"
SLOT_TRIDENTARIUS = "TalismanItemSlotDataTridentarius"
SLOT_ROC          = "TalismanItemSlotDataRoc"

# Vanilla gear-count thresholds (4 gates: 10, 20, 35, 45).
GEARS_LEAVE_LOKITANA    = 10  # Event_Ruins_GoldenGearsEnough
GEARS_LEAVE_SHIVERBEAKS = 20  # Event_Frigid_GoldenGearsEnough
GEARS_ENTER_SPECIAL     = 35  # Event_Ragnar_GoldenGearsEnough
GEARS_ALL_COLLECTED     = 45  # Event_Vindra_GoldenGearsEnough


def has_gears(state: CollectionState, player: int, n: int) -> bool:
    """Player has at least n Golden Gears."""
    return state.count(GEAR_ITEM_NAME, player) >= n


def can_leave_lokitana(state: CollectionState, player: int) -> bool:
    # Beat Jester (= have his slot reward) AND collect 10 gears.
    return state.has(SLOT_JESTER, player) and has_gears(state, player, GEARS_LEAVE_LOKITANA)


def can_leave_shiverbeaks(state: CollectionState, player: int) -> bool:
    # Must already be able to access Shiverbeaks (transitively requires Jester+10).
    # Plus Tridentarius slot AND 20 gears.
    return (
        can_leave_lokitana(state, player)
        and state.has(SLOT_TRIDENTARIUS, player)
        and has_gears(state, player, GEARS_LEAVE_SHIVERBEAKS)
    )


def can_enter_special(state: CollectionState, player: int) -> bool:
    # Roc slot + 35 gears (matches the vanilla Ragnar-castle unlock condition).
    return (
        can_leave_shiverbeaks(state, player)
        and state.has(SLOT_ROC, player)
        and has_gears(state, player, GEARS_ENTER_SPECIAL)
    )


def can_complete_game(
    state: CollectionState, player: int, goal: int, gear_hunt_count: int
) -> bool:
    """The seed is beatable.

    - goal=0 (ragnar_kill): reach Special. The 35-gear gate is already implicit
      in can_enter_special, no additional gear count enforced.
    - goal=1 (gear_hunt): have at least gear_hunt_count Golden Gears. Ragnar is
      NOT required — the player wins by collecting gears anywhere they're
      reachable in logic.
    """
    if goal == 1:
        return has_gears(state, player, gear_hunt_count)
    return can_enter_special(state, player)
