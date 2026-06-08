using System;
using System.Collections.Generic;
using System.Linq;

namespace DemonTidesAP;

/// <summary>
/// Per-save island unlock state. 45 islands live in a two-int bitfield stored
/// in <c>SaveData.worldInts</c> at keys <c>demontides-ap-island-unlocks-lo</c>
/// (bits 0..31) and <c>-hi</c> (bits 32..44). The "starting islands" picked at
/// seed-generation time are merged in by <see cref="ApplyStartingIslands"/> so
/// they're always considered unlocked even before the save persists the bit.
///
/// Phase 2 just maintains the state and dispatches receipt-toasts. Phase 3
/// (scene-load gate, fast-travel UI gate) reads <see cref="IsUnlocked"/> at
/// runtime to allow or block in-game traversal.
/// </summary>
public static class IslandLockManager
{
    public const int  IslandCount         = 45;
    public const long IslandUnlockBaseId  = 12700300L;
    public const long IslandUnlockMaxId   = IslandUnlockBaseId + IslandCount - 1;

    private const string LoKey = "demontides-ap-island-unlocks-lo";
    private const string HiKey = "demontides-ap-island-unlocks-hi";

    /// <summary>Every "Narrative" scene in the game (kind == Narrative in the
    /// level inventory) — the story/lore hubs, crow's nests, shops, flashbacks,
    /// springs, campsite, etc. These are never gated by the island-lock system
    /// (they aren't in the 45-island pool), so we pre-flip their fast-travel
    /// "discovered" flag at save-apply so every story checkpoint is available
    /// from the start. The worldState[sceneName] flag is purely a UI/fast-travel
    /// marker — it does NOT set any story-event flags, so progression is
    /// unaffected.</summary>
    public static readonly string[] StoryScenes =
    {
        "Narrative_Frigid_2_MaskShip",
        "Narrative_Ruins_1_MerchantShips",
        "Narrative_Frigid_0_FirstLanding",
        "Narrative_Ruins_0_Tutorial",
        "Narrative_Golden_6_RagnarFlashback3",
        "Narrative_Frigid_6_HostileCrowsNest",
        "Narrative_Golden_4_CrowsNestHostile",
        "Narrative_Ruins_4_RagnarFlashback1",
        "Narrative_Frigid_5_RagnarFlashback2",
        "Narrative_Frigid_1_RunaCannon",
        "Narrative_Ruins_3_VillageRuins",
        "Narrative_Golden_3_CrowsNest",
        "Narrative_Golden_1_RunaCannon2",
        "Narrative_Golden_5_SmugglersCave",
        "Narrative_Frigid_3_KappernianSprings",
        "Narrative_Frigid_4_CrowsNest",
        "Narrative_Ruins_5_MaskShip",
        "Narrative_Ruins_2_CrowsNest",
        "Narrative_Golden_2_MaskShip",
        "Narrative_Ruins_7_Campsite",
        "Narrative_Ruins_6_CrowsNestHostile",
    };

    /// <summary>Try to interpret an AP item id as an island-unlock bit index.</summary>
    public static bool TryAsIslandUnlockIndex(long itemId, out int idx)
    {
        if (itemId >= IslandUnlockBaseId && itemId <= IslandUnlockMaxId)
        {
            idx = (int)(itemId - IslandUnlockBaseId);
            return true;
        }
        idx = -1;
        return false;
    }

    public static bool IsUnlocked(Fabraz.SaveData.SaveData save, int idx)
    {
        if (save is null || idx < 0 || idx >= IslandCount) return false;
        var (key, mask) = MaskFor(idx);
        return save.TryGetWorldInt(key, out var v) && (v & mask) != 0;
    }

    /// <summary>Set the bit for the given island. Returns true if newly set.</summary>
    public static bool SetUnlocked(Fabraz.SaveData.SaveData save, int idx)
    {
        if (save is null || idx < 0 || idx >= IslandCount) return false;
        var (key, mask) = MaskFor(idx);
        save.TryGetWorldInt(key, out var cur);
        if ((cur & mask) != 0) return false;
        save.SetWorldInt(key, cur | mask);
        return true;
    }

    /// <summary>Ensure every starting island has its bit set on this save, AND
    /// its scene-name worldState flag pre-flipped so the fast-travel UI shows
    /// the island as already-discovered (rediscovered via the diagnostic
    /// observation: visiting fires SetWorldState&lt;sceneName&gt;=true).</summary>
    public static void ApplyStartingIslands(
        Fabraz.SaveData.SaveData save,
        IReadOnlyList<string> allIslands,
        IReadOnlyList<string> startingIslands,
        IReadOnlyDictionary<string, string> islandToScene)
    {
        if (save is null || allIslands is null || startingIslands is null) return;
        var index = new Dictionary<string, int>(allIslands.Count);
        for (int i = 0; i < allIslands.Count; i++) index[allIslands[i]] = i;

        int setCount = 0;
        int markedVisited = 0;
        foreach (var island in startingIslands)
        {
            if (index.TryGetValue(island, out var bit) && SetUnlocked(save, bit))
                setCount++;
            if (MarkIslandVisited(save, island, islandToScene))
                markedVisited++;
        }
        if (setCount > 0 || markedVisited > 0)
            Plugin.Log?.LogInfo($"[IslandLock] Pre-set {setCount} unlock bit(s) + marked {markedVisited} scene(s) as visited on this save.");
    }

    /// <summary>Flip the fast-travel "discovered" flag for every story/lore
    /// (Narrative) scene so all their checkpoints are available from the start.
    /// Idempotent. Returns how many flags were newly set.
    ///
    /// A few Narrative scenes double as the scene-mapping for a *gated* pool
    /// island (e.g. Narrative_Ruins_3_VillageRuins hosts Level_Ruins_6_VillageRuins).
    /// Those are governed by the island system, not the story-scene system:
    ///   * island unlocked  -> leave the flag alone (ApplyStartingIslands /
    ///     ProcessReceivedItem owns it).
    ///   * island locked     -> force the flag OFF. Otherwise a stale "discovered"
    ///     flag surfaces a fast-travel checkpoint, but LevelInstanceLoader.Load
    ///     still blocks the geometry, stranding the player on an empty island.
    /// <paramref name="gatedScenes"/> is SceneToIsland (scene -> islandId);
    /// <paramref name="allIslands"/> is the canonical ordered island list used to
    /// resolve an island's unlock bit.</summary>
    public static int MarkStoryScenesVisited(
        Fabraz.SaveData.SaveData save,
        IReadOnlyDictionary<string, string>? gatedScenes = null,
        IReadOnlyList<string>? allIslands = null)
    {
        if (save is null) return 0;

        Dictionary<string, int>? islandIndex = null;
        if (allIslands is not null)
        {
            islandIndex = new Dictionary<string, int>(allIslands.Count);
            for (int i = 0; i < allIslands.Count; i++) islandIndex[allIslands[i]] = i;
        }

        int marked = 0;
        int cleared = 0;
        foreach (var sceneName in StoryScenes)
        {
            if (string.IsNullOrEmpty(sceneName)) continue;

            if (gatedScenes is not null && gatedScenes.TryGetValue(sceneName, out var islandId))
            {
                // Scene hosts a pool island — let the island system decide.
                bool unlocked = islandIndex is not null
                    && islandIndex.TryGetValue(islandId, out var idx)
                    && IsUnlocked(save, idx);
                if (!unlocked && save.TryGetWorldState(sceneName, out var on) && on)
                {
                    // Stale discovered flag for a still-locked island — clear it.
                    save.SetWorldState(sceneName, false);
                    cleared++;
                }
                continue;
            }

            if (save.TryGetWorldState(sceneName, out var already) && already) continue;
            save.SetWorldState(sceneName, true);
            marked++;
        }
        if (marked > 0 || cleared > 0)
            Plugin.Log?.LogInfo($"[IslandLock] Story scenes: marked {marked} discovered, cleared {cleared} stale gated flag(s).");
        return marked;
    }

    /// <summary>Plant the worldState flag that the fast-travel UI uses for
    /// "this island has been discovered." Idempotent. Returns true if newly
    /// set, false if the scene mapping is unknown or the flag was already on.</summary>
    public static bool MarkIslandVisited(
        Fabraz.SaveData.SaveData save,
        string islandId,
        IReadOnlyDictionary<string, string> islandToScene)
    {
        if (save is null || string.IsNullOrEmpty(islandId)) return false;
        if (islandToScene is null || !islandToScene.TryGetValue(islandId, out var sceneName) || string.IsNullOrEmpty(sceneName))
            return false;
        if (save.TryGetWorldState(sceneName, out var already) && already) return false;
        save.SetWorldState(sceneName, true);
        return true;
    }

    /// <summary>Iterate every currently-unlocked island id (for diagnostics / phase 3 fast-travel UI).</summary>
    public static IEnumerable<string> EnumerateUnlocked(Fabraz.SaveData.SaveData save, IReadOnlyList<string> allIslands)
    {
        if (save is null || allIslands is null) yield break;
        for (int i = 0; i < allIslands.Count && i < IslandCount; i++)
            if (IsUnlocked(save, i)) yield return allIslands[i];
    }

    private static (string Key, int Mask) MaskFor(int idx)
    {
        if (idx < 32) return (LoKey, 1 << idx);
        return (HiKey, 1 << (idx - 32));
    }
}
