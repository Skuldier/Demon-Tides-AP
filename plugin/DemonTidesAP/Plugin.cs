using System.Threading.Tasks;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

namespace DemonTidesAP;

[BepInPlugin(PluginGuid, PluginName, PluginVersion)]
public class Plugin : BasePlugin
{
    public const string PluginGuid    = "com.skuldier.demontidesap";
    public const string PluginName    = "Demon Tides Archipelago";
    public const string PluginVersion = "0.0.3";

    internal static new ManualLogSource? Log;
    internal static ApSettings? Settings;
    internal static DataPackage? DataPkg;
    internal static ApClient? Client;

    public override void Load()
    {
        Log = base.Log;
        Log.LogInfo($"=== {PluginName} v{PluginVersion} loaded ===");

        Settings = new ApSettings(Config);
        Log.LogInfo($"Config bound. Enabled={Settings.Enabled.Value}, Host={Settings.ServerHost.Value}:{Settings.ServerPort.Value}, Slot='{Settings.SlotName.Value}'.");

        try
        {
            DataPkg = DataPackage.LoadEmbedded();
            Log.LogInfo($"DataPackage loaded: {DataPkg.GuidToLocationId.Count} locations, {DataPkg.GuidToItemId.Count} items.");
        }
        catch (System.Exception e)
        {
            Log.LogError($"Failed to load embedded DataPackage: {e}");
            // continue without it; seed.json fallback still works
        }

        if (DataPkg is not null)
        {
            // Build the client but DON'T auto-connect — the AP connection now
            // starts when the player toggles randomize in the main menu (see
            // Patches.SetRandomizerHook). This makes connection state directly
            // observable from the game's UI.
            Client = new ApClient(Settings, DataPkg, Log);
        }

        try
        {
            // Just register the type. GameObject creation is deferred to first
            // main-thread call (from RandomizerHooks postfix) to avoid Unity
            // initializing-before-poll issues.
            GrantHelper.RegisterType();
            MessageOverlay.RegisterType();
            ConnectionMenu.RegisterType();
        }
        catch (System.Exception e)
        {
            Log.LogError($"GrantHelper / MessageOverlay type registration failed: {e}");
        }

        var harmony = new Harmony(PluginGuid);
        harmony.PatchAll(typeof(Patches.RandomizerHooks));
        harmony.PatchAll(typeof(Patches.UnlockItemUnlockHook));
        harmony.PatchAll(typeof(Patches.RewardMenuSetHook));
        harmony.PatchAll(typeof(Patches.RewardMenuExitHook));
        harmony.PatchAll(typeof(Patches.ChestOpenHook));
        harmony.PatchAll(typeof(Patches.SetWorldStateHook));
        harmony.PatchAll(typeof(Patches.TitleMenuAwakeHook));
        harmony.PatchAll(typeof(Patches.TitleMenuTriggerRandomizerPopupHook));
        harmony.PatchAll(typeof(Patches.LevelInstanceLoaderLoadHook));
        harmony.PatchAll(typeof(Patches.SetWorldIntDiagnostic));
        harmony.PatchAll(typeof(Patches.IslandCheckpointTriggerDiagnostic));
        harmony.PatchAll(typeof(Patches.ShopMenuTalismansSetPreviewHook));
        harmony.PatchAll(typeof(Patches.GearListGUITalismanDisplayHook));
        Log.LogInfo("Harmony patches applied.");
    }
}
