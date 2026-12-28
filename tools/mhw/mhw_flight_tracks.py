"""Root travel and body height of every clip of a built flyer, for BossControllerTests --mhw-flight, and a check of the
flight locomotion loops and chains (height pops at loop / clip boundaries, hover clips used as glides).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_flight_tracks.py [--root extracted/daybreak/mhw_ai_f24/bosses] [em002=c6700-... ...]
Writes extracted/mhw/flight/tracks/<registry id>.json: {"<clip>": {"step": s, "x": [], "z": [], "y": [], "loop": bool}} (metres, turning
frame, z forward negative). Default build: the newest one of the monster holding a build_report.json.
"""
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_clips  # noqa: E402

FLYERS = {"em002": ("Rathalos", "c6700"), "em118": ("Bazelgeuse", "c6714"), "em110": ("Paolumu", "c6713"), "em027": ("Teostra", "c6708"),
          "em103": ("Nergigante", "c6707"), "em105": ("Xenojiiva", "c6709"), "em013": ("Fatalis", "c6717"), "em042": ("Barioth", "c6719")}


def newest(chr_id):
    for d in sorted((ROOT / "extracted/mhw/build").glob(chr_id + "-*"), reverse=True):
        if (d / "build_report.json").exists() and (d / "clips").is_dir():
            return d


def tracks(em, build):
    report = json.loads((build / "build_report.json").read_text(encoding="utf8"))
    lift = {tuple(map(int, k.split(":"))): v for k, v in report.get("flight_lift", {}).items()}
    out = {}
    for f in (build / "clips").glob("*.json"):
        if not f.stem.isdigit():
            continue
        cid = int(f.stem)
        if not 10000 <= cid < 100000:
            continue
        rm = json.loads(f.read_text())["root_motion"]
        bm = divmod(cid - 10000, 1000)
        root = mhw_clips.root_height(em, *bm)
        n = len(rm["samples"])
        if not root:
            root = [0.0]
        ys = [root[min(len(root) - 1, round(i * (len(root) - 1) / max(1, n - 1)))] + mhw_clips.lift_at(lift, bm, i / max(1, n - 1)) for i in range(n)]
        mot = mhw_clips._lmt(em, "00", bm[0]).get(bm[1])
        out[str(cid)] = {"step": rm["duration"] / max(1, n - 1), "x": [round(s[0], 4) for s in rm["samples"]], "z": [round(s[2], 4) for s in rm["samples"]],
                         "y": [round(y, 3) for y in ys], "loop": bool(mot and mot.loop_frame >= 0)}
    return out, report


def main():
    args = dict(a.split("=") for a in sys.argv[1:] if "=" in a)
    root = Path(sys.argv[sys.argv.index("--root") + 1]) if "--root" in sys.argv else ROOT / "extracted/daybreak/mhw_ai_f24/bosses"
    dst = ROOT / "extracted/mhw/flight/tracks"; dst.mkdir(parents=True, exist_ok=True)
    for em, (name, chr_id) in FLYERS.items():
        build = ROOT / "extracted/mhw/build" / args[em] if em in args else newest(chr_id)
        t, report = tracks(em, build)
        boss = json.loads((root / "MHW" / name / "boss.json").read_text(encoding="utf8"))["id"]
        (dst / f"{boss}.json").write_text(json.dumps(t))
        air = json.loads((root / "MHW" / name / "ai_air.json").read_text(encoding="utf8"))
        ai = json.loads((root / "MHW" / name / "ai.json").read_text(encoding="utf8"))
        alt = report.get("flight_altitude_m", 0)
        print(f"{em} {name} build {build.name} altitude {alt} m")
        for role, cid in [(k, air[k]) for k in ("idle", "walk", "run")] + list(air["turn"].items()):
            c = t.get(str(cid))
            if not c:
                print(f"   {role} {cid}: not in the build"); continue
            dur = c["step"] * (len(c["y"]) - 1)
            v = math.hypot(c["x"][-1], c["z"][-1]) / dur
            flag = [f"LOOP POP {c['y'][0] - c['y'][-1]:+.2f} m"] if abs(c["y"][0] - c["y"][-1]) > .15 else []
            if abs(c["y"][0] - alt) > .5: flag.append(f"starts {c['y'][0] - alt:+.2f} m off the altitude")
            if role in ("run", "walk") and v < 1: flag.append("NO TRAVEL (a glide that stands still)")
            print(f"   {role:8} {cid} {dur:.2f} s, {v:.1f} m/s, y {min(c['y']):.2f}..{max(c['y']):.2f} {'; '.join(flag)}")


if __name__ == "__main__":
    main()
