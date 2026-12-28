"""Offline integrity and behavior checks against a merged four-definition raid registry."""
import math
import shutil
import subprocess
from pathlib import Path
import sys

from stage_base_raids import load, steps, FOLDERS, OUT, ROOT

sys.path.insert(0, str(ROOT / "tools/poopreign"))
import universal_pools


def check():
    work = OUT / "work/check"
    registry = work / "bosses"
    data = {}
    for key, folder in FOLDERS.items():
        rel = "bosses/RiskOfRain2/" + folder
        merged = work / rel
        merged.mkdir(parents=True, exist_ok=True)
        for fn in ("boss.json", "animations.json", "ror2.json", "vfx.json"):
            path = OUT / "root" / rel / fn
            shutil.copyfile(path if path.exists() else ROOT / rel / fn, merged / fn)
        w = "ror2fx/" + key + "/world.json"
        effects = load(OUT / "files" / w if (OUT / "files" / w).exists() else ROOT / "mod" / w)["effects"]
        cfg = data[key] = load(merged / "ror2.json")
        host = load(ROOT / "bosses/Minecraft/ImpactRoR2/animations.json")
        strikes = {a["name"].split()[-1] for a in host["animations"]}
        for d in cfg["drivers"]:
            assert not d["skill"] or cfg["skills"][d["skill"]]["cooldown"] > 0, d
        for sk in cfg["skills"].values():
            for s in sk["steps"]:
                for h in s["hits"]:
                    assert h["strike"] in strikes and 0 <= h["t"] < s["duration"], (key, s["state"], h)
                for e in s["vfx"] + s["hits"]:
                    for field in ("ghost", "fx", "impact", "hit_fx"):
                        assert not e.get(field) or e[field] in effects, (key, e.get(field))
        model = load(merged / "boss.json")["spawn"]["model"]
        aud = "audio/" + model
        if (OUT / "files" / aud).exists():
            for evs in load(OUT / "files" / aud / "audio.json")["clips"].values():
                for e in evs:
                    for f in e["files"]:
                        assert any((base / aud / f).is_file() for base in (ROOT / "mod", OUT / "files")), f
    a = data["voidraidcrab"]
    assert a["phase_health"] and a["drivers"][0]["first_phase"] == 2
    assert not {"extra0", "extra2"}.intersection(d["skill"] for d in a["drivers"])
    assert [s["hits"][0]["kind"] for s in a["skills"]["secondary"]["steps"][1:]] == ["hitscan"]*5
    t = load(registry / "RiskOfRain2/Voidling/vfx.json")["dummies"]["3042"]
    angles = [math.atan2(x-u, z-v) for (x,y,z),(u,_,v) in zip(t["400"]["p"], t["116"]["p"], strict=True)]
    assert abs(sum(math.remainder(b-a, 2*math.pi) for a,b in zip(angles, angles[1:])) - 4*math.pi) < .001
    assert max(h["radius"] for h in steps(a)["SpinBeamAttack"]["hits"]) < 2
    assert all(h["terrain_cover"] and h["dummy"] == 118 for h in steps(a)["VacuumAttack"]["hits"])
    b = data["brother"]
    assert len(b["skills"]["extra1"]["steps"]) == 3
    assert b["skills"]["special"]["stock"] == 1
    assert [h["t"] for h in steps(b)["UltChannelState"]["hits"]] == [0, 2, 4, 6]
    assert data["brotherhurt"]["steal_items"]
    f = steps(data["falsesonboss"])
    assert len(f["TaintedOffering"]["hits"]) == 9
    assert len(f["PrimeDevastator"]["hits"]) == 5
    assert all(h["dummy"] == 121 for h in f["LunarGazeLaserFire"]["hits"])
    assert all(h["strike"] == "StrikeRor2D174M3K10" for h in f["LunarGazeLaserFirePlus"]["hits"])
    exe = next(p for p in (ROOT / "build_hk/RelWithDebInfo/BossControllerTests.exe",
                           Path("C:/GameMashups/NightreignBossMashup/build_ror2/RelWithDebInfo/BossControllerTests.exe")) if p.exists())
    out = work / "eligibility.json"
    subprocess.run([exe, "--export-eligibility", registry, out], check=True)
    defs = universal_pools.definitions()
    for key, raid in load(OUT / "raids.json").items():
        defs[key]["status"] = raid["status"]
        assert raid["night"] == 2
    pool, excluded = universal_pools.build_pools(defs, load(out))
    pending = {"ror2.voidraidcrab", "ror2.brother", "ror2.falsesonboss"}
    pending -= {e["canonical_registry"] for e in pool if "night2" in e["pools"]}
    assert not pending, [e for e in excluded if e["registry"] in pending]
    print("Raid checks passed including staged loader, effects, audio, stock and Night 2 pool")


if __name__ == "__main__":
    check()
