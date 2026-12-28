"""List Nightreign Bullet rows usable as visual donors for DS1 projectiles (read-only).

    tools/.venv/Scripts/python.exe tools/ds1/native_bullet_donors.py [name filter ...]

A donor's flight effect (sfxId_Bullet) must live in the always-loaded sfxbnd_commoneffects bank, or its visual does
not appear on an imported character (docs/DS1_NATIVE_PROJECTILES.md). Reads extracted/nightreign/params/Bullet.json
and the unpacked commoneffects binder (extracted/critical_vfx_assets/sfxbnd_commoneffects.ffxbnd.dcx.unpacked).
Prints id, row name, flight / hit sfx, speed, life, radius for rows whose flight sfx is resident, filtered by name.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(filters):
    unpacked = ROOT / "extracted/critical_vfx_assets/sfxbnd_commoneffects.ffxbnd.dcx.unpacked"
    resident = {int(m.group(1)) for p in unpacked.rglob("*.fxr") if (m := re.search(r"f0*(\d+)\.fxr$", p.name))}
    rows = json.loads((ROOT / "extracted/nightreign/params/Bullet.json").read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("rows", rows)
    names = {}
    for game in ("NR", "ER"):  # Smithbox community row names (NR first; ER names fill shared ids)
        path = ROOT / "tools/smithbox/Assets/PARAM" / game / "Param Row Names/English/Bullet.json"
        if path.exists():
            for e in json.loads(path.read_text(encoding="utf-8"))["Entries"]:
                if e.get("Entries") and e["Entries"][0] and e["ID"] not in names:
                    names[e["ID"]] = e["Entries"][0]
    out = []
    for r in rows:
        f = r.get("fields", r)
        sfx = int(f.get("sfxId_Bullet", -1) or -1)
        if sfx <= 0 or sfx not in resident:
            continue
        name = (r.get("name") or "").strip() or names.get(r["id"], "")
        if filters and not any(x.lower() in name.lower() for x in filters):
            continue
        out.append((r["id"], name, sfx, f.get("sfxId_Hit"), f.get("initVellocity"), f.get("life"), f.get("hitRadius")))
    for row in out:
        print("{} | {} | sfx {} hit {} | v {} life {} r {}".format(*row))
    print(f"{len(out)} rows with resident flight sfx ({len(resident)} resident effects)")


if __name__ == "__main__":
    main(sys.argv[1:])
