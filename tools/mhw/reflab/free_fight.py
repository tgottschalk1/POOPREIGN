"""Un-forced fights in the MHW lab: the monster chooses everything, the hunter (9999 HP, refilled) runs, rolls and swings.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/free_fight.py [--minutes 9] [--any-time] [em002 ...]

Per monster: lab start (save backed up) -> quest -> `record on free` -> lab stop (save restored) -> records/free/<em>/.
Launches only after 3 min without keyboard / mouse input (--any-time: at once), ends at once when Nightreign is started
or C:/GameMashups/MHWRefLab/STOP exists (STOP RECORDING.bat writes it). Never forces an action, so the distances,
pauses, turns and choices are the game's own. The hunter is only brought back when it is over 25 m away for 12 s; that writes a
`front` command, and readers must drop the 6 s after it.
"""
import argparse, ctypes, json, random, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mhwlab as M, mhw_roster, record_actions as R
OUT = M.LAB / "records/free"; STOP = M.LAB / "STOP"
QUEST = {"em002": 533, "em043": 63108, "em101": 102, "em114": 637}      # the others: roster_log.json (quests that move)


LATE = {"em013"}
PASSIVE = {"em115", "em027", "em101"}  # roamed for the whole recording (2026-12-24)


class Halt(Exception): pass


def tasks(): return subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower()
def halt():
    if STOP.exists(): raise Halt("STOP file")
    if "nightreign.exe" in tasks(): raise Halt("Nightreign was started")


def idle():
    class L(ctypes.Structure): _fields_ = [("cb", ctypes.c_uint), ("t", ctypes.c_uint)]
    l = L(ctypes.sizeof(L)); ctypes.windll.user32.GetLastInputInfo(ctypes.byref(l))
    return ((ctypes.windll.kernel32.GetTickCount() - l.t) & 0xFFFFFFFF) / 1000


def pad(seconds, rng):
    """Hunter inputs: run in a changing direction, sometimes roll (A), swing (Y, B) or stand."""
    out, t = [], 0.
    while t < seconds:
        k = rng.random(); x, y = rng.choice([(32000, 0), (-32000, 0), (0, 32000), (0, -32000), (22000, 22000), (-22000, 22000), (22000, -22000), (-22000, -22000)])
        if k < .75: s = rng.uniform(.8, 2.4); out.append(f"0 0 0 {x} {y} {s:.2f}")
        elif k < .87: s = 1.2; out += [f"1000 0 0 {x} {y} 0.10", "wait 1.10"]
        elif k < .92: s = 1.9; out += ["8000 0 0 0 0 0.10", "wait 0.80", "2000 0 0 0 0 0.10", "wait 0.90"]
        else: s = rng.uniform(.6, 1.6); out.append(f"wait {s:.2f}")
        t += s
    return out


def last_frame(path):
    with path.open("rb") as f:
        f.seek(0, 2); f.seek(max(0, f.tell() - 6000)); lines = f.read().decode("utf8", "replace").splitlines()
    for l in reversed(lines):
        if '"ev":"frame"' in l and l.endswith("}"): return json.loads(l)
    return None


def one(em, quest, kind, minutes):
    rng = random.Random(em); before = set((M.LAB / "records").glob("session-*.jsonl")); t0 = time.time(); note = "ok"
    try:
        M.start(); halt(); M.boot(quest); halt()
        M.cmd(["target", str(kind)]); time.sleep(2)
        R.send("god on", "front 900"); time.sleep(2)
        if em in LATE:  # it stands unspawned at the origin until its entrance is over (Fatalis: about 8 min)
            R.send("record on probe"); q = R.session(); t1 = time.time()
            while time.time() - t1 < 900:
                time.sleep(5); halt(); f = last_frame(q)
                if f and max(map(abs, f["pos"])) > 300: break
            else: return "never appeared"
            time.sleep(20); R.send("record off", "front 900"); time.sleep(2)
        if R.frozen(8): return "frozen"
        if em in PASSIVE:  # it ignores a hunter who has not hit it: draw, then overhead swings from right in front of it
            q = M.LAB / "free_pad.txt"
            q.write_text("\n".join(["8000 0 0 0 0 0.10", "wait 1.00"] + ["8000 0 0 0 32000 0.10", "wait 0.90"] * 4) + "\n")
            for near in (450, 350, 250, 350, 250, 450):
                halt(); R.send(f"front {near}", f"padfile {q}"); time.sleep(6.5)
        R.send("front 700", "record on free"); path = R.session(); end = time.time() + minutes * 60; still = 0; seen = None; far = 0
        p = M.LAB / "free_pad.txt"
        while time.time() < end:
            p.write_text("\n".join(pad(24, rng)) + "\n"); R.send(f"padfile {p}")
            for _ in range(4):
                time.sleep(6); halt(); f = last_frame(path)
                if not M.running(): return "game closed"
                if not f or f["t"] == seen:
                    still += 1
                    if still > 5: return "no frames any more"
                    continue
                still, seen = 0, f["t"]
                if f["hunter"]:
                    d = sum((a - b) ** 2 for a, b in zip(f["pos"][::2], f["hunter"][::2])) ** .5
                    far = far + 1 if d > 2500 else 0   # out of sight it roams and never fights (Great Jagras, 21:31)
                    if far >= 2: R.send("front 600"); far = 0
        R.send("record off", "padstop")
    except Halt as e: note = f"stopped: {e}"; raise
    except (RuntimeError, SystemExit) as e: note = f"failed: {e}"
    finally:
        if M.STATE.exists(): M.stop()
        new = set((M.LAB / "records").glob("session-*.jsonl")) - before
        (OUT / em).mkdir(parents=True, exist_ok=True)
        for s in new: shutil.move(str(s), OUT / em / s.name)
        print(f"{em}: {note}, {(time.time() - t0) / 60:.1f} min", flush=True)
    return note


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("ems", nargs="*"); a.add_argument("--minutes", type=float, default=9); a.add_argument("--any-time", action="store_true"); a = a.parse_args()
    log = json.loads((R.ROOT / "extracted/mhw/reflab/roster_log.json").read_text()); STOP.unlink(missing_ok=True)
    for em in a.ems or [r[2] for r in mhw_roster.ROSTER if r[2] != "em127"]:
        quest = QUEST.get(em) or log.get(em, {}).get("quest"); kind = mhw_roster.entry(em)["game_id"]
        try:
            while not a.any_time and idle() < 180: halt(); time.sleep(20)
            halt()
            if M.running(): raise Halt("Monster Hunter is already open")
            print(em, "quest", quest, "type", kind, time.strftime("%H:%M"), flush=True); r = one(em, quest, kind, a.minutes)
            if r != "ok": print(f"  {em}: {r}", flush=True)
        except Halt as e: print("HALT", e, flush=True); break
