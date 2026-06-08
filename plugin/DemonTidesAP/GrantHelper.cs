using System;
using Il2CppInterop.Runtime.Injection;
using UnityEngine;

namespace DemonTidesAP;

/// <summary>
/// Universal item-grant path. AP callbacks run on a background socket thread but
/// Unity APIs require the main thread, so we queue actions here and pump them
/// from Update().
///
/// The grant itself uses a "synthetic UnlockItem" trick: we attach an UnlockItem
/// MonoBehaviour to a hidden persistent GameObject, set its `data` field to the
/// target ItemData (looked up via ScriptableObjectWithId.StringToObject), and
/// call Unlock() so the game's existing grant pipeline handles all item types
/// uniformly (gear count, talisman wardrobe, outfit wardrobe, etc., plus the
/// reward popup and audio).
/// </summary>
public class GrantHelper : MonoBehaviour
{
    // Required for Il2CppInterop class injection — Unity instantiates managed
    // MonoBehaviours by calling this constructor with the native pointer.
    public GrantHelper(IntPtr ptr) : base(ptr) { }

    private static GrantHelper? _instance;
    public static GrantHelper? Instance => _instance;

    /// <summary>Flips to true once a randomizer save has been generated/loaded.
    /// Update() does not run AP drains until this is set, because earlier the
    /// save's inventory/wardrobe state isn't loaded yet and grants would vanish
    /// into the void.</summary>
    public static bool ReadyToGrant { get; set; }

    /// <summary>Set by anything that wants the AP client to drain its received-
    /// item list on the next Update tick — e.g. AP socket callbacks (which are
    /// on a background thread and can't call Unity APIs themselves).</summary>
    private static bool s_drainRequested;

    public static void RequestDrain() { s_drainRequested = true; }

    private Fabraz.UnlockItem? _unlockItem;
    private bool _updateLoggedOnce;
    // Tick counter for low-frequency periodic checks (e.g. gear-hunt victory).
    private int _periodicTickCounter;
    private const int PeriodicTickInterval = 60; // ~1s at 60fps

    /// <summary>The synthetic UnlockItem we use for granting. Hooks check this to
    /// skip sending a LocationCheck for our own synthetic grant calls.</summary>
    public Fabraz.UnlockItem? SyntheticUnlockItem => _unlockItem;

    private static bool _typeRegistered;

    /// <summary>Register the managed MonoBehaviour with Il2Cpp. Safe to call from
    /// Plugin.Load() — only does the type registration step, no GameObject creation.</summary>
    public static void RegisterType()
    {
        if (_typeRegistered) return;
        ClassInjector.RegisterTypeInIl2Cpp<GrantHelper>();
        _typeRegistered = true;
        Plugin.Log?.LogInfo("[GrantHelper] Type registered with Il2Cpp.");
    }

    /// <summary>Lazy-create the helper GameObject. MUST be called from the main
    /// Unity thread (e.g., inside a Harmony postfix on a game method). Creating the
    /// GameObject too early in BepInEx startup leaves Unity unable to poll our Update.</summary>
    public static void EnsureCreated()
    {
        if (_instance is not null) return;
        if (!_typeRegistered) RegisterType();
        var go = new GameObject("DemonTidesAP_GrantHelper");
        GameObject.DontDestroyOnLoad(go);
        _instance = go.AddComponent<GrantHelper>();
        Plugin.Log?.LogInfo("[GrantHelper] GameObject created.");
    }

    private void Update()
    {
        if (!_updateLoggedOnce)
        {
            _updateLoggedOnce = true;
            Plugin.Log?.LogInfo("[GrantHelper] Update() loop is alive.");
        }
        if (!ReadyToGrant) return;
        if (s_drainRequested)
        {
            s_drainRequested = false;
            try { Plugin.Client?.DrainReceivedItems(); }
            catch (Exception e) { Plugin.Log?.LogError($"[GrantHelper] DrainReceivedItems threw: {e}"); }
        }

        // Periodic check — covers gear_hunt goal where the victory trigger is a
        // gear count threshold (no worldState flag flips when gears change).
        // ragnar_kill is also re-checked here as a safety net; the function is
        // idempotent once victory has been sent.
        if (++_periodicTickCounter >= PeriodicTickInterval)
        {
            _periodicTickCounter = 0;
            try { Plugin.Client?.CheckAndSendVictory(); }
            catch (Exception e) { Plugin.Log?.LogError($"[GrantHelper] CheckAndSendVictory threw: {e}"); }
        }
    }

    /// <summary>Grant immediately. MUST be called on the Unity main thread (the
    /// UnlockItem.Unlock Harmony prefix is on the main thread by construction,
    /// since Unity drives the Unlock call).</summary>
    public void GrantOnMainThread(string guid, string displayName)
    {
        GrantNow(guid, displayName);
    }

    private void GrantNow(string guid, string displayName)
    {
        try
        {
            var dict = Fabraz.ScriptableObjectWithId.StringToObject;
            if (dict is null || !dict.ContainsKey(guid))
            {
                Plugin.Log?.LogWarning($"[GrantHelper] No ItemData registered for GUID {guid} ('{displayName}'). Skipping.");
                return;
            }
            var soBase = dict[guid];
            var itemData = soBase.TryCast<Fabraz.ItemData>();
            if (itemData is null)
            {
                Plugin.Log?.LogWarning($"[GrantHelper] Object at GUID {guid} is not an ItemData (type={soBase.GetIl2CppType().Name}). Skipping.");
                return;
            }

            if (_unlockItem is null)
            {
                _unlockItem = gameObject.AddComponent<Fabraz.UnlockItem>();
            }
            _unlockItem.data = itemData;
            _unlockItem.Unlock();
            Plugin.Log?.LogInfo($"[GrantHelper] Granted '{itemData.name}' (class={itemData.GetIl2CppType().Name}, guid={guid}).");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[GrantHelper] GrantNow({guid}) failed: {e}");
        }
    }
}
