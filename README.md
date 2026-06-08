# Demon Tides — Archipelago

Archipelago multiworld randomizer integration for **[Demon Tides](https://store.steampowered.com/app/2585890/Demon_Tides/)** (Fabraz).

> ⚠️ **Pre-release v0.0.1 — for testing.** Expect rough edges. Please report bugs
> via the issue tracker.

This repository contains two halves:

| Path | What it is |
|------|-----------|
| [`world/demontides/`](world/demontides) | The Archipelago **apworld** (Python) — item/location pool, logic, and options. Runs on the AP generator/server. |
| [`plugin/DemonTidesAP/`](plugin/DemonTidesAP) | The **BepInEx 6 (IL2CPP)** plugin (C#) that connects the running game to an AP server, intercepts chests/shops, and applies received items. |
| [`scripts/`](scripts) | Data-generation helpers used during development to derive the world's item/location tables. |

---

## Installation (testers)

You need **both** pieces: the apworld (host side) and the plugin (your game).

### 1. The apworld (whoever generates the seed)

1. Download `demontides.apworld` from the [latest release](../../releases).
2. Drop it into your Archipelago install's `custom_worlds/` folder (or run it through
   the Archipelago Launcher → *Install APWorld*).
3. Add a Demon Tides YAML to your `Players/` folder (generate a template from the
   Launcher → *Generate Template Options*).

### 2. The game plugin (every Demon Tides player)

1. Install **BepInEx 6 IL2CPP (be.755 or compatible)** into your Demon Tides folder.
   Run the game once so BepInEx generates its folders.
2. Download `DemonTidesAP.dll` from the [latest release](../../releases) and place it in
   `Demon Tides/BepInEx/plugins/`.
3. Launch the game once more to generate the config file at
   `Demon Tides/BepInEx/config/com.skuldier.demontidesap.cfg`.

### 3. Connect

Either:

- **In-game:** press **F8** on the title screen to open the connection menu, enter
  host / port / slot, and connect. *(Starting the randomizer prompts the connection
  menu automatically if you aren't connected yet.)* — or —
- **Config file:** edit `com.skuldier.demontidesap.cfg`:

  ```ini
  [Server]
  Enabled = true
  Host = archipelago.gg
  Port = 38281
  SlotName = YourSlot
  Password =
  ```

---

## Options (YAML)

| Option | Default | Notes |
|--------|---------|-------|
| `goal` | `ragnar_kill` | `ragnar_kill` (reach & beat Ragnar) or `gear_hunt` (collect N gears). |
| `gear_hunt_count` | `30` | Golden Gears required when `goal = gear_hunt` (1–45). |
| `random_starting_outfit` | `on` | Equip a random body+head on a fresh save (cosmetic). |
| `starting_islands` | `3` | How many of the 45 islands begin unlocked. The rest have an `Island Unlock: X` item in the pool. Set to `45` to disable island locking. |
| `death_link` | `off` | **Not implemented yet** — enabling currently has no effect. |

---

## Features

- Full 246-location chest/collectible pool mapped 1:1 with the vanilla randomizer.
- **Island unlock** progression — islands are gated behind `Island Unlock` items;
  start with a configurable number open.
- **Eyetem bundles** and synthetic AP rewards routed through the game's grant pipeline.
- **Kappernian baby** sidequest as AP checks (9 rescues + an all-9 turn-in gate).
- Cross-player items shown in chests and the talisman shop with recipient labels.
- All story/lore (Narrative) scene checkpoints unlocked from the start for free traversal.

## Known limitations

- **Death Link is not wired up** in the client yet (the option exists but does nothing).
- Pre-release: balancing and edge cases are still being tested.

---

## Building from source

**Plugin** (requires .NET SDK + BepInEx/Unity reference assemblies):

```sh
cd plugin/DemonTidesAP
dotnet build -c Release
```

**apworld** — zip the `world/demontides/` folder and rename to `demontides.apworld`,
or symlink it into your Archipelago `worlds/` folder for development.

---

## License

[MIT](LICENSE) © 2026 Skuldier

Demon Tides is © Fabraz. This project is an unofficial fan-made mod and is not
affiliated with or endorsed by Fabraz. No game assets or decompiled game code are
distributed in this repository.
