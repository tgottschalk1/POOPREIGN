"""Valheim reference lab client: sample a prefab's animations in the lab copy (Unity's own evaluation, humanoid clips
included) -> extracted/valheim/<key>/lab_anims.json.

    tools/.venv/Scripts/python.exe tools/reflab/valheim/vhlab.py sample Assets/Characters/Troll/Troll.prefab troll
    tools/.venv/Scripts/python.exe tools/reflab/valheim/vhlab.py batch <prefab>=<key> ...   (one launch)

The lab game starts in a small muted window, runs the job at the main menu (no world, saves blocked) and quits.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "valheim"))
from vh_env import OUT, VH  # noqa: E402
import vh_unity as vu  # noqa: E402

LAB = Path(os.environ.get("VALHEIM_LAB", r"C:\GameMashups\ValheimRefLab"))
REPO = Path(__file__).resolve().parents[3]


def bundles_for(asset_path):
    want, todo = [], [VH.bundle_of(asset_path).name]
    cabs, ext = vu.deps()["cabs"], vu.deps()["externals"]
    while todo:
        b = todo.pop()
        if b in want:
            continue
        want.append(b)
        todo += [cabs[c] for c in ext.get(b, []) if c in cabs and cabs[c] not in want]
    return want


def run_job(lines, timeout=600):
    job = LAB / "jobs/job.txt"
    job.parent.mkdir(parents=True, exist_ok=True)
    job.write_text("\n".join(lines) + "\n")
    (LAB / "recordings/job.log").unlink(missing_ok=True)
    exe = LAB / "game/valheim.exe"
    env = {**os.environ, "SteamAppId": "892970", "SteamGameId": "892970"}
    p = subprocess.Popen([str(exe), "-screen-fullscreen", "0", "-screen-width", "480", "-screen-height", "270", "-window-mode", "windowed"],
                         cwd=exe.parent, env=env)
    mute = REPO / "tools/game_window.ps1"
    t0 = time.time()
    while p.poll() is None and time.time() - t0 < timeout:
        subprocess.run(["powershell", "-NoProfile", "-File", str(mute), "mute", "-Process", "valheim"], capture_output=True)
        time.sleep(2)
    if p.poll() is None:
        p.kill()
        raise SystemExit("lab timed out")
    log = LAB / "recordings/job.log"
    print(log.read_text() if log.exists() else "no job log (see game/BepInEx/LogOutput.log)")


def sample(pairs, timeout=600):
    """[(prefab, key)] in one lab launch: every bundle they need loaded once, then one sample job per prefab."""
    bundles, jobs, targets = [], [], []
    for prefab, key in pairs:
        out = OUT / key
        out.mkdir(parents=True, exist_ok=True)
        target = out / "lab_anims.json"
        target.unlink(missing_ok=True)
        bundles += [b for b in bundles_for(prefab) if b not in bundles]
        jobs.append(f"sample {prefab} {target} 30")
        targets.append(target)
    run_job([f"bundle {VH.bundles / b}" for b in bundles] + jobs, timeout=timeout)
    missing = [str(t) for t in targets if not t.exists()]
    for t in targets:
        if t.exists():
            print(f"{t}: {t.stat().st_size // 1024} KB")
    if missing:
        raise SystemExit(f"no recording: {missing}")


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("cmd", choices=["sample", "batch"])
    a.add_argument("args", nargs="+", help="sample: <prefab> <key>; batch: <prefab>=<key> ...")
    args = a.parse_args()
    if args.cmd == "sample":
        sample([(args.args[0], args.args[1])])
    else:
        pairs = [tuple(x.split("=", 1)) for x in args.args]
        sample(pairs, timeout=300 + 120 * len(pairs))


if __name__ == "__main__":
    main()
