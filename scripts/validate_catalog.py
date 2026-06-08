"""Sanity-check the ItemData catalog: m_Name behavior, baseRewardForRandomizer
encoding, and class labelling per script_ref."""
import json
from collections import Counter
from pathlib import Path
import UnityPy

CAT = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1\itemdata_catalog.json")
catalog = json.loads(CAT.read_text(encoding="utf-8"))

print(f"records: {len(catalog)}")
print(f"first record (raw fields):")
print(json.dumps(catalog[0], indent=2, default=str))

# baseRewardForRandomizer encoding
brfr_vals = Counter(type(r.get("baseRewardForRandomizer")).__name__ for r in catalog)
brfr_distinct = Counter(r.get("baseRewardForRandomizer") for r in catalog)
print("\nbaseRewardForRandomizer types:", brfr_vals)
print("baseRewardForRandomizer values:", brfr_distinct)

# m_Name behavior
no_mname = [r for r in catalog if not r.get("m_Name")]
print(f"\nrecords with empty/missing m_Name: {len(no_mname)}")
print(f"sample m_Names (first 10): {[r['m_Name'] for r in catalog[:10]]}")

# Sentinel lookups by m_Name now
sentinel_mnames = {
    "Level_Ruins_4_Windmills_GoldenGear1": "d238061e-7778-40b6-b983-2ddd6d15edf2",
    "Level_Golden_11_BirdGaol_GoldenGear1": "5e8bc06f-7d90-422e-8ab0-3e6477aaaa02",
    "Talisman - Jump - High Bounce": "318d1cb6-d12f-4d25-bb26-81f774db1f77",
    "Beebz Head Summer Fit": "a031acec-0dab-46e3-9145-3058b4f09e80",
}
by_mn = {r["m_Name"]: r for r in catalog}
print("\nSentinel m_Name -> expected GUID checks:")
for mn, expected in sentinel_mnames.items():
    r = by_mn.get(mn)
    if r is None:
        print(f"  {mn!r}  MISSING")
    else:
        ok = r["internalId"] == expected
        print(f"  {mn!r}  {'OK' if ok else 'WRONG'}  guid={r['internalId']}  nameContent={r['name']!r}")

# To label classes, we need to read the MonoScript objects. UnityPy can pull these
# from the master catalog bundle. We'll match m_PathID -> MonoScript.m_ClassName.
master_bundle = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64") / "b9f816c1937bd9f29bb909e0b19058a4.bundle"
env = UnityPy.load(str(master_bundle))
script_labels = {}
for o in env.objects:
    if o.type.name == "MonoScript":
        try:
            d = o.read_typetree()
            script_labels[(0, o.path_id)] = (d.get("m_Namespace"), d.get("m_ClassName"))
        except Exception:
            pass
print("\nMonoScript labels in master bundle:")
for k, v in script_labels.items():
    print(f"  {k}  ->  {v}")

# Counts per labelled class
print("\nClass counts:")
counts = Counter()
for r in catalog:
    sr = tuple(r["script_ref"]) if isinstance(r["script_ref"], list) else r["script_ref"]
    label = script_labels.get(sr)
    counts[label] += 1
for k, n in counts.most_common():
    print(f"  {k}  -> {n}")

# Items flagged as randomizer base reward (using whatever encoding works)
def truthy(v):
    if isinstance(v, bool): return v
    if isinstance(v, int): return v != 0
    return False
base_rewards = [r for r in catalog if truthy(r.get("baseRewardForRandomizer"))]
print(f"\nItems with baseRewardForRandomizer truthy: {len(base_rewards)}")
print("First 10:")
for r in base_rewards[:10]:
    sr = tuple(r["script_ref"]) if isinstance(r["script_ref"], list) else r["script_ref"]
    print(f"  {r['internalId']}  m_Name={r['m_Name']!r}  class={script_labels.get(sr)}")
