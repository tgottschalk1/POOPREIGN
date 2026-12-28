"""Before / after table of the flight simulation (BossControllerTests --mhw-flight): the proxy's own movement (terrain, walls, clip changes)
apart from what the clips do on purpose, and the worst frames.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_flight_report.py <BossControllerTests.exe> <bosses dir> [--seconds 600] [--modes before,after] [--tracks dir] [--worst]
"""
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
IDS = ["rathalos", "bazelgeuse", "paolumu", "teostra", "nergigante", "xeno_jiiva", "fatalis", "barioth"]


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def one(job):
    exe, bosses, mid, mode, seconds, tracks = job
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "f.csv"
        r = subprocess.run([exe, "--mhw-flight", bosses, f"mhw.{mid}", seconds, str(Path(tracks) / f"mhw.{mid}.json"), mode, str(out)], capture_output=True, text=True, encoding="utf8", errors="replace")
        rows = list(csv.reader(open(out)))[1:]
    j = json.loads(r.stdout.strip().splitlines()[-1])
    a = np.array([[float(x) for x in row] for row in rows])
    t, fly, clip, y, body, speed, yaw = a[:, 0], a[:, 1] > 0, a[:, 2], a[:, 5], a[:, 8], a[:, 9], np.unwrap(np.radians(a[:, 10]))
    dt = np.median(np.diff(t))
    vy = np.r_[0, np.diff(y)] / dt
    step_vy, step_sp = np.abs(np.r_[0, np.diff(vy)]), np.abs(np.r_[0, np.diff(speed)])
    near = np.zeros(len(t), bool)
    for i in np.nonzero(np.diff(clip))[0]:
        near[max(0, i - 1):i + 6] = True
    f = fly & np.r_[False, fly[:-1]]
    p = lambda v, q: float(np.percentile(v, q)) if len(v) else 0
    res = {"air s": j["air_s"], "flights": j["flights"], "longest s": j["flight_max_s"], "proxy dvy p99": p(step_vy[f], 99), "proxy dvy max": p(step_vy[f], 100),
           "joint dspeed p95": p(step_sp[f & near], 95), "joint dspeed max": p(step_sp[f & near], 100), "yaw p50/p90/p99": f"{j['yaw_p50']}/{j['yaw_p90']}/{j['yaw_p99']}", "speed p50/p90": f"{j['speed_p50']}/{j['speed_p90']}",
           "hangs far %": j["hung_pct"], "blocked %": j["wall_pct"], "dist p50": j["dist_p50"], "land err": j["land_err_m"]}
    worst = [(round(float(t[i]), 2), int(clip[i - 1]), int(clip[i]), round(float(speed[i - 1]), 1), round(float(speed[i]), 1)) for i in np.argsort(-(step_sp * (f & near)))[:6]]
    worsty = [(round(float(t[i]), 2), int(clip[i]), round(float(vy[i - 1]), 1), round(float(vy[i]), 1)) for i in np.argsort(-(step_vy * f))[:6]]
    return mid, mode, res, worst, worsty, r.stdout


if __name__ == "__main__":
    exe, bosses = str(Path(sys.argv[1]).resolve()), str(Path(sys.argv[2]).resolve())
    jobs = [(exe, bosses, i, m, arg("--seconds", "600"), arg("--tracks", str(ROOT / "extracted/mhw/flight/tracks"))) for i in arg("--ids", ",".join(IDS)).split(",") for m in arg("--modes", "before,after").split(",")]
    with ThreadPoolExecutor(8) as ex:
        for mid, mode, res, worst, worsty, log in ex.map(one, jobs):
            print(f"{mid:11} {mode:6} " + "  ".join(f"{k} {v:.2f}" if isinstance(v, float) else f"{k} {v}" for k, v in res.items()))
            if "--worst" in sys.argv:
                print("     speed", worst, "\n     vy   ", worsty)
            if "--log" in sys.argv:
                Path(arg("--log", ".")).joinpath(f"{mid}_{mode}.log").write_text(log, encoding="utf8")
