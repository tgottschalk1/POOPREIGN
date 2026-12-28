"""Boss Lab stress test (Milestone 4 step 8): run after tools/lab_session.sh <idx> has spawned the boss.

    python tools/stress_test.py <label> [boss index] [other boss index]

Phases (keys go to the game only; results come from logs/bosslab.log):
  spawn/despawn x5, reset fight x3, switch to the other boss and back (x2), reload data (F12) + spawn,
  loop test (walk forward with Loop on for 8 s), rapid animation switching (12 plays in 3 s),
  player attacks (walk to the boss, 8 light attacks) for natural hit reactions, kill -> natural death.
Output: logs/stress_<label>.json with per-phase pass/fail and the evidence lines.
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "bosslab.log"
VK = {"F2": "0x71", "F3": "0x72", "F4": "0x73", "F6": "0x75", "F12": "0x7B", "PGUP": "0x21", "PGDN": "0x22",
      "END": "0x23", "HOME": "0x24", "INS": "0x2D", "DEL": "0x2E"}


def drive(*cmds):
    line = " ".join(["um", "win", "drive", "--proc", "nightreign", '"focus"', '"scanmode on"', *(f'"{c}"' for c in cmds)])
    for _ in range(3):
        if subprocess.run(["bash", "-lc", line], capture_output=True).returncode == 0:
            return
        time.sleep(1)


def key(name, wait=0.3):
    drive(f"key {VK[name]}")
    time.sleep(wait)


def mark():
    return LOG.stat().st_size


def since(m):
    with open(LOG, "rb") as f:
        f.seek(m)
        return f.read().decode("utf-8", "replace")


def main(label, boss=0, other=2):
    boss, other = int(boss), int(other)
    res = []

    def phase(name, ok, evidence):
        res.append({"phase": name, "pass": bool(ok), "evidence": evidence[-12:]})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({len(evidence)} evidence lines)")

    def lines(text, pat):
        return [l[24:200] for l in text.splitlines() if re.search(pat, l)]

    m = mark()
    for _ in range(5):
        key("F2", 3.0)
        key("F3", 2.0)
    t = since(m)
    phase("spawn/despawn x5", len(re.findall(r"spawned: NpcParam", t)) == 5 and "did not spawn" not in t,
          lines(t, r"spawned|despawned|did not spawn"))

    m = mark()
    key("F2", 3.0)
    for _ in range(3):
        key("F4", 4.0)
    t = since(m)
    phase("reset fight x3", len(re.findall(r"spawned: NpcParam", t)) == 4, lines(t, r"spawned|player reset|did not spawn"))

    m = mark()
    for _ in range(2):
        for _ in range(abs(other - boss)):
            key("PGDN" if other > boss else "PGUP", 0.4)
        key("F2", 5.0)
        for _ in range(abs(other - boss)):
            key("PGUP" if other > boss else "PGDN", 0.4)
        key("F2", 5.0)
    t = since(m)
    names = re.findall(r"lab: (.+?) spawned: NpcParam", t)
    phase("switch boss <-> other x2", len(names) == 4 and len(set(names)) == 2, lines(t, r"spawned|did not spawn"))

    m = mark()
    key("F12", 1.0)
    key("F2", 4.0)
    t = since(m)
    phase("reload data + spawn", "reloaded:" in t and "spawned: NpcParam" in t, lines(t, r"reloaded|spawned"))

    # loop: select walk forward (index 1) - after the reload the selection is index 0
    m = mark()
    key("END", 0.3)
    key("DEL", 0.3)
    key("INS", 8.0)
    key("DEL", 0.5)
    t = since(m)
    restarts = len(re.findall(r"loop restart #\d+ of 200", t))
    phase("loop walk 8 s (restarts)", restarts >= 3, lines(t, r"now playing 200|loop"))

    m = mark()
    for i in range(12):
        key("END" if i % 2 else "HOME", 0.05)
        key("INS", 0.2)
    time.sleep(2)
    t = since(m)
    plays = len(re.findall(r"anim play", t))
    alive = subprocess.run(["bash", "-lc", "um win ps"], capture_output=True, text=True).stdout.lower().count("nightreign") > 0
    phase("rapid switching (12 plays)", plays == 12 and alive, lines(t, r"anim play|now playing")[-12:])

    # natural hit reactions: walk towards the boss (W), then light attacks (left click)
    m = mark()
    key("F4", 4.0)
    drive("hold 0x57 2600")
    for _ in range(8):
        drive("click 960 540")
        time.sleep(0.9)
    time.sleep(2)
    t = since(m)
    hits = lines(t, r"Taurus Demon took|now playing (2000|1750) ")
    phase("player hits register (natural)", any("took" in l for l in hits), hits)

    m = mark()
    key("F6", 7.0)
    t = since(m)
    phase("kill -> natural death clip", re.search(r"now playing 2200 \(length 5\.50s\)", t) is not None, lines(t, r"DEFEATED|now playing"))

    out = ROOT / "logs" / f"stress_{label}.json"
    json.dump(res, open(out, "w"), indent=1)
    print(f"{sum(r['pass'] for r in res)}/{len(res)} phases passed -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
