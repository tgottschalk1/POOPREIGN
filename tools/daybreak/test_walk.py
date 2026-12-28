"""Agent test helper: turn the camera to a bearing (degrees, 0 = +Z, 90 = +X) and walk. Test copy only.
    test_walk.py <bearing> [walk ms] | test_walk.py where"""
import math, re, subprocess, sys, time
from pathlib import Path
T = Path("C:/GameMashups/PoopreignTest"); LOG = T/"logs/bosslab.log"
def look():
    n = LOG.stat().st_size; (T/"logs/lab_cmd.txt").write_text("ground\n")
    for _ in range(30):
        time.sleep(.15)
        with LOG.open("rb") as f: f.seek(n); s = f.read().decode("utf8", "replace")
        if m := re.search(r"player \(([-\d., ]+)\) camera \([^)]*\) forward \(([-\d., ]+)\)", s):
            p = [float(v) for v in m[1].split(",")]; f = [float(v) for v in m[2].split(",")]
            return p, math.degrees(math.atan2(f[0], f[2])) % 360
    raise SystemExit("no answer")
def drive(*c): subprocess.run(["bash", "-c", 'cd C:/GameMashups/PoopreignTest; source tools/game_window.sh; um win drive --proc nightreign focus "scanmode on" ' + " ".join(f"'{x}'" for x in c)], capture_output=True)
def face(want):
    scale = -20.0   # mouse counts per degree; corrected from what the turn did
    for _ in range(8):
        p, yaw = look(); d = (want-yaw+180) % 360-180
        if abs(d) < 4: break
        drive(f"rel {int(max(-1500, min(1500, d*scale)))} 0"); time.sleep(.5)
        _, now = look(); got = (now-yaw+180) % 360-180
        if abs(got) > 2: scale = max(-60, min(60, max(-1500, min(1500, d*scale))/got))
    return look()
if __name__ == "__main__":
    if sys.argv[1] == "where": print(look())
    else:
        print("facing", face(float(sys.argv[1])), end=" ")
        if len(sys.argv) > 2: drive(f"hold 0x57 {sys.argv[2]}"); print("now", look()[0], end="")
        print()
