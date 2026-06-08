"""
Phase 3b: resolve carrier MonoScript references → C# class names.

Each placement record has a `carrier_script` PPtr (m_FileID, m_PathID). To get
the class, we need to find the corresponding MonoScript asset.

Strategy:
  1. Build a global MonoScript catalog: scan every bundle once, harvest every
     MonoScript (path_id -> Namespace.ClassName).
  2. For each unique carrier_script in placements.json:
       - Try (0, m_PathID) first (intra-bundle reference; the placement's home
         bundle isn't recorded yet but PathIDs are unique-ish per script).
       - If not found, try with the PathID directly across the global catalog.
  3. Stamp class names on placements.
"""
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
DUMPS = Path(r"C:\Users\Skuldier\Documents\DemonTidesAP\dumps\v1")
PLACEMENTS = DUMPS / "placements.json"
OUT_PLACEMENTS = DUMPS / "placements_with_classes.json"
OUT_CLASS_INDEX = DUMPS / "monoscript_index.json"
OUT_SUMMARY = DUMPS / "placements_summary.md"


def main():
    placements = json.loads(PLACEMENTS.read_text(encoding="utf-8"))
    print(f"placements: {len(placements)}", flush=True)
    bundles = sorted(GAME_AA.glob("*.bundle"))

    t0 = time.time()
    # path_id -> Namespace.ClassName (the *script* PathID, which is stable per type
    # across the whole project)
    class_by_pathid = {}
    last = t0
    for i, b in enumerate(bundles):
        now = time.time()
        if now - last >= 10 or i == 0:
            print(f"  [{i:4d}/{len(bundles)}] classes={len(class_by_pathid)} elapsed={now - t0:.1f}s", flush=True)
            last = now
        try:
            env = UnityPy.load(str(b))
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name != "MonoScript":
                continue
            try:
                tree = obj.read_typetree()
            except Exception:
                continue
            ns = tree.get("m_Namespace") or ""
            cn = tree.get("m_ClassName") or ""
            cls = f"{ns}.{cn}".strip(".")
            if cls:
                class_by_pathid[obj.path_id] = cls

    print(f"\nGlobal MonoScript index: {len(class_by_pathid)} class path_ids in {time.time() - t0:.1f}s", flush=True)

    OUT_CLASS_INDEX.write_text(json.dumps(
        {str(k): v for k, v in class_by_pathid.items()}, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_CLASS_INDEX}")

    # Stamp class on every placement. carrier_script = [m_FileID, m_PathID]. We use
    # path_id directly - across the project, the same C# script has the same MonoScript
    # PathID wherever it appears.
    unresolved = Counter()
    for p in placements:
        sref = p.get("carrier_script")
        if not sref:
            p["carrier_class"] = None
            continue
        pid = sref[1]
        cls = class_by_pathid.get(pid)
        p["carrier_class"] = cls
        if not cls:
            unresolved[tuple(sref)] += 1

    OUT_PLACEMENTS.write_text(json.dumps(placements, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {OUT_PLACEMENTS}  ({OUT_PLACEMENTS.stat().st_size:,} bytes)")
    print(f"unresolved carriers: {sum(unresolved.values())} placements across {len(unresolved)} distinct script_refs")
    if unresolved:
        for sref, n in unresolved.most_common(10):
            print(f"  {sref}  count={n}")

    # Final summary
    write_summary(placements, class_by_pathid)


def write_summary(placements, class_by_pathid):
    catalog = json.loads((DUMPS / "itemdata_catalog_final.json").read_text(encoding="utf-8"))
    placed_guids = {p["target_internalId"] for p in placements}

    lines = []
    lines.append("# Demon Tides Placement Map")
    lines.append("")
    lines.append(f"- Total ItemData: {len(catalog)}")
    lines.append(f"- Total placement references: {len(placements)}")
    lines.append(f"- ItemData with at least one placement: {len(placed_guids)}")
    lines.append(f"- ItemData with NO placement (filler/vendor/starter): {len(catalog) - len(placed_guids)}")
    lines.append("")

    # Per carrier class
    by_carrier = Counter(p.get("carrier_class") or "UNRESOLVED" for p in placements)
    lines.append("## Placements per carrier component type")
    lines.append("")
    lines.append("| Carrier class | Count |")
    lines.append("|---|---|")
    for cls, n in by_carrier.most_common():
        lines.append(f"| `{cls}` | {n} |")
    lines.append("")

    # Cross-tab carrier × target
    cross = defaultdict(Counter)
    for p in placements:
        cross[p.get("carrier_class") or "UNRESOLVED"][p["target_class"]] += 1
    lines.append("## Carrier × target class matrix")
    lines.append("")
    target_classes = sorted({p["target_class"] for p in placements})
    lines.append("| Carrier | " + " | ".join(target_classes) + " | total |")
    lines.append("|" + ("---|" * (len(target_classes) + 2)))
    for cls, n in by_carrier.most_common():
        row = [f"`{cls}`"]
        total = 0
        for tc in target_classes:
            v = cross[cls].get(tc, 0)
            total += v
            row.append(str(v) if v else "")
        row.append(f"**{total}**")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    # Coverage by target class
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

    # Per-bundle distribution (likely scenes/levels)
    by_bundle = Counter(p["bundle"] for p in placements)
    lines.append("## Top 20 bundles by placement count (= largest level scenes)")
    lines.append("")
    lines.append("| Bundle | Placements |")
    lines.append("|---|---|")
    for b, n in by_bundle.most_common(20):
        lines.append(f"| `{b}` | {n} |")
    lines.append("")

    OUT_SUMMARY.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT_SUMMARY}")


if __name__ == "__main__":
    main()
