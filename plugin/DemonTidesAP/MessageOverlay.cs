using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Text;
using Archipelago.MultiClient.Net.MessageLog.Messages;
using Archipelago.MultiClient.Net.MessageLog.Parts;
using Il2CppInterop.Runtime.Injection;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace DemonTidesAP;

/// <summary>
/// Top-right on-screen feed of multiworld activity. Modeled after Ori BF's
/// RandomizerMessager but rendered via TextMeshPro on a screen-space Canvas
/// (Demon Tides is IL2CPP and strips IMGUI, so OnGUI is unavailable).
/// Driven by <c>session.MessageLog.OnMessageReceived</c>.
/// </summary>
public class MessageOverlay : MonoBehaviour
{
    public MessageOverlay(IntPtr ptr) : base(ptr) { }

    private static MessageOverlay? _instance;
    public static MessageOverlay? Instance => _instance;

    public const int   MaxOnScreen          = 12;
    public const float DefaultDurationSecs  = 8f;
    public const float FadeThresholdSecs    = 2f;
    public const float OverlayWidthFraction = 1f / 3f;
    public const float Margin               = 12f;
    public const int   FontSize             = 22;
    /// <summary>Canvas sort order — high enough to sit above gameplay HUD.</summary>
    public const int   CanvasSortOrder      = 32000;

    private sealed class Line
    {
        public TextMeshProUGUI Label = null!;
        public float Duration;
    }

    // Thread-safe inbox. AP callbacks run on the socket thread.
    private static readonly ConcurrentQueue<(string Text, float Duration)> _pending = new();

    private readonly List<Line> _active = new();
    private RectTransform _rootRect = null!;
    private TMP_FontAsset? _font;

    private static bool _typeRegistered;

    public static void RegisterType()
    {
        if (_typeRegistered) return;
        ClassInjector.RegisterTypeInIl2Cpp<MessageOverlay>();
        _typeRegistered = true;
        Plugin.Log?.LogInfo("[MessageOverlay] Type registered with Il2Cpp.");
    }

    public static void EnsureCreated()
    {
        if (_instance is not null) return;
        if (!_typeRegistered) RegisterType();
        var go = new GameObject("DemonTidesAP_MessageOverlay");
        GameObject.DontDestroyOnLoad(go);
        _instance = go.AddComponent<MessageOverlay>();
        Plugin.Log?.LogInfo("[MessageOverlay] GameObject created.");
    }

    private void Awake()
    {
        try
        {
            // Find a font already loaded by the game — DT uses TMP heavily so
            // there's always at least one available.
            var fonts = Resources.FindObjectsOfTypeAll<TMP_FontAsset>();
            if (fonts is not null && fonts.Length > 0) _font = fonts[0];

            // --- Canvas root ---
            var canvasGo = new GameObject("Canvas");
            canvasGo.transform.SetParent(transform, false);
            GameObject.DontDestroyOnLoad(canvasGo);

            var canvas = canvasGo.AddComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = CanvasSortOrder;

            var scaler = canvasGo.AddComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920f, 1080f);
            scaler.matchWidthOrHeight = 1f;

            // --- Layout container (top-right, vertical) ---
            var rootGo = new GameObject("Root");
            rootGo.transform.SetParent(canvasGo.transform, false);
            _rootRect = rootGo.AddComponent<RectTransform>();
            _rootRect.anchorMin = new Vector2(1f - OverlayWidthFraction, 0f);
            _rootRect.anchorMax = new Vector2(1f, 1f);
            _rootRect.offsetMin = new Vector2(0f, Margin);
            _rootRect.offsetMax = new Vector2(-Margin, -Margin);
            _rootRect.pivot = new Vector2(1f, 1f);

            var layout = rootGo.AddComponent<VerticalLayoutGroup>();
            layout.childAlignment = TextAnchor.UpperRight;
            layout.spacing = 2f;
            layout.childControlWidth = true;
            layout.childControlHeight = true;
            layout.childForceExpandWidth = true;
            layout.childForceExpandHeight = false;

            Plugin.Log?.LogInfo("[MessageOverlay] Canvas + layout initialised.");
        }
        catch (Exception e)
        {
            Plugin.Log?.LogError($"[MessageOverlay] Awake failed: {e}");
        }
    }

    private void Update()
    {
        // 1) Pull pending messages onto the canvas.
        while (_pending.TryDequeue(out var entry))
        {
            try { SpawnLine(entry.Text, entry.Duration); }
            catch (Exception e) { Plugin.Log?.LogError($"[MessageOverlay] SpawnLine threw: {e}"); }
        }

        // 2) Decrement durations + fade.
        float dt = Time.deltaTime;
        for (int i = _active.Count - 1; i >= 0; i--)
        {
            var line = _active[i];
            line.Duration -= dt;

            if (line.Duration <= 0f)
            {
                if (line.Label is not null && line.Label.gameObject is not null)
                    GameObject.Destroy(line.Label.gameObject);
                _active.RemoveAt(i);
                continue;
            }

            float opacity = line.Duration < FadeThresholdSecs
                ? Mathf.Clamp01(line.Duration / FadeThresholdSecs)
                : 1f;
            if (line.Label is not null)
                line.Label.alpha = opacity;
        }

        // 3) Cap visible count — drop the oldest if we exceed the limit.
        while (_active.Count > MaxOnScreen)
        {
            var oldest = _active[0];
            if (oldest.Label is not null && oldest.Label.gameObject is not null)
                GameObject.Destroy(oldest.Label.gameObject);
            _active.RemoveAt(0);
        }
    }

    private void SpawnLine(string text, float duration)
    {
        if (_rootRect is null) return;

        var go = new GameObject("Line");
        go.transform.SetParent(_rootRect, false);

        var label = go.AddComponent<TextMeshProUGUI>();
        if (_font is not null) label.font = _font;
        label.fontSize = FontSize;
        label.alignment = TextAlignmentOptions.TopRight;
        label.enableWordWrapping = true;
        label.richText = true;
        label.text = text;
        label.color = Color.white;

        // Newest at top — insert as first child.
        go.transform.SetAsFirstSibling();

        _active.Add(new Line { Label = label, Duration = duration });
    }

    /// <summary>Add a plain or pre-formatted rich-text message. Thread-safe.</summary>
    public static void Add(string text, float? durationSeconds = null)
    {
        if (string.IsNullOrEmpty(text)) return;
        _pending.Enqueue((text, durationSeconds ?? DefaultDurationSecs));
    }

    /// <summary>Format an AP LogMessage (with per-part colors) into a rich-text
    /// line and queue it. Thread-safe — called from the AP socket thread.</summary>
    public static void Add(LogMessage logMessage)
    {
        if (logMessage is null) return;
        try
        {
            var sb = new StringBuilder();
            foreach (MessagePart part in logMessage.Parts)
            {
                if (part.IsBackgroundColor)
                {
                    sb.Append(part.Text);
                }
                else
                {
                    var c = part.Color;
                    sb.Append("<color=#")
                      .Append(c.R.ToString("X2"))
                      .Append(c.G.ToString("X2"))
                      .Append(c.B.ToString("X2"))
                      .Append('>')
                      .Append(part.Text)
                      .Append("</color>");
                }
            }
            Add(sb.ToString());
        }
        catch (Exception e)
        {
            Plugin.Log?.LogWarning($"[MessageOverlay] Add(LogMessage) failed: {e.Message}");
        }
    }
}
