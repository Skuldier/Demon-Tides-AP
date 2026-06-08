"""
Map each bundle that holds a placement to a human-readable label by inspecting
its contents.

For scene bundles: the bundle's name (as set by Unity's AssetBundle.name) is
the level. For prefab bundles: the root GameObject's m_Name.

We use the Addressables catalog to map bundle file -> Addressable key -> human
path. That gives us "Assets/Scenes/Worlds/Golden/Level_Golden_5_SewerRuins.unity"
for the bundle that contains that scene.
"""
import base64
import json
import struct
from pathlib import Path
from collections import defaultdict

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
catalog_path = GAME_AA / "catalog.json"
catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

# m_InternalIds = list of all internal ids (some bundles, some asset paths)
internal_ids = catalog["m_InternalIds"]

# Decode m_BucketDataString and m_EntryDataString to build the mapping
# m_KeyDataString -> sequence of keys
# m_BucketDataString -> for each key index: offset into entries + count
# m_EntryDataString -> entries (each entry has internalId index, providerIndex,
#                      dependencyKey, depHash, type, primaryKey, resourceType)
# Format: see Unity's ContentCatalogData.cs


def b64decode(s):
    return base64.b64decode(s)


key_data = b64decode(catalog["m_KeyDataString"])
bucket_data = b64decode(catalog["m_BucketDataString"])
entry_data = b64decode(catalog["m_EntryDataString"])
extra_data = b64decode(catalog["m_ExtraDataString"])
print(f"key_data: {len(key_data)} bytes")
print(f"bucket_data: {len(bucket_data)} bytes")
print(f"entry_data: {len(entry_data)} bytes")
print(f"extra_data: {len(extra_data)} bytes")


def read_key(offset):
    """Decode one key. Format: 1 byte kind, then payload."""
    kind = key_data[offset]
    offset += 1
    if kind == 0:  # AsciiString
        length = struct.unpack_from("<i", key_data, offset)[0]
        offset += 4
        s = key_data[offset:offset+length].decode("ascii", errors="replace")
        return s, offset + length
    if kind == 1:  # UnicodeString
        length = struct.unpack_from("<i", key_data, offset)[0]
        offset += 4
        s = key_data[offset:offset+length].decode("utf-16-le", errors="replace")
        return s, offset + length
    if kind == 2:  # UInt16
        v = struct.unpack_from("<H", key_data, offset)[0]
        return v, offset + 2
    if kind == 3:  # UInt32
        v = struct.unpack_from("<I", key_data, offset)[0]
        return v, offset + 4
    if kind == 4:  # Int32
        v = struct.unpack_from("<i", key_data, offset)[0]
        return v, offset + 4
    if kind == 5:  # Hash128 (16 bytes)
        v = key_data[offset:offset+16].hex()
        return v, offset + 16
    if kind == 6:  # Type
        # First 4 bytes = index into m_resourceTypes
        v = struct.unpack_from("<I", key_data, offset)[0]
        return ("type", v), offset + 4
    if kind == 7:  # JsonObject
        # not used commonly
        return ("?json?",), offset + 1
    return ("?kind", kind), offset


# bucket_data layout: int32 count, then for each: int32 keyOffset, int32 entryCount,
# followed by entryCount * int32 entryOffsets.
n_keys = struct.unpack_from("<i", bucket_data, 0)[0]
print(f"buckets: {n_keys}")
buckets = []  # list of (key_value, [entry_indices])
off = 4
for _ in range(n_keys):
    key_off, entry_count = struct.unpack_from("<ii", bucket_data, off)
    off += 8
    entry_indices = list(struct.unpack_from(f"<{entry_count}i", bucket_data, off))
    off += entry_count * 4
    key_val, _ = read_key(key_off)
    buckets.append((key_val, entry_indices))


# entry_data layout: int32 entry_count, then entries of fixed size.
# In Unity addressables, each entry is 28 bytes:
#   int32 internalIdIndex
#   int32 providerIndex
#   int32 dependencyKey
#   int32 depHash
#   int32 dataIndex
#   int32 primaryKey  (key index)
#   int32 resourceType
n_entries = struct.unpack_from("<i", entry_data, 0)[0]
print(f"entries: {n_entries}")
entries = []
off = 4
for _ in range(n_entries):
    internal_id_idx, provider_idx, dep_key, dep_hash, data_idx, primary_key, resource_type = \
        struct.unpack_from("<iiiiiii", entry_data, off)
    off += 28
    entries.append((internal_id_idx, provider_idx, dep_key, dep_hash, data_idx, primary_key, resource_type))

# Build a mapping: bundle path -> list of (key_value, entry)
# A bundle's "key" is its hash filename like "0074ccad...bundle"
# Asset entries reference a bundle as a dependency
bundle_to_keys = defaultdict(list)
for kval, eidx_list in buckets:
    for ei in eidx_list:
        e = entries[ei]
        iid = internal_ids[e[0]] if 0 <= e[0] < len(internal_ids) else None
        if iid and iid.endswith(".bundle"):
            bundle_name = Path(iid.replace("\\", "/")).name
            bundle_to_keys[bundle_name].append((kval, e))

print(f"bundles with at least one entry: {len(bundle_to_keys)}")

# Build a clearer mapping: bundle -> set of asset-path keys
# (the str-typed keys that look like file paths)
bundle_label = {}
for bname, refs in bundle_to_keys.items():
    paths = sorted({kv for kv, _ in refs if isinstance(kv, str) and kv.startswith("Assets/")})
    bundle_label[bname] = paths

# Output mapping
OUT = DUMPS / "bundle_labels.json"
OUT.write_text(json.dumps(bundle_label, indent=2), encoding="utf-8")
print(f"Wrote {OUT}  ({OUT.stat().st_size:,} bytes)")

# Validate: find bundle for a known level
known_levels = [
    "Level_Ruins_4_Windmills",
    "Level_Golden_5_SewerRuins",
    "Level_Frigid_2_Glacier1",
]
print("\nSpot-check known levels:")
for ln in known_levels:
    matches = [(b, ps) for b, ps in bundle_label.items() if any(ln in p for p in ps)]
    for b, ps in matches:
        print(f"  {ln} -> bundle {b}")
        for p in ps:
            if ln in p:
                print(f"      key: {p}")

# Cross-reference with placement bundles - which level holds which placements?
placements = json.loads((DUMPS / "placements_classified.json").read_text(encoding="utf-8"))
REAL = {"CHEST", "CHALLENGE", "SHOP", "BOSS_REWARD"}
real_placements = [p for p in placements if p["category"] in REAL]
print(f"\nReal placements: {len(real_placements)}")

# Group placements by bundle and label
print("\nReal placement bundles and their labels:")
by_bundle = defaultdict(list)
for p in real_placements:
    by_bundle[p["bundle"]].append(p)

unlabeled = []
for bname in sorted(by_bundle):
    paths = bundle_label.get(bname, [])
    if not paths:
        unlabeled.append(bname)
        continue
    # Best label: a Level_* or Scene path
    best = None
    for path in paths:
        if "/Level_" in path or "/Scenes/" in path:
            best = path
            break
    if best is None:
        best = paths[0]
    cats = sorted({p["category"] for p in by_bundle[bname]})
    print(f"  {bname[:30]}  cats={cats}  count={len(by_bundle[bname])}  label={best}")

print(f"\nunlabeled bundles with placements: {len(unlabeled)}")
for b in unlabeled[:10]:
    print(f"  {b}")
