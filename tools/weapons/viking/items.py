"""The five weapons' own item data and inventory pictures, read from the owner's Valheim install -> extracted/viking/items.json, icons/<key>.png

    tools/.venv/Scripts/python.exe tools/weapons/viking/items.py"""
import json
import models as M
import vh_items as vi
import vh_unity as vu


def main():
    path = {k: f"Assets/GameElements/Items/weapons/{p}.prefab" for k, (p, _) in M.WEAPONS.items()}
    env = vu.load_for(*path.values()); dest = M.ROOT/"extracted/viking/icons"; dest.mkdir(parents=True, exist_ok=True); out = {}
    for key, p in path.items():
        go = vu.prefab(env, p); idr = vu.script_reader(go, "ItemDrop"); sh = idr.read_typetree()["m_itemData"]["m_shared"]
        pick = lambda a: {k[2:]: a.get(k) for k in ("m_attackAnimation", "m_attackType", "m_attackStamina", "m_damageMultiplier", "m_forceMultiplier", "m_staggerMultiplier", "m_attackRange", "m_attackChainLevels", "m_drawDurationMin")}
        out[key] = dict(damages={k: v for k, v in sh["m_damages"].items() if v}, attack=pick(sh["m_attack"]), secondary=pick(sh["m_secondaryAttack"]))
        ptr = sh["m_icons"][0]; af = idr.assets_file
        if ptr["m_FileID"]:
            ext = af.externals[ptr["m_FileID"]-1].path.rsplit("/", 1)[-1]; af = next(f for n, f in af.environment.cabs.items() if n.lower() == ext.lower())
        img = af.objects[ptr["m_PathID"]].read().image.convert("RGBA"); img.save(dest/f"{key}.png"); print(key, img.size, json.dumps(out[key]))
    (M.ROOT/"extracted/viking/items.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__": main()
