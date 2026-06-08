"""Dump a few raw MonoBehaviour reads to see what typetree info exists."""
import json
from pathlib import Path
import UnityPy

GAME_AA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Demon Tides\Demon Tides_Data\StreamingAssets\aa\StandaloneWindows64")
b = GAME_AA / "03af7605dc68bbcdcfd0ae9ca3c30f37.bundle"

env = UnityPy.load(str(b))
mbs = [o for o in env.objects if o.type.name == "MonoBehaviour"]
print(f"Bundle: {b.name}  MBs: {len(mbs)}")

def walk(node, depth=0, limit=30, out=None):
    if out is None: out = []
    if len(out) >= limit: return out
    out.append(("  " * depth) + f"{node.m_Type} {node.m_Name}")
    for c in (node.m_Children or []):
        walk(c, depth+1, limit, out)
        if len(out) >= limit: break
    return out

for i, mb in enumerate(mbs[:5]):
    print(f"\n--- MB[{i}] path_id={mb.path_id} ---")
    st = mb.serialized_type
    print(f"  has serialized_type: {st is not None}; has nodes: {getattr(st, 'nodes', None) is not None}")
    if st and getattr(st, "nodes", None):
        n = st.nodes
        # Walk if it's a tree-rooted single node, otherwise iterate
        if hasattr(n, "m_Type") and hasattr(n, "m_Children"):
            for line in walk(n):
                print("    ", line)
        else:
            try:
                for x in n[:30]:
                    print("    ", x.m_Type, x.m_Name)
            except Exception as e:
                print("    iter fail:", e)
    try:
        tree = mb.read_typetree()
        print(f"  typetree type: {type(tree).__name__}")
        if isinstance(tree, dict):
            print(f"  keys: {list(tree.keys())[:40]}")
            for k in ("m_Name", "internalId", "nameContent", "m_Script", "baseRewardForRandomizer"):
                if k in tree:
                    print(f"    {k} = {str(tree[k])[:200]}")
        else:
            print(f"  value: {str(tree)[:200]}")
    except Exception as e:
        print(f"  read_typetree ERR: {type(e).__name__}: {e}")
