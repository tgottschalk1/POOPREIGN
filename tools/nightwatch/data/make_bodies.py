"""data/nightwatch_bodies.json: how tall and thick every enemy is, for the shots of the guns ({NpcParam id: [height, radius]}).

    tools/.venv/Scripts/python.exe tools/nightwatch/data/make_bodies.py [folder with regulation.bin]     # after build_addon.py

The Lords of the Fallen enemies keep the human capsule of their donor: theirs comes from the box around the model.
Source: NpcParam hitHeight / hitRadius (the capsule the game itself moves the enemy with) of the finished regulation."""
import json, struct, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools/streams"))
import regulation as R  # noqa: E402
from param_codec import schema_for  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("C:/GameMashups/PoopreignSoloTest/mod")
data, version = R.tables(folder); raw = R.Raw(data["NpcParam"]); codec = schema_for(ROOT, "NR", "NpcParam", version)
out = {}
for i, _, blob, _ in raw.rows:
    r = codec.decode(blob); h, w = float(r["hitHeight"]), float(r["hitRadius"])
    if h > 0 and w > 0: out[str(i)] = [round(h, 2), round(w, 2)]
for p in sorted((folder/"chr").glob("c98*.chrbnd.dcx")):
    box = struct.unpack_from("<6f", next(bytes(e.data) for e in Binder.from_path(p).entries if e.name.endswith(".flver")), 0x28)
    for i in out:
        if len(i) == 8 and i[0] == "6" and i[1:5] == p.name[1:5]: out[i] = [round(box[4]*.93, 2), round(max(.45, min(box[3]-box[0], box[5]-box[2])*.33), 2)]
(ROOT/"data/nightwatch_bodies.json").write_text(json.dumps(out, separators=(",", ":"))+"\n", encoding="utf-8")
hs = sorted(v[0] for v in out.values()); ws = sorted(v[1] for v in out.values())
print(len(out), "bodies; height", hs[0], hs[len(hs)//2], hs[-1], "radius", ws[0], ws[len(ws)//2], ws[-1])
for i in ("69847000", "98540000"): print(i, out.get(i))
big = sorted(out.items(), key=lambda x: -x[1][0])[:12]; print(big)
