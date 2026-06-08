"""
Phase 3 - correct version. For each bundle, pre-compute which external slot (if
any) points at the master ItemData CAB. Only PPtrs with that m_FileID resolve to
the master bundle and thus are *real* references to one of our 276 ItemData.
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
MASTER_CAB = "CAB-9a7476970aac865f598c0c617ea6bf88"
MONOSCRIPT_INDEX = DUMPS / "monoscript_index.json"

OUT_PLACEMENTS = DUMPS / "placements_v2.json"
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
    class_by_pathid = {int(k): v for k, v in json.loads(MONOSCRIPT_INDEX.read_text(encoding="utf-8")).items()}

    bundles = sorted(GAME_AA.glob("*.bundle"))
    print(f"bundles: {len(bundles)}", flush=True)
    print(f"targets: {len(target_path_ids)}; master CAB: {MASTER_CAB}", flush=True)

    placements = []
    bundles_with_master_dep = 0
    t0 = time.time()
    last = t0

    for i, b in enumerate(bundles):
        if b.name == MASTER_BUNDLE:
            continue
        now = time.time()
        if now - last >= 10 or i == 0:
            print(f"  [{i:4d}/{len(bundles)}] placements={len(placements)} "
                  f"with_master_dep={bundles_with_master_dep} elapsed={now - t0:.1f}s",
                  flush=True)
            last = now

        try:
            env = UnityPy.load(str(b))
        except Exception:
            continue

        # For each asset in this bundle, determine the file_id (1-based) that points
        # at the master CAB. Most bundles will have ZERO such slots (they don't depend
        # on the master). Bundles that DO depend on it will have a specific slot.
        for asset in env.assets:
            externals = asset.externals
            master_fid = None
            for idx, ext in enumerate(externals, start=1):
                if MASTER_CAB.lower() in ext.path.lower():
                    master_fid = idx
                    break
            if master_fid is None:
                continue  # this asset doesn't reference the master bundle at all
            bundles_with_master_dep += 1

            for obj in asset.get_objects():
                if obj.type.name != "MonoBehaviour":
                    continue
                try:
                    tree = obj.read_typetree()
                except Exception:
                    continue
                if not isinstance(tree, dict):
                    continue
                hits = []
                walk(tree, hits, target_path_ids)
                if not hits:
                    continue
                sref = tree.get("m_Script")
                sref_tup = (sref.get("m_FileID"), sref.get("m_PathID")) if isinstance(sref, dict) else None
                cls = class_by_pathid.get(sref_tup[1]) if sref_tup else None
                for (field_path, file_id, path_id) in hits:
                    # Must be the master_fid for this asset.
                    if file_id != master_fid:
                        continue
                    placements.append({
                        "bundle": b.name,
                        "carrier_path_id": obj.path_id,
                        "carrier_script": sref_tup,
                        "carrier_class": cls,
                        "carrier_m_Name": tree.get("m_Name"),
                        "field_path": field_path,
                        "m_FileID": file_id,
                        "target_path_id": path_id,
                        "target_internalId": by_pathid[path_id]["internalId"],
                        "target_m_Name": by_pathid[path_id]["m_Name"],
                        "target_class": by_pathid[path_id]["class"],
                    })

    elapsed = time.time() - t0
    print(f"\nDone: {len(placements)} REAL placement references in {elapsed:.1f}s. "
          f"Bundles depending on master CAB: {bundles_with_master_dep}", flush=True)

    OUT_PLACEMENTS.write_text(json.dumps(placements, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {OUT_PLACEMENTS}  ({OUT_PLACEMENTS.stat().st_size:,} bytes)")

    # Final summary
    placed_guids = {p["target_internalId"] for p in placements}

    lines = []
    lines.append("# Demon Tides Placement Map (verified via master-CAB resolution)")
    lines.append("")
    lines.append(f"- Total ItemData: {len(catalog)}")
    lines.append(f"- Real placement references: **{len(placements)}**")
    lines.append(f"- Bundles depending on the master ItemData bundle: {bundles_with_master_dep}")
    lines.append(f"- ItemData with at least one real placement: {len(placed_guids)}")
    lines.append(f"- ItemData with NO real placement (filler/vendor/starter/code-only): {len(catalog) - len(placed_guids)}")
    lines.append("")

    by_carrier = Counter(p.get("carrier_class") or "UNRESOLVED" for p in placements)
    lines.append("## Placements per carrier component type")
    lines.append("")
    lines.append("| Carrier class | Count |")
    lines.append("|---|---|")
    for cls, n in by_carrier.most_common():
        lines.append(f"| `{cls}` | {n} |")
    lines.append("")

    cross = defaultdict(Counter)
    for p in placements:
        cross[p.get("carrier_class") or "UNRESOLVED"][p["target_class"]] += 1
    target_classes = sorted({p["target_class"] for p in placements})
    lines.append("## Carrier x target class matrix")
    lines.append("")
    lines.append("| Carrier | " + " | ".join(target_classes) + " | total |")
    lines.append("|" + ("---|" * (len(target_classes) + 2)))
    for cls, _ in by_carrier.most_common():
        row = [f"`{cls}`"]
        total = 0
        for tc in target_classes:
            v = cross[cls].get(tc, 0)
            total += v
            row.append(str(v) if v else "")
        row.append(f"**{total}**")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    placed_by_class = defaultdict(int)
    for r in catalog:
        if r["internalId"] in placed_guids:
            placed_by_class[r["class"]] += 1
    total_by_class = Counter(r["class"] for r in catalog)
    lines.append("## Coverage by target ItemData class")
    lines.append("")
    lines.append("| Class | Placed | Total | % |")
    lines.append("|---|---|---|---|")
    for cls, total in total_by_class.most_common():
        placed = placed_by_class.get(cls, 0)
        pct = 100*placed/total if total else 0
        lines.append(f"| {cls} | {placed} | {total} | {pct:.1f}% |")
    lines.append("")

    unique_objs = set((p["bundle"], p["carrier_path_id"]) for p in placements)
    lines.append(f"## Distinct in-world objects holding any ItemData ref: {len(unique_objs)}")
    lines.append("")

    real_bundles = Counter(p["bundle"] for p in placements)
    lines.append(f"## Bundles containing real placements: {len(real_bundles)}")
    lines.append("")
    lines.append("Top 30 by placement count:")
    lines.append("")
    lines.append("| Bundle | Real placements |")
    lines.append("|---|---|")
    for b, n in real_bundles.most_common(30):
        lines.append(f"| `{b}` | {n} |")
    OUT_SUMMARY.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT_SUMMARY}")

    missing = [r for r in catalog if r["internalId"] not in placed_guids]
    OUT_MISSING.write_text(
        "\n".join(f"{r['class']:25s}  {r['internalId']}  {r['m_Name']}"
                 for r in sorted(missing, key=lambda r: (r["class"], r["m_Name"]))),
        encoding="utf-8")
    print(f"missing items: {len(missing)}")


if __name__ == "__main__":
    main()
