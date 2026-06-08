using System;
using HarmonyLib;

namespace DemonTidesAP.Patches;

/// <summary>
/// Hook on UnlockItem.Unlock — the universal grant primitive in Demon Tides.
/// For in-pool chests we suppress the vanilla grant and replace it with a
/// synthetic UnlockItem (via <see cref="DemonTidesAP.GrantHelper"/>) granting
/// whatever AP placed at this location.
/// </summary>
[HarmonyPatch(typeof(Fabraz.UnlockItem), nameof(Fabraz.UnlockItem.Unlock))]
public static class UnlockItemUnlockHook
{
    [HarmonyPrefix]
    public static bool Prefix(Fabraz.UnlockItem __instance)
    {
        // Pass through our own synthetic UnlockItem — it needs vanilla Unlock to
        // run so the game's grant pipeline (gear count, wardrobe add, popup, etc.)
        // actually fires for the target ItemData.
        var helper = DemonTidesAP.GrantHelper.Instance;
        if (helper is not null && helper.SyntheticUnlockItem is not null
            && __instance.Pointer == helper.SyntheticUnlockItem.Pointer)
        {
            return true;
        }

        // Pass through if Chest.Open already swapped this UnlockItem's data
        // (we track the instance by pointer because Chest.Open is async — the
        // SwapInProgress flag has already been cleared by the time vanilla's
        // animation coroutine actually calls Unlock).
        if (ChestOpenHook.ConsumeSwappedUnlockItem(__instance.Pointer))
        {
            return true;
        }

        // Synthetic-mine chest (AP placed an eyetem bundle / island unlock here).
        // The chest's vanilla item would otherwise be granted as a fallback —
        // suppress vanilla Unlock entirely. The AP echo via DrainReceivedItems
        // applies the bundle/unlock effect and shows a toast.
        if (ChestOpenHook.ConsumeSyntheticUnlockItem(__instance.Pointer))
        {
            Plugin.Log?.LogInfo($"[Hook] Suppressed vanilla Unlock on synthetic-mine chest.");
            return false;
        }

        var data = __instance.data;
        if (data is null) return true; // nothing to look up; let vanilla handle

        var guid = data.InternalID;
        var client = Plugin.Client;

        // If we're not connected / haven't scouted, behave as vanilla. The chest
        // gets its normal item. AP integration only kicks in once scouted.
        if (client is null || !client.ScoutCompleted) return true;

        // If this location isn't in our 246-pool scout, it's a non-AP-tracked
        // chest (e.g., a side-quest reward outside the randomizer). Let vanilla
        // handle it normally.
        if (!client.ScoutInfo.TryGetValue(guid, out var entry)) return true;

        // In-pool chest: send the LocationCheck. Always do this regardless of
        // owner so AP knows we cleared the location.
        TrySendLocationCheck(guid);

        if (entry.TargetGuid is not null)
        {
            // Mine items are normally handled by the Chest.Open prefix (which
            // swaps unlockItem.data to the target before vanilla runs). If we
            // got here without a swap, it's likely UnlockItem.Unlock was called
            // from a non-chest code path — fall back to synthetic grant.
            Plugin.Log?.LogInfo(
                $"[Hook] Non-chest unlock for MY {entry.DisplayName}; granting target {entry.TargetGuid} via synthetic.");
            helper?.GrantOnMainThread(entry.TargetGuid, entry.DisplayName);
        }
        else
        {
            // Theirs item — AP routes to the other player. Show a reward popup so
            // the player gets visual feedback (the chest didn't just silently do
            // nothing) but skip the grant entirely.
            var recipient = "another player";
            var recipientGame = "";
            try
            {
                var ownerSlot = entry.ApPlayerSlot;
                if (client.Session is not null)
                {
                    recipient = client.Session.Players.GetPlayerName(ownerSlot) ?? recipient;
                    var info = client.Session.Players.GetPlayerInfo(ownerSlot);
                    if (info is not null && !string.IsNullOrEmpty(info.Game))
                        recipientGame = info.Game;
                }
            }
            catch { /* fall back to defaults */ }

            Plugin.Log?.LogInfo(
                $"[Hook] Chest at '{data.name}' is THEIRS ({entry.DisplayName} for {recipient}); showing popup, no local grant.");
            ShowCrossPlayerPopup(data, entry.DisplayName, recipient, recipientGame);
        }

        return false; // suppress vanilla Unlock
    }

    private static Fabraz.UI.RewardMenu? _cachedRewardMenu;
    /// <summary>Saved modelSlot scale so we can restore after a cross-player
    /// popup hides it. Null when no hide is in flight.</summary>
    private static UnityEngine.Vector3? _savedModelSlotScale;

    private static void ShowCrossPlayerPopup(Fabraz.ItemData chestData, string apItemName, string recipient, string recipientGame)
    {
        try
        {
            if (_cachedRewardMenu is null || _cachedRewardMenu.Pointer == System.IntPtr.Zero)
            {
                // RewardMenu is inactive when no popup is open — FindObjectOfType
                // skips inactive objects by default. FindObjectsOfTypeAll covers
                // both active and inactive loaded instances.
                var menus = UnityEngine.Resources.FindObjectsOfTypeAll<Fabraz.UI.RewardMenu>();
                if (menus is not null && menus.Length > 0)
                    _cachedRewardMenu = menus[0];
            }
            if (_cachedRewardMenu is null)
            {
                Plugin.Log?.LogWarning("[Hook] Could not find a RewardMenu instance in the scene; cross-player popup skipped.");
                return;
            }
            // First, let RewardMenu run its full Set() flow — animation, audio,
            // pose change. We pass the chest's vanilla data so anything that
            // requires a valid ItemData has something to work with.
            _cachedRewardMenu.Set(chestData, null, default);

            // Override the text labels with the AP-routed item + recipient.
            // RewardMenu uses 'flavor' for the small italic line and
            // 'description' for the body.
            CrossPlayerLabelOverride.Title = $"Archipelago: {apItemName}";
            CrossPlayerLabelOverride.Description = string.IsNullOrEmpty(recipientGame)
                ? $"Sent to {recipient}"
                : $"Sent to {recipient} ({recipientGame})";
            CrossPlayerLabelOverride.Apply(_cachedRewardMenu);

            // Hide the 3D model — it would otherwise show the chest's vanilla
            // item, which is misleading for a cross-player item.
            HideModelSlot(_cachedRewardMenu);

            Plugin.Log?.LogInfo($"[Hook] Cross-player popup shown: sent {apItemName} to {recipient} ({recipientGame}).");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] ShowCrossPlayerPopup failed: {e.Message}");
        }
    }

    internal static void HideModelSlot(Fabraz.UI.RewardMenu menu)
    {
        try
        {
            var slot = menu.modelSlot;
            if (slot is null) return;
            if (!_savedModelSlotScale.HasValue)
                _savedModelSlotScale = slot.localScale;
            slot.localScale = UnityEngine.Vector3.zero;
        }
        catch (Exception e)
        {
            Plugin.Log?.LogWarning($"[Hook] HideModelSlot failed: {e.Message}");
        }
    }

    internal static void RestoreModelSlot()
    {
        try
        {
            if (_cachedRewardMenu is null || _cachedRewardMenu.Pointer == System.IntPtr.Zero) return;
            var slot = _cachedRewardMenu.modelSlot;
            if (slot is null) return;
            slot.localScale = _savedModelSlotScale ?? UnityEngine.Vector3.one;
            _savedModelSlotScale = null;
        }
        catch (Exception e)
        {
            Plugin.Log?.LogWarning($"[Hook] RestoreModelSlot failed: {e.Message}");
        }
    }

    /// <summary>
    /// Holds the pending cross-player override text and applies it to the popup
    /// labels. We also patch RewardMenu.Set so any internal coroutine that
    /// re-sets the labels later (e.g. localization fill) is followed up by our
    /// override on the same frame.
    /// </summary>
    internal static class CrossPlayerLabelOverride
    {
        public static string? Title;
        public static string? Description;

        public static void Apply(Fabraz.UI.RewardMenu menu)
        {
            try
            {
                if (Title is not null && menu.flavorLabel is not null)
                    menu.flavorLabel.text = Title;
                if (Description is not null && menu.descriptionLabel is not null)
                    menu.descriptionLabel.text = Description;
            }
            catch (Exception e)
            {
                Plugin.Log?.LogError($"[Hook] CrossPlayerLabelOverride.Apply failed: {e.Message}");
            }
        }

        public static void Clear()
        {
            Title = null;
            Description = null;
        }
    }

    internal static void TrySendLocationCheck(string guid)
    {
        var client = Plugin.Client;
        var pkg = Plugin.DataPkg;
        if (client is null || pkg is null || !client.IsConnected) return;
        if (!pkg.GuidToLocationId.TryGetValue(guid, out var locId)) return;
        try
        {
            client.Session?.Locations.CompleteLocationChecks(locId);
            Plugin.Log?.LogInfo($"[AP] Sent LocationCheck({locId}) for {guid}.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[AP] Failed LocationCheck({locId}) for {guid}: {e.Message}");
        }
    }
}

/// <summary>
/// Postfix on RewardMenu.Set so our cross-player label override fires AFTER any
/// of the menu's own label-setting logic (which would otherwise overwrite us).
/// </summary>
[HarmonyPatch(typeof(Fabraz.UI.RewardMenu), nameof(Fabraz.UI.RewardMenu.Set))]
public static class RewardMenuSetHook
{
    [HarmonyPostfix]
    public static void Postfix(Fabraz.UI.RewardMenu __instance)
    {
        if (UnlockItemUnlockHook.CrossPlayerLabelOverride.Title is not null
            || UnlockItemUnlockHook.CrossPlayerLabelOverride.Description is not null)
        {
            UnlockItemUnlockHook.CrossPlayerLabelOverride.Apply(__instance);
            // Override active => the chest doesn't really hold its vanilla
            // item; hide the 3D model so the player doesn't see a Golden Gear
            // dancing while the title says "Island Unlock: Lighthouse".
            UnlockItemUnlockHook.HideModelSlot(__instance);
        }
    }
}

/// <summary>
/// Clear the cross-player override when the popup is dismissed so future mine-
/// chest popups show their normal text.
/// </summary>
[HarmonyPatch(typeof(Fabraz.UI.RewardMenu), nameof(Fabraz.UI.RewardMenu.Exit))]
public static class RewardMenuExitHook
{
    [HarmonyPostfix]
    public static void Postfix()
    {
        UnlockItemUnlockHook.CrossPlayerLabelOverride.Clear();
        UnlockItemUnlockHook.RestoreModelSlot();
    }
}

/// <summary>
/// Swap chest.unlockItem.data to the AP target ItemData BEFORE vanilla Chest.Open
/// runs. This way the chest's own opening animation, the RewardMenu popup, and
/// the inventory grant all pull from the target item's ScriptableObject — no
/// flash of the vanilla item, no popup mismatch. The location-check is sent
/// from this hook (since UnlockItem.Unlock will see the swapped data and won't
/// recognise the location anymore).
/// </summary>
[HarmonyPatch(typeof(Fabraz.Chest), nameof(Fabraz.Chest.Open))]
public static class ChestOpenHook
{
    /// <summary>Pointers of UnlockItems whose <c>data</c> we've swapped to an
    /// AP target. Consumed by <see cref="ConsumeSwappedUnlockItem"/> on the
    /// first UnlockItem.Unlock call so vanilla flow runs (no scout lookup of
    /// the swapped GUID, which would mis-identify the chest as a different
    /// location). We use a pointer set instead of a "swap in progress" flag
    /// because Chest.Open is async — its animation coroutine drives Unlock
    /// after the synchronous Prefix/Postfix pair has already finished.</summary>
    private static readonly System.Collections.Generic.HashSet<System.IntPtr> _swappedUnlockItems = new();

    /// <summary>Pointers of UnlockItems whose chest hosts a synthetic AP item
    /// (eyetem bundle / island unlock — no real DT ItemData). UnlockItem.Unlock
    /// prefix suppresses these so vanilla doesn't grant the chest's
    /// fallback item; the AP echo handler applies the synthetic effect.</summary>
    private static readonly System.Collections.Generic.HashSet<System.IntPtr> _syntheticUnlockItems = new();

    internal static bool ConsumeSwappedUnlockItem(System.IntPtr ptr) =>
        _swappedUnlockItems.Remove(ptr);

    internal static bool ConsumeSyntheticUnlockItem(System.IntPtr ptr) =>
        _syntheticUnlockItems.Remove(ptr);

    private static string? _pendingLocationCheckGuid;

    [HarmonyPrefix]
    public static void Prefix(Fabraz.Chest __instance)
    {
        var unlockItem = __instance.unlockItem;
        var data = unlockItem?.data;
        var chestId = __instance.id;
        Plugin.Log?.LogInfo(
            $"[Grant] Chest.Open — chest_persistentItemState='{chestId?.name}' location_item='{data?.name}' location_id={data?.InternalID}");

        if (unlockItem is null || data is null) return;

        var locationGuid = data.InternalID;
        var client = Plugin.Client;
        if (client is null || !client.ScoutCompleted) return;
        if (!client.ScoutInfo.TryGetValue(locationGuid, out var entry)) return;

        // Theirs items are handled by the UnlockItem.Unlock hook (it suppresses
        // the grant and shows the cross-player popup). Leave the chest alone.
        if (entry.TargetGuid is null) return;

        // Synthetic target (eyetem bundle, island unlock — anything with no
        // backing DT ItemData)? Don't try to swap, just send the LocationCheck
        // and tell UnlockItem.Unlock to suppress the vanilla grant. The AP
        // echo through ProcessReceivedItem applies the synthetic effect.
        // Pre-set the label override so vanilla's RewardMenu.Set (which fires
        // from Chest.Open's animation with the chest's *original* ItemData)
        // shows the AP-routed name instead of the misleading vanilla gear.
        if (entry.TargetGuid.StartsWith("ap-"))
        {
            _syntheticUnlockItems.Add(unlockItem.Pointer);
            _pendingLocationCheckGuid = locationGuid;
            UnlockItemUnlockHook.CrossPlayerLabelOverride.Title       = $"Archipelago: {entry.DisplayName}";
            UnlockItemUnlockHook.CrossPlayerLabelOverride.Description = "Applied to your save.";
            Plugin.Log?.LogInfo(
                $"[Hook] Chest at '{data.name}' is MY synthetic '{entry.DisplayName}' (target='{entry.TargetGuid}'); suppress vanilla grant, override popup labels.");
            return;
        }

        var dict = Fabraz.ScriptableObjectWithId.StringToObject;
        if (dict is null || !dict.ContainsKey(entry.TargetGuid))
        {
            Plugin.Log?.LogWarning($"[Hook] ChestOpen swap: no ItemData registered for target GUID {entry.TargetGuid}.");
            return;
        }
        var targetItemData = dict[entry.TargetGuid].TryCast<Fabraz.ItemData>();
        if (targetItemData is null)
        {
            Plugin.Log?.LogWarning($"[Hook] ChestOpen swap: target GUID {entry.TargetGuid} is not an ItemData.");
            return;
        }

        unlockItem.data = targetItemData;
        _swappedUnlockItems.Add(unlockItem.Pointer);
        _pendingLocationCheckGuid = locationGuid;
        Plugin.Log?.LogInfo(
            $"[Hook] Chest at '{data.name}' is MY {entry.DisplayName}; swapped UnlockItem.data to target '{targetItemData.name}' — vanilla flow handles popup + grant.");
    }

    [HarmonyPostfix]
    public static void Postfix()
    {
        if (_pendingLocationCheckGuid is not null)
        {
            UnlockItemUnlockHook.TrySendLocationCheck(_pendingLocationCheckGuid);
            _pendingLocationCheckGuid = null;
        }
    }
}

/// <summary>
/// Postfix on SaveData.SetWorldState. The moment Ragnar's BossBeaten flag flips
/// true, run a victory check — if the player meets their chosen goal we send
/// ClientGoal to the AP server.
/// </summary>
/// <summary>
/// Talisman-shop overrides: every button in the list gets its icon + label
/// replaced with the AP-routed item's icon (mine) or an Eyetem placeholder
/// (theirs / cross-player). We patch BOTH a per-button hover hook
/// (<c>SetPreview</c>) AND the population callback (<c>OnItemListChanged</c>)
/// so the swap survives list rebuilds on tab switches or shop re-opens.
/// </summary>
internal static class ShopApSwapper
{
    // Cache loaded sprites by name so the Resources scan only happens once per name.
    private static readonly System.Collections.Generic.Dictionary<string, UnityEngine.Sprite?> _spriteByName = new();
    private static UnityEngine.Sprite? _eyetemSprite;
    private static bool _eyetemSearched;

    private static UnityEngine.Sprite? FindSpriteByName(string name)
    {
        if (string.IsNullOrEmpty(name)) return null;
        if (_spriteByName.TryGetValue(name, out var cached)) return cached;
        UnityEngine.Sprite? found = null;
        var all = UnityEngine.Resources.FindObjectsOfTypeAll<UnityEngine.Sprite>();
        if (all is not null)
        {
            foreach (var s in all)
            {
                if (s is not null && s.name == name) { found = s; break; }
            }
        }
        _spriteByName[name] = found;
        return found;
    }

    internal static UnityEngine.Sprite? GetEyetemSprite()
    {
        if (_eyetemSprite is not null) return _eyetemSprite;
        if (_eyetemSearched) return _eyetemSprite;
        _eyetemSearched = true;
        foreach (var candidate in new[] { "Eyetem", "EyetemIcon", "eyetem", "eyetem_icon", "Icon_Eyetem", "UI_Eyetem", "eyetems" })
        {
            var s = FindSpriteByName(candidate);
            if (s is not null) { _eyetemSprite = s; return s; }
        }
        return null;
    }

    private static UnityEngine.Sprite? _gearSprite;
    private static bool _gearSearched;
    internal static UnityEngine.Sprite? GetGearSprite()
    {
        if (_gearSprite is not null) return _gearSprite;
        if (_gearSearched) return _gearSprite;
        _gearSearched = true;
        foreach (var candidate in new[] { "GoldenGear", "Gear", "Icon_Gear", "Icon_GoldenGear", "UI_GoldenGear", "golden_gear" })
        {
            var s = FindSpriteByName(candidate);
            if (s is not null) { _gearSprite = s; return s; }
        }
        return null;
    }

    /// <summary>Pull a sprite for the target item — first try the ItemData's
    /// own AssetReferenceSprite (works for outfits via .sprite, talismans via
    /// .icon); fall back to a name-based Resources scan.</summary>
    // Cache the loaded sprite for each ItemData GUID so we only do the
    // Addressables sync-load once per item.
    private static readonly System.Collections.Generic.Dictionary<string, UnityEngine.Sprite?> _iconCache = new();

    internal static UnityEngine.Sprite? GetTargetIcon(Fabraz.ItemData item)
    {
        var cacheKey = item.InternalID;
        if (_iconCache.TryGetValue(cacheKey, out var cached)) return cached;

        UnityEngine.Sprite? result = null;
        try
        {
            UnityEngine.AddressableAssets.AssetReferenceSprite? assetRef = null;
            var outfit = item.TryCast<Fabraz.OutfitItemData>();
            if (outfit is not null) assetRef = outfit.sprite;
            else
            {
                var talisman = item.TryCast<Fabraz.TalismanItemData>();
                if (talisman is not null) assetRef = talisman.icon;
                else
                {
                    var gear = item.TryCast<Fabraz.GearItemData>();
                    if (gear is not null)
                    {
                        result = GetGearSprite();
                        Plugin.Log?.LogInfo($"[Hook] Icon for gear target '{item.name}' -> {(result is null ? "(no gear sprite)" : result.name)}.");
                        _iconCache[cacheKey] = result;
                        return result;
                    }
                }
            }

            if (assetRef is not null)
            {
                // Fast path: already cached by Addressables for this AssetReference.
                if (assetRef.Asset is not null)
                {
                    result = assetRef.Asset.TryCast<UnityEngine.Sprite>();
                    if (result is not null)
                    {
                        Plugin.Log?.LogInfo($"[Hook] Icon '{item.name}' from cached AssetReference -> {result.name}.");
                        _iconCache[cacheKey] = result;
                        return result;
                    }
                }

                // Sync load — Addressables WaitForCompletion blocks the main
                // thread, but for a single small Sprite this is unnoticeable
                // and saves us a re-open / cache-miss UX.
                try
                {
                    var handle = assetRef.LoadAssetAsync();
                    result = handle.WaitForCompletion();
                    if (result is not null)
                        Plugin.Log?.LogInfo($"[Hook] Icon '{item.name}' sync-loaded -> {result.name}.");
                    else
                        Plugin.Log?.LogInfo($"[Hook] Icon '{item.name}' sync-load returned null.");
                }
                catch (Exception loadEx)
                {
                    Plugin.Log?.LogWarning($"[Hook] LoadAssetAsync failed for '{item.name}': {loadEx.Message}");
                }
            }
        }
        catch (Exception e) { Plugin.Log?.LogWarning($"[Hook] GetTargetIcon threw: {e.Message}"); }

        if (result is null)
        {
            result = FindSpriteByName(item.name);
            if (result is not null)
                Plugin.Log?.LogInfo($"[Hook] Icon '{item.name}' from name-scan -> {result.name}.");
        }

        _iconCache[cacheKey] = result;
        return result;
    }

    /// <summary>Apply the AP swap to a single shop button — sets containedItemData,
    /// displayImage.sprite, headerText AND descriptionText to match the AP-routed item.
    /// Vanilla otherwise leaves the talisman's flavor text under the swapped header,
    /// which reads like the wrong description.</summary>
    internal static void ApplyToButton(Fabraz.UI.GearButtonData btn)
    {
        if (btn is null) return;
        var sourceData = btn.containedItemData;
        if (sourceData is null) return;

        var client = Plugin.Client;
        if (client is null || !client.ScoutCompleted) return;
        if (!client.ScoutInfo.TryGetValue(sourceData.InternalID, out var entry)) return;

        if (entry.TargetGuid is null)
        {
            // Theirs — eyetem icon, AP item name as the button label.
            var eye = GetEyetemSprite();
            if (eye is not null && btn.displayImage is not null)
                btn.displayImage.sprite = eye;
            if (btn.headerText is not null)
                btn.headerText.text = $"AP: {entry.DisplayName}";
            if (btn.descriptionText is not null)
            {
                var recipient = "another player";
                try
                {
                    if (client.Session is not null)
                        recipient = client.Session.Players.GetPlayerName(entry.ApPlayerSlot) ?? recipient;
                }
                catch { /* fall back */ }
                btn.descriptionText.text = $"Sent to {recipient} on purchase";
            }
            return;
        }

        // Mine — load target icon + swap label + swap description.
        var dict = Fabraz.ScriptableObjectWithId.StringToObject;
        if (dict is null || !dict.ContainsKey(entry.TargetGuid)) return;
        var target = dict[entry.TargetGuid].TryCast<Fabraz.ItemData>();
        if (target is null) return;

        var icon = GetTargetIcon(target);
        if (icon is not null && btn.displayImage is not null)
            btn.displayImage.sprite = icon;
        if (btn.headerText is not null)
        {
            var label = !string.IsNullOrEmpty(target.nameContent) ? target.nameContent : target.name;
            btn.headerText.text = label ?? "";
        }
        if (btn.descriptionText is not null)
        {
            var desc = !string.IsNullOrEmpty(target.locationDescriptionContent)
                ? target.locationDescriptionContent
                : (target.flavorContent ?? "");
            btn.descriptionText.text = desc;
        }
    }
}

[HarmonyPatch(typeof(Fabraz.UI.ShopMenuTalismans), nameof(Fabraz.UI.ShopMenuTalismans.SetPreview))]
public static class ShopMenuTalismansSetPreviewHook
{
    [HarmonyPostfix]
    public static void Postfix(Fabraz.UI.ShopMenuTalismans __instance, Fabraz.UI.GearButtonData data)
    {
        try
        {
            if (data is null) return;
            var sourceData = data.containedItemData;
            if (sourceData is null) return;

            var client = Plugin.Client;
            if (client is null || !client.ScoutCompleted) return;
            if (!client.ScoutInfo.TryGetValue(sourceData.InternalID, out var entry)) return;

            // Always re-apply the swap to the hovered button (Display may have
            // reset it before this hover fired).
            ShopApSwapper.ApplyToButton(data);

            // Preview pane text:
            if (entry.TargetGuid is null)
            {
                var recipient = "another player";
                try
                {
                    if (client.Session is not null)
                        recipient = client.Session.Players.GetPlayerName(entry.ApPlayerSlot) ?? recipient;
                }
                catch { /* fall through */ }
                if (__instance.headerText is not null)
                    __instance.headerText.text = $"Archipelago: {entry.DisplayName}";
                if (__instance.descriptionText is not null)
                    __instance.descriptionText.text = $"Sent to {recipient} on purchase";
                return;
            }

            var dict = Fabraz.ScriptableObjectWithId.StringToObject;
            if (dict is null || !dict.ContainsKey(entry.TargetGuid)) return;
            var target = dict[entry.TargetGuid].TryCast<Fabraz.ItemData>();
            if (target is null) return;

            var name = !string.IsNullOrEmpty(target.nameContent) ? target.nameContent : target.name;
            var desc = !string.IsNullOrEmpty(target.locationDescriptionContent)
                ? target.locationDescriptionContent
                : target.flavorContent;
            if (__instance.headerText is not null) __instance.headerText.text = name ?? "";
            if (__instance.descriptionText is not null && desc is not null) __instance.descriptionText.text = desc;
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] Shop preview override failed: {e}");
        }
    }
}

/// <summary>
/// After the talisman shop list is populated, swap every button to its AP-routed
/// equivalent. Display() runs each time the shop opens or switches tabs, so the
/// override always re-applies — no stale vanilla icons when you re-enter the shop.
///
/// IMPORTANT: GearListGUI_Talisman is reused by GearMenu's slot picker (the menu
/// you see when assigning a talisman to slot 1..5). Owned-talisman buttons there
/// look up to AP location scout info (same GUID == same lookup key) and would
/// otherwise be rewritten to "AP: …" / "Sent to <player>" — which is nonsense
/// for items you already own. Only swap when the list lives under a
/// ShopMenuTalismans in the scene hierarchy.
/// </summary>
[HarmonyPatch(typeof(Fabraz.UI.GearListGUI_Talisman), nameof(Fabraz.UI.GearListGUI_Talisman.Display))]
public static class GearListGUITalismanDisplayHook
{
    [HarmonyPostfix]
    public static void Postfix(Fabraz.UI.GearListGUI_Talisman __instance)
    {
        try
        {
            if (__instance is null) return;
            // Only apply in shop context — owned-talisman pickers must keep
            // their real icons/names.
            var shopAncestor = __instance.GetComponentInParent<Fabraz.UI.ShopMenuTalismans>(true);
            if (shopAncestor is null || shopAncestor.Pointer == System.IntPtr.Zero)
                return;

            var items = __instance.listItems;
            if (items is null) return;
            int n = items.Count;
            int swapped = 0;
            for (int i = 0; i < n; i++)
            {
                var btn = items[i];
                if (btn is null) continue;
                ShopApSwapper.ApplyToButton(btn);
                swapped++;
            }
            Plugin.Log?.LogInfo($"[Hook] GearListGUI_Talisman.Display postfix (shop) — visited {swapped}/{n} buttons.");
        }
        catch (Exception e) { Plugin.Log?.LogError($"[Hook] GearListGUI_Talisman.Display swap failed: {e}"); }
    }
}

/// <summary>
/// Bootstrap our ConnectionMenu GameObject the moment the title screen
/// initialises, so the F8 hotkey is live even when the player never goes
/// through the randomize flow (e.g., loading an existing AP save). Update()
/// only runs once a MonoBehaviour exists in the scene, so we have to create
/// the helper early.
/// </summary>
[HarmonyPatch(typeof(Fabraz.UI.TitleMenu), "Awake")]
public static class TitleMenuAwakeHook
{
    [HarmonyPostfix]
    public static void Postfix()
    {
        try
        {
            DemonTidesAP.ConnectionMenu.EnsureCreated();
            DemonTidesAP.MessageOverlay.EnsureCreated();
        }
        catch (Exception e) { Plugin.Log?.LogError($"[Hook] TitleMenu.Awake bootstrap failed: {e}"); }
    }
}

/// <summary>
/// Intercept the title-screen randomizer popup. If we're not yet connected to
/// AP, suppress the vanilla popup and open our ConnectionMenu instead — the
/// player enters server info, hits Connect, and on success we set AllowNext
/// and re-invoke TriggerRandomizerPopup so the vanilla flow continues. Once
/// connected, the hook is a pass-through.
/// </summary>
[HarmonyPatch(typeof(Fabraz.UI.TitleMenu), "TriggerRandomizerPopup")]
public static class TitleMenuTriggerRandomizerPopupHook
{
    /// <summary>Set true by ConnectionMenu after a successful connect so the
    /// re-invoked TriggerRandomizerPopup is allowed through.</summary>
    internal static bool AllowNext;

    [HarmonyPrefix]
    public static bool Prefix(Fabraz.UI.TitleMenu __instance)
    {
        if (AllowNext) { AllowNext = false; return true; }

        var client = Plugin.Client;
        if (client is null || client.IsConnected) return true; // nothing to do

        Plugin.Log?.LogInfo("[Hook] TriggerRandomizerPopup — not connected, showing ConnectionMenu.");
        try
        {
            DemonTidesAP.ConnectionMenu.EnsureCreated();
            DemonTidesAP.ConnectionMenu.Instance?.Show(__instance);
        }
        catch (Exception e) { Plugin.Log?.LogError($"[Hook] ConnectionMenu.Show threw: {e}"); }
        return false; // suppress vanilla popup until connected
    }
}

/// <summary>
/// Phase-3 island lock: suppress scene loads for any Level_X scene whose
/// island bit isn't set in worldInts. Hook fires for every scene-load attempt
/// (player approach, fast-travel, etc.); we let non-pool scenes (hubs,
/// narratives, micros) pass through unchanged.
/// </summary>
[HarmonyPatch(typeof(Fabraz.Scenes.LevelInstanceLoader), nameof(Fabraz.Scenes.LevelInstanceLoader.Load))]
public static class LevelInstanceLoaderLoadHook
{
    [HarmonyPrefix]
    public static bool Prefix(Fabraz.Scenes.LevelInstanceLoader __instance)
    {
        try
        {
            var sceneName = __instance.levelName;
            if (string.IsNullOrEmpty(sceneName)) return true;

            var client = Plugin.Client;
            if (client is null || client.AllIslands.Count == 0) return true;

            if (!client.SceneToIsland.TryGetValue(sceneName, out var islandId))
                return true; // hub / narrative / micro — not gated

            if (!Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var save) || save is null)
                return true; // no save context — let vanilla handle

            int idx = client.GetIslandBitIndex(islandId);
            if (idx < 0) return true; // shouldn't happen but allow

            if (IslandLockManager.IsUnlocked(save, idx)) return true; // unlocked

            Plugin.Log?.LogInfo($"[Hook] Blocked load of locked island '{islandId}' (scene='{sceneName}').");
            try
            {
                var shortName = ShortIslandName(islandId);
                MessageOverlay.Add($"<color=#FF8888>Island locked:</color> <b>{shortName}</b> — find the unlock first!", 5f);
            }
            catch { /* toast is best-effort */ }
            return false; // suppress vanilla Load — level stays unloaded
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[Hook] LevelInstanceLoader.Load gate threw: {e}");
            return true; // on error, default to allow so we don't softlock
        }
    }

    /// <summary>Strip `Level_<region>_<num>_` prefix so the toast reads as a
    /// human-friendly island slug (e.g. "JesterMinery").</summary>
    private static string ShortIslandName(string islandId)
    {
        if (string.IsNullOrEmpty(islandId) || !islandId.StartsWith("Level_")) return islandId;
        var parts = islandId.Split('_', 4);
        return parts.Length == 4 ? parts[3] : islandId;
    }
}

[HarmonyPatch(typeof(Fabraz.SaveData.SaveData), nameof(Fabraz.SaveData.SaveData.SetWorldState))]
public static class SetWorldStateHook
{
    /// <summary>Event GUID -> (visible rescue AP location id, hidden token-source
    /// AP location id). When DT sets the flag (player rescues the baby) we
    /// fire BOTH checks: the rescue gives a random multiworld item, the token
    /// source always grants a Kappernian Baby Token toward the Dimension Hop
    /// gate. Location IDs MUST stay in sync with locations.json.</summary>
    private static readonly System.Collections.Generic.Dictionary<string, (long Rescue, long TokenSrc)> BabyEventToLocationIds = new()
    {
        { "5fc265fc-3239-405c-88e9-bbbc448fad87", (12701246L, 12701255L) }, // Baby1 ChumNest
        { "9c015a8c-7b43-4d2b-b77b-2254c00ab472", (12701247L, 12701256L) }, // Baby2 Runa
        { "bdb3147d-25fd-4848-9196-b8a6cf7fb8df", (12701248L, 12701257L) }, // Baby3 BabyRescue
        { "7a0ea2df-a4bc-4394-bdc9-be277b36bc27", (12701249L, 12701258L) }, // Baby4 Tundra1
        { "b9b9ac3a-66f3-4fb8-8541-8799e2f15286", (12701250L, 12701259L) }, // Baby5 Tundra2Burg
        { "baad5732-ae50-45b7-895b-2c8a4f5dd31b", (12701251L, 12701260L) }, // Baby6 Volcano1
        { "539b9941-33b0-4761-af2b-3adf1631ddca", (12701252L, 12701261L) }, // Baby7 SewerRuins
        { "ffd5ce56-6ac2-4ce3-8a7e-532261d67dea", (12701253L, 12701262L) }, // Baby8 FloodedMonastery
        { "9dc4cc5a-36f5-4964-8083-af11cd4785ff", (12701254L, 12701263L) }, // Baby9 MushroomVillage
    };

    [HarmonyPostfix]
    public static void Postfix(string id, bool state)
    {
        if (IslandVisitDiagnostic.Enabled)
            Plugin.Log?.LogInfo($"[Diag] SetWorldState('{id}', {state})");

        if (!state) return;

        if (id == ApClient.RagnarBeatenGuid)
        {
            Plugin.Log?.LogInfo("[Hook] Ragnar BossBeaten flag set — checking AP victory condition.");
            try { Plugin.Client?.CheckAndSendVictory(); }
            catch (Exception e) { Plugin.Log?.LogError($"[Hook] CheckAndSendVictory threw: {e}"); }
            return;
        }

        if (BabyEventToLocationIds.TryGetValue(id, out var ids))
        {
            Plugin.Log?.LogInfo($"[Hook] Kappernian baby event {id} fired — sending LocationCheck({ids.Rescue}, {ids.TokenSrc}).");
            try
            {
                var client = Plugin.Client;
                if (client is not null && client.IsConnected)
                    client.Session?.Locations.CompleteLocationChecks(ids.Rescue, ids.TokenSrc);
                else
                    Plugin.Log?.LogWarning($"[Hook] Baby event fired but AP not connected; checks not sent.");
            }
            catch (Exception e) { Plugin.Log?.LogError($"[Hook] Baby LocationChecks threw: {e}"); }
            return;
        }
    }
}

/// <summary>Toggle for the island-visit observation hooks. Default ON during
/// development — flip off (or wire to a BepInEx config) once the auto-register
/// implementation is figured out.</summary>
public static class IslandVisitDiagnostic
{
    public static bool Enabled = true;
}

/// <summary>Log every SetWorldInt during the diagnostic session so we can see
/// what int-flags fire when an island is first visited.</summary>
[HarmonyPatch(typeof(Fabraz.SaveData.SaveData), nameof(Fabraz.SaveData.SaveData.SetWorldInt))]
public static class SetWorldIntDiagnostic
{
    [HarmonyPostfix]
    public static void Postfix(string id, int state)
    {
        if (!IslandVisitDiagnostic.Enabled) return;
        Plugin.Log?.LogInfo($"[Diag] SetWorldInt('{id}', {state})");
    }
}

/// <summary>Capture before/after state when an IslandCheckpointRegisterer
/// trigger fires (i.e., the player physically walked into an island's
/// checkpoint zone). Logs scene name, currentIsland, and IsIslandKnown so we
/// can reverse-engineer the persistence of "visited" for auto-register.</summary>
[HarmonyPatch(typeof(Fabraz.CharacterController.IslandCheckpointRegisterer), "OnTriggerEnter")]
public static class IslandCheckpointTriggerDiagnostic
{
    [HarmonyPrefix]
    public static void Prefix(Fabraz.CharacterController.IslandCheckpointRegisterer __instance)
    {
        if (!IslandVisitDiagnostic.Enabled) return;
        try
        {
            var sceneName = __instance.gameObject?.scene.name ?? "(?)";
            Plugin.Log?.LogInfo($"[Diag] === IslandCheckpointRegisterer.OnTriggerEnter === scene={sceneName}");
            if (Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var save) && save is not null)
            {
                Plugin.Log?.LogInfo($"[Diag] BEFORE: IsIslandKnown('{sceneName}')={save.IsIslandKnown(sceneName)}, currentIsland='{save.CurrentIsland}'");
            }
        }
        catch (Exception e) { Plugin.Log?.LogWarning($"[Diag] prefix threw: {e.Message}"); }
    }

    [HarmonyPostfix]
    public static void Postfix(Fabraz.CharacterController.IslandCheckpointRegisterer __instance)
    {
        if (!IslandVisitDiagnostic.Enabled) return;
        try
        {
            var sceneName = __instance.gameObject?.scene.name ?? "(?)";
            if (Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var save) && save is not null)
            {
                Plugin.Log?.LogInfo($"[Diag] AFTER:  IsIslandKnown('{sceneName}')={save.IsIslandKnown(sceneName)}, currentIsland='{save.CurrentIsland}'");
            }
        }
        catch (Exception e) { Plugin.Log?.LogWarning($"[Diag] postfix threw: {e.Message}"); }
    }
}
