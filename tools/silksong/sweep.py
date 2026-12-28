"""Quick headless sweep: hero beside each boss's main health owner, list warnings."""
import json, re, subprocess, sys
from sources import ROOT
SIM = str(ROOT / "build/RelWithDebInfo/HkSim.exe")
roster = json.loads((ROOT / "data/silksong_roster.json").read_text(encoding="utf-8"))["bosses"]
keys = sys.argv[1:] or [b["key"] for b in roster]
for b in roster:
    if b["key"] not in keys: continue
    path = ROOT / "extracted/silksong" / b["key"] / "world/world.json"
    w = json.loads(path.read_text(encoding="utf-8"))
    hms = [(c["data"].get("hp", 0), o["name"]) for o in w["objects"].values() if not o["prefab"]
           for c in o["components"] if c["type"] == "HealthManager"]
    hms.sort(reverse=True)
    fight = b.get("fight", {})
    args = [SIM, str(path), "--seconds", "40", "--hit-every", "1", "--damage", "13"]
    if "hero" in fight: args += ["--hero", *map(str, fight["hero"])]
    for k, v in fight.get("player_data", {}).items(): args += ["--pd", f"{k}={'true' if v is True else v}"]
    name = hms[0][1] if hms else None
    if name: args += ["--watch", name, "--watch-every", "100"]
    out = subprocess.run(args, capture_output=True, text=True, timeout=600).stdout
    warns = re.findall(r"^  (unsupported action \S+|.*)$", out.split("=== warnings")[1], re.M)[1:] if "=== warnings" in out else []
    acts = sorted({m for m in re.findall(r"unsupported action (\S+)", out)})
    bosses = out.split("=== bosses")[1].split("===")[0].strip().splitlines()[:4] if "=== bosses" in out else []
    print(f"## {b['key']}: top HMs {hms[:3]}")
    print("   bosses:", " | ".join(x.strip() for x in bosses))
    print(f"   warnings {len(warns)}; unsupported {len(acts)}: {' '.join(acts)}")
    other = [x for x in warns if "unsupported action" not in x]
    if other: print("   other:", other[:5])
