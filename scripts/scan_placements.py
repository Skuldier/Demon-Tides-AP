"""
Phase 3: find every in-world placement of each ItemData.

For each MonoBehaviour in each bundle, scan its typetree for nested PPtr dicts
(`{m_FileID, m_PathID}`) whose `m_PathID` matches one of our 276 ItemData path_ids.

Output:
  dumps/v1/placements.json - flat list of placement records
  dumps/v1/placements_summary.md
  dumps/v1/placements_missing.txt

We do NOT resolve carrier C# class names here - that's a separate, faster pass
(scripts/resolve_carrier_scripts.py).
"""
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
CATALOG = DUMPS / "itemdata_catalog_final.json"
MASTER_BUNDLE = "b9f816c1937bd9f29bb909e0b19058a4.bundle"
OUT_PLACEMENTS = DUMPS / "placements.json"
OUT_SUMMARY = DUMPS / "placements_summary.md"
OUT_MISSING = DUMPS / "placements_missing.txt"


def walk(node, hits_out, targets, path=""):
    if isinstance(node, dict):
        if len(node) == 2 and "m_FileID" in node and "m_PathID" in node:
            pid = node["m_PathID"]
            if pid in targets:
                hits_out.append((path or "<root>", node["m_FileID"], pid))
            return
        for k, v in node.items():
            walk(v, hits_out, targets, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for idx, v in enumerate(node):
            walk(v, hits_out, targets, f"{path}[{idx}]")


def main():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    by_pathid = {r["path_id"]: r for r in catalog}
    target_path_ids = set(by_pathid.keys())
    print(f"target ItemData path_ids: {len(target_path_ids)}", flush=True)

    bundles = sorted(GAME_AA.glob("*.bundle"))
    print(f"bundles: {len(bundles)}", flush=True)

    placements = []
    errors = []
    t0 = time.time()
    last_progress = t0

    for i, b in enumerate(bundles):
        if b.name == MASTER_BUNDLE:
            continue
        now = time.time()
        if now - last_progress >= 10 or i == 0:
            print(f"  [{i:4d}/{len(bundles)}] placements={len(placements)} elapsed={now - t0:.1f}s", flush=True)
            last_progress = now

        try:
            env = UnityPy.load(str(b))
        except Exception as e:
            errors.append((b.name, "load", repr(e)))
            continue

        for obj in env.objects:
            if obj.type.name != "MonoBehaviour":
                continue
            try:
                tree = obj.read_typetree()
            except Exception as e:
                errors.append((b.name, f"read({obj.path_id})", repr(e)))
                continue
            if not isinstance(tree, dict):
                continue
            hits = []
            walk(tree, hits, target_path_ids)
            if not hits:
                continue
            sref = tree.get("m_Script")
            sref_tup = (sref.get("m_FileID"), sref.get("m_PathID")) if isinstance(sref, dict) else None
            for (field_path, fileID, pathID) in hits:
                placements.append({
                    "bundle": b.name,
                    "carrier_path_id": obj.path_id,
                    "carrier_script": sref_tup,
                    "carrier_m_Name": tree.get("m_Name"),
                    "field_path": field_path,
                    "m_FileID": fileID,
                    "target_path_id": pathID,
                    "target_internalId": by_pathid[pathID]["internalId"],
                    "target_m_Name": by_pathid[pathID]["m_Name"],
                    "target_class": by_pathid[pathID]["class"],
                })

    elapsed = time.time() - t0
    print(f"\nDone: {len(placements)} placement references in {elapsed:.1f}s. errors: {len(errors)}", flush=True)

    # Write placements immediately
    OUT_PLACEMENTS.write_text(json.dumps(placements, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {OUT_PLACEMENTS}  ({OUT_PLACEMENTS.stat().st_size:,} bytes)", flush=True)

    # Summary
    lines = []
    lines.append("# Demon Tides Placement Map (carrier classes unresolved)")
    lines.append("")
    lines.append(f"- Total ItemData: {len(catalog)}")
    lines.append(f"- Total placement references found: {len(placements)}")
    by_target_class = Counter(p["target_class"] for p in placements)
    lines.append(f"- Distinct target classes: {len(by_target_class)}")
    lines.append("")
    lines.append("## Placements per target ItemData class")
    for cls, n in by_target_class.most_common():
        lines.append(f"- **{cls}**: {n}")

    placed_guids = {p["target_internalId"] for p in placements}
    placed_by_class = defaultdict(int)
    for r in catalog:
        if r["internalId"] in placed_guids:
            placed_by_class[r["class"]] += 1
    total_by_class = Counter(r["class"] for r in catalog)
    lines.append("")
    lines.append("## Coverage")
    lines.append("")
    lines.append("| Class | Placed | Total | % |")
    lines.append("|---|---|---|---|")
    for cls, total in total_by_class.most_common():
        placed = placed_by_class.get(cls, 0)
        pct = 100*placed/total if total else 0
        lines.append(f"| {cls} | {placed} | {total} | {pct:.1f}% |")
    OUT_SUMMARY.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT_SUMMARY}", flush=True)

    # Missing
    missing = [r for r in catalog if r["internalId"] not in placed_guids]
    if missing:
        OUT_MISSING.write_text(
            "\n".join(f"{r['class']:25s}  {r['internalId']}  {r['m_Name']}"
                     for r in sorted(missing, key=lambda r: r["class"])),
            encoding="utf-8")
        print(f"{len(missing)} ItemData with no placement (see {OUT_MISSING})", flush=True)
    else:
        print("Every ItemData has at least one placement.", flush=True)


if __name__ == "__main__":
    main()
