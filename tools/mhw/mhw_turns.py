"""How an MHW monster turns, per motion: from the reference-lab recordings (per-frame monster rotation) and the LMT root
tracks. Used by build_mhw_enemy.py for the clip-driven turning of boss_ai (ai.json "turning": "clip").

What the lab shows (Rathalos, 2026-11-02 analysis, MHW_IMPORT_PROGRESS.md "v5"):
- MHW angle-corrects most attack motions toward the target inside a fixed window of the motion, whatever the LMT root
  track holds: BITE 0:90 frames 10-25, VERTICAL_KICK wind-up 0:81 14-28 (21..162 deg), kick progress 2:139 44-84. The
  total follows the target (QUICK_TURN 0:28, a 90 deg motion, turned 47..162 deg; NORMAL_BREATH 0:57, a 180 deg
  variant, turned 13 / 77 deg). -> mode "aim": the heading turns toward the target over the window, tracking it until
  the window ends.
- A few motions turn the same amount every time (rolling tail spins 2:51-2:54: 180 deg in frames 96-138, the catch
  5:103, the low tail sweeps 2:181 / 2:182, part-break falls) -> mode "fixed": the heading follows the LMT root curve.
- Motions with neither stay put (mode none).
- Turn motions are left early: QUICK_TURN 0:28 (94 frames) hands over to the next action at frame ~35, the 180 deg
  0:30 at ~49 -> "cut" (the clip's end for the controller).
Aimed attacks also come in target-angle variant families laid out as two triples [0, -90, -180] [0, +90, +180] of
consecutive motions (dash bite 0:39-44, back-step breath 0:45-50, ground breath 0:52-57, its shot 0:58-63): the
controller plays the member nearest the target's bearing (its legs step around), then aims the rest.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_turns.py em002 [--motions 0:28,0:90]
"""
import argparse
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_clips  # noqa: E402
import mhw_tree  # noqa: E402
from mhw_hits import LAB  # noqa: E402

SRC_FPS = 60.0
MIN_TURN = 12.0  # deg: smaller recorded rotations are drift / steering noise


def _yaw_deg(q):
    x, y, z, w = q
    return math.degrees(2 * math.atan2(y, w))


def recorded_instances(em, refresh=False):
    """{"b:m": [[total deg, first frame, 5 % frame, 95 % frame, last frame], ...]}: every uninterrupted play of a motion
    in the lab sessions (frame = the motion's own frame, 60 fps). Cached in extracted/mhw/reflab/<em>_turns.json."""
    cache = ROOT / f"extracted/mhw/takes23/{em}_turns.json"  # tree nodes resolved to their motions (mhw_tree.resolved)
    folder = LAB / em if (LAB / em).is_dir() else LAB
    sessions = sorted(folder.glob("session-*.jsonl")) if folder.is_dir() else []
    if cache.exists() and (not refresh or not sessions):
        return json.loads(cache.read_text())
    out = {}

    def close(key, seq):
        if key is None or len(seq) < 4:
            return
        y0 = seq[0][1]
        tot = seq[-1][1] - y0
        if abs(tot) >= MIN_TURN:
            f5 = next(f for f, y in seq if abs(y - y0) >= 0.05 * abs(tot))
            f95 = next(f for f, y in seq if abs(y - y0) >= 0.95 * abs(tot))
        else:
            f5 = f95 = seq[0][0]
        for b_, m_ in key:  # every leaf of a blend shares its aim window
            out.setdefault(f"{b_}:{m_}", []).append([round(tot, 1), round(seq[0][0], 1), round(f5, 1), round(f95, 1), round(seq[-1][0], 1)])
    for path in sessions:
        key, seq = None, []
        for e in mhw_tree.resolved(em, path):
            if "anim" not in e or "rot" not in e:
                continue
            k = tuple(e["keys"])
            if k != key or (seq and e["frame"] + 0.5 < seq[-1][0]):  # another motion, or the same one restarted
                close(key, seq)
                key, seq = k, []
            y = _yaw_deg(e["rot"])
            if seq:
                y = seq[-1][1] + math.remainder(y - seq[-1][1], 360.0)
            seq.append((float(e["frame"]), y))
        close(key, seq)
    cache.write_text(json.dumps(out, indent=0))
    return out


def recorded_travel(em, refresh=False):
    """{"b:m": [[[frame, x, z], ...] per play]}: where the monster actually went while the motion played, as root
    motion in Nightreign's frame (metres; x right, z = -forward; each step taken in the body's facing at that moment,
    the same 'turning frame' mhw_clips writes). MHW moves monsters by action code as much as by animation: the BITE
    wind-up 0:90 carries 8.1 m of root travel but moves ~1 m, the charge start 4:55 3.5 m but none, the dash-bite
    wind-up 0:41 none but up to 6.5 m. Cached in extracted/mhw/reflab/<em>_travel.json."""
    cache = ROOT / f"extracted/mhw/takes23/{em}_travel.json"  # tree nodes resolved to their motions (mhw_tree.resolved)
    folder = LAB / em if (LAB / em).is_dir() else LAB
    sessions = sorted(folder.glob("session-*.jsonl")) if folder.is_dir() else []
    if cache.exists() and (not refresh or not sessions):
        return json.loads(cache.read_text())
    out = {}

    def close(key, seq):
        if key is None or len(seq) < 4 or len(key) > 1:  # a blend's travel depends on the angle: its leaves keep their own
            return
        acc, track = [0.0, 0.0], [[round(seq[0][0], 2), 0.0, 0.0]]
        for (f0, p0, a0), (f1, p1, a1) in zip(seq, seq[1:]):
            dx, dz = p1[0] - p0[0], p1[2] - p0[2]
            a = (a0 + a1) / 2                                   # MHW yaw (rad) of the body during the step
            lx, lz = dx * math.cos(a) - dz * math.sin(a), dx * math.sin(a) + dz * math.cos(a)  # un-turn by -a
            acc[0] += lx * 0.01
            acc[1] += -lz * 0.01                                # MHW +Z forward -> Nightreign -Z forward
            track.append([round(f1, 2), round(acc[0], 4), round(acc[1], 4)])
        out.setdefault(f"{key[0][0]}:{key[0][1]}", []).append(track)
    for path in sessions:
        key, seq = None, []
        for e in mhw_tree.resolved(em, path):
            if "anim" not in e or "rot" not in e or "pos" not in e:
                continue
            k = tuple(e["keys"])
            if k != key or (seq and e["frame"] + 0.5 < seq[-1][0]):
                close(key, seq)
                key, seq = k, []
            x, y, z, w = e["rot"]
            a = 2 * math.atan2(y, w)
            if seq:
                a = seq[-1][2] + math.remainder(a - seq[-1][2], 2 * math.pi)
            seq.append((float(e["frame"]), e["pos"], a))
        close(key, seq)
    cache.write_text(json.dumps(out))
    return out


def travel_override(em, bank, motion, lmt_xz, tracks):
    """The recorded travel to use instead of the LMT root track, or None (keep the LMT). Each play is compared with
    the LMT root travel over the same frames (MHW often leaves a motion early: the BITE wind-up 0:90 plays 48 of 280
    frames). MHW applies the animation's travel when some play matched it within 30 % (charges stopped by the arena
    walls do not count against it); otherwise the action moves the monster its own way and the longest play is used
    (held after its end). lmt_xz(frame) -> LMT root travel (m) from frame 0."""
    plays = [t for t in tracks.get(f"{bank}:{motion}", []) if t[0][0] <= 2 and t[-1][0] - t[0][0] >= 10]
    if len(plays) < 2:  # one play can be a blocked one (a wall, the hunter): not enough to overrule the animation
        return None
    for t in plays:
        rec = math.hypot(t[-1][1], t[-1][2])
        lmt = lmt_xz(t[-1][0])
        if abs(rec - lmt) <= max(0.5, 0.3 * lmt):
            return None
    best = max(plays, key=lambda t: t[-1][0] - t[0][0])
    # A travelling clip whose recorded plays all stand still was blocked or only blended in, not moved by its action
    # (Paolumu's combat walk 0:112: 10.6 m in the animation, 0.7 m recorded -> it walked on the spot for 25 s, 2026-12-24)
    if bank in (0, 1) and lmt_xz(1e9) >= 5 and max(math.hypot(t[-1][1], t[-1][2]) for t in plays) < 0.1 * lmt_xz(1e9):
        return None
    return best


AIRBORNE_MIN = 3.5  # m: a motion whose lowest recorded world height is above this is only ever played in flight


def recorded_heights(em, refresh=False):
    """{"b:m": [frames, 5th percentile, median] world height (m) of the monster while the motion played}. MHW holds a
    flying monster at its flight altitude in the world position: most flying motions carry no root height (Rathalos'
    flying breath 0:61, flying bite 0:73, glides 0:33 / 0:34: root Y 0, recorded world height >= 4.0 m), only take-off,
    landing and the fly idle 1:1 (root 4.0 m) have it in the animation. Cached in extracted/mhw/reflab/<em>_heights.json."""
    cache = ROOT / f"extracted/mhw/takes23/{em}_heights.json"  # tree nodes resolved to their motions (mhw_tree.resolved)
    folder = LAB / em if (LAB / em).is_dir() else LAB
    sessions = sorted(folder.glob("session-*.jsonl")) if folder.is_dir() else []
    if cache.exists() and (not refresh or not sessions):
        return json.loads(cache.read_text())
    ys = {}
    for path in sessions:
        for e in mhw_tree.resolved(em, path):
            if "pos" in e:
                for b_, m_ in e["keys"]:
                    ys.setdefault(f"{b_}:{m_}", []).append(e["pos"][1] / 100.0)
    out = {k: [len(v), round(_pct(v, 0.05), 2), round(_pct(v, 0.5), 2)] for k, v in sorted(ys.items())}
    cache.write_text(json.dumps(out, indent=0))
    return out


def flight_altitude(heights):
    """The monster's flight altitude (m): the typical lowest world height of its airborne-only motions."""
    lows = [v[1] for v in heights.values() if v[0] >= 30 and v[1] >= AIRBORNE_MIN]
    return round(statistics.median(lows), 2) if lows else 0.0


def airborne(heights, bank, motion):
    """True / False from the recordings, None when the motion was never recorded (enough)."""
    v = heights.get(f"{bank}:{motion}")
    return None if not v or v[0] < 30 else v[1] >= AIRBORNE_MIN


def _pct(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, max(0, int(round(p * (len(v) - 1)))))]


def smoothstep_profile(start_s, end_s, duration, step):
    """0..1 ease-in-out between start and end (seconds), sampled every `step` s over the clip."""
    out = []
    for i in range(int(math.floor(duration / step)) + 2):
        t = i * step
        x = 0.0 if t <= start_s else 1.0 if t >= end_s else (t - start_s) / max(1e-6, end_s - start_s)
        out.append(round(x * x * (3 - 2 * x), 5))
    return out


def aim_window(start, end, duration, source):
    """Aim profile over [start, end] seconds (also shared by a variant family whose other members were not recorded)."""
    step = 1.0 / mhw_clips.FPS
    end = min(max(end, start + 4 / SRC_FPS), max(duration, start + 4 / SRC_FPS))
    return {"mode": "aim", "yaw_curve": {"step": round(step, 6), "rad": smoothstep_profile(start, end, duration, step)},
            "aim_end": round(end, 4), "max_deg": 180.0, "window": [round(start, 4), round(end, 4)], "source": source}


def profile(em, bank, motion, duration, yaw_curve, records, is_turn=False):
    """Turn data of one clip for animations.json, or None (no turn).
    yaw_curve: the clip's LMT root turn (radians, 30 fps samples, mhw_clips meta). Returns
    {"mode": "fixed"|"aim", "yaw_curve": {...}, "aim_end": s, "max_deg": deg, "cut": s (turn motions), "source": ...}."""
    step = 1.0 / mhw_clips.FPS
    lmt_total = math.degrees(yaw_curve[-1]) if yaw_curve else 0.0
    inst = records.get(f"{bank}:{motion}", [])
    turning = [r for r in inst if abs(r[0]) >= MIN_TURN and r[1] <= 2.0]  # recorded from the motion's start
    out = None
    if abs(lmt_total) >= 20 and turning and \
            sum(abs(abs(r[0]) - abs(lmt_total)) <= 0.15 * abs(lmt_total) for r in turning) >= 0.8 * len(turning) and not is_turn:
        out = {"mode": "fixed", "yaw_curve": {"step": round(step, 6), "rad": yaw_curve}, "source": f"lab: {len(turning)}x {lmt_total:.0f} deg"}
    elif turning and (len(turning) >= 0.3 * len(inst) or abs(lmt_total) >= 20 or is_turn):
        start = _pct([r[2] for r in turning], 0.25) / SRC_FPS
        end = _pct([r[3] for r in turning], 0.75) / SRC_FPS
        end = max(end, start + 4 / SRC_FPS)
        out = aim_window(start, end, duration, f"lab: {len(turning)}/{len(inst)} plays turned {min(abs(r[0]) for r in turning):.0f}.."
                                               f"{max(abs(r[0]) for r in turning):.0f} deg, window {start * SRC_FPS:.0f}-{end * SRC_FPS:.0f}")
    elif abs(lmt_total) >= 20:  # never recorded turning: the LMT root curve's shape, aimed (variant members)
        n = [min(1.0, max(0.0, v / yaw_curve[-1])) for v in yaw_curve]
        end = next((i * step for i, v in enumerate(n) if v >= 0.98), duration)
        out = {"mode": "aim", "yaw_curve": {"step": round(step, 6), "rad": [round(v, 5) for v in n]},
               "aim_end": round(end, 4), "max_deg": 180.0, "source": f"LMT {lmt_total:.0f} deg curve (not recorded)"}
    if out and is_turn:
        lasts = [r[4] for r in inst if r[1] <= 2.0]
        cut = statistics.median(lasts) / SRC_FPS if lasts else None
        if cut is None or cut < out.get("aim_end", 0):
            cut = out.get("aim_end", duration) + 10 / SRC_FPS
        out["cut"] = round(min(duration, cut), 4)
    return out


FAMILY_PATTERNS = ([0, -90, -180, 0, 90, 180], [0, 90, 180, 0, -90, -180])


def family(em, bank, motion, variant="00", tolerance=6.0, heights=None):
    """Target-angle variant family of a motion: [(turn deg, motion)] (two triples of consecutive motions with root turns
    [0, -90, -180] + [0, +90, +180], either order), or [] when the motion is in none.
    heights (recorded_heights): the triples can belong to different states - Rathalos 0:58-0:60 are ground breath shots,
    0:61-0:63 the airborne ones - so only the motion's own triple stays when the recordings put the other one in the
    other state (a triple's unrecorded members take its recorded members' state)."""
    fam = _family(em, bank, motion, variant, tolerance)
    if not fam or heights is None:
        return fam
    triples = [fam[:3], fam[3:]]
    state = []
    for tri in triples:
        seen = {airborne(heights, bank, m) for _, m in tri} - {None}
        state.append(seen.pop() if len(seen) == 1 else None)
    if state[0] is not None and state[1] is not None and state[0] != state[1]:
        return next(tri for tri in triples if any(m == motion for _, m in tri))
    return fam


def _family(em, bank, motion, variant="00", tolerance=6.0):
    turns = {}
    for m in range(motion - 5, motion + 6):
        y = mhw_clips.root_yaw(em, bank, m, variant, step=4) if m >= 0 else None
        if y is not None:
            turns[m] = y[-1]
    # one pattern at a time: a window straddling two families of the first layout also reads as the second one
    # (Rathalos 0:55-0:60 = the right half of the breath + the left half of its shot)
    for pat in FAMILY_PATTERNS:
        for first in range(motion - 5, motion + 1):
            ms = list(range(first, first + 6))
            if all(m in turns and abs(turns[m] - p) <= tolerance for m, p in zip(ms, pat)):
                return [(float(p), m) for m, p in zip(ms, pat)]
    return []


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="?", default="em002")
    ap.add_argument("--motions", default="0:28,0:30,0:57,0:90,0:81,2:51")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    rec = recorded_instances(a.em, refresh=a.refresh)
    for spec in a.motions.split(","):
        b, m = (int(x) for x in spec.split(":"))
        y = mhw_clips.root_yaw(a.em, b, m, step=2) or [0.0]
        curve = [math.radians(v) for v in y]
        dur = (len(y) - 1) * 2 / SRC_FPS
        p = profile(a.em, b, m, dur, curve, rec, is_turn=(b, m) in ((0, 28), (0, 29), (0, 30), (0, 31)))
        print(spec, family(a.em, b, m), {k: v for k, v in (p or {}).items() if k != "yaw_curve"})
