using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using BepInEx;

namespace DemonTidesAP.Seed;

/// <summary>
/// On-disk AP seed file. Phase 6a uses a hand-crafted JSON; Phase 6b will write
/// this file from the Python AP world.
/// </summary>
public class ApSeed
{
    /// <summary>Unique seed identifier (for logging / connecting to the AP server).</summary>
    public string seedId { get; set; } = "";

    /// <summary>File format version. Bump when the schema changes.</summary>
    public int version { get; set; } = 1;

    /// <summary>
    /// Maps each "location" ItemData GUID to the "replacement" ItemData GUID.
    /// Same shape as the vanilla randomizerDictionary.
    /// </summary>
    public Dictionary<string, string> mapping { get; set; } = new();

    public static string DefaultPath =>
        Path.Combine(Paths.ConfigPath, "DemonTidesAP", "seed.json");

    public static ApSeed? TryLoad(string path)
    {
        if (!File.Exists(path)) return null;
        var json = File.ReadAllText(path);
        var opts = new JsonSerializerOptions
        {
            PropertyNameCaseInsensitive = true,
            ReadCommentHandling = JsonCommentHandling.Skip,
            AllowTrailingCommas = true,
        };
        return JsonSerializer.Deserialize<ApSeed>(json, opts);
    }
}
