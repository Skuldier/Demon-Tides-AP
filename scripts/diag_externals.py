"""Inspect master bundle CAB names and a sample level bundle's externals list."""
from pathlib import Path
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
MASTER = "b9f816c1937bd9f29bb909e0b19058a4.bundle"

env_master = UnityPy.load(str(GAME_AA / MASTER))
print(f"Master bundle: {MASTER}")
print(f"  cabs: {list(env_master.cabs.keys())}")
for a in env_master.assets:
    print(f"  asset name={a.name!r}  has {len(list(a.get_objects()))} objects")

# Now load a known level bundle with placements (e.g., the heaviest one)
heavy = "8ec18ea5fe02b8bb9e5b712d262c45a2.bundle"
env_level = UnityPy.load(str(GAME_AA / heavy))
print(f"\nLevel bundle: {heavy}")
print(f"  cabs: {list(env_level.cabs.keys())}")
for a in env_level.assets:
    print(f"  asset name={a.name!r}")
    print(f"  externals:")
    for i, ext in enumerate(a.externals, start=1):
        print(f"    [{i}] {ext.path!r}  (file_id={ext.file_id if hasattr(ext, 'file_id') else '?'})")
