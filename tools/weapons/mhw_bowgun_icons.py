"""Bowgun menu icons from the owner's icon sheet -> extracted/mhw/weapons/bowgun_icons/menu.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_bowgun_icons.py"""
import json

import mhw_bowgun_data as data
import weapon_mhw

OUT = data.ROOT / "extracted/mhw/weapons/bowgun_icons"

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        for key in data.GUNS:
            p = OUT / f"mhw_{key}.json"
            p.write_text(json.dumps(data.build(key)), encoding="utf-8")
            weapon_mhw.use(p)
            print(key, weapon_mhw.icon_images(OUT)["id"])
    finally:
        weapon_mhw.use(weapon_mhw.GS_DATA)
