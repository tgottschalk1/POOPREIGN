"""Summarise MHW lab recordings into per-action motion sequences (the action -> animation link the AI port needs).

    tools/.venv/Scripts/python.exe tools/mhw/reflab/summarize.py [session.jsonl ...] [--out extracted/mhw/reflab/em002_actions.json]

Per recorded label a<id>: the chain of (action, LMT bank, motion) segments in play order with their start time,
duration, frame span and mean animation speed (MHW motions run at 60 frames per second), the monster's travel in
its own facing frame (x right, z forward, metres), height change, turn, and the hunter's position relative to it.
"""
import argparse
from collections import OrderedDict
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
LAB = Path("C:/GameMashups/MHWRefLab")
LEV_DIR = ROOT / "extracted/mhw/thirdparty/Leviathon/common/ActionDumps"
LEV = LEV_DIR / "em001.txt"  # default table (Rathalos / Rathian); --names emXXX for other monsters


def yaw(q):
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + x * x))


def local(d, heading):
    """World XZ offset -> monster frame (x right, z forward) for a heading measured as yaw about +Y."""
    s, c = math.sin(heading), math.cos(heading)
    return d[0] * c - d[2] * s, d[0] * s + d[2] * c


def trimmed(seq, aid):
    """Drop the previous action's tail (recording starts before the force) and sub-frame blips."""
    first = next((i for i, x in enumerate(seq) if x["action"] == aid), None)
    if first is None:
        return []
    return [x for x in seq[first:] if x["duration_s"] > 0.02]


def hooked_motions(paths):
    """(bank, motion) pairs the game's animation hook announced: per-frame ids that never fired it are an overlay
    layer during transitions, not motions of the monster (Deviljho lesson, 2026-11-02)."""
    out = set()
    for path in paths:
        for line in open(path, encoding="utf8"):
            if '"ev":"anim"' in line:
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                out.add((e["lmt"], e["motion"]))
    return out


def summarize(paths, hooked_only=False):
    hooked = hooked_motions(paths) if hooked_only else None
    names = {}
    if LEV.exists():
        for line in LEV.read_text().splitlines():
            m = re.search(r"ID:(\d+),Name:ACTION::(\w+)", line)
            if m:
                names[int(m.group(1))] = m.group(2)
    blocks = OrderedDict()
    current = None
    for path in paths:
        for line in open(path, encoding="utf8"):
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("ev") == "frame" and isinstance(e.get("label", None), str):
                pass
            label = e.get("label")
            if e.get("ev") == "frame":
                label = current
            if e.get("ev") == "cmd" and e["cmd"].startswith("record on"):
                parts = e["cmd"].split()
                current = parts[2] if len(parts) > 2 else ""
                blocks[current] = []
                continue
            if e.get("ev") == "cmd" and e["cmd"].startswith("record off"):
                current = None
                continue
            if e.get("ev") == "frame" and current:
                if hooked is not None and (e["anim"][0], e["anim"][1]) not in hooked:
                    continue
                blocks[current].append(e)
    out = OrderedDict()
    for label, frames in blocks.items():
        m = re.match(r"a(\d+)$", label or "")
        if not m or len(frames) < 2:
            continue
        aid = int(m.group(1))
        segs = []
        for f in frames:
            key = (f["action"][1], f["anim"][0], f["anim"][1])
            if not segs or segs[-1]["key"] != key or f["frame"] + 0.5 < segs[-1]["last_frame"]:
                segs.append({"key": key, "t0": f["t"], "t1": f["t"], "first_frame": f["frame"], "last_frame": f["frame"],
                             "max": f["max"], "speeds": [], "p0": f["pos"], "p1": f["pos"], "r0": f["rot"], "r1": f["rot"]})
            s = segs[-1]
            s.update(t1=f["t"], last_frame=f["frame"], p1=f["pos"], r1=f["rot"])
            s["speeds"].append(f["speed"])
        h0 = yaw(frames[0]["rot"])
        seq = []
        for s in segs:
            d = [b - a for a, b in zip(s["p0"], s["p1"])]
            lx, lz = local(d, yaw(s["r0"]))
            seq.append({"action": s["key"][0], "action_name": names.get(s["key"][0], "?"), "bank": s["key"][1],
                        "motion": s["key"][2], "start_s": round(s["t0"] - frames[0]["t"], 3),
                        "duration_s": round(s["t1"] - s["t0"], 3), "frames": [round(s["first_frame"], 2), round(s["last_frame"], 2)],
                        "motion_frames": s["max"], "speed": round(sum(s["speeds"]) / len(s["speeds"]), 3),
                        "travel_m": [round(lx / 100, 3), round(lz / 100, 3)], "rise_m": round(d[1] / 100, 3),
                        "turn_deg": round(math.degrees(yaw(s["r1"]) - yaw(s["r0"])), 1)})
        hunter = frames[0].get("hunter")
        rel = None
        if hunter:
            d = [b - a for a, b in zip(frames[0]["pos"], hunter)]
            rel = [round(v / 100, 2) for v in local(d, h0)]
        out[str(aid)] = {"name": names.get(aid, "?"), "hunter_rel_m": rel, "height_m": round(frames[0]["pos"][1] / 100, 2),
                         "sequence": trimmed(seq, aid)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--out", default=str(ROOT / "extracted/mhw/reflab/em002_actions.json"))
    ap.add_argument("--names", default="em001", help="Leviathon action table of the monster")
    ap.add_argument("--hooked-only", action="store_true", help="keep only motions the animation hook announced")
    a = ap.parse_args()
    LEV = LEV_DIR / f"{a.names}.txt"
    paths = [Path(p) for p in a.paths] or sorted((LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)[-1:]
    result = summarize(paths, a.hooked_only)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=1))
    print(f"{len(result)} actions -> {a.out}")
    for aid, r in list(result.items())[:5]:
        print(aid, r["name"], [(s["action_name"], s["bank"], s["motion"], s["duration_s"]) for s in r["sequence"]])
