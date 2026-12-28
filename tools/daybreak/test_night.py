"""Agent test helper: from anywhere in a running Limveld expedition to the centre of a night circle, then skip to night.
    test_night.py 1|2 [--no-skip]     Prints when the boss is up is the caller's job (logs/bosslab.log)."""
import re, struct, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import test_where
T = test_where.T; LOG = T/"logs/bosslab.log"
def cmd(c, wait=1.3):
    n = LOG.stat().st_size; (T/"logs/lab_cmd.txt").write_text(c+"\n"); time.sleep(wait)
    with LOG.open("rb") as f: f.seek(n); return f.read().decode("utf8", "replace")
def dump(at, count):
    d = {}
    for l in cmd(f"memdumpabs {at:x} {count}").splitlines():
        if "memdumpabs" in l and "command file" not in l:
            for a, b in re.findall(r" ([0-9A-F]+):([0-9A-F]+)", l.split("memdumpabs", 1)[1]): d[int(a, 16)] = int(b, 16)
    return d
def circle(night):
    """WorldPlayAreaManagerImp: +0x78 / +0xD8 = the second circle of day 1 / 2: tile, local x, y, z, radius."""
    pid = (T/"logs/agent_session.txt").read_text().split()[0]
    base = int(subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).MainModule.BaseAddress.ToInt64()"], capture_output=True, text=True).stdout)
    p = dump(base+0x3C13158, 2); a = dump(p[0] | p[4] << 32, 64); o = 0x78 if night == 1 else 0xD8; f = lambda v: struct.unpack("<f", struct.pack("<I", v))[0]
    tile = a[o]; return ((tile >> 8 & 255)*256+f(a[o+4]), (tile >> 16 & 255)*256+f(a[o+12]))
def here():
    cmd("poopreign census", 2); return test_where.where([f"{x}_{z}" for x in range(41, 47) for z in range(35, 42)])[0]
if __name__ == "__main__":
    cmd("test"); (x, z), votes = here(); tx, tz = circle(int(sys.argv[1])); print("at", (x, z), votes, "votes; target", (round(tx), round(tz)))
    n = max(1, int(((tx-x)**2+(tz-z)**2)**.5//190)+1)
    for k in range(n): cmd(f"tprel {(tx-x)/n:.1f} 100 {(tz-z)/n:.1f}", 3)
    time.sleep(1.5); print("now", here())
    if "--no-skip" not in sys.argv: cmd("poopreign skipnight"); print("skipping to night")
