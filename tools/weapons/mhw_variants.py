"""More MONSTER HUNTER: WORLD weapons on the finished MHW movesets (docs/MHW_WEAPONS.md "Variants").

A variant is a real MHW weapon with its own complete model (wp/<folder>/<folder>NNN), name and stats. It plays its
class's moveset, so it needs a model, a weapon row, a text entry and an award: no animation / behavior rebuild.

    mhw_variants.py models [key...]    # extract + convert -> extracted/mhw/weapons/wp_a_<model>[_l].partsbnd.dcx
    mhw_variants.py stage              # data/weapons/variants.json + regulation spec + text (nothing in mod/)
    mhw_variants.py install            # parts -> mod/parts; then: tools/lab/install_lab_warps.py --install and
                                       # bash tools/ror2/reinstall_regulation.sh. Game closed.

Damage: MHW's Master Rank attack is over 4x that of the starting weapons, but the monsters' HP here is scaled to the
starting ones, so a variant deals its class weapon's damage x (1 + 0.6 * (rarity - 1) / 11): rarity 12 = x1.6. The
real MHW attack is shown in the caption.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
DATA = ROOT / "data/weapons/variants.json"
SPEC = ROOT / "extracted/sekiro/roster_specs/cMhwVariants.json"
FILES = ROOT / "extracted/mhw/files"
# base key: (class file, model folder, left piece prefix or None, [(short key, model number, weapon name in MHW)])
PICKS = {
    "sns": ("sword", "one", "sld", [("fatalis", 34, "True Fatalis Sword"), ("teostra", 1, "Teostra's Emblem")]),
    "db": ("w_sword", "sou_r", "sou",  # MHW: sou_r is the right blade, sou the left one (Zireael: sword / dagger)
           [("fatalis", 32, "Fatalis Dual Skies"), ("zireael", 29, "Zireael+")]),
    "ls": ("tachi", "swo", None, [("fatalis", 34, "Fatalis Zaggespanon"), ("rathalos", 3, 'Wyvern Blade "Blood"')]),
    "hammer": ("hammer", "ham", None, [("fatalis", 33, "Fatalis Demolisher"), ("nergigante", 11, "Ruinous Obliteration")]),
    "hh": ("whistle", "hue", None, [("fatalis", 29, "Fatalis Menace Wailer"), ("nergigante", 11, "Ruinous Desolation")]),
    "lance": ("lance", "lan", "sld", [("fatalis", 30, "True Fatalis Lance"), ("rathalos", 1, "Red Tail")]),
    "gl": ("g_lance", "gun", "sld", [("fatalis", 30, "True Fatalis Gunlance"), ("rathalos", 2, "Red Rook")]),
    "sa": ("s_axe", "saxe", None, [("fatalis", 25, "True Fatalis End"), ("hades", 7, "Axe of Hades")]),
    "cb": ("c_axe", "caxe", "sld", [("fatalis", 31, "True Fatalis Charger"), ("dante", 9, "Dante's Devil Sword+")]),
    "ig": ("rod", "rod", None, [("fatalis", 29, "True Fatalis Dyaus"), ("rathalos", 26, "Azure Flightmaster")]),
}


def entries():
    import mhw_weapon_stats as st
    out = []
    for base, (cls, folder, left, picks) in PICKS.items():
        doc = json.loads((ROOT / f"data/weapons/mhw_{base}.json").read_text(encoding="utf-8"))["weapon"]
        wp, bloat = next((w[1], w[3]) for w in st.WEAPONS if w[0] == cls)
        for k, (short, number, name) in enumerate(picks, 1):
            _, e, _ = st.entry(cls, name)
            main = struct.unpack_from("<I6h", e, 0)[2]
            if main != number:
                raise SystemExit(f"{name}: MHW model {main}, expected {number}")
            rarity, raw = e[20] + 1, struct.unpack_from("<H", e, 23)[0]
            root = folder.split("_")[0]
            stem = f"wp/{root}/{root}{number:03d}/mod/"
            out.append({
                "key": f"mhw_{base}_{short}", "base": f"mhw_{base}", "name": name, "class": doc["class"],
                "id": 92000000 + wp * 10000 + k * 200000, "model": 9100 + wp + 20 * k,
                "trigger": 66990600 + wp + 20 * k, "award_event": 9990600 + wp + 20 * k,
                "damage": round(1 + 0.6 * (rarity - 1) / 11, 3), "mhw": {"rarity": rarity, "true_raw": raw, "attack": round(raw * bloat)},
                "source": f"{stem}{folder}{number:03d}", **({"left": f"{stem}{left}{number:03d}"} if left else {}),
                **({"paired_style": doc["paired_style"]} if doc.get("paired_style") else {}),
            })
    return out


def models(keys):
    import mhw_chunk
    import mhw_mod3
    todo = [v for v in entries() if not keys or v["key"] in keys]
    mhw_chunk.extract([f"^{v['source'].rsplit('/', 2)[0]}/" for v in todo])

    def one(v):
        tip = max(float(m.positions[:, 2].max()) for m in mhw_mod3.read(FILES / f"{v['source']}.mod3")[3])
        cmd = [sys.executable, str(ROOT / "tools/weapons/mhw_weapon_model.py"), v["source"], str(v["model"]), "--grip", "0",
               "--scale", "1.14", "--capsule", f"{tip:.0f}"] + (["--left", v["left"]] if v.get("left") else [])
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
        return v["key"], tip, r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1:]
    with ThreadPoolExecutor(4) as pool:
        for key, tip, code, tail in pool.map(one, todo):
            print("ok  " if code == 0 else "FAIL", key, f"tip {tip:.0f} cm", tail if code else "", flush=True)


def stage():
    import weapon_params
    native = weapon_params.Native()
    rows, vs = [], entries()
    for v in vs:
        doc = json.loads((ROOT / f"data/weapons/{v['base']}.json").read_text(encoding="utf-8"))["weapon"]
        rows += [{"param": "EquipParamWeapon", "id": v["id"], "copy_from": doc["template"], "name": f"MHW import {v['name']}",
                  "set": {"equipModelId": v["model"], "iconId": doc["icon"]["id"], "absorpParamId": doc["absorp"]["id"],
                          "behaviorVariationId": doc["variation"], "rarity": 3, "swordArtsTableId": -1, "enableSparringGrounds": 1,
                          "sparringGroundsEventFlagId": 0, "heroID": 0, "heroMovesetOverrideID": 0, "heroBehaviorVariationID": -1,
                          "attachEffectId": -1, **({"isDualBlade": 1} if v.get("paired_style") else {})}},
                 {"param": "ItemLotParam_map", "id": v["id"], "copy_from": 0, "name": f"Boss Lab: {v['name']}",
                  "set": {"lotItemId01": v["id"], "lotItemCategory01": 2, "lotItemBasePoint01": 1000, "lotItemNum01": 1, "getItemFlagId01": 0}},
                 {"param": "SpEffectParam", "id": v["trigger"], "copy_from": 2, "name": f"Boss Lab: give {v['name']}",
                  "set": {"effectEndurance": 1.5, "vfxId": -1}}]
    taken = {(r["param"], r["id"]) for p in SPEC.parent.glob("c*.json") if p != SPEC for r in json.loads(p.read_text()).get("rows", [])}
    clash = [(r["param"], r["id"]) for r in rows if (r["param"], r["id"]) in taken]
    if clash or len({(r["param"], r["id"]) for r in rows}) != len(rows):
        raise SystemExit(f"row ids already used: {clash}")
    own = {v["id"] for v in vs}
    used = {native.decode("EquipParamWeapon", i)["equipModelId"] for i in native.table("EquipParamWeapon").rows if i not in own}
    if used & {v["model"] for v in vs}:
        raise SystemExit("model ids used by Nightreign")
    DATA.write_text(json.dumps({"comment": "MHW weapons that share a class moveset (tools/weapons/mhw_variants.py)", "weapons": vs},
                               indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    SPEC.write_text(json.dumps({"rows": rows}, indent=1) + "\n")
    text = ROOT / "data/msg_extra/engus.json"
    msg = json.loads(text.read_text(encoding="utf-8"))
    msg["sources"]["mhw_variants"] = {
        "WeaponName": {str(v["id"]): v["name"] for v in vs},
        "WeaponCaption": {str(v["id"]): f"A {v['class'].lower()} from MONSTER HUNTER: WORLD ({v['name']}, rarity {v['mhw']['rarity']}, "
                                         f"attack {v['mhw']['attack']}).\nPlays with MHW's own moveset, motion values and controls." for v in vs}}
    text.write_text(json.dumps(msg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(vs)} variants, {len(rows)} regulation rows")


def install():
    if "nightreign.exe" in subprocess.check_output(["tasklist"], text=True).lower():
        raise SystemExit("Close Nightreign first")
    n = 0
    for v in json.loads(DATA.read_text(encoding="utf-8"))["weapons"]:
        for suffix in ("", "_l"):
            name = f"wp_a_{v['model']:04d}{suffix}.partsbnd.dcx"
            shutil.copy2(ROOT / "extracted/mhw/weapons" / name, ROOT / "mod/parts" / name)
            n += 1
    print(n, "parts installed")


if __name__ == "__main__":
    {"models": lambda: models(sys.argv[2:]), "stage": stage, "install": install}[sys.argv[1]]()
