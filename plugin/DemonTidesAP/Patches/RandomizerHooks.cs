using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using BepInEx;
using HarmonyLib;

namespace DemonTidesAP.Patches;

/// <summary>
/// Postfix on GenerateRandomizerDictionary. We bypass the dict-driven grant model
/// entirely — instead of trying to map every location to the AP-routed item via
/// the dict (which has a 1:1 inverse-key constraint and can't represent
/// cross-player items), we:
///   1. Set every dict entry to identity (locationGuid -> locationGuid),
///   2. Set randomizerActive = true so the save UI treats this as a randomizer save,
///   3. Suppress UnlockItem.Unlock for in-pool chests (<see cref="UnlockItemUnlockHook"/>),
///   4. Grant items via a synthetic UnlockItem (<see cref="DemonTidesAP.GrantHelper"/>).
/// Effect: no dict collisions are possible, cross-player items handled cleanly,
/// rotation can pick any candidate without coordination constraints.
/// </summary>
[HarmonyPatch(typeof(Fabraz.SaveData.SaveData), nameof(Fabraz.SaveData.SaveData.GenerateRandomizerDictionary))]
public static class RandomizerHooks
{
    // Tutorial-event GUIDs from dumps/v1/events_resolved.json. Setting all of
    // these to true in the new save's worldState skips intro cutscenes.
    private static readonly string[] TutorialEventGuids = new[]
    {
        "8b8ded11-4746-4b96-b625-14f8dbf710be", // Event_Ruins_Tutorial_Cleared
        "f98708d8-5968-45d3-857c-2f097f9e543a", // Event_Ruins_Tutorial_Cutscene_Intro
        "5150cf43-84b0-44df-bbe2-0479accffbb5", // Event_Ruins_Tutorial_Cutscene_Crew1
        "bd7a7cbc-0d5b-4889-af90-11fbe512517d", // Event_Ruins_Tutorial_Cutscene_Crew2
        "bb267600-763a-4150-ab50-b54c33311cfa", // Event_Ruins_Tutorial_Cutscene_Luci
        "38e70308-f8c1-42ff-82e9-225b1c4e0c91", // Event_Ruins_Tutorial_Cutscene_DK
        "ecb475ba-dd9b-4497-ab53-d08c26be657b", // Event_Ruins_Tutorial_Cutscene_Midgi
    };

    [HarmonyPostfix]
    public static void Postfix(Fabraz.SaveData.SaveData __instance)
    {
        // Lazy-create the grant helper on main thread and flip the ready flag
        // so any cross-player items received during the main menu now get
        // drained and granted into the loaded save. A direct drain runs in
        // addition to the flag — for an existing save the counter in worldInts
        // skips items we've already granted; for a brand-new save the counter
        // is 0 and we re-grant every item the AP slot has ever received
        // (async / save-corruption recovery).
        DemonTidesAP.GrantHelper.EnsureCreated();
        DemonTidesAP.MessageOverlay.EnsureCreated();
        DemonTidesAP.ConnectionMenu.EnsureCreated();
        DemonTidesAP.GrantHelper.ReadyToGrant = true;
        try { Plugin.Client?.DrainReceivedItems(); }
        catch (Exception drainEx)
        {
            Plugin.Log?.LogError($"[Hook] DrainReceivedItems on save load threw: {drainEx}");
        }

        // Cover the case where the player loads a save that already has Ragnar
        // beaten — SetWorldStateHook won't fire on load, so check here.
        try { Plugin.Client?.CheckAndSendVictory(); }
        catch (Exception victoryEx)
        {
            Plugin.Log?.LogError($"[Hook] CheckAndSendVictory on save load threw: {victoryEx}");
        }

        var randDict = __instance.randomizerDictionary;
        var unrandDict = __instance.unrandomizerDictionary;
        if (randDict is null || unrandDict is null)
        {
            Plugin.Log?.LogError("[Hook] randomizerDictionary or unrandomizerDictionary is null. Aborting setup.");
            return;
        }

        DumpVanilla(randDict);

        // Force the dict to identity. This means if the game's GetRandomizedItem<T>
        // is ever consulted (e.g., for an out-of-pool chest or our own synthetic
        // UnlockItem), it returns the same item — no surprise swaps.
        try
        {
            int vanillaCount = randDict.Count;
            randDict.Clear();
            unrandDict.Clear();
            if (Plugin.DataPkg is not null)
            {
                foreach (var guid in Plugin.DataPkg.GuidToLocationId.Keys)
                {
                    randDict.Add(guid, guid);
                    unrandDict.Add(guid, guid);
                }
            }
            __instance.randomizerActive = true;
            Plugin.Log?.LogInfo(
                $"[Hook] Dict set to identity ({randDict.Count} entries, replaced {vanillaCount} vanilla). randomizerActive=true. " +
                "Grants are routed through UnlockItem.Unlock hook + synthetic UnlockItem.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] Failed to install identity dict: {e}");
        }

        if (Plugin.Settings?.QuickStart.Value == true)
            ApplyQuickStart(__instance);

        ApplyStartingOutfitOnce(__instance);

        SyncApServerSidecar(__instance);

        ApplyStartingIslands(__instance);
    }

    /// <summary>
    /// Plant the slot_data-supplied starting island bits onto this save's
    /// worldInts bitfield. Idempotent — IslandLockManager.SetUnlocked is a
    /// no-op if the bit's already set. Runs on every save load so a fresh
    /// save (no bits yet) gets the seed's starting set, and existing saves
    /// are reaffirmed harmlessly.
    /// </summary>
    private static void ApplyStartingIslands(Fabraz.SaveData.SaveData saveData)
    {
        try
        {
            var client = Plugin.Client;
            if (client is null) return;
            // Story/lore (Narrative) scenes are unlocked from the start,
            // independent of the island-pool config (runs even on a
            // 0-starting-island seed). Scenes that double as a gated pool
            // island's mapping are skipped (SceneToIsland) so we don't surface
            // a checkpoint the island-load gate will leave empty.
            IslandLockManager.MarkStoryScenesVisited(saveData, client.SceneToIsland, client.AllIslands);
            if (client.AllIslands.Count == 0 || client.StartingIslands.Count == 0) return;
            IslandLockManager.ApplyStartingIslands(
                saveData, client.AllIslands, client.StartingIslands, client.IslandToScene);
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] ApplyStartingIslands failed: {e}");
        }
    }

    /// <summary>
    /// Per-save AP server-info sidecar. We store a random UID inside the save
    /// (worldInts) and a matching JSON file at
    /// <c>{Paths.ConfigPath}/DemonTidesAP/saves/&lt;uid&gt;.json</c>. On every save
    /// load:
    ///   * If the save already has a UID + matching sidecar exists, we apply
    ///     those server values to ApSettings and kick off an auto-reconnect.
    ///     The player doesn't have to re-enter anything.
    ///   * If the save is brand new and we're already connected (the player
    ///     came in via ConnectionMenu), we generate a fresh UID and write the
    ///     current ApSettings out as the sidecar.
    ///   * If a UID exists but the sidecar is missing (config wipe / new
    ///     install with old saves) we recreate it from current ApSettings.
    /// </summary>
    private const string SaveUidWorldIntKey = "demontides-ap-save-uid";

    private static string SidecarPathFor(int uid) =>
        Path.Combine(Paths.ConfigPath, "DemonTidesAP", "saves", $"{uid}.json");

    private sealed class ServerSidecar
    {
        public string Host { get; set; } = "";
        public int Port { get; set; }
        public string Slot { get; set; } = "";
        public string Password { get; set; } = "";
    }

    private static void SyncApServerSidecar(Fabraz.SaveData.SaveData saveData)
    {
        try
        {
            var settings = Plugin.Settings;
            var client = Plugin.Client;
            if (settings is null || client is null) return;

            // 1) If the save has a UID + sidecar, apply the sidecar values to
            //    the live settings so subsequent loads use the same server
            //    even if BepInEx config was changed in the meantime.
            bool hasUid = saveData.TryGetWorldInt(SaveUidWorldIntKey, out var uid);
            if (hasUid)
            {
                var path = SidecarPathFor(uid);
                if (File.Exists(path))
                {
                    try
                    {
                        var sc = JsonSerializer.Deserialize<ServerSidecar>(File.ReadAllText(path));
                        if (sc is not null && !string.IsNullOrWhiteSpace(sc.Slot))
                        {
                            settings.ServerHost.Value = sc.Host;
                            settings.ServerPort.Value = sc.Port;
                            settings.SlotName.Value = sc.Slot;
                            settings.Password.Value = sc.Password ?? "";
                            settings.Enabled.Value = true;
                            Plugin.Log?.LogInfo(
                                $"[Hook] Applied sidecar uid={uid} ({sc.Host}:{sc.Port} as '{sc.Slot}').");
                        }
                    }
                    catch (Exception scEx)
                    {
                        Plugin.Log?.LogWarning($"[Hook] Sidecar uid={uid} unreadable: {scEx.Message}");
                    }
                }
            }
            else
            {
                uid = new Random().Next(1, int.MaxValue);
                saveData.SetWorldInt(SaveUidWorldIntKey, uid);
                Plugin.Log?.LogInfo($"[Hook] Generated new AP save uid={uid}.");
            }

            // 2) Auto-connect: any randomizer-active save loaded without a live
            //    AP connection triggers a connect attempt using the current
            //    settings (which may have just been overwritten by the sidecar
            //    above, or are whatever the user has in their BepInEx config).
            //    Covers legacy saves with no UID/sidecar AND fresh post-quit reloads.
            if (saveData.randomizerActive
                && !client.IsConnected
                && settings.Enabled.Value
                && !string.IsNullOrWhiteSpace(settings.SlotName.Value))
            {
                Plugin.Log?.LogInfo(
                    $"[Hook] Auto-connecting AP on save load -> {settings.ServerHost.Value}:{settings.ServerPort.Value} as '{settings.SlotName.Value}'.");
                _ = Task.Run(() => client.TryConnectAsync());
            }

            // 3) If we have a UID but no sidecar yet, write one now so future
            //    loads (after BepInEx config drift) still hit the right server.
            //    Only write if the current settings actually look usable.
            var sidecarPath = SidecarPathFor(uid);
            if (!File.Exists(sidecarPath) && !string.IsNullOrWhiteSpace(settings.SlotName.Value))
            {
                WriteSidecar(uid, settings);
            }
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] SyncApServerSidecar failed: {e}");
        }
    }

    private static void WriteSidecar(int uid, ApSettings settings)
    {
        try
        {
            var path = SidecarPathFor(uid);
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            var sc = new ServerSidecar
            {
                Host = settings.ServerHost.Value,
                Port = settings.ServerPort.Value,
                Slot = settings.SlotName.Value,
                Password = settings.Password.Value ?? "",
            };
            File.WriteAllText(path, JsonSerializer.Serialize(sc, new JsonSerializerOptions { WriteIndented = true }));
            Plugin.Log?.LogInfo($"[Hook] Wrote AP server sidecar uid={uid} -> {path}.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] WriteSidecar uid={uid} failed: {e}");
        }
    }

    /// <summary>
    /// First time this save is loaded under our plugin, grant + equip the
    /// seed's starting outfit GUIDs (from slot_data). A worldState marker
    /// guarantees we only do this once per save — subsequent loads no-op.
    /// Classic head/body are NOT granted here — when random_starting_outfit is
    /// on the world substitutes them into the AP item pool, so they're
    /// findable in chests like any other outfit.
    /// </summary>
    private const string StartingOutfitAppliedMarker = "demontides-ap-starting-outfit-applied";

    private static void ApplyStartingOutfitOnce(Fabraz.SaveData.SaveData saveData)
    {
        try
        {
            if (saveData.TryGetWorldState(StartingOutfitAppliedMarker, out var already) && already)
                return;

            var client = Plugin.Client;
            if (client is null) return;

            var head = client.StartingHeadGuid;
            var body = client.StartingBodyGuid;
            if (head is null && body is null)
            {
                // Mark anyway so we don't re-check every load.
                saveData.SetWorldState(StartingOutfitAppliedMarker, true);
                return;
            }

            var helper = DemonTidesAP.GrantHelper.Instance;

            if (head is not null)
            {
                helper?.GrantOnMainThread(head, "Starting Head");
                saveData.EquippedHead = head;
            }
            if (body is not null)
            {
                helper?.GrantOnMainThread(body, "Starting Body");
                saveData.EquippedBody = body;
            }

            saveData.SetWorldState(StartingOutfitAppliedMarker, true);
            Plugin.Log?.LogInfo(
                $"[Hook] Starting outfit applied — head={head ?? "(default)"}, body={body ?? "(default)"}. " +
                "(Classic head/body are findable in the AP pool when random_starting_outfit is on.)");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] ApplyStartingOutfitOnce failed: {e}");
        }
    }

    private static void ApplyQuickStart(Fabraz.SaveData.SaveData saveData)
    {
        try
        {
            foreach (var guid in TutorialEventGuids)
                saveData.SetWorldState(guid, true);
            Plugin.Log?.LogInfo($"[QuickStart] Fired {TutorialEventGuids.Length} tutorial events — intro should be skipped on this save.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[QuickStart] Failed to set tutorial events: {e}");
        }
    }

    private static void DumpVanilla(RotaryHeart.Lib.SerializableDictionary.SerializableDictionaryBase<string, string> dict)
    {
        try
        {
            var managed = new Dictionary<string, string>(dict.Count);
            foreach (var kv in dict)
                managed[kv.Key] = kv.Value;

            var dumpPath = Path.Combine(Paths.ConfigPath, "DemonTidesAP", "vanilla_dump.json");
            Directory.CreateDirectory(Path.GetDirectoryName(dumpPath)!);
            File.WriteAllText(dumpPath, JsonSerializer.Serialize(
                new { entryCount = managed.Count, mapping = managed },
                new JsonSerializerOptions { WriteIndented = true }));
            Plugin.Log?.LogInfo($"[Hook] Dumped {managed.Count} vanilla entries to {dumpPath}.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] Vanilla dump failed: {e}");
        }
    }
}
