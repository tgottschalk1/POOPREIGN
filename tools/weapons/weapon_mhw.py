"""MHW Great Sword player animations for tools/weapons/er_weapons.py (docs/MHW_GREATSWORD.md).

Roles in data/weapons/mhw_greatsword.json -> anim id anim_base + bank_offset + motion (a000_7xxxxx). Each MHW hunter
motion is retargeted onto c0000 (tools/mhw/mhw_hunter.py), spline-encoded, converted by NrTool nr-anims (cached in
extracted/mhw/hunter/nr_clips), then:
  * clips  -> appended to the c0000_a00_hi division (a000_* clips are only found in the a00 divisions);
  * a00.tae -> one entry per id (attack windows from MHW's own collision timeline as Attack Behavior events, judge id
               per attack role; BehaviorParam_PC rows of the MHW weapon's variation resolve them);
  * graph  -> one Event<id> state per id (NrTool graph-event-add: W_Event<id> wildcard, looping for loop motions), so
              the DLL can play any of them with RequestAnimation (ForceAnimation path).
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
sys.path.insert(0, str(ROOT / "tools/ror2"))
DATA = ROOT / "data/weapons/mhw_greatsword.json"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
CACHE = ROOT / "extracted/mhw/hunter/nr_clips"
SRC_FPS = 60.0
JUDGE_BASE = 100          # attack judge ids 100 + attack index (BehaviorParam_PC 1e8 + variation * 1000 + judge)
DONOR_ANIM, DONOR_TYPE, JUDGE_OFFSET = 30010, 1, 8   # NR a23 straight sword R1: Attack Behavior, judge at byte 8
HIDE_DONOR, HIDE_TYPE = 50000, 710  # NR a00 50000: one 710 event hiding the right-hand weapon
HIDE_PAIR_DONOR = 90008  # NR a00 90008 hides both hands


def run(*args):
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def config():
    return json.loads(DATA.read_text(encoding="utf-8"))


GS_DATA = DATA


def datafiles():
    """The Great Sword plus every generic MHW weapon (data/weapons/mhw_<key>.json, tools/weapons/mhw_weapon_moveset.py)
    that is ready to build: it has a weapon id and its model was converted."""
    out = [GS_DATA]
    for p in sorted(DATA.parent.glob("mhw_*.json")):
        if p == GS_DATA or p.name in ("mhw_weapon_stats.json",):
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        if doc.get("runner") == "gun":  # bowguns are added on top by tools/daybreak/bowgun_stage.py
            continue
        w = doc.get("weapon", {})
        if w.get("id") and w.get("model") and (ROOT / "extracted/mhw/weapons" / f"wp_a_{w['model']:04d}.partsbnd.dcx").exists():
            out.append(p)
    return out


def use(path):
    global DATA
    DATA = path


def each(fn, *args, **kw):
    """fn(*args) for every MHW weapon data file (DATA switched per call); results in datafiles() order"""
    out = []
    try:
        for p in datafiles():
            use(p)
            out.append(fn(*args, **kw))
    finally:
        use(GS_DATA)
    return out


def all_clips(work):
    info = {}
    for part in each(clips, work):
        info.update(part)
    return info


def all_tae(work, anibnd, info, donor_tae):
    by_role = {}
    for i, p in enumerate(datafiles()):
        use(p)
        mine = {aid: m for aid, m in info.items() if m.get("data") == p.name}
        by_role[p.name] = tae(work, anibnd, mine, donor_tae, with_switch=(i == 0))
    use(GS_DATA)
    return by_role


def all_params():
    return [r for rows in each(params) for r in rows]


def all_text():
    out = {}
    for t in each(text):
        for fmg, rows in t.items():
            out.setdefault(fmg, {}).update(rows)
    return out


def all_parts():
    out = {}
    for part in each(parts):
        out.update(part)
    return out


def all_icon_images(work):
    return each(icon_images, work)


RETARGET_VERSION = 3  # 3: R_Weapon follows MHW's weapon bone, arm IK, spine follows the pelvis (2026-11-29)


def spec_of(spec):
    """motion spec (dict {bank, motion, from, id, loop} or the old [bank, motion, note]) -> dict"""
    if isinstance(spec, dict):
        return spec
    return {"bank": spec[0], "motion": spec[1]}


def roles():
    """[(role, anim id, bank, motion, loop, start frame)]"""
    import mhw_hunter
    c = config()
    out = []
    for role, raw in c["motions"].items():
        sp = spec_of(raw)
        bank, motion = sp["bank"], sp["motion"]
        aid = sp.get("id") or c["anim_base"] + c["bank_offset"][bank] + motion
        loop = sp.get("loop", mhw_hunter.motion(bank, motion).loop_frame >= 0)
        out.append((role, aid, bank, motion, loop, float(sp.get("from", 0))))
    return out


def attack_roles():
    c = config()
    return [r for r in c["attacks"] if r != "comment"]


def judge_of(role):
    return JUDGE_BASE + attack_roles().index(role)


def switch_anims():
    """[(Event anim id, native a000 equip anim)] of data 'switch_away'."""
    sw = config().get("switch_away", {})
    return [tuple(v) for v in sw.get("anims", {}).values()]


# Where the second piece (_l model, slot 1) goes while both hands hold the item: the left-hand point 21, drawn. The
# template rows are one-piece weapons and never draw slot 1, so shields and second blades were invisible (2026-12-22).
# Same values as every plain ELDEN RING pair (Rellana's Twin Blades, row 261).
PAIRED_ABSORP = {"both_1": 21, "leftBoth_1": 21, "dispPosType_rightBoth_1": 1, "dispPosType_leftBoth_1": 1,
                 "wepInvisibleType_1": 2}

SHIELD_BANKS = {"wp01", "wp06", "wp07", "wp09"}


def retarget(bank):
    import mhw_hunter
    if bank not in SHIELD_BANKS:
        return mhw_hunter.Retarget(left=bank != "wp00")

    class ShieldRetarget(mhw_hunter.Retarget):
        def _pass(self, src, over):
            world = super()._pass(src, over)
            # MHW swings the blade in the left hand. NR binds its damaging main
            # part to R_Weapon and shield to L_Weapon. Swap mounts before local
            # conversion so the whole item, including hit dummies, follows suit.
            r, l = self.dst_index["R_Weapon"], self.dst_index["L_Weapon"]
            world[r], world[l] = world[l], world[r]
            return world

    return ShieldRetarget(left=True)


def clips(work):
    """NR clips (hkx) for every role into work/clips/c0000_a9x; returns {id: (role, duration, loop)}."""
    import mhw_hunter
    from hk_spline_encode import encode_clip
    CACHE.mkdir(parents=True, exist_ok=True)
    export = work / "mhw_export"
    export.mkdir(exist_ok=True)
    changed = set()
    rt = None
    info = {}
    pads = {k: v for k, v in config().get("hold_pad_s", {}).items() if k != "comment"}
    for role, aid, bank, motion, loop, start in roles():
        name = f"a000_{aid:06d}"
        cached = CACHE / f"{name}.hkx"
        meta_path = CACHE / f"{name}.json"
        pad = pads.get(role)
        old = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        rtv = RETARGET_VERSION if bank == "wp00" else RETARGET_VERSION + 1  # 4: L_Weapon follows MHW's fn 30 too
        if bank in SHIELD_BANKS:
            rtv += 1
        raw = config()["motions"][role]
        lower = raw.get("lower") if isinstance(raw, dict) else None  # guns: legs of the stance / walk (mhw_bowgun_clips)
        stale = (old.get("lower") != lower or old.get("pad") != pad or old.get("rt") != rtv or old.get("motion") != motion
                 or float(old.get("start", 0)) != start or old.get("loop") != loop)
        if not cached.exists() or not meta_path.exists() or stale:
            if rt is None or rt.left != (bank != "wp00"):
                rt = retarget(bank)
            if lower is None:
                frames, rm, meta = mhw_hunter.convert(rt, bank, motion, aid, start)
            else:
                import mhw_bowgun_clips
                frames, rm, meta = mhw_bowgun_clips.layered(rt, bank, motion, lower, aid, start)
                rm = [[float(x) for x in r] for r in rm]
                meta["travel"], meta["yaw_total"] = rm[-1][:3], rm[-1][3]
            if pad:  # hold the last pose (MHW keeps a held motion on its last frame)
                extra = max(0, int(round(pad * mhw_hunter.FPS)) + 1 - len(frames))
                frames = list(frames) + [frames[-1]] * extra
                rm = list(rm) + [rm[-1]] * extra
            enc = encode_clip(frames, mhw_hunter.FPS, aid, "c0000", root_motion=rm, nr_name=name)
            (export / f"{aid}.json").write_text(json.dumps(enc))
            changed.add(aid)
            meta_path.write_text(json.dumps({**meta, "role": role, "loop": loop, "duration": enc["duration"], "pad": pad,
                                             "rt": rtv}))
        info[aid] = json.loads(meta_path.read_text()) | {"role": role, "data": DATA.name}
    if changed:
        out = work / "mhw_nr"
        run("nr-anims", export, "c0000", out)
        for f in out.glob("a000_*.hkx"):
            if int(f.stem.split("_")[1]) in changed:
                shutil.copy2(f, CACHE / f.name)
    dest = work / "clips" / "c0000_a00_hi"  # a000 clips are only looked up in the a00 divisions
    dest.mkdir(parents=True, exist_ok=True)
    for aid in info:
        shutil.copy2(CACHE / f"a000_{aid:06d}.hkx", dest / f"a000_{aid:06d}.hkx")
    return info


def blend_of(role, loop):
    """TAE Blend length (s) of a role (data blend_s): loops long, charged-slash releases short, rest default."""
    b = config()["blend_s"]
    if role in ("draw", "charge_from_draw"):
        return b["draw"]
    if loop or role.startswith("walk") or role.startswith("turn"):
        return b["loop"]
    if role.startswith(("vslash", "strong_vslash", "tcs_lv", "tcs_finish")) or role.startswith("link_"):
        return b["release"]
    if role.startswith("dodge"):
        return b["dodge"]
    return b["default"]


def tae(work, anibnd, info, donor_tae, with_switch=True, *, pack=True):
    """Adds the MHW entries to a00.tae (entry 5000000) of the staged c0000.anibnd, in place."""
    c = config()
    by_role = {r: aid for r, aid, *_ in roles()}
    spec = {"anims": []}
    a00 = work / "a00.tae"  # Nightreign's own a00 (extracted below, before tae-add-anims reads it as a donor)
    hide = {k: v for k, v in c.get("hide_windows", {}).items() if k != "comment"}
    for aid, meta in sorted(info.items()):
        events = []
        native = c.get("native_inputs", {})
        if meta["role"] in native.get("roles", []):  # Nightreign's own common keys (weapon switch) stay usable
            for jt in native["jump_tables"]:
                events.append({"type": 0, "start": 0.0, "end": 100.0, "donor_tae": str(a00),
                               "donor_anim": native["donor_anim"], "donor_type": 0, "donor_nth": native["donor_nth"],
                               "patch_i32": {"0": jt}})
        # Jump Table 7 "Disable Turning" over the whole clip (1068 native uses): the engine never turns the body itself,
        # the DLL steers it toward the stick. Without it lock-on turned the hunter to face the target every frame, so
        # the stick only walked toward / away from it (owner 2026-11-30: "lock on = only the camera, not the player").
        native = c.get("native_inputs", {})
        events.append({"type": 0, "start": 0.0, "end": 100.0, "donor_tae": str(a00),
                       "donor_anim": native["donor_anim"], "donor_type": 0, "donor_nth": native["donor_nth"],
                       "patch_i32": {"0": 7}})
        if meta["role"] in hide:
            f0, f1 = hide[meta["role"]]
            events.append({"type": HIDE_TYPE, "start": f0 * meta["duration"],
                           "end": 100.0 if f1 >= 1 else f1 * meta["duration"], "donor_tae": str(a00),
                           "donor_anim": HIDE_PAIR_DONOR if c["weapon"].get("paired_style") else HIDE_DONOR,
                           "donor_type": HIDE_TYPE})
        blend = blend_of(meta["role"], meta["loop"])
        if blend > 0:  # blends out of the previous pose (native attacks: TAE Blend 0-0.2 s)
            events.append({"type": 16, "start": 0.0, "end": min(blend, meta["duration"]), "donor_tae": str(a00),
                           "donor_anim": c["blend_s"]["donor_anim"], "donor_type": 16})
        for start, end in c["attacks"].get(meta["role"], []):
            events.append({"type": 1, "start": start / SRC_FPS, "end": end / SRC_FPS, "donor_tae": str(donor_tae),
                           "donor_anim": DONOR_ANIM, "donor_type": DONOR_TYPE,
                           "patch_i32": {str(JUDGE_OFFSET): judge_of(meta["role"])}})
        spec["anims"].append({"id": aid, "file": f"a000_{aid:06d}.hkt", "loop": meta["loop"], "events": events})
    for aid, native in (switch_anims() if with_switch else []):  # equip clips keep Nightreign's own TAE events
        spec["anims"].append({"id": aid, "file": f"a000_{native:06d}.hkt",
                              "copy_events_from": {"tae": str(a00), "anim": native}})
    (work / "mhw_tae.json").write_text(json.dumps(spec, indent=1))
    run("binder-get", anibnd, 5000000, a00)
    run("tae-add-anims", a00, work / "mhw_tae.json", work / "a00_mhw.tae")
    if pack:
        run("binder-replace", anibnd, 5000000, work / "a00_mhw.tae")
    return by_role


def graph(work, graph_in, graph_out, info):
    spec = [{"id": aid, "loop": meta["loop"]} for aid, meta in sorted(info.items())]
    for aid, native in switch_anims():  # Nightreign's own equip clips as Event states the DLL can request
        spec.append({"id": aid, "loop": False, "clip": f"a000_{native:06d}"})
    (work / "mhw_graph.json").write_text(json.dumps(spec))
    return run("graph-event-add", graph_in, "Event60492", work / "mhw_graph.json", graph_out).strip().splitlines()[-1]


def params():
    """Regulation rows of the MHW Great Sword: weapon, behavior per attack judge, attack, Boss Lab item lot + trigger."""
    c = config()
    w = c["weapon"]
    # owner rule: never shown on the back. A weapon in an inactive slot hangs at its WepAbsorpPosParam *Hang dummy
    # polys; the sword's own row (a copy of its template's) has none, so it is only drawn in the hands.
    absorp = dict(w["absorp"])
    if absorp["copy_from"] == "template":  # the template weapon's own hang row (generic MHW weapons)
        import weapon_params
        absorp["copy_from"] = weapon_params.Native().decode("EquipParamWeapon", w["template"])["absorpParamId"]
    rows = [{"param": "WepAbsorpPosParam", "id": absorp["id"], "copy_from": absorp["copy_from"],
             "name": f"MHW import {w['name']}: never on the back",
             "set": {**{f"{side}Hang_{m}": -1 for side in ("left", "right") for m in range(4)},
                     **(PAIRED_ABSORP if w.get("paired_style") else {})}}]
    rows += [{"param": "EquipParamWeapon", "id": w["id"], "copy_from": w["template"], "name": f"MHW import {w['name']}",
             "set": {"equipModelId": w["model"], "iconId": w["icon"]["id"], "absorpParamId": absorp["id"], "behaviorVariationId": w["variation"],
                     "rarity": 3, "swordArtsTableId": -1,
                     "enableSparringGrounds": 1, "sparringGroundsEventFlagId": 0, "heroID": 0, "heroMovesetOverrideID": 0,
                     "heroBehaviorVariationID": -1, "attachEffectId": -1,
                     **({"isDualBlade": 1} if w.get("paired_style") else {})}}]
    for role in attack_roles():
        judge = judge_of(role)
        atk = w["atk_base"] + judge
        shot = c.get("shots", {}).get(role)
        if shot:
            import mhw_bowgun_rows
            rows += mhw_bowgun_rows.shot_rows(w, role, judge, atk, shot)
            continue
        rows.append({"param": "BehaviorParam_PC", "id": 100000000 + w["variation"] * 1000 + judge, "copy_from": w["donor_behavior"],
                     "name": f"MHW GS {role}", "set": {"variationId": w["variation"], "behaviorJudgeId": judge, "refType": 0,
                                                        "refId": atk, "stamina": 0}})
        rows.append({"param": "AtkParam_Pc", "id": atk, "copy_from": w["donor_atk"], "name": f"MHW GS {role}",
                     # the DLL deals MHW's own damage (src/lab/mhw_weapon.cpp DamageTick): the native hit only keeps a
                     # token share so its hit reaction / poise / blood still happen and the DLL sees the HP drop
                     "set": {"atkPhysCorrection": int(w.get("native_correction", 10)),
                             "hit0_Radius": w["hit_radius"]}})
    rows.append({"param": "ItemLotParam_map", "id": w["id"], "copy_from": 0, "name": f"Boss Lab: {w['name']}",
                 "set": {"lotItemId01": w["id"], "lotItemCategory01": 2, "lotItemBasePoint01": 1000, "lotItemNum01": 1,
                         "getItemFlagId01": 0}})
    rows.append({"param": "SpEffectParam", "id": w["trigger"], "copy_from": 2, "name": f"Boss Lab: give {w['name']}",
                 "set": {"effectEndurance": 1.5, "vfxId": -1}})
    return rows


def icon_images(work):
    """MHW's own weapon-class icon for the menus (owner 2026-11-29: icons must be the source game's pictures). MHW draws
    item icons as 64 px white line art from ui/common/tex/cmn_item00_ID.tex, tinted by rarity; Nightreign wants 1024 px
    (hi) / 512 px (low) MENU_Knowledge textures and a 160 px MENU_ItemIcon atlas cell. Upscaled smoothly, then the alpha
    edge re-sharpened so the line art stays crisp. -> {"id", "hi", "low", "atlas"} BC7 DDS paths (DXGI 98)."""
    import numpy as np
    from PIL import Image
    import mhw_chunk
    import mhw_tex
    spec = config()["weapon"]["icon"]
    tex = ROOT / "extracted/mhw/files" / spec["source"]
    if not tex.exists():
        mhw_chunk.extract(["^" + spec["source"].replace(".", "[.]") + "$"])
    size = spec["cell_size"]
    row, col = spec["cell"]
    cell = mhw_tex.read(tex).convert("RGBA").crop((col * size, row * size, col * size + size, row * size + size))
    tint = np.array(spec["tint"], np.float32) / 255.0
    out = {"id": spec["id"]}
    for key, px in (("hi", 1024), ("low", 512), ("atlas", 160)):
        inner = int(px * spec["fill"])
        big = np.asarray(cell.resize((inner, inner), Image.BICUBIC), np.float32) / 255.0
        a = np.clip((big[..., 3] - 0.5) * 2.5 + 0.5, 0, 1)            # re-sharpened alpha edge
        rgb = np.clip(big[..., :3] * tint, 0, 1)
        img = np.zeros((px, px, 4), np.float32)
        o = (px - inner) // 2
        img[o:o + inner, o:o + inner, :3] = rgb
        img[o:o + inner, o:o + inner, 3] = a
        path = work / "menu" / f"mhw_icon_{spec['id']}_{key}.dds"
        path.parent.mkdir(parents=True, exist_ok=True)
        pic = Image.fromarray((img * 255 + 0.5).astype(np.uint8), "RGBA")
        bc7_dds(pic, path, mips=key != "atlas")
        out[key] = path
        if key == "atlas":
            out["atlas_png"] = path.with_suffix(".png")
            pic.save(out["atlas_png"])
    return out


def bc7_dds(img, path, mips=True):
    """BC7_UNORM DDS (DX10 header, DXGI 98) with a box-filtered mip chain."""
    import struct
    import etcpak
    from PIL import Image
    w, h = img.size
    data, levels, cur = b"", 0, img
    while True:
        data += etcpak.compress_bc7(cur.tobytes("raw", "RGBA"), cur.size[0], cur.size[1], None)
        levels += 1
        if not mips or min(cur.size) <= 4:
            break
        cur = cur.resize((max(4, cur.size[0] // 2), max(4, cur.size[1] // 2)), Image.BOX)
    head = bytearray(148)
    struct.pack_into("<4sIIIIIII", head, 0, b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000 | (0x20000 if levels > 1 else 0),
                     h, w, w // 4 * 16, 0, levels)
    struct.pack_into("<II4s", head, 76, 32, 0x4, b"DX10")
    struct.pack_into("<I", head, 108, 0x1000 | (0x400008 if levels > 1 else 0))
    struct.pack_into("<IIIII", head, 128, 98, 3, 0, 1, 0)
    path.write_bytes(bytes(head) + data)


def text():
    w = config()["weapon"]
    return {"WeaponName": {str(w["id"]): w["name"]}, "WeaponCaption": {str(w["id"]): w["caption"]}}


def parts():
    """{published rel path: staged file} of the converted MHW weapon model (tools/weapons/mhw_weapon_model.py)."""
    w = config()["weapon"]
    out = {}
    for suffix in ("", "_l"):
        p = ROOT / "extracted/mhw/weapons" / f"wp_a_{w['model']:04d}{suffix}.partsbnd.dcx"
        if not p.exists():
            raise RuntimeError(f"{p.name} missing: run tools/weapons/mhw_weapon_model.py first")
        out[f"parts/{p.name}"] = p
    return out


def _name_table(native, names):
    """Appends names to a Nightreign action/*nameid.txt table (Shift-JIS header, 'Num  = N', 'id = "name"' lines, NUL
    padded to 16 bytes). The engine resolves behavior event / state names ONLY through these tables: an event missing
    from eventnameid.txt is never fired even when the graph has it (W_Event<id> of RequestAnimation included)."""
    data = native.rstrip(b"\0")
    lines = data.split(b"\n")
    num_i = next(i for i, l in enumerate(lines) if l.startswith(b"Num"))
    num = int(lines[num_i].split(b"=")[1])
    have = {l.split(b"=", 1)[1].strip().strip(b'"') for l in lines[num_i + 1:] if b"=" in l}
    body = lines[:]
    while body and not body[-1].strip():
        body.pop()
    added = 0
    for n in names:
        if n.encode() in have:
            continue
        num += 1
        added += 1
        body.append(f"{num:<4} = \"{n}\"".encode())
    body[num_i] = f"Num  = {num}".encode()
    out = b"\n".join(body) + b"\n"
    return out + b"\0" * (-len(out) % 16), added


def action_names(work, info_ids):
    """{mod rel path: staged file} of eventnameid.txt / statenameid.txt with the MHW Event<id> states registered."""
    out = {}
    info_ids = list(info_ids) + [aid for aid, _ in switch_anims()]
    for fname, names in (("eventnameid.txt", [f"W_Event{i}" for i in info_ids]),
                         ("statenameid.txt", [f"Event{i}" for i in info_ids])):
        native = work / "action_native" / fname
        if not native.exists():
            run("extract", f"/action/{fname}", native.parent)
        data, added = _name_table(native.read_bytes(), names)
        staged = work / "action" / fname
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(data)
        print(f"{fname}: +{added} names")
        out[f"action/{fname}"] = staged
    return out
