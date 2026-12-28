"""How far do clips pull a body out of its own shape? For every clip: local bone lengths against the mesh's bind pose, and skin edges against their
bind length. stretch.py [key ...]  -> table; the worst bones per creature."""
import json, sys, collections
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent)); from lotf_extract import OUT, cv, cs, roster
def one(key):
    raw = OUT/"raw"/key; m = json.loads((raw/"mesh.json").read_text()); A = json.loads((raw/"anims.json").read_text()); cfg = roster()[key]
    B = {b["name"]: np.array(b["t"], float) for b in m["bones"]}; par = {b["name"]: b["parent"] for b in m["bones"]}; root = m["bones"][0]["name"]; worst = collections.Counter(); clips = {}; const = {}
    for n, c in cfg["clips"].items():
        a = A[c["anim"]]; d = np.fromfile(raw/"anim"/f"{c['anim']}.bin", "<f4").reshape(a["frames"], len(a["bones"]), 10); hit = 0
        for i, b in enumerate(a["bones"]):
            if b not in B or b == root or par[b] < 0: continue
            e = np.linalg.norm(d[:, i, :3]-B[b], axis=1); worst[b] = max(worst[b], float(e.max())); const.setdefault(b, []).append((float(e.mean()), float(d[:, i, :3].std(0).max()))); hit = max(hit, float(e.max()))
            s = np.abs(d[:, i, 7:10]-1).max()
            if s > .02: clips.setdefault("scaled", set()).add(b)
        if a.get("additive"): clips.setdefault("ADDITIVE", set()).add(n)
        miss = [b for b in B if b not in a["bones"]]; clips.setdefault("missing", collections.Counter()).update(miss)
    print(f"== {key}: {len(B)} bones, {len(cfg['clips'])} clips; additive {sorted(clips.get('ADDITIVE', []))}; bones not in a clip {len(clips['missing'])}; scaled {sorted(clips.get('scaled', []))[:5]}")
    for b, v in worst.most_common(9): print(f"   {b:28s} off by up to {v:6.1f} cm (bone {np.linalg.norm(B[b]):5.1f} cm), fixed offset {np.mean([x[0] for x in const[b]]):6.1f}, moves by itself {np.max([x[1] for x in const[b]]):5.1f}")
for k in sys.argv[1:] or roster(): one(k)
