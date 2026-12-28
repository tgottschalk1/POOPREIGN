"""Entry point of the `weapons` stream: everything under extracted/daybreak/weapons/ except work/.

    tools/.venv/Scripts/python.exe tools/daybreak/weapons_stream.py [--skip-player]
"""
import json
import shutil
import sys

import weapons_player
import weapons_rows
from weapons_common import DB, MOD, OUT, ROOT, WORK, original
import weapon_mhw


def parts(models):
    out = OUT / "files/parts"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for m in models:
        for s in ("", "_l"):
            name = f"wp_a_{m:04d}{s}.partsbnd.dcx"
            if (DB / "parts" / name).exists():
                raise SystemExit(f"{name} exists in Daybreak")
            shutil.copy2(MOD / "parts" / name, out / name)
            n += 1
    print(f"ok   parts: {n} files, none in Daybreak")


def root_data():
    """data/weapons for the addon: our files unchanged, the ELDEN RING list emptied (Daybreak has those weapons)"""
    out = OUT / "root/data/weapons"
    out.mkdir(parents=True, exist_ok=True)
    (out / "er_weapons.json").write_text(json.dumps(
        {"comment": "Daybreak addon: the ELDEN RING weapon imports are dropped, Daybreak has its own.", "weapons": []}, indent=1) + "\n")


def weapons_check():
    """every MHW motion: staged TAE entry with the source's attack windows, judge -> behaviour row -> attack row, state"""
    regs = weapons_rows.Reg(MOD)
    keep = set(weapons_rows.kept())
    tae = {a["id"]: a for a in json.loads((WORK / "check_a00.json").read_text(encoding="utf-8-sig"))}
    states = {e["id"]: e for e in json.loads((WORK / "events.json").read_text())}
    bad, roles, hits = [], 0, 0
    for path in weapon_mhw.datafiles():
        weapon_mhw.use(path)
        c = weapon_mhw.config()
        for role, aid, _, _, loop, _ in weapon_mhw.roles():
            roles += 1
            t, s = tae.get(aid), states.get(aid)
            if not t or not s or s["loop"] != bool(loop):
                bad.append((path.name, role, aid, "entry / state"))
                continue
            got = sorted((round(e["start"], 3), round(e["end"], 3), int(e["params"]["Behavior Judge ID"])) for e in t["events"] if e["type"] == 1)
            want = sorted((round(a / 60, 3), round(b / 60, 3), weapon_mhw.judge_of(role)) for a, b in c["attacks"].get(role, []))
            if len(got) != len(want) or any(abs(x - y) > 0.002 for g, w in zip(got, want) for x, y in zip(g, w)):
                bad.append((path.name, role, aid, "attack windows", got[:3], want[:3]))
            for *_, judge in got:
                hits += 1
                beh = 100000000 + c["weapon"]["variation"] * 1000 + judge
                r = regs.row("BehaviorParam_PC", beh)
                if ("BehaviorParam_PC", beh) not in keep or not r or r["refType"] != 0 or ("AtkParam_Pc", r["refId"]) not in keep:
                    bad.append((path.name, role, beh, "row closure"))
        for ev, _ in weapon_mhw.switch_anims():
            if ev not in tae or ev not in states:
                bad.append((path.name, "switch_away", ev))
    weapon_mhw.use(weapon_mhw.GS_DATA)
    print("ok  " if not bad else "FAIL", f"weapons: {roles} motions, {hits} attack windows against the staged TAE, states and rows", bad[:8])
    return not bad


if __name__ == "__main__":
    ok = True
    if "--skip-player" not in sys.argv:
        ok = all(r[1] for r in weapons_player.verify(*weapons_player.build()))
    models, problems = weapons_rows.build()
    parts(models)
    root_data()
    ok = weapons_check() and ok and not problems
    print("ALL OK" if ok else "NOT OK")
    sys.exit(not ok)
