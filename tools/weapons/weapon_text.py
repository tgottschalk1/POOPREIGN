"""Text stage of tools/weapons/er_weapons.py: ELDEN RING's own English names / captions for the imported weapons.

Weapon name + info + caption by the ER weapon id -> the NR weapon id; skill name + caption by SwordArtsParam.textId.
ER keeps DLC text in item_dlc01/02 (FMGs *_dlc01 / *_dlc02); Nightreign's item_dlc01 has WeaponName / WeaponInfo /
WeaponCaption / ArtsName / ArtsCaption. Written to data/msg_extra/engus.json (source "er_weapons") on install and
applied to the native package's msg bundle by tools/poopreign/extra_msg.py.
"""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
DATA = ROOT / "data/msg_extra/engus.json"
ER_MSG = ["/msg/engus/item.msgbnd.dcx", "/msg/engus/item_dlc01.msgbnd.dcx", "/msg/engus/item_dlc02.msgbnd.dcx"]


def dump(path, fmg, ids):
    out = subprocess.run([str(TOOL), "msg-dump", str(path), fmg, "^(" + "|".join(map(str, ids)) + ")$"],
                         capture_output=True, text=True, cwd=ROOT, encoding="utf-8", errors="replace")
    rows = {}
    for line in out.stdout.splitlines():
        name, i, text = line.split("\t", 2)
        if text.strip():
            rows[(name.split("_dlc")[0], int(i))] = text.replace("\\n", "\n")
    return rows


def stage(work, weapons, src, report):
    found = {}
    for w in weapons:
        ids = [w["source"]] + ([w["_arts"]["textId"]] if w["_arts"] else [])
        for bank in ER_MSG:
            if src.has("ER", bank):
                found.update(dump(src.get("ER", bank), "^(Weapon|Arts)(Name|Info|Caption)", ids))
    out = {}
    for w in weapons:
        for fmg in ("WeaponName", "WeaponInfo", "WeaponCaption"):
            if (fmg, w["source"]) in found:
                out.setdefault(fmg, {})[str(w["id"])] = found[(fmg, w["source"])]
        if w["_arts"]:
            t = w["_arts"]["textId"]
            for fmg in ("ArtsName", "ArtsInfo", "ArtsCaption"):
                if (fmg, t) in found:
                    out.setdefault(fmg, {})[str(t)] = found[(fmg, t)]
    import weapon_mhw  # MHW Great Sword name / caption
    for fmg, rows in weapon_mhw.all_text().items():
        out.setdefault(fmg, {}).update(rows)
    staged = work / "msg_extra_er_weapons.json"
    staged.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    report["text"] = {fmg: sorted(rows) for fmg, rows in out.items()}
    names = [out.get("WeaponName", {}).get(str(w["id"]), "?") for w in weapons]
    print(f"text: {sum(len(v) for v in out.values())} entries ({', '.join(names)})")
    return staged


def install(staged):
    data = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {"sources": {}}
    data["comment"] = "Extra item text applied to the native package's msg bundle (tools/poopreign/extra_msg.py)."
    data["sources"]["er_weapons"] = json.loads(Path(staged).read_text(encoding="utf-8"))
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
