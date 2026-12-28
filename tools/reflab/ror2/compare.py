"""Compare a Nightreign import's behaviour trace with the original RoR2 reference.

    python tools/reflab/ror2/compare.py beetle golem wisp magmaworm brother [--scenario approach] [--trace-dir logs]

Nightreign side: logs/ror2_trace_ror2_<key>.jsonl, written by the DLL (src/lab/ror2_ai.cpp Ror2Controller::Trace)
while the import fights (30 Hz: physics position, yaw, animation, driver / skill / step, player).
RoR2 side: data/reference/ror2/<key>.json (tools/reflab/ror2/analyze.py) plus the raw recording of the same scenario.

Distances are compared in units of each game's body scale where that is what the import preserves (travel speed,
dash distance: Nightreign value / body scale = RoR2 value); timings are compared directly.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import analyze  # noqa: E402

ROSTER = REPO / "bosses" / "RiskOfRain2"


def roster_folder(key):
    for path in ROSTER.glob("*/boss.json"):
        if json.loads(path.read_text(encoding="utf-8"))["id"] == f"ror2.{key}":
            return path.parent
    raise SystemExit(f"no roster entry for {key}")


def nightreign(trace):
    rows = [json.loads(l) for l in trace.read_text(encoding="utf-8").splitlines() if l.strip()]
    if rows and "spawn" in rows[0]:  # several spawns in one session: compare the longest
        by = defaultdict(list)
        for r in rows:
            by[r["spawn"]].append(r)
        rows = max(by.values(), key=len)
    speeds, turn, gaps = [], [], []
    steps = defaultdict(list)
    open_step, prev = None, None
    for i, r in enumerate(rows):
        j = i - 3
        if j >= 0 and r["t"] > rows[j]["t"]:
            speeds.append(math.hypot(r["pos"][0] - rows[j]["pos"][0], r["pos"][2] - rows[j]["pos"][2]) / (r["t"] - rows[j]["t"]))
        if prev is not None and r["t"] > prev["t"]:
            turn.append(abs(analyze.angle_diff(math.degrees(r["yaw"]), math.degrees(prev["yaw"]))) / (r["t"] - prev["t"]))
        gaps.append(r["gap"])
        key = (r["skill"], r["step"]) if r["skill"] else None
        if key != (open_step[0] if open_step else None):
            if open_step:
                s0 = open_step[1]
                dur = prev["t"] - s0["t"]
                disp = math.hypot(prev["pos"][0] - s0["pos"][0], prev["pos"][2] - s0["pos"][2])
                to = [s0["player"][0] - s0["pos"][0], 0, s0["player"][2] - s0["pos"][2]]
                fwd = [-math.sin(s0["yaw"]), 0, -math.cos(s0["yaw"])]
                face = abs(analyze.angle_diff(analyze.yaw_of(fwd), analyze.yaw_of(to)))
                steps[open_step[0][1]].append((dur, disp, face, abs(analyze.angle_diff(math.degrees(prev["yaw"]), math.degrees(s0["yaw"])))))
            open_step = (key, r) if key else None
        prev = r
    moving = [s for s in speeds if s > 0.3]
    run_d = run_t = 0.0
    snaps = []  # physics position jumps (> 1.5 m in one 1/30 s tick): warps, unstuck resets, rubber-band snaps
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        dt = b["t"] - a["t"]
        step_d = math.hypot(b["pos"][0] - a["pos"][0], b["pos"][2] - a["pos"][2])
        if step_d > 1.5:
            snaps.append((round(b["t"], 2), round(step_d, 2), b["step"] or "-"))
            continue
        if dt > 0 and step_d / dt > 0.3:
            run_d += math.hypot(b["pos"][0] - a["pos"][0], b["pos"][2] - a["pos"][2])
            run_t += dt
    return {
        "seconds": round(rows[-1]["t"] - rows[0]["t"], 1) if rows else 0,
        "speed_median": analyze.pct(moving, 0.5), "speed_p90": analyze.pct(moving, 0.9),
        "speed_mean_moving": round(run_d / run_t, 3) if run_t > 0 else None, "snaps": snaps,
        "moving_fraction": round(len(moving) / max(1, len(speeds)), 3),
        "turn_p90": analyze.pct(turn, 0.9), "gap_median_last2_3": analyze.pct(gaps[len(gaps) // 3:], 0.5),
        "steps": {k: {"n": len(v), "dur": analyze.pct([x[0] for x in v], 0.5), "disp": analyze.pct([x[1] for x in v], 0.5),
                      "face_entry": analyze.pct([x[2] for x in v], 0.5), "turn": analyze.pct([x[3] for x in v], 0.5)} for k, v in steps.items()},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--scenario", default="approach")
    parser.add_argument("--trace-dir", default=str(REPO / "logs"))
    args = parser.parse_args()
    for key in args.keys:
        ref_path = analyze.OUT / f"{key}.json"
        trace = Path(args.trace_dir) / f"ror2_trace_ror2_{key}.jsonl"
        if not ref_path.exists() or not trace.exists():
            print(f"{key}: missing {'reference' if not ref_path.exists() else 'Nightreign trace'}")
            continue
        ref = json.loads(ref_path.read_text(encoding="utf-8"))
        cfg = json.loads((roster_folder(key) / "ror2.json").read_text(encoding="utf-8"))
        scale = float(cfg.get("scale", {}).get("body", 1.0))
        sc = ref["scenarios"].get(args.scenario) or next(iter(ref["scenarios"].values()))
        nr = nightreign(trace)
        mv = sc["movement"]
        print(f"\n=== {key} (body scale {scale:.3f}; RoR2 values x scale = expected Nightreign) - {nr['seconds']} s traced")
        best = max((x["movement"] for x in ref["scenarios"].values()), key=lambda m: m["moving_fraction"])
        rows = [
            ("mean speed moving, most-moving scen.", best["speed_mean_moving"], nr["speed_mean_moving"], scale),
            ("travel speed median (m/s)", mv["speed_median"], nr["speed_median"], scale),
            ("travel speed p90 (m/s)", mv["speed_p90"], nr["speed_p90"], scale),
            ("moving fraction", mv["moving_fraction"], nr["moving_fraction"], None),
            ("turn rate p90 (deg/s)", mv["turn_rate_p90_deg_s"], nr["turn_p90"], None),
        ]
        print(f"  {'metric':34} {'RoR2':>10} {'expected':>10} {'Nightreign':>11}")
        for name, r, n, k in rows:
            exp = None if r is None else (r * k if k else r)
            print(f"  {name:34} {r if r is not None else '-':>10} {round(exp, 3) if exp is not None else '-':>10} {n if n is not None else '-':>11}")
        print(f"  position snaps (>1.5 m in one tick): {nr['snaps'] or 'none'}")
        print("  states / steps:  RoR2 dur | disp(scaled) | turn    vs   Nightreign dur | disp | turn | facing error at start")
        for name, st in ref["states"].items():
            short = name.split("/", 1)[1]
            n = nr["steps"].get(short)
            r_disp = st.get("displacement_median")
            line = f"    {short:22} {st['duration_median']!s:>6} | {round(r_disp * scale, 2) if r_disp is not None else '-':>6} | {st.get('turn_during_median_deg')!s:>6}"
            if n:
                line += f"   vs  n={n['n']} {n['dur']!s:>6} | {n['disp']!s:>6} | {n['turn']!s:>6} | {n['face_entry']}"
            else:
                line += "   vs  (not seen)"
            print(line)


if __name__ == "__main__":
    main()
