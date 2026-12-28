"""Read-only audit. Run from project root after Hd2Sim, redirect output to Markdown."""
import json
import re
from pathlib import Path

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def simulation(name):
    raw = Path("build_f24_hd2", name + ".txt").read_bytes()
    s = raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else "utf8")
    rows = re.findall(r"^(hd2\.\S+).*?flicker (\d+) +bursts +(\d+) \( *(\d+) on", s, re.M)
    assert len(rows) == 35 and all(f == "0" for _, f, _, _ in rows)
    return {k: f"{b}/{m}" for k, _, b, m in rows}

def pair(v):
    return "-".join(f"{x:g}" for x in v)

def main():
    before, after = simulation("before"), simulation("after")
    roster = read("data/hd2_roster.json")["units"]
    print("Base Gunship shown separately from staged transports. Each sim column shows total/moving fire clip entries over 300 seconds. Controller RNG varies. "
          "Band and step show old to new metres. Step is the configured random reposition distance, "
          "separate from mandatory closing and squad separation. Speed compares source combat to WalkF clip, "
          "not achieved travel. Gun shows RPM/magazine then configured burst/pause seconds. "
          "Projectile shows source speed and gravity multiplier then latest built primary bullet speed, gravity and radius. "
          "Dashes indicate absent records or secondary-only weapons. Carrier uses separate flight logic.\n")
    print("|Unit|Band|Step (was 3-6)|Speed|Gun|Projectile|Before|After|")
    print("|---|" + "---|" * 7)
    for p in sorted(Path("bosses/Helldivers2").glob("*/hd2.json")):
        d = read(p)
        key = d["unit"]
        overlay = Path("extracted/daybreak/invasions/root") / p
        if overlay.exists() and key != "gunship":
            d = read(overlay)
        uid = read(p.with_name("boss.json"))["id"]
        src = read(Path("extracted/hd2", key, "hd2_gameplay.json"))
        combat = src["ai"]["combat"]
        assert d["source_ai"]["combat"] == combat
        a, w = d["ai"], d["weapon"]
        old = pair([a["engage_min"], a["engage_max"]])
        band = pair(combat["engage"][:2])
        band = "carrier" if "carrier" in d else old if old == band else old + " → " + band
        step = pair(combat["reposition"]["distance"])
        speed = f"{combat['speed']:g}/{d['speeds'].get('WalkF', 0):g}"
        gun = projectile = "-"
        if w.get("magazine"):
            matches = [x for x in src["weapons"] if x.get("projectile") and
                       x.get("rpm", w["rpm"]) == w["rpm"] and
                       all(w[k] == x["projectile"][k] for k in ("speed", "gravity"))]
            assert matches and w["aim_time"] == combat["aim_time"], key
            gun = f"{w['rpm']:g}/{w['magazine']} {w['burst']}/{w['burst_delay']:g}"
            if matches[0]["magazine"] != w["magazine"]:
                gun += f" (source mag {matches[0]['magazine']})"
            if "rpm" not in matches[0]:
                gun += " (estimated rate)"
            dst = roster[key]["dst"]
            specs = sorted(Path("extracted/hd2/build").glob(dst + "-*/spec.json"))
            projectile = f"{w['speed']:g}/{w['gravity']:g}"
            if specs:
                for row in read(specs[-1])["rows"]:
                    if row["param"] == "Bullet" and row["id"] % 10000 == 20:
                        b = row["set"]
                        projectile += f" → {b['initVellocity']:g}/{b['gravityInRange']:g}/{b['hitRadius']:g}"
                        break
        print(f"|{key}|{band}|{step}|{speed}|{gun}|{projectile}|{before[uid]}|{after[uid]}|")

if __name__ == "__main__":
    main()
