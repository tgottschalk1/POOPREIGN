"""Overlay corrected Automaton weapons after invasion_stream.py, before the lead merges.
Only writes staged data under extracted/. Retain the base build NPC edits and the existing sound bank.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/eldenring")]
import binder_layout
import death_mist

STREAM = ROOT / "extracted/streams/invasions"
# Its gun did nothing before 2026-12-24: at full damage the first raids of a run hit 32 % harder (limit 25 %).
DAMAGE = {"shotgun_trooper": 0.7}
UNITS = ("shotgun_trooper", "pyro_trooper", "hulk_scorcher", "jet_hulk_scorcher", "hulk_firebomber")


def read(p):
    return p.read_text(encoding="utf8")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1) + "\n", encoding="utf8")


def stage(unit, temp, rows):
    cfg = json.loads(read(ROOT / "data/hd2_roster.json"))["units"][unit]
    model = cfg["dst"]
    work = sorted((ROOT / "extracted/hd2/build").glob(model + "-*"))[-1]
    d = json.loads(read(work / "definition.json"))
    ctl = d["controller"]
    gun = ctl["weapon"]
    assert ctl["unit"] == unit and gun["native"] and gun["magazine"] > 0 and "FireAim" in ctl["clips"]
    gun["range_m"] = gun["speed"] * gun["lifetime"] if unit == "shotgun_trooper" else 7.0
    if unit == "shotgun_trooper":
        assert gun["pellets"] == 6 and "rockets" not in ctl
    if unit == "hulk_firebomber":
        assert ctl["rockets"]["bands"]
    folder = Path("bosses/Helldivers2") / cfg["folder"]
    old = json.loads(read(ROOT / folder / "hd2.json"))
    if "sounds" in old:
        ctl["sounds"] = old["sounds"]
    dest = temp / "root" / folder
    write(dest / "hd2.json", ctl)
    write(dest / "animations.json", {"animations": d["animations"]})
    write(dest / "boss.json", d["boss"])
    for sub, pattern in (("package/chr", model+"*"), ("sfx", "sfxbnd_"+model+"*")):
        src = list((work / sub).glob(pattern))
        assert src, (work, pattern)
        for f in src:
            out = temp / "files" / f.parent.name / f.name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, out)
    # Keep original scaled rows when unchanged. Never replace NPC, think, HP or rewards.
    def index(spec):
        return {(r["param"], r["id"]): r for r in json.loads(read(spec))["rows"]}
    base = index(ROOT / "extracted/sekiro/roster_specs" / (model + ".json"))
    for k, row in index(work / "spec.json").items():
        if k[0] == "Bullet" and k[1] % 10000 == 20 and unit == "shotgun_trooper":
            row["set"].update(life=gun["lifetime"], dist=gun["range_m"])
        if k[0] == "AtkParam_Npc" and k[1] % 10000 == 20 and unit in DAMAGE:
            for f in ("atkPhys", "atkMag", "atkFire", "atkThun"):
                if row["set"].get(f):
                    row["set"][f] = max(1, round(row["set"][f] * DAMAGE[unit]))
        if k[0] in ("Bullet", "BehaviorParam", "AtkParam_Npc") and row != base.get(k):
            rows[k] = dict(row, **{"from": "ours"})
    print(work.name, gun["rpm"], gun["burst"], gun["pellets"], flush=True)
    return model, ctl["clips"]


def main():
    with tempfile.TemporaryDirectory(dir=ROOT / "extracted/streams") as tmp:
        temp = Path(tmp)
        rows = {}
        units = dict(stage(u, temp, rows) for u in UNITS)
        death_mist.CHR = temp / "files/chr"
        death_mist.ROOT = temp / "root"
        (death_mist.ROOT / "extracted").mkdir()
        sys.argv = ["death_mist.py", "--only", ",".join(units)]
        death_mist.main()
        report = json.loads(read(death_mist.ROOT / "extracted/death_mist_report.json"))
        for f in death_mist.CHR.iterdir():
            raw, moved = binder_layout.repair_bytes(f.read_bytes())
            if moved:
                f.write_bytes(raw)
            binder_layout.require_alignment(raw)
        for model, clips in units.items():
            assert "tae" in report[model], report[model]
            tae = death_mist.tae_entries(model)
            assert tae and all(not tae.get(i, [False])[0] for n, i in clips.items() if "Death" not in n)
        path = STREAM / "rows.json"
        data = json.loads(read(path))
        data["rows"] = [r for r in data["rows"] if (r["param"], r["id"]) not in rows] + list(rows.values())
        for sub in ("files", "root/bosses"):
            shutil.copytree(temp / sub, STREAM / sub, dirs_exist_ok=True)
        write(path, data)
        print(len(rows), "weapon rows staged")


if __name__ == "__main__":
    main()
