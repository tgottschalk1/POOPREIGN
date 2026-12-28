"""Boss Lab animation test: play every animation of the spawned boss and check what the game reports.

    python tools/anim_cycle.py <boss folder> <label> [first index] [count]

Needs the game running with the boss spawned (tools/lab_session.sh). For each entry of <boss folder>/animations.json:
select it with End (next, select only) and play it with Insert, wait the clip's duration, take a screenshot, then read
logs/bosslab.log: the DLL logs every base-layer state change ("anim: <boss> now playing <id> (length ...)"), so an
animation passes when the game entered state <id> with the clip's length (a missing clip shows a different length).
Output: logs/anim_cycle_<label>.json + logs/anim_cycle_<label>_sheet.png (contact sheet).
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "bosslab.log"


def um(*args):
    for _ in range(3):
        if subprocess.run(["bash", "-lc", " ".join(["um", *(f"\"{a}\"" for a in args)])], capture_output=True).returncode == 0:
            return True
        time.sleep(1)
    return False


def key(vk):
    um("win", "drive", "--proc", "nightreign", "focus", "scanmode on", f"key {vk}")


def main(boss_dir, label, first=0, count=None):
    anims = json.load(open(Path(boss_dir) / "animations.json"))["animations"]
    count = len(anims) if count is None else int(count)
    shots, rows = [], []
    # the Lab starts at index 0 after a spawn; End moves to index 1, so step to `first` first
    pos = 0
    first = int(first)
    for i in range(first, min(first + count, len(anims))):
        a = anims[i]
        steps = (i - pos) % len(anims)
        log_mark = LOG.stat().st_size
        for _ in range(steps):
            key("0x23")  # End: select the next animation (does not play it)
            time.sleep(0.08)
        key("0x2D")      # Insert: play the selected animation
        pos = i
        time.sleep(min(max(a["duration"] * 0.5, 0.4), 3.0))
        shot = ROOT / "logs" / f"anim_{label}_{a['id']}.png"
        um("win", "shot", "--exe", "nightreign.exe", str(shot))
        time.sleep(max(a["duration"] * 0.5, 0.3) + 0.4)
        with open(LOG, "rb") as f:
            f.seek(log_mark)
            new = f.read().decode("utf-8", "replace")
        seen = [(int(m.group(1)), float(m.group(2))) for m in re.finditer(r"now playing (-?\d+) \(length ([-\d.na]+)s\)", new)
                if m.group(2) not in ("-nan", "nan")]
        hit = [s for s in seen if s[0] == a["id"]]
        # 1-frame poses report their own length (0.03 s) for one frame only - seeing the state is the proof
        ok = bool(hit) and (abs(hit[0][1] - a["duration"]) < 0.05 or a["duration"] < 0.1)
        rows.append({"index": i, "id": a["id"], "request": a.get("request", a["id"]), "name": a["name"], "duration": a["duration"],
                     "states_seen": seen[:6], "pass": ok})
        print(f"{i:2} {a['id']:5} req {a.get('request', a['id']):5} {'PASS' if ok else 'FAIL'}  {a['name'][:40]:40} seen {seen[:4]}")
        if shot.exists():
            shots.append((a, shot, ok))
        # clips with a Death State event really kill the boss (DS1 TAE jump table 12, honoured by Nightreign):
        # reset the fight (F4 = respawn) so the next clip has a live boss; the Lab's list restarts at index 0
        if a.get("category") == "death" or "death" in a["name"]:
            key("0x73")  # F4 reset fight; the Lab keeps the animation selection
            time.sleep(4)
    out = ROOT / "logs" / f"anim_cycle_{label}.json"
    json.dump(rows, open(out, "w"), indent=1)
    passed = sum(r["pass"] for r in rows)
    print(f"{passed}/{len(rows)} animations entered with the right clip length -> {out}")
    if shots:
        cols, w, h = 8, 240, 135
        sheet = Image.new("RGB", (cols * w, ((len(shots) + cols - 1) // cols) * (h + 14)), "black")
        d = ImageDraw.Draw(sheet)
        for k, (a, p, ok) in enumerate(shots):
            im = Image.open(p)
            im = im.crop((im.width * 0.2, 0, im.width * 0.8, im.height * 0.85)).resize((w, h))
            x, y = (k % cols) * w, (k // cols) * (h + 14)
            sheet.paste(im, (x, y))
            d.text((x + 2, y + h), f"{a['id']} {'ok' if ok else 'FAIL'} {a['name'][:24]}", fill=(120, 255, 120) if ok else (255, 90, 90))
        sheet.save(ROOT / "logs" / f"anim_cycle_{label}_sheet.png")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
