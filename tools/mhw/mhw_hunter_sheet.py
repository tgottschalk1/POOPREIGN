"""Contact sheets of a hunter motion bank (identify motions by eye): 20 motions per sheet, 6 poses each (side view,
hunter's own skeleton, right arm blue / left red), with frames, loop frame, root travel and turn.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hunter_sheet.py wp00 [first last]
"""
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_hunter as h  # noqa: E402
import mhw_lmt  # noqa: E402

OUT = h.ROOT / "extracted/mhw/hunter/sheets"


def poses(rt, bank, index, picks=6):
    mot = h.motion(bank, index)
    tracks = {}
    for t in mot.tracks:
        tracks.setdefault(t.bone, {})[t.usage % 3] = t
    root = tracks.get(-1, {})
    out = []
    for k in range(picks):
        f = mot.frames * k / max(1, picks - 1)
        pose = {}
        for fn, tr in tracks.items():
            if fn < 0 or fn not in rt.src_index:
                continue
            b = rt.src[rt.src_index[fn]]
            pose[fn] = (h.nr_point(mhw_lmt.sample(tr[1], f)[:3]) if 1 in tr else b["t"],
                        h.nr_quat(tuple(mhw_lmt.sample(tr[0], f))) if 0 in tr else b["q"], b["s"])
        p = h.nr_point(mhw_lmt.sample(root[1], f)[:3]) if 1 in root else (0, 0, 0)
        q = h.nr_quat(tuple(mhw_lmt.sample(root[0], f))) if 0 in root else (0, 0, 0, 1)
        base = h.mat((0.0, p[1], 0.0), q)
        out.append({fn: base @ m for fn, m in rt.src_world(pose).items()})
    p0 = h.nr_point(mhw_lmt.sample(root[1], 0)[:3]) if 1 in root else (0, 0, 0)
    p1 = h.nr_point(mhw_lmt.sample(root[1], mot.frames)[:3]) if 1 in root else (0, 0, 0)
    q0 = h.nr_quat(tuple(mhw_lmt.sample(root[0], 0))) if 0 in root else (0, 0, 0, 1)
    q1 = h.nr_quat(tuple(mhw_lmt.sample(root[0], mot.frames))) if 0 in root else (0, 0, 0, 1)
    turn = math.degrees(h.yaw_of(q1) - h.yaw_of(q0))
    return mot, out, (p1[0] - p0[0], p1[2] - p0[2]), turn


def main():
    bank = sys.argv[1]
    rt = h.Retarget()
    ids = sorted(h._LMT.get(bank) or h.mhw_lmt.read(h.lmt_path(bank))[1])
    h.motion(bank, ids[0])
    if len(sys.argv) > 3:
        ids = [i for i in ids if int(sys.argv[2]) <= i <= int(sys.argv[3])]
    for s in range(0, len(ids), 20):
        chunk = ids[s:s + 20]
        img = Image.new("RGB", (6 * 130 + 230, 130 * len(chunk)), (22, 22, 26))
        d = ImageDraw.Draw(img)
        for row, i in enumerate(chunk):
            mot, ps, travel, turn = poses(rt, bank, i)
            y0 = row * 130
            d.text((4, y0 + 4), f"{bank} #{i}", fill=(255, 255, 255))
            d.text((4, y0 + 22), f"{mot.frames} fr ({mot.frames / 60:.2f}s) loop {mot.loop_frame}", fill=(200, 200, 200))
            d.text((4, y0 + 40), f"travel x{travel[0]:+.2f} z{travel[1]:+.2f}", fill=(200, 200, 200))
            d.text((4, y0 + 58), f"turn {turn:+.0f} deg", fill=(200, 200, 200))
            for col, w in enumerate(ps):
                cx, base = 230 + col * 130 + 65, y0 + 122
                for b in rt.src:
                    if b["parent"] not in w or b["function"] > 63 or b["function"] in (0, 13) and b["parent"] in (253, 0):
                        continue
                    a, c = w[b["parent"]][:3, 3], w[b["function"]][:3, 3]
                    f = b["function"]
                    col_ = (120, 160, 255) if 9 <= f <= 12 or 18 <= f <= 21 or 47 <= f <= 63 else \
                        (255, 120, 120) if 5 <= f <= 8 or 14 <= f <= 17 or 30 <= f <= 46 else (220, 220, 220)
                    d.line((cx - a[2] * 55, base - a[1] * 55, cx - c[2] * 55, base - c[1] * 55), fill=col_, width=2)
        path = OUT / f"{bank}_{chunk[0]:03d}-{chunk[-1]:03d}.png"
        img.save(path)
        print(path.name)


if __name__ == "__main__":
    main()
