"""Reference-lab batch for the MHW tier-1 weapons (docs/MHW_WEAPONS.md): for each weapon type, back to Astera
(Player:ChangeWeapon crashes MHW inside a quest), swap the hunter's weapon, load quest 533, dump the action class
names (hunterdump) and run tools/mhw/reflab/weapon_explore.py.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/explore_all.py wp03 wp01 ... [--rounds 6]
The lab must be running and in Astera or a quest (mhwlab.py start; mhwlab.py boot 0).
"""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhwlab  # noqa: E402

HUNTER = ROOT / "extracted/mhw/hunter"


def session():
    return max((mhwlab.LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)


def lines_after(n):
    return session().read_text(encoding="utf8").splitlines()[n:]


def count():
    return len(session().read_text(encoding="utf8").splitlines())


def status():
    n = count()
    mhwlab.cmd(["status"])
    for _ in range(10):
        time.sleep(0.5)
        st = [json.loads(l) for l in lines_after(n) if '"ev":"status"' in l]
        if st:
            return st[-1]
    return {}


def wait_for(pred, tries=40, gap=4.0):
    for _ in range(tries):
        time.sleep(gap)
        st = status()
        if pred(st):
            return st
    raise SystemExit(f"lab: condition not reached (last status {st})")


def to_astera():
    st = status()
    if st.get("quest", 0) in (0, -1, None) or not st.get("monsters"):
        return
    mhwlab.cmd(["abandon"])
    time.sleep(20)
    wait_for(lambda s: not s.get("monsters"), tries=30)
    time.sleep(8)


def main():
    wps = [a for a in sys.argv[1:] if a.startswith("wp")]
    rounds = sys.argv[sys.argv.index("--rounds") + 1] if "--rounds" in sys.argv else "6"
    for wp in wps:
        print(f"== {wp}", flush=True)
        to_astera()
        n = count()
        mhwlab.cmd(["hunterweapon", str(int(wp[2:])), "1"])
        for _ in range(20):
            time.sleep(1)
            if any('"ev":"hunterweapon"' in l for l in lines_after(n)):
                break
        time.sleep(6)
        mhwlab.cmd(["quest", "533"])
        wait_for(lambda s: s.get("quest") == 533 and s.get("monsters"), tries=40, gap=5)
        time.sleep(4)
        # tutorial pop-ups ("Exit the tutorial?" defaults to Yes; a weapon's first quest can show two, late):
        # confirm several times over ~15 s (F in the field only interacts with nearby objects)
        # the pop-ups listen to the pad (A = confirm), not to F
        pad = mhwlab.LAB / "popup_pad.txt"
        pad.write_text("1000 0 0 0 0 0.150\nwait 1.0\nend\n")
        for _ in range(5):
            mhwlab.cmd(["padfile", str(pad)])
            time.sleep(3)
        if "--params" in sys.argv:
            subprocess.run([sys.executable, str(ROOT / "tools/mhw/reflab/dump_params.py"), wp, "--no-swap"])
        shot = HUNTER / f"{wp}_lab.png"
        subprocess.run(["um", "win", "shot", "--exe", "MonsterHunterWorld.exe", str(shot)], capture_output=True, shell=True)
        n = count()
        mhwlab.cmd(["hunterdump"])
        time.sleep(3)
        names = {}
        for l in lines_after(n):
            r = json.loads(l)
            if r.get("ev") == "hactionname" and r["set"] == 3:
                names[str(r["id"])] = r["name"]
        (HUNTER / f"{wp}_action_names.json").write_text(json.dumps(names, indent=0))
        print(f"   {len(names)} action names", flush=True)
        steps = []
        if "--no-explore" not in sys.argv:
            steps.append([str(ROOT / "tools/mhw/reflab/weapon_explore.py"), wp, "--rounds", rounds])
        if "--fuzz" in sys.argv:  # random input sequences (gated parts of the graph), tools/mhw/reflab/weapon_fuzz.py
            steps.append([str(ROOT / "tools/mhw/reflab/weapon_fuzz.py"), wp, "--tests", sys.argv[sys.argv.index("--fuzz") + 1]])
        for step in steps:
            r = subprocess.run([sys.executable, *step], capture_output=True, text=True, encoding="utf8", errors="replace")
            print("   " + "\n   ".join((r.stdout + r.stderr).strip().splitlines()[-4:]), flush=True)


if __name__ == "__main__":
    main()
