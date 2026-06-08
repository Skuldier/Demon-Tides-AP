using BepInEx.Configuration;

namespace DemonTidesAP;

/// <summary>
/// BepInEx-backed configuration. The .cfg file is auto-generated on first launch at:
///   <GameDir>\BepInEx\config\com.skuldier.demontidesap.cfg
/// Edit it externally (or in-game once we add UI later); changes are picked up at next launch.
/// </summary>
public class ApSettings
{
    public readonly ConfigEntry<bool> Enabled;
    public readonly ConfigEntry<string> ServerHost;
    public readonly ConfigEntry<int> ServerPort;
    public readonly ConfigEntry<string> SlotName;
    public readonly ConfigEntry<string> Password;
    public readonly ConfigEntry<bool> DeathLink;
    public readonly ConfigEntry<int> ConnectionTimeoutSeconds;
    public readonly ConfigEntry<bool> QuickStart;

    public ApSettings(ConfigFile cfg)
    {
        const string srv = "Server";
        const string opt = "Options";

        Enabled = cfg.Bind(srv, "Enabled", false,
            "Master switch. When false, the plugin reads from seed.json (Phase 6a behavior). When true, it connects to an Archipelago server.");

        ServerHost = cfg.Bind(srv, "Host", "archipelago.gg",
            "Archipelago server host (no scheme, no port).");

        ServerPort = cfg.Bind(srv, "Port", 38281,
            "Archipelago server port.");

        SlotName = cfg.Bind(srv, "SlotName", "",
            "Your slot name in the Archipelago session.");

        Password = cfg.Bind(srv, "Password", "",
            "Server password (empty if the session has none).");

        DeathLink = cfg.Bind(opt, "DeathLink", false,
            "If true, opt into Death Link (your death kills other DeathLink players and vice-versa).");

        ConnectionTimeoutSeconds = cfg.Bind(opt, "ConnectionTimeoutSeconds", 10,
            "How long to wait for the connection attempt before giving up.");

        QuickStart = cfg.Bind(opt, "QuickStart", false,
            "Dev/testing toggle. When true, new randomizer saves have the tutorial events pre-fired (skips intro cutscenes / forced tutorial). You arrive at the world map immediately instead of playing through the intro.");
    }

    public string ServerUri => $"ws://{ServerHost.Value}:{ServerPort.Value}";
}
