using System;
using Il2CppInterop.Runtime.Injection;
using TMPro;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace DemonTidesAP;

/// <summary>
/// Main-menu Archipelago connection panel. Opens when the player presses the
/// randomize button on the title screen (we hook
/// <c>TitleMenu.TriggerRandomizerPopup</c>) and gates the vanilla randomize
/// popup behind a successful AP connect. Lets the player enter server info
/// (host, port, slot, password) before connecting — overrides BepInEx config
/// for the rest of the session.
/// </summary>
public class ConnectionMenu : MonoBehaviour
{
    public ConnectionMenu(IntPtr ptr) : base(ptr) { }

    private static ConnectionMenu? _instance;
    public static ConnectionMenu? Instance => _instance;

    // The TitleMenu we'll call back into once the player successfully connects.
    private Fabraz.UI.TitleMenu? _pendingTitleMenu;

    // UI references built in Awake.
    private GameObject _canvasGo = null!;
    private GameObject _panelRoot = null!;
    private TMP_InputField _hostField = null!;
    private TMP_InputField _portField = null!;
    private TMP_InputField _slotField = null!;
    private TMP_InputField _passwordField = null!;
    private TextMeshProUGUI _statusLabel = null!;
    private Button _connectButton = null!;
    private Button _cancelButton = null!;
    private TMP_FontAsset? _font;

    private bool _connecting;

    // Demon Tides UI palette (eyeballed from the in-game randomize popup +
    // settings menu): cream panels with thick dark borders, magenta titles
    // and labels, dark navy body text, blue accents.
    private static readonly Color ColPanelCream   = new(0.95f, 0.93f, 0.88f, 1f);
    private static readonly Color ColPanelBorder  = new(0.13f, 0.10f, 0.16f, 1f);
    private static readonly Color ColMagenta      = new(0.93f, 0.13f, 0.48f, 1f);
    private static readonly Color ColDarkText     = new(0.18f, 0.13f, 0.20f, 1f);
    private static readonly Color ColInputBack    = new(0.86f, 0.84f, 0.79f, 1f);
    private static readonly Color ColInputBorder  = new(0.32f, 0.26f, 0.34f, 1f);
    private static readonly Color ColButtonWhite  = new(0.98f, 0.97f, 0.93f, 1f);
    private static readonly Color ColAccentBlue   = new(0.26f, 0.62f, 0.86f, 1f);

    // Restore cursor + time state when the menu closes.
    private bool _savedCursorVisible;
    private CursorLockMode _savedCursorLock;
    private float _savedTimeScale = 1f;
    private bool _panelOwnsCursor;

    private static bool _typeRegistered;
    public static void RegisterType()
    {
        if (_typeRegistered) return;
        ClassInjector.RegisterTypeInIl2Cpp<ConnectionMenu>();
        _typeRegistered = true;
        Plugin.Log?.LogInfo("[ConnectionMenu] Type registered with Il2Cpp.");
    }

    public static void EnsureCreated()
    {
        if (_instance is not null) return;
        if (!_typeRegistered) RegisterType();
        var go = new GameObject("DemonTidesAP_ConnectionMenu");
        GameObject.DontDestroyOnLoad(go);
        _instance = go.AddComponent<ConnectionMenu>();
    }

    /// <summary>Display the panel. <paramref name="titleMenu"/> is the
    /// <c>TitleMenu</c> to re-invoke the randomizer popup on after a successful
    /// connect — pass null when opening in-game (e.g., from the F8 hotkey),
    /// in which case Connect just dismisses the panel.</summary>
    public void Show(Fabraz.UI.TitleMenu? titleMenu)
    {
        _pendingTitleMenu = titleMenu;
        if (_panelRoot is null) return;
        if (_canvasGo is not null) _canvasGo.SetActive(true);

        // Take over input state so the game behind us doesn't react.
        if (!_panelOwnsCursor)
        {
            _savedCursorVisible = Cursor.visible;
            _savedCursorLock = Cursor.lockState;
            _savedTimeScale = Time.timeScale;
            _panelOwnsCursor = true;
        }
        Cursor.visible = true;
        Cursor.lockState = CursorLockMode.None;
        Time.timeScale = 0f;

        // Some scenes don't ship with a usable EventSystem (or it's wired to
        // the game's custom InputModule), so pointer clicks don't reach our
        // Canvas. Spawn a dedicated one and route to it while we're open.
        EnsureEventSystem();

        // Pre-populate with current settings.
        if (Plugin.Settings is not null)
        {
            _hostField.text = Plugin.Settings.ServerHost.Value ?? "";
            _portField.text = Plugin.Settings.ServerPort.Value.ToString();
            _slotField.text = Plugin.Settings.SlotName.Value ?? "";
            _passwordField.text = Plugin.Settings.Password.Value ?? "";
        }
        _statusLabel.text = "Enter Archipelago server details.";
        _connecting = false;
        _connectButton.interactable = true;
        _panelRoot.SetActive(true);

        // Give controller users a selected widget to navigate from.
        try
        {
            var es = UnityEngine.EventSystems.EventSystem.current;
            if (es is not null && _hostField is not null)
                es.SetSelectedGameObject(_hostField.gameObject);
        }
        catch (Exception e) { Plugin.Log?.LogWarning($"[ConnectionMenu] auto-select threw: {e.Message}"); }
    }

    public void Hide()
    {
        if (_panelRoot is not null) _panelRoot.SetActive(false);
        if (_canvasGo is not null) _canvasGo.SetActive(false); // also kill the backdrop
        _pendingTitleMenu = null;

        if (_panelOwnsCursor)
        {
            Cursor.visible = _savedCursorVisible;
            Cursor.lockState = _savedCursorLock;
            Time.timeScale = _savedTimeScale;
            _panelOwnsCursor = false;
        }
        TeardownEventSystem();
    }

    private void Awake()
    {
        try
        {
            var fonts = Resources.FindObjectsOfTypeAll<TMP_FontAsset>();
            if (fonts is not null && fonts.Length > 0) _font = fonts[0];

            // --- Canvas ---
            _canvasGo = new GameObject("Canvas");
            _canvasGo.transform.SetParent(transform, false);
            var canvasGo = _canvasGo;
            var canvas = canvasGo.AddComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = 31000; // above MessageOverlay
            var scaler = canvasGo.AddComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920f, 1080f);
            scaler.matchWidthOrHeight = 1f;
            canvasGo.AddComponent<GraphicRaycaster>();

            // --- Backdrop (dim screen behind panel) ---
            var backdropGo = new GameObject("Backdrop");
            backdropGo.transform.SetParent(canvasGo.transform, false);
            var brt = backdropGo.AddComponent<RectTransform>();
            brt.anchorMin = Vector2.zero;
            brt.anchorMax = Vector2.one;
            brt.offsetMin = Vector2.zero;
            brt.offsetMax = Vector2.zero;
            var backImg = backdropGo.AddComponent<Image>();
            backImg.color = new Color(0f, 0f, 0f, 0.55f);

            // --- Panel: outer dark border + inner cream fill (DT cartoony look) ---
            var borderGo = new GameObject("PanelBorder");
            borderGo.transform.SetParent(canvasGo.transform, false);
            var brrt = borderGo.AddComponent<RectTransform>();
            brrt.anchorMin = new Vector2(0.5f, 0.5f);
            brrt.anchorMax = new Vector2(0.5f, 0.5f);
            brrt.pivot = new Vector2(0.5f, 0.5f);
            brrt.sizeDelta = new Vector2(700f, 580f);
            var borderImg = borderGo.AddComponent<Image>();
            borderImg.color = ColPanelBorder;

            _panelRoot = new GameObject("Panel");
            _panelRoot.transform.SetParent(borderGo.transform, false);
            var prt = _panelRoot.AddComponent<RectTransform>();
            prt.anchorMin = Vector2.zero;
            prt.anchorMax = Vector2.one;
            prt.offsetMin = new Vector2(8f, 8f);
            prt.offsetMax = new Vector2(-8f, -8f);
            var panelImg = _panelRoot.AddComponent<Image>();
            panelImg.color = ColPanelCream;

            var layout = _panelRoot.AddComponent<VerticalLayoutGroup>();
            layout.padding = new RectOffset(32, 32, 28, 28);
            layout.spacing = 12f;
            layout.childAlignment = TextAnchor.UpperCenter;
            layout.childForceExpandWidth = true;
            layout.childForceExpandHeight = false;

            // --- Title (magenta, bold, large) ---
            AddLabel(_panelRoot.transform, "ARCHIPELAGO!", 40, FontStyles.Bold, TextAlignmentOptions.Center, ColMagenta);
            AddLabel(_panelRoot.transform, "Enter your server details, then hit CONNECT.",
                     20, FontStyles.Normal, TextAlignmentOptions.Center, ColDarkText);

            // --- Input fields ---
            _hostField     = AddInputField(_panelRoot.transform, "Host (e.g. archipelago.gg)", false);
            _portField     = AddInputField(_panelRoot.transform, "Port", false);
            _slotField     = AddInputField(_panelRoot.transform, "Slot Name", false);
            _passwordField = AddInputField(_panelRoot.transform, "Password (optional)", true);

            // --- Status ---
            _statusLabel = AddLabel(_panelRoot.transform, "", 18, FontStyles.Italic, TextAlignmentOptions.Center, ColAccentBlue);

            // --- Buttons row ---
            var rowGo = new GameObject("Buttons");
            rowGo.transform.SetParent(_panelRoot.transform, false);
            var rowRt = rowGo.AddComponent<RectTransform>();
            rowRt.sizeDelta = new Vector2(0f, 60f);
            var rowLayout = rowGo.AddComponent<HorizontalLayoutGroup>();
            rowLayout.spacing = 20f;
            rowLayout.childAlignment = TextAnchor.MiddleCenter;
            rowLayout.childForceExpandWidth = true;
            rowLayout.childForceExpandHeight = true;

            _connectButton = AddButton(rowGo.transform, "CONNECT!", ColMagenta,  OnConnectClicked);
            _cancelButton  = AddButton(rowGo.transform, "NOPE!",    ColDarkText, OnCancelClicked);

            _panelRoot.SetActive(false);
            _canvasGo.SetActive(false); // entire canvas off until Show() — otherwise the backdrop dims forever
            Plugin.Log?.LogInfo("[ConnectionMenu] Panel initialised.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[ConnectionMenu] Awake failed: {e}");
        }
    }

    private TextMeshProUGUI AddLabel(Transform parent, string text, int size, FontStyles style, TextAlignmentOptions align, Color? color = null)
    {
        var go = new GameObject("Label");
        go.transform.SetParent(parent, false);
        var rt = go.AddComponent<RectTransform>();
        rt.sizeDelta = new Vector2(0f, size + 8f);
        var label = go.AddComponent<TextMeshProUGUI>();
        if (_font is not null) label.font = _font;
        label.fontSize = size;
        label.fontStyle = style;
        label.alignment = align;
        label.color = color ?? ColDarkText;
        label.text = text;
        var le = go.AddComponent<LayoutElement>();
        le.preferredHeight = size + 12f;
        le.minHeight = size + 12f;
        return label;
    }

    private TMP_InputField AddInputField(Transform parent, string placeholder, bool isPassword)
    {
        // Outer dark border ring (1-2px) + inner pale input area, mirroring
        // the cartoony outlined look of DT's settings tiles.
        var borderGo = new GameObject("InputBorder");
        borderGo.transform.SetParent(parent, false);
        var brt = borderGo.AddComponent<RectTransform>();
        brt.sizeDelta = new Vector2(0f, 52f);
        var brdImg = borderGo.AddComponent<Image>();
        brdImg.color = ColInputBorder;
        var le = borderGo.AddComponent<LayoutElement>();
        le.preferredHeight = 52f;
        le.minHeight = 52f;
        le.flexibleHeight = 0f;

        var rowGo = new GameObject("InputRow");
        rowGo.transform.SetParent(borderGo.transform, false);
        var rowRt = rowGo.AddComponent<RectTransform>();
        rowRt.anchorMin = Vector2.zero;
        rowRt.anchorMax = Vector2.one;
        rowRt.offsetMin = new Vector2(3f, 3f);
        rowRt.offsetMax = new Vector2(-3f, -3f);
        var rowImg = rowGo.AddComponent<Image>();
        rowImg.color = ColInputBack;

        var textArea = new GameObject("TextArea");
        textArea.transform.SetParent(rowGo.transform, false);
        var taRt = textArea.AddComponent<RectTransform>();
        taRt.anchorMin = Vector2.zero;
        taRt.anchorMax = Vector2.one;
        taRt.offsetMin = new Vector2(14f, 6f);
        taRt.offsetMax = new Vector2(-14f, -6f);
        textArea.AddComponent<RectMask2D>();

        var phGo = new GameObject("Placeholder");
        phGo.transform.SetParent(textArea.transform, false);
        var phRt = phGo.AddComponent<RectTransform>();
        phRt.anchorMin = Vector2.zero;
        phRt.anchorMax = Vector2.one;
        phRt.offsetMin = Vector2.zero;
        phRt.offsetMax = Vector2.zero;
        var phLabel = phGo.AddComponent<TextMeshProUGUI>();
        if (_font is not null) phLabel.font = _font;
        phLabel.fontSize = 22;
        phLabel.fontStyle = FontStyles.Italic;
        phLabel.color = new Color(ColDarkText.r, ColDarkText.g, ColDarkText.b, 0.45f);
        phLabel.alignment = TextAlignmentOptions.MidlineLeft;
        phLabel.text = placeholder;

        var textGo = new GameObject("Text");
        textGo.transform.SetParent(textArea.transform, false);
        var txRt = textGo.AddComponent<RectTransform>();
        txRt.anchorMin = Vector2.zero;
        txRt.anchorMax = Vector2.one;
        txRt.offsetMin = Vector2.zero;
        txRt.offsetMax = Vector2.zero;
        var txLabel = textGo.AddComponent<TextMeshProUGUI>();
        if (_font is not null) txLabel.font = _font;
        txLabel.fontSize = 22;
        txLabel.color = ColDarkText;
        txLabel.alignment = TextAlignmentOptions.MidlineLeft;

        var input = rowGo.AddComponent<TMP_InputField>();
        input.textViewport = taRt;
        input.textComponent = txLabel;
        input.placeholder = phLabel;
        input.fontAsset = _font;
        input.pointSize = 22;
        input.caretColor = ColMagenta;
        input.selectionColor = new Color(ColMagenta.r, ColMagenta.g, ColMagenta.b, 0.35f);
        if (isPassword)
        {
            input.contentType = TMP_InputField.ContentType.Password;
            input.asteriskChar = '*';
        }
        return input;
    }

    private Button AddButton(Transform parent, string label, Color tint, Action onClick)
    {
        // Outer dark border + inner cream fill, matching DT's "NOPE / RANDOMIZE / HEX YEAH" pills.
        var borderGo = new GameObject("ButtonBorder");
        borderGo.transform.SetParent(parent, false);
        var brt = borderGo.AddComponent<RectTransform>();
        brt.sizeDelta = new Vector2(180f, 60f);
        var brdImg = borderGo.AddComponent<Image>();
        brdImg.color = ColPanelBorder;
        var le = borderGo.AddComponent<LayoutElement>();
        le.preferredHeight = 60f;
        le.minHeight = 60f;
        le.preferredWidth = 200f;

        var go = new GameObject("Button");
        go.transform.SetParent(borderGo.transform, false);
        var rt = go.AddComponent<RectTransform>();
        rt.anchorMin = Vector2.zero;
        rt.anchorMax = Vector2.one;
        rt.offsetMin = new Vector2(4f, 4f);
        rt.offsetMax = new Vector2(-4f, -4f);
        var img = go.AddComponent<Image>();
        img.color = ColButtonWhite;
        var btn = go.AddComponent<Button>();
        btn.targetGraphic = img;

        // Highlighted / selected = magenta tinted, focused button reads loud.
        var colors = btn.colors;
        colors.normalColor      = Color.white;
        colors.highlightedColor = new Color(1.10f, 0.85f, 0.95f, 1f);
        colors.selectedColor    = new Color(1.05f, 0.80f, 0.92f, 1f);
        colors.pressedColor     = new Color(0.85f, 0.65f, 0.78f, 1f);
        colors.disabledColor    = new Color(0.7f, 0.65f, 0.65f, 1f);
        colors.colorMultiplier  = 1f;
        btn.colors = colors;

        var textGo = new GameObject("Text");
        textGo.transform.SetParent(go.transform, false);
        var trt = textGo.AddComponent<RectTransform>();
        trt.anchorMin = Vector2.zero;
        trt.anchorMax = Vector2.one;
        trt.offsetMin = Vector2.zero;
        trt.offsetMax = Vector2.zero;
        var text = textGo.AddComponent<TextMeshProUGUI>();
        if (_font is not null) text.font = _font;
        text.fontSize = 26;
        text.fontStyle = FontStyles.Bold;
        text.alignment = TextAlignmentOptions.Center;
        text.color = tint; // pass color through as the label color (magenta/dark)
        text.text = label;

        // Use Il2CppInterop's DelegateSupport so the managed lambda actually
        // survives the cross-runtime hop. Direct cast to UnityAction silently
        // drops the listener.
        Action wrapped = () =>
        {
            Plugin.Log?.LogInfo($"[ConnectionMenu] '{label}' button clicked.");
            try { onClick(); }
            catch (Exception e) { Plugin.Log?.LogError($"[ConnectionMenu] {label} handler threw: {e}"); }
        };
        var il2cppAction = Il2CppInterop.Runtime.DelegateSupport.ConvertDelegate<UnityAction>(wrapped);
        btn.onClick.AddListener(il2cppAction);

        return btn;
    }

    private void OnConnectClicked()
    {
        if (_connecting) return;
        _connecting = true;
        _connectButton.interactable = false;
        _statusLabel.text = "Connecting...";

        var client = Plugin.Client;
        if (client is null || Plugin.Settings is null)
        {
            _statusLabel.text = "Internal error: no client available.";
            _connecting = false;
            _connectButton.interactable = true;
            return;
        }

        // Stash the entered values into BepInEx config so the live ApSettings
        // reads them on the next TryConnectAsync. (Also persists for future
        // launches — same as if the user edited the config file.)
        if (!string.IsNullOrWhiteSpace(_hostField.text))
            Plugin.Settings.ServerHost.Value = _hostField.text.Trim();
        if (int.TryParse(_portField.text?.Trim(), out var p) && p > 0 && p < 65536)
            Plugin.Settings.ServerPort.Value = p;
        if (!string.IsNullOrWhiteSpace(_slotField.text))
            Plugin.Settings.SlotName.Value = _slotField.text.Trim();
        Plugin.Settings.Password.Value = _passwordField.text ?? "";
        Plugin.Settings.Enabled.Value = true;

        _ = System.Threading.Tasks.Task.Run(async () =>
        {
            var ok = false;
            try { ok = await client.TryConnectAsync(); }
            catch (Exception e) { Plugin.Log?.LogError($"[ConnectionMenu] Connect threw: {e}"); }
            // Hop back to main thread to mutate UI.
            ConnectionMenu.Instance?.QueueResult(ok);
        });
    }

    // Thread-safe result delivery — Update() picks this up next frame.
    private volatile int _pendingResult; // 0 none, 1 success, 2 failure
    public void QueueResult(bool ok) => _pendingResult = ok ? 1 : 2;

    private bool _updateLogged;
    private void Update()
    {
        if (!_updateLogged)
        {
            _updateLogged = true;
            Plugin.Log?.LogInfo("[ConnectionMenu] Update() loop is alive.");
        }

        // F8 hotkey — toggle the panel any time, in-game or in menu. Lets the
        // player connect manually after loading a save without going through
        // the title-screen flow.
        try
        {
            if (UnityEngine.Input.GetKeyDown(UnityEngine.KeyCode.F8))
            {
                Plugin.Log?.LogInfo("[ConnectionMenu] F8 keydown detected.");
                if (_canvasGo is not null && _canvasGo.activeSelf)
                {
                    Hide();
                }
                else
                {
                    Show(null);
                }
            }
        }
        catch (Exception e) { Plugin.Log?.LogError($"[ConnectionMenu] F8 toggle threw: {e}"); }

        // While the panel is up, force cursor visible every frame (the game
        // re-hides it on its own Update otherwise) and handle Tab navigation
        // between the input fields and buttons.
        if (_canvasGo is not null && _canvasGo.activeSelf)
        {
            Cursor.visible = true;
            Cursor.lockState = CursorLockMode.None;

            try
            {
                if (UnityEngine.Input.GetKeyDown(UnityEngine.KeyCode.Tab))
                {
                    AdvanceFocus(reverse: UnityEngine.Input.GetKey(UnityEngine.KeyCode.LeftShift)
                                       || UnityEngine.Input.GetKey(UnityEngine.KeyCode.RightShift));
                }
                else if (UnityEngine.Input.GetKeyDown(UnityEngine.KeyCode.Escape))
                {
                    Hide();
                }
            }
            catch (Exception e) { Plugin.Log?.LogWarning($"[ConnectionMenu] focus key threw: {e.Message}"); }
        }

        var result = _pendingResult;
        if (result == 0) return;
        _pendingResult = 0;
        if (result == 1)
        {
            _statusLabel.text = "Connected!";
            try
            {
                var slot = Plugin.Settings?.SlotName.Value ?? "?";
                var host = Plugin.Settings?.ServerHost.Value ?? "?";
                MessageOverlay.Add(
                    $"<color=#88FF88>Archipelago connected</color> as <b>{slot}</b> ({host})",
                    durationSeconds: 6f);
            }
            catch (Exception e) { Plugin.Log?.LogWarning($"[ConnectionMenu] toast threw: {e.Message}"); }
            var tm = _pendingTitleMenu;
            Hide();
            // Hand control back to vanilla — re-trigger the randomizer popup
            // now that AP is connected; the prefix will let it through this time.
            // Use HarmonyLib.AccessTools to invoke the private method by name —
            // Unity's MonoBehaviour.Invoke(string) doesn't reliably resolve
            // private methods through Il2CppInterop.
            if (tm is not null)
            {
                try
                {
                    Patches.TitleMenuTriggerRandomizerPopupHook.AllowNext = true;
                    var method = HarmonyLib.AccessTools.Method(typeof(Fabraz.UI.TitleMenu), "TriggerRandomizerPopup");
                    if (method is not null)
                    {
                        method.Invoke(tm, null);
                        Plugin.Log?.LogInfo("[ConnectionMenu] Re-invoked TriggerRandomizerPopup.");
                    }
                    else
                    {
                        Plugin.Log?.LogWarning("[ConnectionMenu] TriggerRandomizerPopup not found via AccessTools.");
                    }
                }
                catch (Exception e) { Plugin.Log?.LogError($"[ConnectionMenu] Re-invoke popup failed: {e}"); }
            }
        }
        else
        {
            _statusLabel.text = "Connection failed. Check settings + server, then retry.";
            _connecting = false;
            _connectButton.interactable = true;
        }
    }

    private void OnCancelClicked()
    {
        Hide();
    }

    private GameObject? _ownEventSystemGo;
    private EventSystem? _savedEventSystem;

    private void EnsureEventSystem()
    {
        try
        {
            // If a working EventSystem is already current AND it has a usable
            // input module, leave it alone.
            var current = EventSystem.current;
            if (current is not null)
            {
                var module = current.GetComponent<StandaloneInputModule>();
                if (module is not null && module.enabled) return;
            }

            // Else stand up our own and make it current.
            if (_ownEventSystemGo is null)
            {
                _ownEventSystemGo = new GameObject("DemonTidesAP_EventSystem");
                GameObject.DontDestroyOnLoad(_ownEventSystemGo);
                var es = _ownEventSystemGo.AddComponent<EventSystem>();
                _ownEventSystemGo.AddComponent<StandaloneInputModule>();
                _savedEventSystem = current;
                EventSystem.current = es;
                Plugin.Log?.LogInfo("[ConnectionMenu] Created dedicated EventSystem for pointer input.");
            }
            else
            {
                _ownEventSystemGo.SetActive(true);
                EventSystem.current = _ownEventSystemGo.GetComponent<EventSystem>();
            }
        }
        catch (Exception e)
        {
            Plugin.Log?.LogWarning($"[ConnectionMenu] EnsureEventSystem failed: {e.Message}");
        }
    }

    private void TeardownEventSystem()
    {
        try
        {
            if (_ownEventSystemGo is not null)
            {
                _ownEventSystemGo.SetActive(false);
                EventSystem.current = _savedEventSystem;
            }
        }
        catch (Exception e) { Plugin.Log?.LogWarning($"[ConnectionMenu] TeardownEventSystem failed: {e.Message}"); }
    }

    /// <summary>Cycle the EventSystem's current selection through the four
    /// input fields and two buttons. Tab forward, Shift+Tab backward. Also
    /// activates the field so typing flows into it immediately.</summary>
    private void AdvanceFocus(bool reverse)
    {
        var es = UnityEngine.EventSystems.EventSystem.current;
        if (es is null) return;

        var order = new GameObject?[]
        {
            _hostField?.gameObject,
            _portField?.gameObject,
            _slotField?.gameObject,
            _passwordField?.gameObject,
            _connectButton?.gameObject,
            _cancelButton?.gameObject,
        };

        // Find current index — fall back to -1 (which maps to index 0 going forward).
        int current = -1;
        var sel = es.currentSelectedGameObject;
        for (int i = 0; i < order.Length; i++)
        {
            if (order[i] is not null && order[i]!.Equals(sel)) { current = i; break; }
        }

        int next = current;
        for (int step = 0; step < order.Length; step++)
        {
            next = ((reverse ? next - 1 : next + 1) + order.Length) % order.Length;
            if (order[next] is not null) break;
        }

        var target = order[next];
        if (target is null) return;
        es.SetSelectedGameObject(target);

        // For input fields, also call ActivateInputField so typing goes in
        // without an extra click.
        var input = target.GetComponent<TMP_InputField>();
        if (input is not null) input.ActivateInputField();
    }
}
