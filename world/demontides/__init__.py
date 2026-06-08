"""Demon Tides Archipelago world.

v1: region-only gating. 246 location/item pool (1:1 with the vanilla randomizer).
Item integrations follow the vanilla `Fabraz.SaveData.SaveData.randomizerDictionary`
shape; the BepInEx plugin overlays this seed onto the live game.
"""
from __future__ import annotations

from BaseClasses import ItemClassification, Tutorial
from worlds.AutoWorld import WebWorld, World

from BaseClasses import ItemClassification

from .items import (
    BABY_TOKEN_COUNT,
    BABY_TOKEN_NAME,
    CLASSIC_BODY_GUID,
    CLASSIC_BODY_NAME,
    CLASSIC_HEAD_GUID,
    CLASSIC_HEAD_NAME,
    DemonTidesItem,
    EYETEM_BUNDLE_LARGE_NAME,
    EYETEM_BUNDLE_MEDIUM_NAME,
    EYETEM_BUNDLE_SMALL_NAME,
    GAME_NAME,
    GEAR_ITEM_NAME,
    ISLAND_IDS,
    ISLAND_TO_SCENE,
    ITEM_TABLE,
    ITEM_NAME_TO_ID,
    LOCATION_TO_ISLAND,
    island_unlock_name,
    make_item,
)
from .locations import (
    DemonTidesLocation,
    LOCATION_NAME_TO_ID,
)
from .options import DemonTidesOptions
from .regions import create_regions
from .rules import (
    ALTAR_OF_HANDS_ISLANDS,
    ALTAR_OF_HANDS_LOCATION,
    BOSS_PREREQ_ISLANDS,
    KAPPERNIAN_REWARD_LOCATION,
    can_complete_game,
    has_all_baby_tokens,
    has_all_islands,
    has_island,
)


class DemonTidesWeb(WebWorld):
    theme = "ocean"
    tutorials = [
        Tutorial(
            tutorial_name="Setup Guide",
            description="A guide to setting up Demon Tides for Archipelago.",
            language="English",
            file_name="setup_en.md",
            link="setup/en",
            authors=["Skuldier"],
        )
    ]


class DemonTidesWorld(World):
    """Demon Tides (Fabraz, 2025). Sequel to Demon Turf."""
    game = GAME_NAME
    options_dataclass = DemonTidesOptions
    options: DemonTidesOptions
    topology_present = True
    web = DemonTidesWeb()

    item_name_to_id = ITEM_NAME_TO_ID
    location_name_to_id = LOCATION_NAME_TO_ID

    def create_item(self, name: str) -> DemonTidesItem:
        return make_item(name, self.player)

    def generate_early(self) -> None:
        """Resolve seed-time choices (starting outfit, starting islands) once
        so create_items, set_rules, and fill_slot_data all see the same values
        without re-rolling self.random."""
        self._starting_head_guid: str | None = None
        self._starting_body_guid: str | None = None
        if self.options.random_starting_outfit.value:
            self._starting_head_guid, self._starting_body_guid = self._pick_random_starting_outfit()

        # Island unlocks: pick N islands to start unlocked. The rest get their
        # `Island Unlock: X` item placed in the AP pool. Fully random — no
        # per-region quota.
        count = max(0, min(int(self.options.starting_islands.value), len(ISLAND_IDS)))
        all_islands = list(ISLAND_IDS)
        self.random.shuffle(all_islands)
        self._starting_islands: list[str] = sorted(all_islands[:count])
        self._pool_islands: list[str]     = sorted(all_islands[count:])

    def create_regions(self) -> None:
        create_regions(self.multiworld, self.player)

    def create_items(self) -> None:
        # 246 items / 246 locations baseline. When random_starting_outfit is on,
        # we remove the rolled starting head + body from the pool (the player
        # already has them equipped at save start) and put the Classic head +
        # Classic body in their place — so Classic is findable in chests for
        # this seed. Net count stays exactly 246.
        skip_guids: set[str] = set()
        add_classic_head = False
        add_classic_body = False
        if self._starting_head_guid is not None:
            skip_guids.add(self._starting_head_guid)
            add_classic_head = True
        if self._starting_body_guid is not None:
            skip_guids.add(self._starting_body_guid)
            add_classic_body = True

        bundle_names = {
            EYETEM_BUNDLE_SMALL_NAME,
            EYETEM_BUNDLE_MEDIUM_NAME,
            EYETEM_BUNDLE_LARGE_NAME,
        }
        all_unlock_names = {island_unlock_name(i) for i in ISLAND_IDS}
        baby_token_name = BABY_TOKEN_NAME

        pool: list = []
        for rec in ITEM_TABLE.values():
            # Don't include Classic head/body unless we're substituting them in.
            if rec.name == CLASSIC_HEAD_NAME and not add_classic_head:
                continue
            if rec.name == CLASSIC_BODY_NAME and not add_classic_body:
                continue
            # Eyetem bundles + island unlocks + baby tokens are injected
            # separately so we control their counts (and, for bundles +
            # unlocks, the filler swap-out).
            if rec.name in bundle_names or rec.name in all_unlock_names or rec.name == baby_token_name:
                continue
            # Skip the rolled starting outfits — the player gets them free.
            if any(g in skip_guids for g in rec.guids):
                continue
            for _ in range(rec.quantity):
                pool.append(make_item(rec.name, self.player))

        # Now inject the special items: 25 Eyetem Bundles + one Island Unlock
        # per non-starting island. Each new item costs one filler-class swap-out
        # so the pool stays at exactly 246 = our location count.
        bundle_plan = (
            (EYETEM_BUNDLE_SMALL_NAME,  10),
            (EYETEM_BUNDLE_MEDIUM_NAME, 10),
            (EYETEM_BUNDLE_LARGE_NAME,   5),
        )
        bundles_to_add = sum(qty for _, qty in bundle_plan)
        unlock_names = [island_unlock_name(i) for i in self._pool_islands]
        unlocks_to_add = len(unlock_names)
        # We added 9 new visible Baby Rescue locations (their twin token-source
        # locations are filled by pre_fill). Keep 9 extra filler items in the
        # pool to land random rewards on those rescues — reduce the swap by 9.
        total_swaps = max(0, bundles_to_add + unlocks_to_add - BABY_TOKEN_COUNT)

        filler_indices = [
            i for i, it in enumerate(pool)
            if it.classification == ItemClassification.filler
        ]
        if len(filler_indices) < total_swaps:
            raise RuntimeError(
                f"Demon Tides: not enough filler items to swap out for "
                f"{total_swaps} injected items ({bundles_to_add} bundles + "
                f"{unlocks_to_add} island unlocks); only {len(filler_indices)} filler available."
            )
        self.random.shuffle(filler_indices)
        drop = set(filler_indices[:total_swaps])
        pool = [it for i, it in enumerate(pool) if i not in drop]

        for name, qty in bundle_plan:
            for _ in range(qty):
                pool.append(make_item(name, self.player))
        for name in unlock_names:
            pool.append(make_item(name, self.player))

        # Baby tokens are placed by `pre_fill` directly onto the 9 phantom
        # "Baby Token Source: X" locations — they aren't part of the random
        # AP fill. The 9 visible "Baby Rescue: X" locations get the standard
        # random items (the filler we kept by reducing the swap count above).

        self.multiworld.itempool += pool

    def pre_fill(self) -> None:
        """Force the 9 Kappernian Baby Tokens onto the 9 hidden token-source
        locations. AP's normal placement then fills the rest of the pool
        around them. The visible Baby Rescue locations stay random."""
        player = self.player
        for suffix in (
            "ChumNest", "Runa", "BabyRescue",
            "Tundra1", "Tundra2Burg", "Volcano1",
            "SewerRuins", "FloodedMonastery", "MushroomVillage",
        ):
            try:
                loc = self.multiworld.get_location(f"Baby Token Source: {suffix}", player)
            except KeyError:
                continue
            token = make_item(BABY_TOKEN_NAME, player)
            loc.place_locked_item(token)

    def set_rules(self) -> None:
        goal = int(self.options.goal.value)
        gear_hunt_count = int(self.options.gear_hunt_count.value)
        player = self.player
        starting = set(self._starting_islands)

        # Per-location island gates. Locations whose physical home island isn't
        # pre-unlocked require the corresponding `Island Unlock: X` item. Hub /
        # shop locations (no island mapping) stay reachable via region rules.
        for loc_rec in self.multiworld.get_locations(player):
            island = LOCATION_TO_ISLAND.get(loc_rec.name)
            if island is None or island in starting:
                continue
            island_local = island  # bind for the closure
            loc_rec.access_rule = (lambda state, _i=island_local: has_island(state, player, _i))

        # Boss-reward composite gates — Jester/Tridentarius/Roc require their
        # prereq islands to be reachable too (matches vanilla event chain).
        # Altar of Hands gates Talisman - Human - BubbleWhite by the 3
        # Lokitana islands that physically host the 3 RelicCrystal hands.
        composite_rules: list[tuple[str, tuple[str, ...]]] = list(BOSS_PREREQ_ISLANDS.items())
        composite_rules.append((ALTAR_OF_HANDS_LOCATION, ALTAR_OF_HANDS_ISLANDS))
        for loc_name, prereqs in composite_rules:
            try:
                loc = self.multiworld.get_location(loc_name, player)
            except KeyError:
                continue
            # Trim prereqs that are pre-unlocked (they'd always be true).
            gated = tuple(p for p in prereqs if p not in starting)
            if not gated:
                continue
            existing = loc.access_rule
            gated_local = gated
            loc.access_rule = (
                lambda state, _existing=existing, _gated=gated_local:
                    _existing(state) and has_all_islands(state, player, _gated)
            )

        # Kappernian babies all-9 turn-in reward — Dimension Hop is reachable
        # only with all 9 baby tokens in hand.
        try:
            reward_loc = self.multiworld.get_location(KAPPERNIAN_REWARD_LOCATION, player)
            existing = reward_loc.access_rule
            reward_loc.access_rule = (
                lambda state, _existing=existing:
                    _existing(state) and has_all_baby_tokens(state, player)
            )
        except KeyError:
            pass

        self.multiworld.completion_condition[player] = (
            lambda state: can_complete_game(state, player, goal, gear_hunt_count)
        )

    def _pick_random_starting_outfit(self) -> tuple[str | None, str | None]:
        """Pick one Beebz Body and one Beebz Head GUID from the catalog for
        this seed. Filters out '*Variant' filler outfits so the starting look
        leans toward the base/distinct sets — variants still drop normally."""
        heads: list[str] = []
        bodies: list[str] = []
        for rec in ITEM_TABLE.values():
            if rec.name.endswith(" Variant"):
                continue
            if rec.name.startswith("Beebz Head") and rec.guids:
                heads.append(rec.guids[0])
            elif rec.name.startswith("Beebz Body") and rec.guids:
                bodies.append(rec.guids[0])
        head_guid = self.random.choice(heads) if heads else None
        body_guid = self.random.choice(bodies) if bodies else None
        return head_guid, body_guid

    def fill_slot_data(self) -> dict:
        """Slot data sent to the connecting client.
        The plugin uses these to know the chosen goal + threshold at runtime.
        """
        data: dict = {
            "goal": int(self.options.goal.value),
            "gear_hunt_count": int(self.options.gear_hunt_count.value),
            "death_link": bool(self.options.death_link.value),
            # Version is bumped manually when the protocol changes.
            "world_version": 5,
            # Island unlock data — `all_islands` is the canonical 45-element
            # ordered list (matches item id `12700300 + index`); the plugin
            # uses index-in-this-list as the bit position. `island_to_scene`
            # is used by the plugin's scene-load gate (phase 3).
            "all_islands": list(ISLAND_IDS),
            "starting_islands": list(self._starting_islands),
            "island_to_scene": dict(ISLAND_TO_SCENE),
        }
        if self._starting_head_guid is not None:
            data["starting_head_guid"] = self._starting_head_guid
        if self._starting_body_guid is not None:
            data["starting_body_guid"] = self._starting_body_guid
        return data
