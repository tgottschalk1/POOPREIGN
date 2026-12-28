"""Writes data/weapons/mhw_lbg.json and mhw_hbg.json (bowguns) from the owner's gun banks and tables.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_bowgun_data.py

Clip sizes: shell_table.shl_tbl, the row each gun's .wp_dat_g entry names. Timings (60 fps source frames): the clips' own
timelines. Values listed under "estimate" are ours: the .shlp shell files are not readable yet, and the recoil / reload
classes of the table have no decoded meaning, so each ammo's shot and reload clip is a choice."""
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
import mhw_melee_hits  # noqa: E402

EQUIP = ROOT / "extracted/mhw/files/common/equip"
SHARED = ("blend_s", "hold_pad_s", "hide_windows", "native_inputs", "switch_away")
SLOTS = {"normal": 0, "pierce": 3, "spread": 6, "sticky": 13, "fire": 17, "water": 18, "ice": 19, "thunder": 20}
# shot clip -> (fires at, free at), reload clip -> (loads at, free at), source frames
SHOT = {"light": (122, 2, 20), "heavy": (125, 4, 27)}
RELOAD = {"fast": (102, 28, 57), "slow": (107, 71, 112)}
# mv is per hit; estimate: everything but the clip size
AMMO = {
    "normal": dict(label="Normal", mv=14, speed=110, range=45, radius=0.12, recoil="light", reload="fast"),
    "pierce": dict(label="Pierce", mv=8, speed=120, range=55, radius=0.12, pierce=True, recoil="heavy", reload="fast"),
    "spread": dict(label="Spread", mv=7.5, speed=80, range=14, radius=0.15, count=3, spread=4, recoil="heavy", reload="fast"),
    "sticky": dict(label="Sticky", mv=36, speed=70, range=40, radius=0.3, recoil="heavy", reload="slow"),
    "thunder": dict(label="Thunder", mv=14, speed=110, range=45, radius=0.15, recoil="light", reload="fast"),
    "ice": dict(label="Ice", mv=14, speed=110, range=45, radius=0.15, recoil="light", reload="fast")}
# special: clips (enter, loop, shot, leave) + ours: rounds, mv, recharge. burst: bullets of one pull (rapid fire), frames apart, mv of each: a burst
# may do as much per second as the other ammo types, not three times as much (tools/daybreak/weapon_balance.py)
SPECIAL = {
    "mine": dict(label="Mine", clips=(None, None, 200, None), fires=(30,), rounds=1, mv=45, hits=1, speed=0.1, range=0.8, radius=1.2, recharge=40),
    "mounted": dict(label="Mounted fire", clips=(140, 141, 143, 142), fires=(2,), rounds=20, mv=7, hits=1, speed=110, range=45, radius=0.15,
                    recharge=90, shot_s=0.13),
    "snipe": dict(label="Snipe", clips=(242, 243, 244, 245), fires=(2,), rounds=1, mv=90, hits=3, speed=140, range=70, radius=0.25, pierce=True, recharge=90)}
BURST = {("lbg", "normal"): (3, 8, 7)}
GUNS = {
    "lbg": dict(wp=13, table=15, anim_base=830000, ammo=("normal", "pierce", "spread", "sticky", "ice"), rolls=(42, 43, 44, 45),
                specials=("mine",), picks=((1, "Gulgoleth's Ruin", 183, "lbg010", "mine"), (2, "Devil's Madness", 93, "lbg008", "mine")),
                extra={"slide": 161, "step_F": 38, "step_B": 39, "step_L": 40, "step_R": 41},
                weapon=dict(id=92130000, name="Chain Blitz I", model=9113, variation=9213, trigger=66990593, award_event=9990593, cell=11),
                cls="Light Bowgun", caption="A light bowgun. Aim with the left trigger, fire with the right."),
    "hbg": dict(wp=12, table=24, anim_base=820000, ammo=("normal", "pierce", "spread", "sticky", "thunder"), rolls=(40, 41, 42, 43),
                specials=("mounted", "snipe"), picks=((1, "Burning Igna", 183, "hbg016", "mounted"), (2, "Baleful Night", 146, "hbg014", "snipe")),
                extra={},
                weapon=dict(id=92120000, name="Iron Assault I", model=9112, variation=9212, trigger=66990592, award_event=9990592, cell=12),
                cls="Heavy Bowgun", caption="A heavy bowgun: slow on its feet, hard hitting. Aim with the left trigger, fire with the right.")}


def clip_sizes(row):
    d = (EQUIP / "shell_table.shl_tbl").read_bytes()
    if row >= struct.unpack_from("<I", d, 6)[0]:
        raise ValueError(f"shell table has no row {row}")
    return {k: d[10 + row * 111 + 3 * i] for k, i in SLOTS.items()}


def build(key):
    g, base = GUNS[key], json.loads((ROOT / "data/weapons/mhw_hammer.json").read_text(encoding="utf-8"))
    bank, sizes = f"wp{g['wp']}", clip_sizes(g["table"])
    m = lambda motion, **kw: {"bank": bank, "motion": motion, **kw}  # noqa: E731
    motions = {"idle_drawn": m(1, loop=True), "draw": m(2), "sheathe": m(3), "walk_drawn": m(4, loop=True),
               "aim": m(15, loop=True), "aim_walk": m(21, loop=True)}
    motions |= {f"dodge_{d}": m(n) for d, n in zip("FBLR", g["rolls"])} | {k: m(n) for k, n in g["extra"].items()}
    motions["dodge"] = m(g["rolls"][0], id=g["anim_base"] + 1900)
    for k, (n, *_) in RELOAD.items():
        motions[f"reload_{k}"] = m(n, lower=15)
    ammo, attacks, shots, mvs = [], {}, {}, {}
    for i, name in enumerate(g["ammo"]):
        n, gap, mv = BURST.get((key, name), (1, 0, None))
        a = AMMO[name] | ({"mv": mv} if mv else {})
        if not sizes[name]:
            raise ValueError(f"{key} cannot load {name}")
        clip, fires, free = SHOT[a["recoil"]]
        _, loads, done = RELOAD[a["reload"]]
        for j, (suffix, lower) in enumerate((("", 15), ("_walk", 21))):  # one clip per ammo: each fires its own Bullet row
            role = f"shot_{name}{suffix}"
            motions[role] = m(clip, lower=lower, id=g["anim_base"] + 1910 + 2 * i + j)
            attacks[role] = [[fires + b * gap, fires + b * gap + 4] for b in range(n)]
            shots[role] = {k: a[k] for k in ("speed", "range", "radius", "count", "spread", "pierce") if k in a}
            mvs[role] = [float(a["mv"])] * n
        ammo.append({"key": name, "label": a["label"], "clip": sizes[name], "mv": a["mv"], "speed": a["speed"], "range": a["range"], "hits": n * (3 if a.get("pierce") else a.get("count", 1)),
                     "next_shot": round((free + (n - 1) * gap) / 60, 3), "load_at": round(loads / 60, 3), "reload_free": round(done / 60, 3),
                     "reload": f"reload_{a['reload']}", "estimate": ["mv", "hits", "speed", "range", "radius", "recoil", "reload"]})
    lengths = {k: v.frames / 60 for k, v in mhw_melee_hits.timelines(bank)[1].items()}
    span = lambda n: round(lengths[n], 3) if n is not None else 0.0  # noqa: E731
    specials = {}
    for i, name in enumerate(g["specials"]):
        s = SPECIAL[name]
        for j, (part, n) in enumerate(zip(("enter", "loop", "shot", "leave"), s["clips"])):
            if n is not None:
                motions[f"{name}_{part}"] = m(n, id=g["anim_base"] + 1950 + 10 * i + j, **({"loop": True} if part == "loop" else {}))
        role = f"{name}_shot"
        attacks[role] = [[f, f + 4] for f in s["fires"]]
        shots[role] = {k: s[k] for k in ("speed", "range", "radius", "pierce") if k in s}
        mvs[role] = [float(s["mv"])] * len(s["fires"])
        specials[name] = {"key": name, **{k: s[k] for k in ("label", "rounds", "mv", "hits", "speed", "range")}, "recharge_s": s["recharge"],
                          "enter_s": span(s["clips"][0]), "shot_s": s.get("shot_s", span(s["clips"][2])), "leave_s": span(s["clips"][3]),
                          "estimate": ["rounds", "mv", "hits", "speed", "range", "recharge_s"]}
    variants = []
    for k, name, row, model, special in g["picks"]:
        d = (EQUIP / f"{key}.wp_dat_g").read_bytes()[10 + row * 69:79 + row * 69]
        own, rarity, raw = clip_sizes(struct.unpack_from("<H", d, 59)[0]), d[58], struct.unpack_from("<H", d, 25)[0]
        if struct.unpack_from("<h", d, 6)[0] != int(model[-3:]) or not 1 <= rarity <= 12:
            raise ValueError(f"{name}: row {row} is another gun")
        variants.append({"key": f"mhw_{key}_{k}", "name": name, "id": 92000000 + g["wp"] * 10000 + k * 200000, "model": 9100 + g["wp"] + 20 * k,
                         "trigger": 66990600 + g["wp"] + 20 * k, "award_event": 9990600 + g["wp"] + 20 * k,
                         "damage": round(1 + 0.6 * (rarity - 1) / 11, 3), "mhw": {"rarity": rarity, "true_raw": raw},
                         "source": f"wp/{key}/{model}/mod/{model}", "special": special,
                         "clips": {a: own[a] for a in g["ammo"] if own[a]}})
    w = g["weapon"]
    return {"comment": f"{g['cls']}, written by tools/weapons/mhw_bowgun_data.py. Runner: src/lab/mhw_bowgun.hpp + GunTick",
            "runner": "gun", "wp": g["wp"], "anim_base": g["anim_base"], "bank_offset": {bank: 1000},
            **{k: base[k] for k in SHARED},
            "native_inputs": {**base["native_inputs"], "roles": ["idle_drawn", "walk_drawn", "aim", "aim_walk"]},
            "motions": motions, "attacks": attacks, "shots": shots, "gun": {"ammo": ammo, "special": g["specials"][0], "specials": specials}, "variants": variants,
            "weapon": {"id": w["id"], "name": w["name"], "class": g["cls"], "model": w["model"], "template": 12000000,
                       "caption": g["caption"] + "\nAmmo never runs out, but every clip has to be reloaded.",
                       "icon": {**base["weapon"]["icon"], "id": 29100 + g["wp"], "cell": [15, w["cell"]]},
                       "absorp": {"id": w["model"], "copy_from": "template"}, "variation": w["variation"], "atk_base": w["variation"] * 1000,
                       "donor_behavior": 100300000, "donor_atk": 300000, "hit_radius": 0.12, "native_correction": 10,
                       "trigger": w["trigger"], "award_event": w["award_event"], "motion_values": mvs}}


if __name__ == "__main__":
    for key in GUNS:
        doc = build(key)
        out = ROOT / f"data/weapons/mhw_{key}.json"
        out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("->", out.name, len(doc["motions"]), "motions;", ", ".join(f"{a['label']} {a['clip']}" for a in doc["gun"]["ammo"]))
