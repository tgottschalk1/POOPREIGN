"""Agent research helper: which field of a character names the player who hit it? (reward credit)
    test_credit.py hit <npc>     go to the nearest living <npc>, attack it, list where its memory holds the player's handle"""
import json, math, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import test_night as t
def census():
    t.cmd("poopreign census", 2); c = json.loads((t.T/"logs/poopreign_census.json").read_text())["chars"]; return next(x for x in c if x.get("main_player")), c
def drive(*a): subprocess.run(["bash", "-c", "cd C:/GameMashups/PoopreignTest && source tools/game_window.sh && um win drive --proc nightreign focus 'scanmode on' "+" ".join(f"'{x}'" for x in a)], capture_output=True)
def handles(chr_, me, n=1024):
    d = t.dump(chr_, n); low = me & 0xffffffff; high = me >> 32
    return [hex(o) for o in d if d[o] == low and d.get(o+4) == high]
if __name__ == "__main__":
    me, chars = census(); npc = int(sys.argv[2]); h = t.dump(int(me["chr"], 16)+8, 2); mine = h[0] | h[4] << 32; print("player handle", hex(mine))
    e = min((c for c in chars if c["npc"] == npc and c["hp"] > 0), key=lambda c: math.dist(c["pos"], me["pos"])); at = int(e["chr"], 16)
    print("target", e["npc"], e["hp"], e["pos"], "before:", handles(at, mine))
    p = e["pos"]; t.cmd(f"tp {p[0]+1.6:.1f} {p[1]+.6:.1f} {p[2]:.1f}", 1.5); drive("hold 0x51 120")
    for k in range(3):
        drive("click 960 540"); time.sleep(.7); d = census()[1]; now = next((c for c in d if c["chr"] == e["chr"]), None); print("hp", now and now["hp"], handles(at, mine))
        if now and now["hp"] < e["hp"]: break
