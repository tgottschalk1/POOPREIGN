"""Behaviour numbers of all think-mode monsters from BossControllerTests --mhw-sim (offline; the hunter circles at 4-24 m, 50 damage / s).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_sim_report.py <BossControllerTests.exe> <bosses dir> [seconds] [out.json]
"""
import collections
import json
from pathlib import Path
import re
import subprocess
import sys

exe, bosses, seconds = str(Path(sys.argv[1]).resolve()), Path(sys.argv[2]).resolve(), sys.argv[3] if len(sys.argv) > 3 else "300"
total, out = collections.Counter(), {}
for f in sorted((bosses / "MHW").glob("*/boss.json")):
    b = json.loads(f.read_text(encoding="utf8"))
    t = subprocess.run([exe, "--mhw-sim", str(bosses), b["id"], seconds], capture_output=True, text=True, encoding="utf8", errors="replace").stdout
    skips = collections.Counter(re.findall(r"mhw skips (\S+)", t))
    c = {"chains": len(re.findall(r"\[chain\]", t)), "moves": len(re.findall(r"\[(?:walk|run)\]", t)), "turns": len(re.findall(r"\[turn\]", t)),
         "waits": len(re.findall(r"\[wait\]", t)), "stalls": t.count("issued nothing playable"), "skips": sum(skips.values()),
         "runs_in": t.count("out of reach"), "flinch": len(re.findall(r"mhw flinch", t)), "topple": len(re.findall(r"mhw topple", t)),
         "breaks": t.count(" broken ("), "errors": t.count("think error"), "distinct": len(set(re.findall(r"-> (\S+) \[chain\]", t)))}
    out[b["id"]] = {**c, "top_skips": skips.most_common(4), "stall_at": collections.Counter(re.findall(r"nothing playable \((\S+)", t)).most_common(3)}
    total.update(c)
    print(b["id"][4:].ljust(14), " ".join(f"{k}={v}" for k, v in c.items()), dict(skips.most_common(4)), dict(out[b["id"]]["stall_at"]), flush=True)
print("TOTAL", dict(total))
if len(sys.argv) > 4:
    Path(sys.argv[4]).write_text(json.dumps(out, indent=1))
