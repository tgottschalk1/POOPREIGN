"""Rhythm of a fight, original (records/free/<em>, tools/mhw/reflab/free_fight.py) against ours (BossControllerTests --mhw-flight).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_fight.py [--bosses dir] [--tracks dir] [--exe path] [--seconds 540] [--out file.json] [em ...]

Per side: attacks / min, share of time in attacks / moves / turns / idles / reactions, metres to the hunter (p25 p50 p75), body speed in moves,
turn rate (deg/s, p50 and p90 while it turns), median pause between two attacks, share of time in the air by action name, the most used attacks.
The hunters differ: the original's is a scripted pad (runs, rolls, swings at nothing), ours circles at 5.5 m/s. Distances depend on that.
"""
import collections, csv, json, math, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_roster, mhw_thk
ROOT = Path(__file__).resolve().parents[2]; FREE = Path("C:/GameMashups/MHWRefLab/records/free")
KINDS = [("react", r"DAMAGE|FLINCH|TOPPLE|STUN|DOWN|DEAD|DIE|STAGGER"), ("turn", r"TURN(?!.*ATTACK)"), ("idle", r"^(IDLE|THREAT|WAIT|NONE|SEARCH|COMBAT_SEARCH|CAUTION|ANGER_SEARCH)"),
         ("move", r"^(WALK|RUN|DASH_MOVE|GLIDE|STEP|BACK_?STEP|SIDE_?STEP|TAKE_?OFF|LAND|MOVE|FLY_MOVE|SWIM|HOVER|DIRECT)|_(MOVE|LANDING|TAKE_OFF)(_|$)")]


def kind(name):
    name = str(name)
    if name.startswith("SWIM_") and "TURN" not in name:   # Jyuratodus fights in the mud: the plain name decides
        if name in ("SWIM_TO_STAND", "SWIM_TO_STAND_COMBAT", "SWIM_DASH", "SWIM_SEARCH", "SWIM_JUMP"): return "move"
        if re.search("IDLE|THREAT|MUD_COVER|MARKING", name): return "idle"
        return "react" if "DAMAGE" in name else "attack"
    if name in ("SWIM", "STAND_TO_SWIM"): return "move"
    for k, p in KINDS:
        if re.search(p, str(name)): return k
    return "attack"


def pct(v, q): v = sorted(v); return round(v[int(q * (len(v) - 1))], 1) if v else None


def measure(seq, frames):
    """seq [(t, name)] (action starts), frames [(t, x, z, yaw deg, distance m)] at about 10 Hz, both of un-cut stretches."""
    share, gaps, mix, end = collections.Counter(), [], collections.Counter(), None; total = 0
    lengths = collections.defaultdict(list)
    for (t, n), (u, _) in zip(seq, seq[1:]):
        if not 0 < u - t < 30: end = None; continue
        k = kind(n); share[k] += u - t; total += u - t; lengths[n].append(u - t)
        if k == "attack":
            if end is not None: gaps.append(t - end)
            end = u; mix[n] += 1
    starts, i, speed, yaws = [t for t, _ in seq], 0, [], []
    for a, b in zip(frames, frames[1:]):
        dt = b[0] - a[0]
        if not .05 < dt < .3: continue
        while i + 1 < len(starts) and starts[i + 1] <= a[0]: i += 1
        w = abs(math.remainder(b[3] - a[3], 360)) / dt
        if w > 8: yaws.append(w)
        if seq and kind(seq[i][1]) == "move": speed.append(math.hypot(b[1] - a[1], b[2] - a[2]) / dt)
    import bisect
    ft = [f[0] for f in frames]; moves = collections.defaultdict(list)
    for (t, n), (u, _) in zip(seq, seq[1:]):  # every move: seconds, distance to the hunter at its start and end
        if kind(n) in ("move", "turn") and 0 < u - t < 30 and ft:
            a, b = (frames[min(len(ft) - 1, bisect.bisect_left(ft, q))] for q in (t, u))
            moves[n].append((u - t, a[4], b[4]))
    moves = {n: [len(v)] + [pct([x[i] for x in v], .5) for i in range(3)] for n, v in sorted(moves.items(), key=lambda q: -sum(x[0] for x in q[1]))[:9]}
    d = [f[4] for f in frames]; m = max(total, 1) / 60
    return {"min": round(m, 1), "attacks/min": round(sum(mix.values()) / m, 1), "share": {k: round(100 * v / max(total, 1)) for k, v in share.most_common()},
            "dist": [pct(d, q) for q in (.25, .5, .75)], "move m/s": [pct(speed, .5), pct(speed, .9)], "turn deg/s": [pct(yaws, .5), pct(yaws, .9)],
            "pause": pct(gaps, .5), "air": round(100 * sum(sum(v) for n, v in lengths.items() if "FLY" in str(n)) / max(total, 1)),
            "attack_s": pct([x for n, v in lengths.items() if kind(n) == "attack" for x in v], .5), "top": mix.most_common(8), "moves (n, s, from m, to m)": moves, "distinct": len(mix)}


def original(em):
    names = {int(k): v for k, v in mhw_thk.action_names(mhw_roster.action_table(em)).items()}; seq, frames = [], []; base = 0
    for path in sorted((FREE / em).glob("session-*.jsonl")) or [max((FREE.parent).glob("session-*.jsonl"))]:
        quiet, next_f, on = 0, 0, False
        for line in path.open(encoding="utf8", errors="replace"):
            if '"ev":"frame"' in line and '"label"' not in line and not on: continue
            try: e = json.loads(line)
            except ValueError: continue
            ev = e.get("ev")
            if ev == "cmd":
                c = e["cmd"]
                if c.startswith("record"): on = c == "record on free"
                if c.startswith(("warp", "front")): quiet = e["t"] + 6
            elif not on or e.get("t", 0) < quiet: continue
            elif ev == "action": seq.append((base + e["t"], names.get(e["id"], e["id"])))
            elif ev == "frame" and e["t"] >= next_f and e.get("hunter"):
                next_f = e["t"] + .1; x, y, z, w = e["rot"]; p, h = e["pos"], e["hunter"]
                frames.append((base + e["t"], p[0] / 100, p[2] / 100, math.degrees(math.atan2(2 * (x * z + w * y), 1 - 2 * (x * x + y * y))), math.hypot(p[0] - h[0], p[2] - h[2]) / 100))
        base += 1e5
    return measure(seq, frames) if len(seq) > 10 else None


def ours(em, exe, bosses, tracks, seconds):
    mid = "mhw." + mhw_roster.entry(em)["key"]
    d = next((f.parent for f in Path(bosses, "MHW").glob("*/boss.json") if json.loads(f.read_text(encoding="utf8"))["id"] == mid), None)
    if d is None or not Path(tracks, mid + ".json").exists(): return None
    name = {}
    for f in ("ai.json", "ai_air.json"):
        if not (d / f).exists(): continue
        a = json.loads((d / f).read_text(encoding="utf8")); fly = "_FLY" if "air" in f else ""
        for x in a["attacks"].values():
            if x.get("source"): name.setdefault(x["animation"], x["source"])
            for b in x.get("combo_branches", x.get("branches", [])) or []:
                for c in (b.get("clips", []) if isinstance(b, dict) else []): name.setdefault(c, x.get("source"))
        name[a["idle"]] = "IDLE" + fly; name[a["walk"]] = "WALK" + fly; name[a["run"]] = "RUN" + fly
        for c in a["turn"].values(): name[c] = "TURN" + fly
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "f.csv"
        r = subprocess.run([exe, "--mhw-flight", str(bosses), mid, str(seconds), str(Path(tracks) / (mid + ".json")), "after", str(out)], capture_output=True, text=True, encoding="utf8", errors="replace", env={**os.environ, "MHW_FAIR": "1"})
        if "--logs" in sys.argv: Path(sys.argv[sys.argv.index("--logs") + 1], em + ".log").write_text(r.stdout, encoding="utf8")
        rows = [[float(v) for v in x] for x in list(csv.reader(open(out)))[1:]]
    seq, frames, last, next_f = [], [], None, 0
    for q in rows:
        clip = int(q[2])
        if clip != last or (seq and q[3] < before - .5):
            n = name.get(clip)
            if n is None: n = seq[-1][1] if seq else "IDLE"            # a later clip of the same chain
            elif not (last is not None and n == seq[-1][1] and clip != last): seq.append((q[0], n))
            last = clip
        before = q[3]
        if q[0] >= next_f: next_f = q[0] + .1; frames.append((q[0], q[4], q[6], q[10], q[11]))
    return measure(seq, frames)


if __name__ == "__main__":
    def opt(n, d): return sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
    values = {sys.argv[i + 1] for i, x in enumerate(sys.argv[:-1]) if x.startswith("--")}
    ems = [x for x in sys.argv[1:] if re.fullmatch(r"em\d+", x) and x not in values] or [p.name for p in sorted(FREE.iterdir()) if p.is_dir()]
    exe = str(Path(opt("--exe", ROOT / "build_hk/RelWithDebInfo/BossControllerTests.exe")).resolve()); bosses = opt("--bosses", "C:/GameMashups/PoopreignSoloTest/bosses")
    tracks = opt("--tracks", str(ROOT / "extracted/mhw/flight/tracks_all")); secs = opt("--seconds", "540"); res = {}
    with ThreadPoolExecutor(4) as ex:
        for em, a, b in ex.map(lambda e: (e, original(e), ours(e, exe, bosses, tracks, secs)), ems):
            res[em] = {"original": a, "ours": b}; print("==", em, mhw_roster.entry(em)["name"])
            for n, r in (("MHW ", a), ("ours", b)): print(" ", n, r and {k: v for k, v in r.items() if k != "top" and k[:5] != "moves"}); print("      ", r and r["top"]); print("      ", r and r["moves (n, s, from m, to m)"])
    if "--out" in sys.argv: Path(opt("--out", "")).write_text(json.dumps(res, indent=1))
