"""How MHW moves a flying monster: position, height, speed, vertical speed, acceleration, yaw rate, pitch / roll per frame, from
the reference-lab recordings (C:/GameMashups/MHWRefLab/records/<em>). Read only.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_flight_truth.py em002 em118 ... [--motions]      # table; --motions = per motion
Writes extracted/mhw/flight/<em>_truth.json (percentiles over all airborne frames, and per motion).
Height = world height above the session's floor (its 2 % height); airborne = more than 1.5 m above it for 0.5 s or longer.
"""
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_tree  # noqa: E402
from mhw_hits import LAB  # noqa: E402

NAMES = {"em002": "Rathalos", "em118": "Bazelgeuse", "em110": "Paolumu", "em027": "Teostra", "em103": "Nergigante", "em105": "Xeno'jiiva",
         "em013": "Fatalis", "em042": "Barioth", "em023": "Rajang", "em109": "Tobi-Kadachi"}


def pct(v, *ps):
    return [round(float(x), 2) for x in np.percentile(v, ps)] if len(v) else []


def sessions(em):
    for path in sorted((LAB / em).glob("session-*.jsonl")):
        rows = [e for e in mhw_tree.resolved(em, path) if "pos" in e and "rot" in e]
        if len(rows) > 120:
            yield path, rows


def euler(q):
    x, y, z, w = q
    f = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))      # +Z axis
    r = (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y))      # +X axis
    return math.atan2(f[0], f[2]), math.degrees(math.asin(max(-1, min(1, f[1])))), math.degrees(math.asin(max(-1, min(1, r[1]))))


def measure(em):
    air = {k: [] for k in ("h", "speed", "vy", "acc", "vacc", "yaw", "yacc", "pitch", "roll")}
    per, durations, jumps = {}, [], {"h": [], "y": []}
    for path, rows in sessions(em):
        t = np.array([e["t"] for e in rows]); dt = np.diff(t)
        p = np.array([e["pos"] for e in rows]) / 100
        ang = [euler(e["rot"]) for e in rows]
        yaw = np.unwrap([a[0] for a in ang]); pitch = np.array([a[1] for a in ang]); roll = np.array([a[2] for a in ang])
        floor = np.percentile(p[:, 1], 2)
        h = p[:, 1] - floor
        ok = (dt > .004) & (dt < .05)
        hd = np.hypot(*np.diff(p[:, [0, 2]], axis=0).T)
        ok &= (hd < 1.6) & (np.abs(np.diff(p[:, 1])) < 1.6)   # lab warps
        dts = np.where(ok, dt, np.nan)
        # 5-frame means: the lab writes positions with 1/60 s jitter
        k = np.ones(5) / 5
        vxz = np.stack([np.convolve(np.diff(p[:, i]) / dts, k, "same") for i in (0, 2)], 1)
        sp = np.hypot(vxz[:, 0], vxz[:, 1]); vy = np.convolve(np.diff(p[:, 1]) / dts, k, "same")
        yr = np.convolve(np.degrees(np.diff(yaw)) / dts, k, "same")
        acc = np.r_[np.hypot(*np.diff(vxz, axis=0).T), np.nan] / dts
        vacc = np.r_[np.diff(vy), np.nan] / dts
        yacc = np.r_[np.diff(yr), np.nan] / dts
        up = h[:-1] > 1.5
        i = 0
        while i < len(up):
            if not up[i]:
                i += 1; continue
            j = i
            while j < len(up) and up[j]:
                j += 1
            if t[j - 1] - t[i] >= .5:
                durations.append(float(t[j - 1] - t[i]))
                s = slice(i, j)
                good = np.isfinite(sp[s]) & np.isfinite(vacc[s]) & np.isfinite(yacc[s])
                for name, a in (("h", h[:-1]), ("speed", sp), ("vy", vy), ("acc", acc), ("vacc", np.abs(vacc)), ("yaw", np.abs(yr)), ("yacc", np.abs(yacc)), ("pitch", pitch[:-1]), ("roll", roll[:-1])):
                    air[name] += list(a[s][good])
                for q in np.arange(i, j)[good]:
                    e = rows[q]
                    per.setdefault("/".join(f"{b}:{m}" for b, m in e["keys"][:2]), []).append((h[q], sp[q], vy[q], abs(yr[q]), pitch[q], roll[q]))
            i = j
    out = {"name": NAMES.get(em, em), "air_s": round(sum(durations), 1), "flights": len(durations), "flight_s": pct(durations, 50, 90),
           "air": {k: pct(v, 5, 50, 90, 99) for k, v in air.items()},
           "motions": {k: {"frames": len(v), **{n: pct([x[i] for x in v], 5, 50, 95) for i, n in enumerate(("h", "speed", "vy", "yaw", "pitch", "roll"))}}
                       for k, v in sorted(per.items(), key=lambda x: -len(x[1])) if len(v) >= 20}}
    dst = ROOT / "extracted/mhw/flight"; dst.mkdir(parents=True, exist_ok=True)
    (dst / f"{em}_truth.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    for em in [a for a in sys.argv[1:] if a.startswith("em")] or list(NAMES):
        o = measure(em)
        print(em, o["name"], "air", o["air_s"], "s in", o["flights"], "flights; s", o["flight_s"])
        print("   5/50/90/99 %:", {k: v for k, v in o["air"].items()})
        if "--motions" in sys.argv:
            for k, v in list(o["motions"].items())[:22]:
                print("     ", k, v)
