"""Clips used while alive (skills, transitions, spawn, idle, moves) that carry a Death State event: the engine kills the actor there.
    POOPREIGN_DST=<package> python tools/daybreak/check_death_clips.py"""
import json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; DST = Path(os.environ.get("POOPREIGN_DST", "C:/GameMashups/PoopreignDaybreak"))
def dead(model):
    out = subprocess.run([str(ROOT/"tools/NrTool/bin/out/NrTool.exe"), "tae-dump", str(DST/f"mod/chr/{model}.anibnd.dcx"), "NR"], capture_output=True, text=True, encoding="utf8", errors="replace").stdout
    cur, r = None, set()
    for l in out.splitlines():
        if l.startswith("anim"): cur = int(l.split()[1])
        elif cur is not None and "(Death State)" in l: r.add(cur)
    return r, bool(out)
bad = n = 0
for f in sorted((DST/"bosses/RiskOfRain2").glob("*/ror2.json")):
    j = json.loads(f.read_text(encoding="utf8")); b = json.loads((f.parent/"boss.json").read_text(encoding="utf8"))
    used = {}
    for k in ("idle", "spawn", "hurt"): used.setdefault(j.get(k), []).append(k)
    for t in j.get("transitions", []):
        for c in t["clips"]: used.setdefault(c, []).append(f"transition {t['below_hp']}")
    for name, s in (j["skills"].items() if isinstance(j["skills"], dict) else enumerate(j["skills"])):
        for st in s["steps"]:
            for k in ("clip", "move_clip"): used.setdefault(st.get(k), []).append(f"{name}/{st.get('state')}")
    d, ok = dead(b["spawn"]["model"]); n += 1
    if not ok: print("NO TAE", f.parent.name, b["spawn"]["model"]); bad += 1
    for c in sorted(set(used) & d, key=str): print(f.parent.name, b["spawn"]["model"], "clip", c, "kills it:", sorted(set(used[c]))); bad += 1
print(n, "RoR2 actors, problems:", bad); sys.exit(bool(bad))
