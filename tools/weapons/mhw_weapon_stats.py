"""MHW weapon stats from the owner's MHW files (common/equip/<class>.wp_dat[_g] + kireaji.kire + text/steam/<class>_eng.gmd)
for the owner's tier-1 list (2026-11-30). -> data/weapons/mhw_weapon_stats.json

wp_dat (melee, 66-byte rows after a 10-byte header, count u32 at 6): id u32 @0, cost u32 @16, rarity @20, sharpness
(kire) id @21, handicraft @22, true raw u16 @23, name gmd index u16 @58 (checked: Buster Sword I = raw 80 = 384 shown
at the Great Sword's x4.8 bloat). wp_dat_g (bowguns / bow, 69-byte rows): true raw u16 @25, name index u16 @59 or the
first u16 field matching. kireaji.kire (18-byte rows): id u32, then the cumulative ends of red .. purple out of 400 at
full Handicraft; the weapon's own bar ends 50 earlier (Handicraft 5 = +50).

Damage model used by the DLL (src/lab/mhw_weapon.cpp MhwDamage, owner: "its damage scaled to how its damage is in
mhw"): MHW damage = true raw x motion value / 100 x sharpness x hitzone / 100, x data/mhw_hp_scale.json factor (the
same factor the MHW monsters' HP got), so every weapon takes as many hits as in MHW. The sharpness used is the
weapon's top colour with at least 30 points of bar (a thinner top colour is gone after a few hits); hitzone 50 is the
assumed average over a fight (weak points 60-80, armour 25-45).

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_stats.py
"""
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/weapons"))
FILES = ROOT / "extracted/mhw/files/common"
OUT = ROOT / "data/weapons/mhw_weapon_stats.json"

# owner's list (2026-11-30): class file, MHW weapon-type number (wpNN = hm/wp/wpNN), model folder, bloat, weapon
WEAPONS = [
    ("l_sword", 0, "two", 4.8, "Buster Sword I", "Great Sword"),
    ("sword", 1, "one", 1.4, "Hunter's Knife I", "Sword and Shield"),
    ("w_sword", 2, "sou", 1.4, "Matched Slicers I", "Dual Blades"),
    ("tachi", 3, "swo", 3.3, "Iron Katana I", "Long Sword"),
    ("hammer", 4, "ham", 5.2, "Iron Hammer I", "Hammer"),
    ("whistle", 5, "hue", 4.2, "Metal Bagpipe I", "Hunting Horn"),
    ("lance", 6, "lan", 2.3, "Iron Lance I", "Lance"),
    ("g_lance", 7, "gun", 2.3, "Iron Gunlance I", "Gunlance"),
    ("s_axe", 8, "saxe", 3.5, "Proto Iron Axe I", "Switch Axe"),
    ("c_axe", 9, "caxe", 3.6, "Proto Commission Axe I", "Charge Blade"),
    ("rod", 10, "rod", 3.1, "Iron Blade I", "Insect Glaive"),
    ("bow", 11, "bow", 1.2, "Iron Bow I", "Bow"),
    ("hbg", 12, "hbg", 1.5, "Iron Assault I", "Heavy Bowgun"),
    ("lbg", 13, "lbg", 1.3, "Chain Blitz I", "Light Bowgun"),
]
SHARP = ["red", "orange", "yellow", "green", "blue", "white", "purple"]
SHARP_MULT = [0.5, 0.75, 1.0, 1.05, 1.2, 1.32, 1.39]
HITZONE = 50


def gmd(path):
    import mhw_gs_hud
    return mhw_gs_hud.gmd(path)


def kire_table():
    d = (FILES / "equip/kireaji.kire").read_bytes()
    n = struct.unpack_from("<I", d, 6)[0]
    sz = (len(d) - 10) // n
    return {struct.unpack_from("<I", d, 10 + i * sz)[0]: list(struct.unpack_from("<7H", d, 10 + i * sz + 4)) for i in range(n)}


def entry(cls, name):
    keys, texts = gmd(FILES / f"text/steam/{cls}_eng.gmd")
    ni = texts.index(name)
    gun = cls in ("bow", "hbg", "lbg")
    d = (FILES / f"equip/{cls}.wp_dat{'_g' if gun else ''}").read_bytes()
    n = struct.unpack_from("<I", d, 6)[0]
    sz = (len(d) - 10) // n
    for i in range(n):
        e = d[10 + i * sz:10 + (i + 1) * sz]
        names = [struct.unpack_from("<H", e, o)[0] for o in ((59, 57) if gun else (58,))]
        if ni in names or (gun and struct.unpack_from("<H", e, 4)[0] == ni):
            return i, e, gun
    raise SystemExit(f"{name}: no {cls} row")


def main():
    kire = kire_table()
    out = {"comment": __doc__.strip().splitlines()[0], "hitzone": HITZONE, "weapons": {}}
    for cls, wp, folder, bloat, name, kind in WEAPONS:
        i, e, gun = entry(cls, name)
        rec = {"name": name, "class": kind, "file": cls, "wp": wp, "row": i, "id": struct.unpack_from("<I", e, 0)[0],
               "model": f"wp/{folder}/bs_{folder}001" if folder not in ("bow",) else f"wp/{folder}/{folder}001"}
        if gun:
            raw = struct.unpack_from("<H", e, 25)[0]
            rec.update(true_raw=raw, attack=round(raw * bloat), sharpness=None, sharpness_mult=1.0)
        else:
            kid, hc, raw = e[21], e[22], struct.unpack_from("<H", e, 23)[0]
            ends = kire[kid]
            cap = max(ends) - 50                      # the bar without Handicraft
            bar, prev = [], 0
            for col, end in zip(SHARP, ends):
                seg = max(0, min(end, cap) - prev)
                if seg > 0:
                    bar.append((col, seg))
                prev = max(prev, min(end, cap))
            top = next((c for c, s in reversed(bar) if s >= 30), bar[-1][0])
            rec.update(true_raw=raw, attack=round(raw * bloat), kire=kid, handicraft=hc, sharpness=dict(bar),
                       sharpness_used=top, sharpness_mult=SHARP_MULT[SHARP.index(top)])
        out["weapons"][kind] = rec
        print(f"{kind:17s} {name:24s} row {i:3d} raw {rec['true_raw']:4d} (shown {rec['attack']:4d}) "
              f"sharp {rec.get('sharpness')} -> x{rec['sharpness_mult']}  {rec['model']}")
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
