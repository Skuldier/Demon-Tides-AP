using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Archipelago.MultiClient.Net;
using Archipelago.MultiClient.Net.Enums;
using Archipelago.MultiClient.Net.Helpers;
using BepInEx.Logging;

namespace DemonTidesAP;

/// <summary>
/// Owns the <see cref="ArchipelagoSession"/> lifetime and the scouted location
/// info. Phase 6f-FULL design: we DON'T modify the in-game randomizer
/// dictionary's contents (beyond setting it to identity in <see cref="Patches.RandomizerHooks"/>).
/// All item granting happens via a synthetic <see cref="Fabraz.UnlockItem"/> in
/// <see cref="GrantHelper"/>, driven by:
///   * the UnlockItem.Unlock hook (for mine items at chest-open), and
///   * ReceivedItem callbacks (for cross-player items).
/// </summary>
public class ApClient
{
    private const string GameName = "Demon Tides";

    private readonly ApSettings _settings;
    private readonly DataPackage _dataPackage;
    private readonly ManualLogSource _log;
    private ArchipelagoSession? _session;
    private int? _ownSlot;

    /// <summary>Per-AP-item-id rotation index. Same counter is used at scout time
    /// (for mine-location target assignment) and at receive time (for cross-player
    /// item grants), so a Golden Gear granted from a chest and a Golden Gear
    /// received from another player won't pick the same gear instance twice.</summary>
    private readonly Dictionary<long, int> _rotation = new();

    /// <summary>AP location ids that hold MY items. Used to de-duplicate echoed
    /// ReceivedItems (the chest-open hook already granted these).</summary>
    private readonly HashSet<long> _myLocationIds = new();

    public readonly record struct ScoutEntry(
        long ApItemId,
        int ApPlayerSlot,
        string DisplayName,
        /// <summary>The Demon Tides ItemData GUID to grant when this location's
        /// chest opens. Null for theirs-owned items (they go to the other player
        /// via AP routing — we suppress local grant but don't replace it).</summary>
        string? TargetGuid);

    /// <summary>locationGuid -> ScoutEntry. Populated by <see cref="ScoutAllLocationsAsync"/>.</summary>
    public IReadOnlyDictionary<string, ScoutEntry> ScoutInfo { get; private set; } =
        new Dictionary<string, ScoutEntry>();

    public bool ScoutCompleted { get; private set; }
    public bool IsConnected => _session?.Socket.Connected ?? false;
    public ArchipelagoSession? Session => _session;
    public int? OwnSlot => _ownSlot;

    public const int GoalRagnarKill = 0;
    public const int GoalGearHunt   = 1;

    /// <summary>Goal option from slot_data: 0 = ragnar_kill, 1 = gear_hunt.</summary>
    public int Goal { get; private set; } = GoalRagnarKill;
    /// <summary>Gear threshold for victory when goal = gear_hunt (1..45). Unused for ragnar_kill.</summary>
    public int GearHuntCount { get; private set; } = 30;
    /// <summary>Cleared once we've sent a goal-achieved status update for this session.</summary>
    private bool _victorySent;

    /// <summary>Outfit GUIDs the world picked for this seed's starting look.
    /// Applied once on a brand-new save by <see cref="Patches.RandomizerHooks"/>.
    /// Either or both may be null (option disabled, missing slot_data, etc.).</summary>
    public string? StartingHeadGuid { get; private set; }
    public string? StartingBodyGuid { get; private set; }

    /// <summary>Canonical 45-element ordered list of island ids. The index of
    /// each entry IS the bit index used by <see cref="IslandLockManager"/>.</summary>
    public IReadOnlyList<string> AllIslands { get; private set; } = Array.Empty<string>();
    /// <summary>Islands the world pre-unlocked at seed time — applied to fresh saves.</summary>
    public IReadOnlyList<string> StartingIslands { get; private set; } = Array.Empty<string>();
    /// <summary>Island id -> Unity scene name. Phase 3 (scene-load gate) reads this.</summary>
    public IReadOnlyDictionary<string, string> IslandToScene { get; private set; } = new Dictionary<string, string>();
    /// <summary>Unity scene name -> island id (reverse of IslandToScene). Built once on slot_data read.</summary>
    public IReadOnlyDictionary<string, string> SceneToIsland { get; private set; } = new Dictionary<string, string>();
    /// <summary>Island id -> bit index in IslandLockManager (= position in AllIslands). Built once on slot_data read.</summary>
    private Dictionary<string, int> _islandBitIndex = new();

    public int GetIslandBitIndex(string islandId) =>
        _islandBitIndex.TryGetValue(islandId, out var idx) ? idx : -1;

    public ApClient(ApSettings settings, DataPackage dataPackage, ManualLogSource log)
    {
        _settings = settings;
        _dataPackage = dataPackage;
        _log = log;
    }

    /// <summary>Guards against concurrent connect attempts (both Plugin.Load
    /// auto-connect and a SetRandomizer-triggered manual connect can fire
    /// in close succession). Idempotent: returns the already-running task.</summary>
    private Task<bool>? _connectTask;
    private readonly object _connectGate = new();

    public Task<bool> TryConnectAsync()
    {
        lock (_connectGate)
        {
            if (IsConnected) return Task.FromResult(true);
            if (_connectTask is not null && !_connectTask.IsCompleted) return _connectTask;
            _connectTask = ConnectInternalAsync();
            return _connectTask;
        }
    }

    private async Task<bool> ConnectInternalAsync()
    {
        if (!_settings.Enabled.Value)
        {
            _log.LogInfo("[AP] Disabled in config — skipping connection.");
            return false;
        }
        if (string.IsNullOrWhiteSpace(_settings.SlotName.Value))
        {
            _log.LogWarning("[AP] SlotName is empty in config — skipping connection.");
            return false;
        }

        var uri = _settings.ServerUri;
        _log.LogInfo($"[AP] Connecting to {uri} as '{_settings.SlotName.Value}'...");

        try
        {
            _session = ArchipelagoSessionFactory.CreateSession(uri);
            var tags = _settings.DeathLink.Value ? new[] { "DeathLink" } : Array.Empty<string>();

            var connectTask = Task.Run(() => _session.TryConnectAndLogin(
                GameName,
                _settings.SlotName.Value,
                ItemsHandlingFlags.AllItems,
                password: string.IsNullOrEmpty(_settings.Password.Value) ? null : _settings.Password.Value,
                tags: tags));

            var timeoutTask = Task.Delay(TimeSpan.FromSeconds(_settings.ConnectionTimeoutSeconds.Value));
            if (await Task.WhenAny(connectTask, timeoutTask) != connectTask)
            {
                _log.LogError($"[AP] Connection timed out after {_settings.ConnectionTimeoutSeconds.Value}s.");
                return false;
            }

            var result = await connectTask;
            if (result is LoginFailure fail)
            {
                _log.LogError($"[AP] Login failed: {string.Join(" | ", fail.Errors)}");
                return false;
            }

            var success = (LoginSuccessful)result;
            _ownSlot = success.Slot;
            _log.LogInfo($"[AP] Connected. Team={success.Team} Slot={success.Slot}");
            if (success.SlotData != null && success.SlotData.Count > 0)
            {
                _log.LogInfo($"[AP] SlotData keys: {string.Join(", ", success.SlotData.Keys)}");
                ReadGoalFromSlotData(success.SlotData);
            }

            _session.Socket.SocketClosed += OnSocketClosed;
            _session.Items.ItemReceived += OnItemReceived;
            _session.MessageLog.OnMessageReceived += OnLogMessage;

            await ScoutAllLocationsAsync();
            return true;
        }
        catch (Exception e)
        {
            _log.LogError($"[AP] Connection threw: {e}");
            return false;
        }
    }

    private async Task ScoutAllLocationsAsync()
    {
        if (_session is null || _ownSlot is null) return;

        var allIds = _dataPackage.LocationIdToGuid.Keys.ToArray();
        _log.LogInfo($"[AP] Scouting {allIds.Length} locations...");

        try
        {
            var scoutResult = await _session.Locations.ScoutLocationsAsync(false, allIds);
            var richInfo = new Dictionary<string, ScoutEntry>(allIds.Length);
            _myLocationIds.Clear();
            _rotation.Clear();
            int mine = 0, theirs = 0;

            foreach (var (locId, info) in scoutResult)
            {
                if (!_dataPackage.LocationIdToGuid.TryGetValue(locId, out var locGuid)) continue;

                string? targetGuid = null;
                if (info.Player.Slot == _ownSlot.Value)
                {
                    // Pre-allocate the GUID this chest will grant when opened.
                    targetGuid = PickNextTarget(info.ItemId);
                    // Only treat as a real DT chest grant (and skip the echo) if
                    // the target is a vanilla GUID. Synthetic items (bundles,
                    // island unlocks) need the echo to flow through
                    // ProcessReceivedItem so the synthetic handler fires.
                    if (targetGuid is not null && !targetGuid.StartsWith("ap-"))
                        _myLocationIds.Add(locId);
                    mine++;
                }
                else
                {
                    theirs++;
                }

                richInfo[locGuid] = new ScoutEntry(info.ItemId, info.Player.Slot, info.ItemDisplayName ?? "", targetGuid);
            }

            ScoutInfo = richInfo;
            ScoutCompleted = true;
            _log.LogInfo(
                $"[AP] Scouted: mine={mine}, theirs={theirs}, total={richInfo.Count}. " +
                $"Mine targets pre-allocated; cross-player items will be granted on receive.");

            // Any items received during the scout phase were buffered by the AP
            // helper; trigger a drain so they get processed now that we know
            // which locations are mine vs theirs.
            GrantHelper.RequestDrain();
        }
        catch (Exception e)
        {
            _log.LogError($"[AP] Scout failed: {e}");
        }
    }

    /// <summary>Round-robin through DataPackage.ItemIdToGuids[apItemId]. Same counter
    /// used by scout-time mine allocation and receive-time cross-player grants, so
    /// each Golden Gear instance is used at most once across the whole seed.</summary>
    private string? PickNextTarget(long apItemId)
    {
        if (!_dataPackage.ItemIdToGuids.TryGetValue(apItemId, out var candidates) || candidates.Count == 0)
            return null;
        var idx = _rotation.GetValueOrDefault(apItemId);
        _rotation[apItemId] = idx + 1;
        return candidates[idx % candidates.Count];
    }

    private void OnSocketClosed(string reason) =>
        _log.LogWarning($"[AP] Socket closed: {reason}");

    /// <summary>AP server broadcast — found/sent items, hints, deaths, victories.
    /// Runs on the socket thread; the overlay's static Add is thread-safe.</summary>
    private void OnLogMessage(Archipelago.MultiClient.Net.MessageLog.Messages.LogMessage message)
    {
        try { MessageOverlay.Add(message); }
        catch (Exception e) { _log.LogError($"[AP] OnLogMessage threw: {e}"); }
    }

    /// <summary>Stored inside the save's worldInts dict so it persists across
    /// game restarts. A brand-new save naturally has no entry → counter = 0 →
    /// every AP item the slot ever received gets re-granted, which is exactly
    /// what we want for save corruption / async-join recovery.</summary>
    private const string GrantCounterKey = "demontides-ap-grant-counter";

    private void OnItemReceived(ReceivedItemsHelper helper)
    {
        // We don't process the item here directly — that has to happen on the
        // Unity main thread with a loaded save. Just advance the AP-side queue
        // pointer and signal Update() to drain.
        try { helper.DequeueItem(); }
        catch (Exception e) { _log.LogError($"[AP] DequeueItem threw: {e}"); }
        GrantHelper.RequestDrain();
    }

    /// <summary>Process every AP-received item whose index is past our save's
    /// stored counter — granting cross-player items via the helper, skipping
    /// echoes from our own chests, and advancing the counter. Idempotent and
    /// safe to call repeatedly. MUST be called on the Unity main thread (it
    /// reads/writes <see cref="Fabraz.SaveData.SaveData"/>).</summary>
    public void DrainReceivedItems()
    {
        if (_session is null || !ScoutCompleted) return;
        if (!Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var saveData) || saveData is null)
        {
            _log.LogInfo("[AP] DrainReceivedItems skipped — no save currently loaded.");
            return;
        }

        saveData.TryGetWorldInt(GrantCounterKey, out var counter);
        var allItems = _session.Items.AllItemsReceived;
        int initial = counter;
        int total = allItems.Count;

        while (counter < total)
        {
            try { ProcessReceivedItem(allItems[counter]); }
            catch (Exception e) { _log.LogError($"[AP] Drain item {counter} threw: {e}"); }
            counter++;
        }

        if (counter > initial)
        {
            saveData.SetWorldInt(GrantCounterKey, counter);
            _log.LogInfo($"[AP] Drained AP items [{initial}..{counter}); save counter persisted.");
        }
    }

    private void ReadGoalFromSlotData(System.Collections.Generic.Dictionary<string, object> slotData)
    {
        try
        {
            if (slotData.TryGetValue("goal", out var g)) Goal = ToInt(g, GoalRagnarKill);
            if (slotData.TryGetValue("gear_hunt_count", out var ghc)) GearHuntCount = ToInt(ghc, 30);
            if (slotData.TryGetValue("starting_head_guid", out var sh) && sh is string headStr)
                StartingHeadGuid = headStr;
            if (slotData.TryGetValue("starting_body_guid", out var sb) && sb is string bodyStr)
                StartingBodyGuid = bodyStr;

            if (slotData.TryGetValue("all_islands",      out var aiObj)) AllIslands      = ToStringList(aiObj);
            if (slotData.TryGetValue("starting_islands", out var siObj)) StartingIslands = ToStringList(siObj);
            if (slotData.TryGetValue("island_to_scene",  out var itsObj)) IslandToScene  = ToStringDict(itsObj);

            // Build reverse + index maps once.
            _islandBitIndex = new Dictionary<string, int>(AllIslands.Count);
            for (int i = 0; i < AllIslands.Count; i++) _islandBitIndex[AllIslands[i]] = i;
            var reverse = new Dictionary<string, string>(IslandToScene.Count);
            foreach (var kv in IslandToScene)
                if (!string.IsNullOrEmpty(kv.Value))
                    reverse[kv.Value] = kv.Key;
            SceneToIsland = reverse;

            if (AllIslands.Count > 0)
                _log.LogInfo($"[AP] Island unlocks: {StartingIslands.Count}/{AllIslands.Count} pre-unlocked, {SceneToIsland.Count} scenes mapped.");
            _log.LogInfo(
                Goal == GoalGearHunt
                    ? $"[AP] Goal=gear_hunt, threshold={GearHuntCount} gears."
                    : "[AP] Goal=ragnar_kill (Ragnar BossBeaten triggers victory).");
            if (StartingHeadGuid is not null || StartingBodyGuid is not null)
                _log.LogInfo($"[AP] Starting outfit — head={StartingHeadGuid ?? "(default)"}, body={StartingBodyGuid ?? "(default)"}.");
        }
        catch (Exception e)
        {
            _log.LogWarning($"[AP] Could not read goal from slot_data: {e.Message}. Defaulting to ragnar_kill.");
        }
    }

    private static int ToInt(object value, int fallback) => value switch
    {
        int i => i,
        long l => (int)l,
        double d => (int)d,
        string s when int.TryParse(s, out var p) => p,
        _ => fallback,
    };

    /// <summary>Coerce a slot_data value into a string list. Handles
    /// <see cref="Newtonsoft.Json.Linq.JArray"/>, generic <c>IEnumerable</c>,
    /// or a JSON-string fallback.</summary>
    private static List<string> ToStringList(object value)
    {
        var result = new List<string>();
        if (value is null) return result;
        if (value is IEnumerable<object> objs)
        {
            foreach (var o in objs) if (o is not null) result.Add(o.ToString() ?? "");
            return result;
        }
        if (value is IEnumerable<string> strs) { result.AddRange(strs); return result; }
        try
        {
            var json = System.Text.Json.JsonSerializer.Serialize(value);
            var parsed = System.Text.Json.JsonSerializer.Deserialize<List<string>>(json);
            if (parsed is not null) result.AddRange(parsed);
        }
        catch { /* fall through */ }
        return result;
    }

    /// <summary>Strip the `Level_&lt;Region&gt;_&lt;Num&gt;_` prefix so an island id
    /// renders as just `JesterMinery` etc.</summary>
    private static string ShortName(string islandId)
    {
        if (string.IsNullOrEmpty(islandId)) return islandId;
        if (!islandId.StartsWith("Level_")) return islandId;
        var parts = islandId.Split('_', 4);
        return parts.Length == 4 ? parts[3] : islandId;
    }

    private static Dictionary<string, string> ToStringDict(object value)
    {
        var result = new Dictionary<string, string>();
        if (value is null) return result;
        // MultiClient.Net hands slot_data values as Newtonsoft JTokens. A
        // JObject doesn't implement IDictionary<string, object>; we have to
        // enumerate its Properties() instead.
        if (value is Newtonsoft.Json.Linq.JObject jObj)
        {
            foreach (var prop in jObj.Properties())
                result[prop.Name] = prop.Value?.ToString() ?? "";
            return result;
        }
        if (value is IDictionary<string, object> dictO)
        {
            foreach (var kv in dictO) result[kv.Key] = kv.Value?.ToString() ?? "";
            return result;
        }
        if (value is IDictionary<string, string> dictS)
        {
            foreach (var kv in dictS) result[kv.Key] = kv.Value ?? "";
            return result;
        }
        // Last resort: JSON round-trip via Newtonsoft (better at JToken types
        // than System.Text.Json).
        try
        {
            var json = Newtonsoft.Json.JsonConvert.SerializeObject(value);
            var parsed = Newtonsoft.Json.JsonConvert.DeserializeObject<Dictionary<string, string>>(json);
            if (parsed is not null) foreach (var kv in parsed) result[kv.Key] = kv.Value;
        }
        catch { /* fall through */ }
        return result;
    }

    /// <summary>The Demon Tides worldState GUID set true the moment Ragnar dies.
    /// Hooking <see cref="Fabraz.SaveData.SaveData.SetWorldState"/> on this key
    /// is our victory trigger.</summary>
    public const string RagnarBeatenGuid = "0cd8d769-7331-4178-bbab-55f39d466ad3";

    /// <summary>Check the chosen goal against current save state and, if met,
    /// tell AP we've beaten the game. MUST be called from the Unity main thread.
    /// Idempotent — repeated calls after the first success are no-ops.</summary>
    public void CheckAndSendVictory()
    {
        if (_victorySent) return;
        if (_session is null || !IsConnected) return;
        if (!Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var saveData) || saveData is null) return;

        bool achieved;
        string reason;
        if (Goal == GoalGearHunt)
        {
            achieved = saveData.currentGoldenGearCount >= GearHuntCount;
            reason = $"goal=gear_hunt, gears={saveData.currentGoldenGearCount}/{GearHuntCount}";
        }
        else // GoalRagnarKill (default)
        {
            achieved = saveData.TryGetWorldState(RagnarBeatenGuid, out var beaten) && beaten;
            reason = $"goal=ragnar_kill, Ragnar BossBeaten={achieved}";
        }

        if (!achieved) return;

        try
        {
            _session.SetGoalAchieved();
            _victorySent = true;
            _log.LogInfo($"[AP] *** Goal achieved! Sent ClientGoal to server. ({reason}) ***");
        }
        catch (Exception e)
        {
            _log.LogError($"[AP] SetGoalAchieved threw: {e}");
        }
    }

    // Eyetem bundle AP item IDs — MUST stay in sync with items.py.
    private const long EyetemBundleSmallId  = 12700204;
    private const long EyetemBundleMediumId = 12700205;
    private const long EyetemBundleLargeId  = 12700206;

    private void ProcessReceivedItem(Archipelago.MultiClient.Net.Models.ItemInfo item)
    {
        // Echoes from our own locations are granted at chest open via the
        // chest-data swap — skip here to avoid double-grants.
        if (_myLocationIds.Contains(item.LocationId))
        {
            _log.LogInfo(
                $"[AP] Receipt index for MY location {item.LocationId} ('{item.ItemDisplayName}') — granted at chest open, skipping.");
            return;
        }

        // Island unlock? Set the bit in worldInts + toast. Phase 3 will read
        // these bits to actually allow the scene to load.
        if (IslandLockManager.TryAsIslandUnlockIndex(item.ItemId, out var islandIdx))
        {
            try
            {
                if (Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var save) && save is not null)
                {
                    string islandName = islandIdx < AllIslands.Count ? AllIslands[islandIdx] : $"island#{islandIdx}";
                    bool newlySet = IslandLockManager.SetUnlocked(save, islandIdx);
                    bool markedVisited = IslandLockManager.MarkIslandVisited(save, islandName, IslandToScene);
                    var sender = item.Player.Name ?? "?";
                    if (newlySet)
                    {
                        _log.LogInfo(
                            $"[AP] Island unlock '{islandName}' from {sender} — bit {islandIdx} set" +
                            (markedVisited ? ", scene flagged as visited." : "."));
                        MessageOverlay.Add($"<color=#88FFBB>Unlocked Island:</color> <b>{ShortName(islandName)}</b>", 6f);
                    }
                    else
                    {
                        _log.LogInfo($"[AP] Island unlock '{islandName}' from {sender} — already unlocked, no-op.");
                    }
                }
                else
                {
                    _log.LogWarning($"[AP] Island unlock idx={islandIdx} arrived but no save loaded — will re-fire on next drain.");
                }
            }
            catch (Exception e) { _log.LogError($"[AP] Island unlock grant threw: {e}"); }
            return;
        }

        // Eyetem bundle? These are synthetic AP items with no DT ItemData —
        // just add to currentEyetemCount via the public property.
        int eyetems = item.ItemId switch
        {
            EyetemBundleSmallId  => 10,
            EyetemBundleMediumId => 25,
            EyetemBundleLargeId  => 50,
            _ => 0,
        };
        if (eyetems > 0)
        {
            try
            {
                if (Fabraz.SaveData.SaveDataManager.IsCurrentSaveLoaded(out var save) && save is not null)
                {
                    save.CurrentEyetemCount = save.CurrentEyetemCount + eyetems;
                    var sender = item.Player.Name ?? "?";
                    _log.LogInfo($"[AP] +{eyetems} Eyetems from {sender} (total now {save.CurrentEyetemCount}).");
                    MessageOverlay.Add($"<color=#FFD050>+{eyetems} Eyetems</color>", 4f);
                }
                else
                {
                    _log.LogWarning($"[AP] Eyetem bundle +{eyetems} arrived but no save loaded — skipping.");
                }
            }
            catch (Exception e) { _log.LogError($"[AP] Eyetem bundle grant threw: {e}"); }
            return;
        }

        var target = PickNextTarget(item.ItemId);
        if (target is null)
        {
            _log.LogWarning($"[AP] Cross-player item id={item.ItemId} ('{item.ItemDisplayName}') has no Demon Tides target in DataPackage.");
            return;
        }

        var displayName = item.ItemDisplayName ?? $"item#{item.ItemId}";
        var senderName  = item.Player.Name ?? "?";
        _log.LogInfo($"[AP] Cross-player '{displayName}' from {senderName} -> target GUID {target} — granting.");
        GrantHelper.Instance?.GrantOnMainThread(target, displayName);
    }
}
