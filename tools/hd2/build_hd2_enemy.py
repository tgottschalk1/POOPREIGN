"""Build (and optionally install) one HELLDIVERS 2 unit from data/hd2_roster.json as a native Nightreign enemy.

    tools/.venv/Scripts/python.exe tools/hd2/build_hd2_enemy.py <key> [--install] [--extract]

Source: extracted/hd2/<key>/ (tools/hd2/hd2_extract.py: the unit's own model, baked LUT textures, clips;
tools/hd2/hd2_gameplay.py: the entity's health zones, weapons, grenade, melee and AI settings from the game data).
Native side: the verified NrTool steps of the Valheim / RoR2 imports (donor clone, unity-model FLVER + texbnd,
nr-skeleton, fitted ragdoll capsules, nr-anims + pack-anims, tae-json attack windows, nr-rig-retarget,
nr-graph-remap, param rows). The DLL runs the Helldivers 2 enemy systems (controller type "hd2", src/lab/hd2_ai.*)
configured by bosses/Helldivers2/<Folder>/hd2.json. Melee: a TAE attack window at the punch's strike frame (native
AtkParam); bolts and grenades fly in the DLL and the shared impact host (registry "minecraft.impact") strikes them.

Scale (data/scaling.json pipeline "hd2"): HP x4 (Trooper 125 -> 500), damage x5 (a 35 bolt -> 175).
"""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools/ror2"))
sys.path.insert(0, str(ROOT / "tools/convert"))
sys.path.insert(0, str(ROOT / "tools/valheim"))
sys.path.insert(0, str(ROOT / "tools"))
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import ror2_controller  # noqa: E402
from scaling.profile import pipeline_scale  # noqa: E402

OUT = ROOT / "extracted/hd2"
import re  # noqa: E402

# zone weights: the share of hits a body region takes (HD2 hitbox areas: torso biggest, head smallest), split over the
# zones of each region (Devastator: chest / boss / pelvis torso, hips + legs)
REGIONS = [("head", r"head|neck|eye", 0.07), ("torso", r"chest|boss|pelvis|torso|back|stomach", 0.45),
           ("arms", r"arm|hand|shoulder|elbow", 0.16), ("legs", r"leg|hip|knee|foot", 0.30), ("other", r".", 0.02)]


def zone_weights(zones):
    region = {}
    for z in zones:
        name = z["name"] if not re.fullmatch(r"[0-9a-f]{8}", z["name"]) else " ".join(z["actors"])
        region[id(z)] = next(r for r, pat, _ in REGIONS if re.search(pat, name, re.I))
    count = {r: sum(1 for z in zones if region[id(z)] == r) for r, _, _ in REGIONS}
    share = {r: w for r, _, w in REGIONS}
    return {id(z): round(share[region[id(z)]] / count[region[id(z)]], 4) for z in zones}


def capsule_weights(work, zones):
    """Zone hit shares from the body itself: each zone's actors (HD2 hit bodies = bone names) matched to the capsules
    fitted to this model's skin (ragdoll_source.json), weighted by capsule surface area (2 pi r L + 4 pi r^2). The
    random zone a hit lands on then follows the unit's real proportions (a Hulk's small head, a Devastator's broad
    chest) instead of fixed regional shares. Zones without a fitted capsule get a quarter of the median. None when the
    capsules are missing or match too little."""
    import math as m_
    path = Path(work) / "ragdoll_source.json"
    if not path.exists():
        return None
    caps = {}
    for body in json.loads(path.read_text()).get("bodies", []):
        a, b_, r = body.get("a", [0, 0, 0]), body.get("b", [0, 0, 0]), float(body.get("radius", 0))
        length = m_.dist(a, b_)
        caps[body["name"].replace("Ragdoll_", "", 1)] = 2 * m_.pi * r * length + 4 * m_.pi * r * r
    areas = [sum(caps.get(a, 0.0) for a in z.get("actors", [])) for z in zones]
    known = sorted(x for x in areas if x > 0)
    if len(known) < max(2, len(zones) // 2):
        return None
    floor = known[len(known) // 2] * 0.25
    areas = [x if x > 0 else floor for x in areas]
    total = sum(areas)
    return {id(z): round(x / total, 4) for z, x in zip(zones, areas)}


def muzzle_of(src, joint, reach):
    """The muzzle from the gun's attach joint in the bind pose (model space: forward -Z, right -X): height, forward
    (the joint plus `reach` metres of barrel) and right offsets for the controller's bolts."""
    import numpy as np
    bones = json.loads((src / "skeleton.json").read_text())["bones"]
    world = []
    for b in bones:
        t, q = b["t"][:3], b["r"]
        x, y, z, w = q
        m = np.eye(4)
        m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        m[:3, 3] = t
        world.append(world[b["parent"]] @ m if b["parent"] >= 0 else m)
    idx = next((i for i, b in enumerate(bones) if b["name"] == joint), None)
    if idx is None:
        return {"muzzle_height": 1.35, "muzzle_forward": 0.75, "muzzle_right": 0.25}
    p = world[idx][:3, 3]
    return {"muzzle_height": round(float(p[1]), 3), "muzzle_forward": round(float(-p[2]) + reach, 3), "muzzle_right": round(float(-p[0]), 3)}


def gun_muzzle_bind(key, cfg, gun):
    """(position, direction) of the wielded gun's muzzle in the BIND pose (Nightreign model space), for a dummy that
    follows the hand bone: Stingray +Y is the gun's forward."""
    import numpy as np
    import hd2_extract as hx
    import hd2_unit as hu
    char = hx.Character(key, cfg)
    joints = {j.name: j for j in char.unit["joints"]}
    base = (gun.get("unit") or "").split("/")[-1]
    for att in cfg.get("attachments", []):
        if att.get("pose") or att["unit"].split("/")[-1] != base or att["joint"] not in joints:
            continue
        gu = hu.read_unit(char.dd.read(int(att["unit"], 16) if att["unit"].startswith("0x") else att["unit"], "unit"))
        try:
            bh, bn = hu.read_bones(char.dd.read(gu["bones"], "bones"))
            names = dict(zip(bh, bn))
        except Exception:
            names = {}
        named = [(names.get(j.name_hash, char.thin.get(j.name_hash, "")), j) for j in gu["joints"]]
        mj = next((j for n, j in named if n == "attach_muzzle"), None) or next((j for n, j in named if "muzzle" in n), None)
        if mj is None:
            return None
        M = joints[att["joint"]].matrix @ mj.matrix
        pos = [round(float(x), 4) for x in char.P @ (M @ np.array([0, 0, 0, 1.0]))[:3]]
        d = char.P @ (M @ np.array([0, 1.0, 0, 0]))[:3]
        d = d / max(1e-6, float(np.linalg.norm(d)))
        return pos, [round(float(x), 4) for x in d]
    return None


def gun_muzzles(key, cfg, gun):
    """The gun's muzzle(s) in the unit's Aim pose (Nightreign model space, metres): the wielded weapon unit's
    attach_muzzle joint carried by the hand joint as posed by the HD2 Aim clip (twin guns: one per attachment). The
    bullets leave from dummies there. Mounted weapons without a separate unit (Scout Strider hull gun): the roster's
    muzzle_joint posed, plus muzzle_reach metres forward. [] when nothing can be posed."""
    import numpy as np
    import hd2_archive as ar
    import hd2_extract as hx
    import hd2_unit as hu
    char = hx.Character(key, cfg)
    u = char.unit
    aim = (cfg.get("clips", {}).get("Aim") or {}).get("animation")
    if not aim:
        return []
    anim = int(aim, 16) if aim.startswith("0x") else ar.murmur64a(aim)
    skin = char.pose_skin(u, anim)
    joints = u["joints"]
    posed = {j.name: skin[j.index] @ j.matrix for j in joints}
    to_nr = lambda p: [round(float(x), 4) for x in char.P @ np.asarray(p[:3])]
    out = []
    base = (gun.get("unit") or "").split("/")[-1]
    for att in cfg.get("attachments", []):
        if att.get("pose") or att["unit"].split("/")[-1] != base or att["joint"] not in posed:
            continue
        gu = hu.read_unit(char.dd.read(int(att["unit"], 16) if att["unit"].startswith("0x") else att["unit"], "unit"))
        try:
            bh, bn = hu.read_bones(char.dd.read(gu["bones"], "bones"))
            names = dict(zip(bh, bn))
        except Exception:
            names = {}
        named = [(names.get(j.name_hash, char.thin.get(j.name_hash, "")), j) for j in gu["joints"]]
        mj = next((j for n, j in named if n == "attach_muzzle"), None) or next((j for n, j in named if "muzzle" in n), None)
        if mj is None:  # no muzzle joint: the gun's farthest joint from its grip
            mj = max((j for _, j in named), key=lambda j: float(np.linalg.norm(j.matrix[:3, 3])))
        out.append(to_nr(posed[att["joint"]] @ mj.matrix @ np.array([0, 0, 0, 1.0])))
    if not out:
        jn = cfg.get("muzzle_joint") or gun.get("attach")
        if jn in posed:
            p = to_nr(posed[jn] @ np.array([0, 0, 0, 1.0]))
            p[2] -= float(cfg.get("muzzle_reach", 0.6))
            out.append([round(x, 4) for x in p])
    return out


def native_bullet_rows(cfg, var, nf):
    """AtkParam + Bullet + BehaviorParam of the gun's native shot (+ the long-range bullet target search).
    Aim (a DLL-driven NPC has no engine target; tools/ror2/build_ror2_enemy.py measured 2026-10-12): the bullet leaves
    along the muzzle dummy's forward (= the body's facing, which the DLL keeps on the player), the bullet's own target
    search (autoSearchNPCThinkID) corrects it - here a strong pitch correction (homingAngleX: the player's height) and a
    weak yaw one, so HD2's spread survives: shootAngleY/XMaxRandom = half the weapon's spread cone (WeaponData mrad).
    Speed = the projectile's (HD2 m/s); bolts stop at walls (impact effect on the surface)."""
    j = nf["judge"]
    atk = r2.ATK_BASE + var * 1000 + j
    sek_p = r2.sekiro_params
    dmg = max(1, int(nf["damage"]))
    atk_set = {**r2.ENEMY_ONLY, "atkPhys": 0 if nf["spray"] else dmg, "atkFire": dmg if nf["spray"] else 0, "atkMag": 0, "atkThun": 0,
               # HD2 bolts flinch a diver, they do not stun him: Minimum Stagger (8) for light bolts, Short (1) for heavy
               # ones, half the poise damage (a squad's bursts stun-locked the player at level 1 / 2, in game 2026-11-07)
               "atkStam": max(1, dmg // 8), "atkSuperArmor": max(3, dmg // 12), "dmgLevel": 8 if dmg < 120 else 1,
               "knockbackDist": round(min(1.5, nf["push"] / 20), 2), "isDisableParry": 1}
    for i in range(16):
        atk_set.update({f"hit{i}_Radius": 0, f"hit{i}_DmyPoly1": -1, f"hit{i}_DmyPoly2": -1})
    # flame: 20 m/s slowing at 30 m/s^2 stops ~6.7 m out after 0.67 s (HD2 conscript_flamer: 60 m/s, drag 10 -> ~6 m)
    life = 0.9 if nf["spray"] else round(min(6.0, nf["reach"] / max(1.0, nf["speed"])), 3)
    fx = nf.get("fx", {})
    bullet = {"atkId_Bullet": atk, "life": life, "dist": round(nf["reach"], 2),
              "initVellocity": nf["speed"], "maxVellocity": nf["speed"], "minVellocity": 0.0 if nf["spray"] else nf["speed"],
              "accelInRange": -30.0 if nf["spray"] else 0, "accelOutRange": -30.0 if nf["spray"] else 0,  # flame slows (HD2 drag 10)
              "gravityInRange": 0, "gravityOutRange": 0, "hitRadius": nf["radius"], "hitRadiusMax": 1.3 if nf["spray"] else -1,
              "numShoot": max(1, nf["pellets"]), "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0,
              # vertical scatter at half the horizontal: an upward miss passes over the player's head - the Heavy
              # Devastator's 2.6 deg cone put every other bolt over him at 15 m (owner 2026-12-13 "go above my head")
              "shootAngleYMaxRandom": nf["spread_deg"], "shootAngleXMaxRandom": round(nf["spread_deg"] * 0.5, 3),
              "homingAngle": 0 if nf["spray"] else 20, "homingAngleX": 0 if nf["spray"] else 8,
              # homing stops for good 5 m from the player: a bolt that missed sideways kept pitch-homing on a target behind
              # it and swung up over the player's head (in game 2026-11-07); the last 5 m are flown straight
              "hormingStopRange": 5.0, "homingBeginDist": 0, "autoSearchNPCThinkID": 0 if nf["spray"] else r2.ROR2_SEARCH_THINK,
              "HitBulletID": -1, "intervalCreateBulletId": -1, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)},
              **r2.SILENT_BULLET, **r2.AIM_AT_TARGET,
              "sfxId_Bullet": fx.get("bolt", -1), "sfxId_Hit": fx.get("impact", -1), "sfxId_Flick": fx.get("impact", -1),
              "bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1, **NO_PENETRATE}
    rows = [{"param": "AtkParam_Npc", "id": atk, "copy_from": sek_p.DONOR_ATTACK, "name": f"HD2 {cfg['name']} shot", "set": {**atk_set, **(ENERGY_HIT if nf["spray"] else BOLT_HIT)}},
            {"param": "Bullet", "id": atk, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} shot", "set": bullet},
            {"param": "BehaviorParam", "id": 200000000 + var * 1000 + j, "copy_from": sek_p.DONOR_BEHAVIOR,
             "set": {"variationId": var, "behaviorJudgeId": j, "refType": 1, "refId": atk}}]
    if not nf["spray"]:
        rows.append(r2.ROR2_SEARCH_ROW)
    return rows


_CHARS = {}


def strike_times(key, cfg, clip_name):
    """Every blow of an HD2 melee clip: the frames where a limb end (hand / wrist / foot / claw / saw / weapon bone)
    peaks in speed (>= 60 % of the clip's fastest) while moving forward (>= 30 % of its fastest forward speed), between
    5 and 90 % of the clip, peaks >= 0.25 s apart. The Berserker's chainsaw clips swing twice (0.2 s and 0.77 s) but had
    one TAE attack window, so the second visible blow dealt nothing (owner 2026-12-13: "visually hits twice but i only
    take damage once"). [] when the clip cannot be sampled."""
    import re as re_
    import numpy as np
    import hd2_archive as ar
    import hd2_extract as hx
    anim = (cfg.get("clips", {}).get(clip_name) or {}).get("animation")
    if not anim:
        return []
    ck = (cfg.get("unit"), cfg.get("facing", "+y"))
    char = _CHARS.get(ck) or _CHARS.setdefault(ck, hx.Character(key, cfg))
    bones = char.skeleton()
    idx = [i for i, b_ in enumerate(bones) if re_.search(r"hand|wrist|foot|toe|claw|saw|weapon", b_["name"], re_.I)]
    frames = char.sample(int(anim, 16) if anim.startswith("0x") else ar.murmur64a(anim))[0]
    if not idx or len(frames) < 6:
        return []
    sp, fw, prev = [], [], None
    for pose in frames:
        w_ = hx._worlds(bones, pose)
        pts = np.array([w_[i][:3, 3] for i in idx])
        if prev is not None:
            d_ = (pts - prev) * hx.FPS
            sp.append(float(np.max(np.linalg.norm(d_, axis=1))))
            fw.append(float(np.max(-d_[:, 2])))
        prev = pts
    lo, hi = max(1, int(len(sp) * 0.05)), max(2, int(len(sp) * 0.9))
    smax, fmax = max(sp[lo:hi]), max(fw[lo:hi])
    if smax <= 1e-3 or fmax <= 1e-3:
        return []
    out = []
    for f in range(lo, hi):
        win = sp[max(lo, f - 6):min(hi, f + 7)]
        if sp[f] < max(win) or sp[f] < 0.6 * smax or max(fw[max(0, f - 2):f + 3]) < 0.3 * fmax:
            continue
        t_ = round((f + 1) / hx.FPS, 4)
        if t_ < 0.2:  # a wind-up flick (the Cyborg Elite's 0.13 s), not a blow
            continue
        if not out or t_ - out[-1] >= 0.25:
            out.append(t_)
    return out


def posed_joint(key, cfg, clip_name, joint, t=0.0):
    """A body joint's position (Nightreign model space) at time t of one of the roster's HD2 clips, or None."""
    import numpy as np
    import hd2_archive as ar
    import hd2_extract as hx
    anim = (cfg.get("clips", {}).get(clip_name) or {}).get("animation")
    if not anim:
        return None
    ck = (cfg.get("unit"), cfg.get("facing", "+y"))
    char = _CHARS.get(ck) or _CHARS.setdefault(ck, hx.Character(key, cfg))  # reading the unit is the slow part
    skin = char.pose_skin(char.unit, int(anim, 16) if anim.startswith("0x") else ar.murmur64a(anim), t)
    j = next((j for j in char.unit["joints"] if j.name == joint), None)
    if j is None:
        return None
    p = (skin[j.index] @ j.matrix) @ np.array([0, 0, 0, 1.0])
    return [round(float(x), 4) for x in char.P @ p[:3]]


def throw_release(key, cfg, duration):
    """(time, hand position) of the grenade's release in the HD2 throw clip: the frame where either hand moves forward
    fastest (the Trooper throws overhand with its left hand: 2.0 m up, 15 m/s forward at 1.45 s - the old fixed
    1.05 s release was mid wind-up)."""
    best = None
    for hand in ("attach_l_hand", "attach_r_hand"):
        prev = None
        for k in range(int(duration / 0.025)):
            t = k * 0.025
            p = posed_joint(key, cfg, "Grenade", hand, t)
            if p is None:
                break
            if prev is not None:
                fwd = -(p[2] - prev[2]) / 0.025          # model forward is -Z
                if best is None or fwd > best[0]:
                    best = (fwd, round(t - 0.0125, 3), prev)
            prev = p
    return (best[1], best[2]) if best else (1.05, None)


def proj_explodes(ptype):
    """HD2 ProjectileInfo.ExplosionTypeOnImpact (offset 144) of a projectile type, 0 when it does not explode."""
    import struct
    import hd2_gameplay as hg
    d, offs = hg.records("projectile_settings", "ProjectileSettings", "ProjectileInfo")
    return next((struct.unpack_from("<I", d, o + 144)[0] for o in offs if struct.unpack_from("<I", d, o)[0] == ptype), 0)


def is_rocket(w):
    """A slow projectile (<= 150 m/s) that explodes on impact, or any slow launcher round on a vehicle (the Barrager's
    50 m/s rockets): the rocket path. Fast explosive rounds (cyborg rifle 250 m/s, War Strider cannons 450) are guns -
    the cyborg rifle as a "rocket" left the Cyborg Elite posing in its idle firing nothing (owner 2026-11-08)."""
    p = w.get("projectile") or {}
    if not p.get("type") or "flare" in w.get("entity", ""):
        return False
    # Spray jets and pellet patterns use the gun path even with slow or explosive rounds.
    if w.get("kind") == "spray" or (p.get("count") or 1) > 1:
        return False
    slow = float(p.get("speed") or 999) <= 150
    return slow and (bool(proj_explodes(p["type"])) or bool(w.get("explosion")) or float(p.get("speed") or 999) <= 80)


def mounted_rockets(cfg, weapons):
    """Exploding projectile weapons mounted on the body (the Hulk Bruiser's arm pod, the Obliterator's twin launchers,
    the Firebomber's lobbed bombs): the rocket path of body_rockets, launched from each launcher's attach joint."""
    import hd2_fx
    import hd2_gameplay as hg
    # also "throwables" that fire a projectile (the War Strider's cannons: ExplosiveComponent + ProjectileWeapon)
    rk = [w for w in weapons if w.get("kind") in ("projectile", "throwable") and is_rocket(w)]
    if not rk:
        return None
    w = rk[0]
    p = w["projectile"]
    ex = hg.explosion(proj_explodes(p["type"])) if proj_explodes(p["type"]) else w.get("explosion")
    if not ex or not ex.get("damage"):  # no explosion record (the Barrager's rockets): the Rocket Devastator's (ExplosionInfo 91)
        ex = hg.explosion(91)
    if not ex:
        return None
    fxp = hd2_fx.projectile_fx(p["type"]) or {}
    colours = hd2_fx.particle_colours(fxp["thruster"]) if fxp.get("thruster") else []
    pods = []
    for w_ in rk:
        j_ = w_.get("attach") or cfg.get("muzzle_joint") or "r_hand_attach"
        if j_ not in pods:
            pods.append(j_)
    return {"projectile": p, "explosion": ex, "rpm": w.get("rpm", 60.0), "magazine": w.get("magazine", 3) * len(rk), "weapon": w,
            "spread_mrad": (w.get("spread_mrad") or [100.0])[0], "colours": colours, "pods": pods[:2],
            "gravity": round(9.8 * float(p.get("gravity") or 0), 2) if float(p.get("gravity") or 0) >= 0.5 else 0.0}


def body_rockets(cfg):
    """A weapon on the unit's own entity whose projectile explodes on impact (the Rocket Devastator's shoulder pods:
    cha_soldier_rpg ProjectileWeaponComponent -> projectile 250, 45 m/s, 30 + explosion 91, 12 rockets, 350 RPM), with
    its pod joints (l_ / r_missile_pod3) and the rocket's thruster colours. None when the entity has none."""
    import struct
    import hd2_datalib as dl
    import hd2_extract as hx
    import hd2_fx
    import hd2_gameplay as hg
    entity = cfg.get("entity")
    if not entity or "ProjectileWeaponComponentData" not in {n for n, _ in dl.components_of(entity)}:
        return None
    w = hg.weapon(entity, {})
    p = w.get("projectile") or {}
    d, offs = hg.records("projectile_settings", "ProjectileSettings", "ProjectileInfo")
    etype = next((struct.unpack_from("<I", d, o + 144)[0] for o in offs if struct.unpack_from("<I", d, o)[0] == p.get("type")), 0)
    ex = hg.explosion(etype) if etype else None
    if not ex:
        return None
    fxp = hd2_fx.projectile_fx(p["type"]) or {}
    colours = hd2_fx.particle_colours(fxp["thruster"]) if fxp.get("thruster") else []
    names = [j.name for j in hx.Character("", cfg).unit["joints"]]
    pods = sorted(n for n in names if "missile_pod" in n)
    tips = [max((n for n in pods if n.startswith(side)), default=None) for side in ("l_", "r_")]
    return {"projectile": p, "explosion": ex, "rpm": w.get("rpm", 350.0), "magazine": w.get("magazine", 12),
            "spread_mrad": (w.get("spread_mrad") or [100.0])[0], "colours": colours, "pods": [t for t in tips if t]}


def rocket_rows(cfg, var, rk, fx):
    """Rocket (direct hit damage, weak yaw / strong pitch correction like the bolts, HD2's spread) -> on impact the
    explosion: the outer radius deals half the blast and creates the inner radius for the rest (ExplosionInfo 91:
    0.65 / 1.65 m)."""
    sek_p = r2.sekiro_params
    base = r2.ATK_BASE + var * 1000
    rid, outer, inner = base + 40, base + 41, base + 42
    rows = []

    def atk(aid, name, dmg, fire, push):
        a = {**r2.ENEMY_ONLY, "atkPhys": dmg - fire, "atkFire": fire, "atkMag": 0, "atkThun": 0, "atkStam": max(1, dmg // 6),
             "atkSuperArmor": max(10, dmg // 4), "dmgLevel": 2, "knockbackDist": push, "isDisableParry": 1}
        for i in range(16):
            a.update({f"hit{i}_Radius": 0, f"hit{i}_DmyPoly1": -1, f"hit{i}_DmyPoly2": -1})
        rows.append({"param": "AtkParam_Npc", "id": aid, "copy_from": sek_p.DONOR_ATTACK, "name": f"HD2 {cfg['name']} {name}", "set": {**a, **ENERGY_HIT}})
    blank = {"intervalCreateBulletId": -1, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)}, **r2.SILENT_BULLET,
             "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0, "numShoot": 1, "accelInRange": 0, "accelOutRange": 0,
             "bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1, **NO_PENETRATE}
    half = rk["blast"] // 2
    atk(outer, "rocket explosion", rk["blast"] - half, (rk["blast"] - half) // 2, round(min(3.0, rk["push"] / 15), 2))
    atk(inner, "rocket explosion core", half, half // 2, round(min(3.5, rk["push"] / 12), 2))
    atk(rid, "rocket", rk["damage"], 0, 1.0)
    for bid, r, nxt in ((outer, rk["radii"][1], inner), (inner, rk["radii"][0], -1)):
        rows.append({"param": "Bullet", "id": bid, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} rocket explosion {r} m", "set": {
            **blank, "atkId_Bullet": bid, "life": 0.12, "dist": 0, "initVellocity": 0, "maxVellocity": 0, "minVellocity": 0, "gravityInRange": 0,
            "gravityOutRange": 0, "hitRadius": r, "hitRadiusMax": -1, "HitBulletID": -1, "homingAngle": 0, "hormingStopRange": 0,
            "autoSearchNPCThinkID": 0, "sfxId_Bullet": fx.get("rocket_explosion", -1) if bid == outer else -1, "sfxId_Hit": -1, "sfxId_Flick": -1,
            **SFX_PLAY_OUT,
            **({"intervalCreateBulletId": nxt, "intervalCreateWaitTime": 0.02, "intervalCreateTimeMin": 60, "intervalCreateTimeMax": 60} if nxt > 0 else {})}})
    rows.append({"param": "Bullet", "id": rid, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} rocket", "set": {
        **blank, "atkId_Bullet": rid, "life": round(min(4.0, 120 / max(1.0, rk["speed"])), 3), "dist": 120.0, "initVellocity": rk["speed"],
        "maxVellocity": rk["speed"], "minVellocity": rk["speed"], "gravityInRange": rk.get("gravity", 0), "gravityOutRange": rk.get("gravity", 0),
        "hitRadius": 0.25, "hitRadiusMax": -1,
        "shootAngleYMaxRandom": rk["spread_deg"] * 0.6, "shootAngleXMaxRandom": rk["spread_deg"] * 0.6, "homingAngle": 30, "homingAngleX": 200,
        "hormingStopRange": 5.0, "homingBeginDist": 0, "autoSearchNPCThinkID": r2.ROR2_SEARCH_THINK, **r2.AIM_AT_TARGET, "HitBulletID": outer,
        "sfxId_Bullet": fx.get("rocket", -1), "sfxId_Hit": -1, "sfxId_Flick": -1}})
    rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + rk["judge"], "copy_from": sek_p.DONOR_BEHAVIOR,
                 "set": {"variationId": var, "behaviorJudgeId": rk["judge"], "refType": 1, "refId": rid}})
    if rk.get("gravity"):
        # lobbed bombs: the homing line overrode the arc (the Firebomber's bombs flew straight on, owner 2026-12-13);
        # no homing, gravity only, the band's own launch speed (the default clip flies the middle band's)
        lob = {"homingAngle": 0, "homingAngleX": 0, "hormingStopRange": 0, "autoSearchNPCThinkID": 0, "lockShootLimitAng": 0,
               "shootAngleXMaxRandom": round(rk["spread_deg"] * 0.2, 3)}
        bands = rk.get("bands") or []
        main = next(r for r in rows if r["param"] == "Bullet" and r["id"] == rid)["set"]
        main.update(lob)

        def speed_of(b):  # the grenades' band bullet: constant launch speed, gravity does the arc
            return {"initVellocity": b["speed"], "maxVellocity": max(40.0, b["speed"]), "minVellocity": 0.0, "dist": 9999,
                    "life": round(b["flight"] * 1.6 + 0.5, 3)}
        if bands:
            main.update(speed_of(bands[len(bands) // 2]))
        for b in bands:
            bid = base + b["judge"]
            rows.append({"param": "Bullet", "id": bid, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} lob {b['range']} m",
                         "set": {**main, **speed_of(b)}})
            rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + b["judge"], "copy_from": sek_p.DONOR_BEHAVIOR,
                         "set": {"variationId": var, "behaviorJudgeId": b["judge"], "refType": 1, "refId": bid}})
        return rows
    rows.append(r2.ROR2_SEARCH_ROW)
    return rows


def foot_contacts(key, cfg, clip_name, duration, foot):
    """Times the foot plants in an HD2 locomotion clip (looping): the frame where its height drops into the floor band
    (within 1.5 cm of its lowest) after being lifted (above 3 cm), the loop seam included (sampled at 30 fps from the
    game's own animation). A planted foot's jitter no longer counts as a second step."""
    n = max(2, int(duration * 30))
    hs = []
    for k in range(n + 1):
        p = posed_joint(key, cfg, clip_name, foot, min(duration, k / 30.0))
        if p is None:
            return []
        hs.append(p[1])
    low = min(hs)
    hs = hs[:n]  # the last sample is the loop seam (= the first)
    out, lifted = [], hs[-1] > low + 0.03
    for k in range(n):
        if hs[k] > low + 0.03:
            lifted = True
        elif lifted and hs[k] <= low + 0.015:
            out.append(round(k / 30.0, 3))
            lifted = False
    # at most two plants per foot per cycle, >= 0.3 s apart (jittery walker feet spammed the step sound, owner 2026-11-08)
    kept = []
    for t_ in out:
        if not kept or t_ - kept[-1] >= 0.3:
            kept.append(t_)
    return kept[:2]


GRENADE_BANDS = (12.5, 17.5, 23.0, 30.0)   # upper distance of each throw band (the controller throws at 8 - 30 m)
GRENADE_PITCH = 40.0                        # lob angle; each band's own throw speed lands it mid-band


def lob_aim(position, target_range, pitch):
    """Horizontal distance and unit launch direction from the actual pod to the centre line."""
    x, _, z = position
    dx, dz = -x, -target_range - z
    distance = math.hypot(dx, dz)
    if dz >= 0:
        raise ValueError("lob target must be beyond the launcher")
    th = math.radians(pitch)
    return distance, [math.cos(th) * dx / distance, math.sin(th), math.cos(th) * dz / distance]


def throw_speed(d, h, pitch=GRENADE_PITCH, g=9.81):
    """Launch speed landing `d` metres away from `h` metres up at `pitch` degrees (ballistic, no drag)."""
    th = math.radians(pitch)
    return math.sqrt(g * d * d / (2 * math.cos(th) ** 2 * (d * math.tan(th) + h)))


def grenade_flare_rows(cfg, var, gn, fl, fx):
    """Native grenade and flare bullet chains (2026-11-07: they were DLL overlay sprites - a blinking dot and Minecraft's
    explosion). Grenade: a thrown bullet per band (gravity 9.8, HD2's lob) -> on landing the fuse bullet lies blinking
    for the rest of HD2's 5 s fuse -> three concentric explosion bullets (ExplosionInfo inner 1.2 m / mid / outer 6 m:
    HD2's falloff as 1000 / 550 / 250 summed hits, x5 scale). Flare: up at 40 m/s for 0.5 s (projectile 333), then a
    red flare hangs, slowly falling, while the DLL calls the bot drop."""
    sek_p = r2.sekiro_params
    base = r2.ATK_BASE + var * 1000
    rows = []
    blank = {"HitBulletID": -1, "intervalCreateBulletId": -1, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)},
             **r2.SILENT_BULLET, "homingAngle": 0, "homingAngleX": 0, "hormingStopRange": 0, "autoSearchNPCThinkID": 0,
             "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0, "numShoot": 1, "accelInRange": 0, "accelOutRange": 0,
             "bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1, **NO_PENETRATE}

    def bullet(bid, name, **kw):
        rows.append({"param": "Bullet", "id": bid, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} {name}", "set": {**blank, **kw}})

    def attack(aid, name, dmg, radius, push, stagger_level):
        a = {**r2.ENEMY_ONLY, "atkPhys": dmg // 2, "atkFire": dmg - dmg // 2, "atkMag": 0, "atkThun": 0, "atkStam": max(1, dmg // 6),
             "atkSuperArmor": max(10, dmg // 4), "dmgLevel": stagger_level, "knockbackDist": push, "isDisableParry": 1}
        for i in range(16):
            a.update({f"hit{i}_Radius": 0, f"hit{i}_DmyPoly1": -1, f"hit{i}_DmyPoly2": -1})
        rows.append({"param": "AtkParam_Npc", "id": aid, "copy_from": sek_p.DONOR_ATTACK, "name": f"HD2 {cfg['name']} {name}", "set": {**a, **ENERGY_HIT}})

    def behavior(judge, bid):
        rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + judge, "copy_from": sek_p.DONOR_BEHAVIOR,
                     "set": {"variationId": var, "behaviorJudgeId": judge, "refType": 1, "refId": bid}})
    if gn:
        fuse_id, outer, mid, inner = base + 30, base + 31, base + 32, base + 33
        r_in, r_out = gn["radii"]
        r_mid = round((r_in + r_out) / 2 * 0.8, 2)
        total = gn["damage"]
        tiers = ((inner, r_in, total - round(total * 0.55)), (mid, r_mid, round(total * 0.55) - round(total * 0.25)), (outer, r_out, round(total * 0.25)))
        # outer carries the explosion effect and creates mid, mid creates inner (one creation each, as the RoR2 at-target eruption)
        for k, (bid, r, dmg) in enumerate(tiers):
            attack(bid, f"HE explosion {r} m", dmg, r, round(min(4.0, 1.5 + 2.5 * (1 - k / 2)), 2), 3 if k == 0 else 2)
            nxt = {inner: -1, mid: inner, outer: mid}[bid]
            bullet(bid, f"HE explosion {r} m", atkId_Bullet=bid, life=0.12, dist=0, initVellocity=0, maxVellocity=0, minVellocity=0,
                   gravityInRange=0, gravityOutRange=0, hitRadius=r, hitRadiusMax=-1,
                   sfxId_Bullet=fx.get("explosion", -1) if bid == outer else -1, sfxId_Hit=-1, sfxId_Flick=-1, **SFX_PLAY_OUT,
                   **({"intervalCreateBulletId": nxt, "intervalCreateWaitTime": 0.02, "intervalCreateTimeMin": 60, "intervalCreateTimeMax": 60} if nxt > 0 else {}))
        bullet(fuse_id, "HE grenade fuse", atkId_Bullet=-1, life=round(gn["fuse_left"] + 0.1, 3), dist=0, initVellocity=0, maxVellocity=0, minVellocity=0,
               gravityInRange=0, gravityOutRange=0, hitRadius=0, hitRadiusMax=-1, sfxId_Bullet=fx.get("fuse", -1), sfxId_Hit=-1, sfxId_Flick=-1,
               intervalCreateBulletId=outer, intervalCreateWaitTime=round(gn["fuse_left"], 3), intervalCreateTimeMin=60, intervalCreateTimeMax=60)
        for b_, band in enumerate(gn["bands"]):
            tid = base + 21 + b_
            bullet(tid, f"HE grenade throw {band['range']} m", atkId_Bullet=-1, life=4.0, dist=9999, initVellocity=band["speed"],
                   maxVellocity=40.0, minVellocity=0, gravityInRange=9.81, gravityOutRange=9.81, hitRadius=0.15, hitRadiusMax=-1,
                   shootAngleYMaxRandom=3.0, shootAngleXMaxRandom=2.0, HitBulletID=fuse_id,
                   sfxId_Bullet=fx.get("grenade", -1), sfxId_Hit=-1, sfxId_Flick=-1)
            behavior(band["judge"], tid)
    if fl:
        rise, hang = base + 26, base + 27
        bullet(hang, "flare burning", atkId_Bullet=-1, life=6.0, dist=0, initVellocity=0, maxVellocity=3, minVellocity=0, gravityInRange=0.4,
               gravityOutRange=0.4, hitRadius=0, hitRadiusMax=-1, sfxId_Bullet=fx.get("flare_hang", -1), sfxId_Hit=-1, sfxId_Flick=-1)
        bullet(rise, "flare", atkId_Bullet=-1, life=0.55, dist=9999, initVellocity=40.0, maxVellocity=40.0, minVellocity=0, gravityInRange=9.81,
               gravityOutRange=9.81, hitRadius=0, hitRadiusMax=-1, sfxId_Bullet=fx.get("flare_rise", -1), sfxId_Hit=-1, sfxId_Flick=-1,
               intervalCreateBulletId=hang, intervalCreateWaitTime=0.5, intervalCreateTimeMin=60, intervalCreateTimeMax=60)
        behavior(fl["judge"], rise)
    return rows


def jetpack_rows(cfg, var, jt, fx):
    """Jet Brigade death: a still bullet where the body lies carries the sparking jetpack for its fuse, then creates
    the explosion (outer radius half the blast, creating the inner radius for the rest: explosion 133, 2 / 3 m)."""
    sek_p = r2.sekiro_params
    base = r2.ATK_BASE + var * 1000
    fuse, outer, inner = base + 50, base + 51, base + 52
    rows = []
    blank = {"spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)}, **r2.SILENT_BULLET, "HitBulletID": -1,
             "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0, "numShoot": 1, "accelInRange": 0, "accelOutRange": 0,
             "homingAngle": 0, "hormingStopRange": 0, "autoSearchNPCThinkID": 0, "dist": 0, "initVellocity": 0, "maxVellocity": 0,
             "minVellocity": 0, "gravityInRange": 0, "gravityOutRange": 0, "hitRadiusMax": -1, "sfxId_Hit": -1, "sfxId_Flick": -1,
             "bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1}
    half = jt["blast"] // 2
    for aid, name, dmg in ((outer, "jetpack explosion", jt["blast"] - half), (inner, "jetpack explosion core", half)):
        a = {**r2.ENEMY_ONLY, "atkPhys": dmg // 2, "atkFire": dmg - dmg // 2, "atkMag": 0, "atkThun": 0, "atkStam": max(1, dmg // 6),
             "atkSuperArmor": max(10, dmg // 4), "dmgLevel": 3, "knockbackDist": round(min(3.5, jt["push"] / 12), 2), "isDisableParry": 1}
        for i in range(16):
            a.update({f"hit{i}_Radius": 0, f"hit{i}_DmyPoly1": -1, f"hit{i}_DmyPoly2": -1})
        rows.append({"param": "AtkParam_Npc", "id": aid, "copy_from": sek_p.DONOR_ATTACK, "name": f"HD2 {cfg['name']} {name}", "set": {**a, **ENERGY_HIT}})
    rows.append({"param": "Bullet", "id": inner, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} jetpack core",
                 "set": {**blank, "atkId_Bullet": inner, "life": 0.12, "hitRadius": jt["radii"][0], "sfxId_Bullet": -1, "intervalCreateBulletId": -1}})
    rows.append({"param": "Bullet", "id": outer, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} jetpack explosion",
                 "set": {**blank, **SFX_PLAY_OUT, "atkId_Bullet": outer, "life": 0.12, "hitRadius": jt["radii"][1], "sfxId_Bullet": fx.get("jet_explosion", -1),
                         "intervalCreateBulletId": inner, "intervalCreateWaitTime": 0.02, "intervalCreateTimeMin": 60, "intervalCreateTimeMax": 60}})
    rows.append({"param": "Bullet", "id": fuse, "copy_from": sek_p.VISUALS["emitter"], "name": f"HD2 {cfg['name']} jetpack fuse",
                 "set": {**blank, "atkId_Bullet": -1, "life": round(jt["fuse"] + 0.1, 3), "hitRadius": 0, "sfxId_Bullet": fx.get("jet_fuse", -1),
                         "intervalCreateBulletId": outer, "intervalCreateWaitTime": round(jt["fuse"], 3), "intervalCreateTimeMin": 60, "intervalCreateTimeMax": 60}})
    rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + jt["judge"], "copy_from": sek_p.DONOR_BEHAVIOR,
                 "set": {"variationId": var, "behaviorJudgeId": jt["judge"], "refType": 1, "refId": fuse}})
    return rows


EYE_LIFE, EYE_STEP = 0.6, 0.5


# the visual donor bullet (sekiro_params VISUALS["emitter"] 10301000) penetrates characters, objects and the map: HD2
# bolts / rockets stop where they hit, and a thrown grenade must land (its HitBulletID starts the fuse)
NO_PENETRATE = {"isPenetrateChr": 0, "isPenetrateObj": 0, "isPenetrateMap": 0}
# an explosion bullet lives 0.12 s; with sfx delete type 1 (Deletion) its effect died with it - the fireballs, embers and
# smoke never showed, only the first flash (in game 2026-11-08). 0 = Emitter Stopped: the particles play out.
SFX_PLAY_OUT = {"bulletSfxDeleteType_byHit": 0, "bulletSfxDeleteType_byLifeDead": 0, "bulletSfxDeleteType_byForceErase": 0}
# hit effect of every HD2 shot / explosion: the melee donor attack (4600350: material 3, Strike) sprayed Nightreign blood
# geysers off the player at every bolt (in game 2026-11-07); Nightreign's own projectiles mostly use material 6,
# Standard, with a special attribute - HD2's lasers / fire / explosions burn: Fire
ENERGY_HIT = {"atkMaterial": 6, "atkAttribute": 3, "spAttribute": 11}
# bolts: the same without the Fire attribute - with it the player's body showed Nightreign's burn glow at every laser hit
# (in game 2026-11-08); (6, 0, 3) is what 1139 native bullet attacks use
BOLT_HIT = {"atkMaterial": 254, "atkAttribute": 3, "spAttribute": 0}  # 6 + no attribute brought the blood geysers back (2026-11-08); 254: no native hit effect, only ours


METAL_HIT = {"materialSe1": 140, "materialSfx1": 114, "materialSe_Weak1": 112, "materialSfx_Weak1": 115,
             "materialSe2": 139, "materialSfx2": 112, "materialSe_Weak2": 139, "materialSfx_Weak2": 112}


def launch_dummy(did, name, pos, direction, cfg, bone=0):
    """A bullet-launch dummy: the launch direction in Forward, a perpendicular (tilted up) in Upward. Settled in game
    2026-11-07 by an A/B: with the direction in Upward the Trooper's bolts and the Rocket Devastator's rockets went
    straight up; the Devastator (direction in Forward) shot level and hit."""
    import math as m_
    dx, dy, dz = direction
    n_ = m_.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    d = [round(dx / n_, 4), round(dy / n_, 4), round(dz / n_, 4)]
    h = m_.hypot(d[0], d[2])
    perp = [round(-d[0] * d[1] / h, 4), round(h, 4), round(-d[2] * d[1] / h, 4)] if h > 1e-4 else [0.0, 0.0, -1.0]
    return {"id": did, "name": name, "bone": bone, "position": pos, "forward": d, "up": perp}


FIRE_BASES = ("Aim", "WalkF", "WalkB", "WalkL", "WalkR")
FIRE_OFFSET = 100  # FireAim = Aim + 100 ...
BAND_OFFSET, BAND_STEP, BAND_DUMMY = 300, 100, 170  # aim band k: fire clip = base + 300 + 100 k, muzzles 170 + 2 k (+1)
CHEST = 1.2


def aim_bands(height, tol=0.45, near=4.0, far=40.0, cap=5):
    """Distance bands for a gun whose muzzle stands `height` m up (2026-12-14). A native bullet leaves along its fixed
    launch dummy, so one pitch reaches the player's chest at one distance only: the old single pitch (chest at 15 m,
    the drop clamped to 2 m) put the Factory Strider's chin guns (5.3 m) 3-4 m over the player inside 15 m and the
    tanks' / striders' cannons (2.7-2.9 m) over his head up close (owner 2026-12-13: "projectiles miss" / "go above my
    head"). Each band gets its own muzzle dummies pitched at chest height for the band's middle distance and its own
    fire clips; the controller picks the band by distance when a burst starts. Geometric bands sized so the shot stays
    within ~`tol` m of the chest across the band (capped at `cap` bands). [] = one pitch is close enough (humanoids)."""
    drop = height - CHEST
    if drop <= tol * 1.6:
        return []
    r = min(0.6, tol / drop)
    q = (1 + r) / (1 - r)
    n = min(cap, max(2, math.ceil(math.log(far / near) / math.log(q))))
    edges = [near * (far / near) ** (i / n) for i in range(n + 1)]
    out = []
    for i in range(n):
        lo, hi = (0.0 if i == 0 else edges[i]), (999.0 if i == n - 1 else edges[i + 1])
        aim = edges[1] * 0.6 if i == 0 else edges[n - 1] * 1.35 if i == n - 1 else math.sqrt(edges[i] * edges[i + 1])
        out.append({"max": round(hi, 2), "aim": round(aim, 2)})
    return out


def pitched(fwd_xz, height, dist):
    """A launch direction from `fwd_xz` (level) pitched down to cross chest height `dist` m out (level from below it)."""
    p_ = math.atan2(max(0.0, height - CHEST), dist)
    return [round(fwd_xz[0] * math.cos(p_), 4), round(-math.sin(p_), 4), round(fwd_xz[2] * math.cos(p_), 4)]


def blend_seconds(name, cfg):
    """TAE 16 blend-in length for an HD2 clip (HD2's state machine cross-fades its locomotion / actions over ~0.2-0.3 s;
    Nightreign natives use 0.17-0.33 s). Fire variants of a walk start on the walk's own loop seam (same pose): short.
    Bot-drop falling starts in mid-air: none. Roster "blend_s" {clip name: seconds} overrides."""
    over = (cfg.get("blend_s") or {}).get(name)
    if over is not None:
        return float(over)
    vehicle = bool(cfg.get("lift_m")) or any((c or {}).get("proc") for c in cfg.get("clips", {}).values())
    if name.startswith("Fire") and any(name[4:].startswith(b_) for b_ in FIRE_BASES):  # (+ any aim-band variants)
        return 0.1
    if name == "SpawnFalling":
        return 0.0
    if name == "SpawnLanding":
        return 0.08
    if name.startswith("Stagger"):
        return 0.1
    if name.startswith("Melee"):
        return 0.15
    if name.startswith("Turn"):
        return 0.2
    if name in ("Death", "Stunned", "Leap", "Reload", "FireFlare") or name.startswith(("Grenade", "FireRockets")):
        return 0.2
    return 0.35 if vehicle else 0.25


def roster():
    return json.loads((ROOT / "data/hd2_roster.json").read_text())


def build(key, install=False, reextract=False):
    cfg = roster()["units"][key]
    dst, size = cfg["dst"], cfg.get("size", "human")
    src = OUT / key
    if reextract or not (src / "model.json").exists():
        subprocess.run([sys.executable, str(HERE / "hd2_extract.py"), key], check=True)
    if reextract or not (src / "hd2_gameplay.json").exists():
        subprocess.run([sys.executable, str(HERE / "hd2_gameplay.py"), key], check=True, stdout=subprocess.DEVNULL)
    hp_scale, dmg_scale = pipeline_scale("hd2", "hp"), pipeline_scale("hd2", "attack")
    work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build(key, work)
    report = {"model": key, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((src / "model.json").read_text())
        meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}
        game = json.loads((src / "hd2_gameplay.json").read_text())
        clip = {v["name"]: k for k, v in meta.items()}
        hurt = clip.get("StaggerB", clip["Idle"])
        loco = {"idle": clip["Idle"], "walk": clip.get("Walk", clip["WalkF"]), "run": clip.get("Run", clip["WalkF"]),
                "death": clip["Death"], "hurt": hurt, "stun": clip.get("Stunned", hurt), "spawn": None}
        graph_roles, native_states = r2.roles(loco, size, "none")

        # clips: the locomotion cycles move at their own root travel (constant, along their direction)
        clip_dir = work / "clips"
        shutil.copytree(src / "clips", clip_dir)
        for cid, m in meta.items():
            ov = (cfg["clips"].get(m["name"]) or {}).get("travel_override")
            if ov and m.get("duration"):
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                ror2_controller.set_root_motion(c, float(ov[0]) / float(m["duration"]), float(ov[1]) / float(m["duration"]))
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))
                continue
            if m.get("travel_mps", 0) > 0:
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                d = m.get("travel_dir", [0.0, -1.0])
                ror2_controller.set_root_motion(c, d[0] * float(m["travel_mps"]), d[1] * float(m["travel_mps"]))
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))

        # melee: a TAE attack window at each punch's strike frame, an AtkParam sphere ahead of the chest
        weapons = game["weapons"]
        melee = game.get("melee") or {}
        events, sources = {}, []
        judge = 10
        # the strike sphere where the blow lands: ~60 % of the melee range out, radius ~45 % (the old 0.85 m / 0.75 m box
        # never reached a player standing at the big units' stand-off - "melee does nothing", owner 2026-11-08)
        mrange_ = float(cfg.get("melee_range", 2.4))
        mreach_ = max(0.85, mrange_ * 0.6)
        mrad_ = max(0.75, mrange_ * 0.45)
        mh_ = max(1.1, min(2.2, float(cfg.get("capsule_height", 1.85)) * 0.45))
        model["dummies"].append({"id": 110, "name": "Attack110", "bone": 0, "position": [0.0, round(mh_, 3), round(-mreach_, 3)],
                                 "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        model["dummy_names"]["Attack110"] = 110
        melee_clips = [n for n in ("Melee", "Melee2") if n in clip]
        melee_strikes = {}  # clip name -> every blow's time (hd2.json melee.strikes: the DLL's swing sounds)
        multi_hit = False
        if melee and melee_clips:
            for n in melee_clips:
                ts_ = [float(x) for x in (cfg.get("strikes") or {}).get(n, [])] or strike_times(key, cfg, n)
                if len(ts_) < 2:  # one blow: the tuned single strike frame (wrist reach / fastest limb)
                    ts_ = [float(meta[clip[n]].get("hit_time", 0.6))]
                melee_strikes[n] = [round(x, 4) for x in ts_]
                for k_, t in enumerate(ts_):
                    # a multi-blow clip (Berserker chainsaws): every blow but the last only nudges (judge 11), so the
                    # player is still in reach for the next one; the last carries the unit's knockback (judge 10)
                    j_ = judge if k_ == len(ts_) - 1 else judge + 1
                    multi_hit = multi_hit or j_ != judge
                    events.setdefault(clip[n], []).append({"type": 1, "start": round(max(0.0, t - 0.08), 4), "end": round(t + 0.1, 4),
                                                           "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": j_}]})
            report["melee_strikes"] = melee_strikes
            sources.append({"judge": judge, "kind": "melee", "state": f"HELLDIVERS 2 {cfg['name']} melee", "damage": round(melee["damage"] * dmg_scale),
                            # a Devastator / Hulk / Berserker blow throws the diver clear in HD2; with the old <= 2 m push the
                            # punch's own lunge left the Devastator standing inside the player (0.8 m, in game 2026-11-07)
                            "dummy": 110, "knockback": float(cfg.get("melee_knockback", round(min(2.0, max(0.3, melee.get("push", 10) / 15)), 2))),
                            **({"dmg_level": 3} if cfg.get("melee_knockback") else {}),
                            "radius": round(mrad_, 2),
                            "hitbox": [{"radius": round(mrad_, 2), "dummies": [110, -1]}], "element": "physical"})
            if multi_hit:  # the leading blows of a multi-blow clip: same damage, a short push, a flinch
                sources.append({**sources[-1], "judge": judge + 1, "state": f"HELLDIVERS 2 {cfg['name']} melee (leading blow)",
                                "knockback": 0.3, "dmg_level": 8})

        # the impact host's strikes: the gun's bolt and the grenade's falloff tiers
        strikes = []
        # the main gun: the first projectile / spray weapon that does not explode (exploding launchers are rockets)
        gun = next((w for w in weapons if "flare" not in w["entity"] and (w.get("kind") in ("projectile", "spray") or
                    (w.get("kind") == "throwable" and w.get("rpm") and (w.get("projectile") or {}).get("type"))) and
                    not is_rocket(w)), None)
        nade = next((w for w in weapons if w.get("kind") == "throwable"), None)
        weapon_cfg, grenade_cfg = None, None
        if gun:
            pdmg = gun["projectile"]["damage"]
            mag = int(gun.get("magazine", 30))
            name = f"hd2_{key}_bolt"
            strikes.append({"name": name, "kind": "melee", "clips": [f"Strike{''.join(w.title() for w in name.split('_'))}"],
                            "start": 0.0, "end": 0.1, "damage_nr": round(pdmg["damage"] * dmg_scale * float(cfg.get("hit_damage_factor", 0.5 if gun.get("kind") == "spray" else 1.0))),
                            "element": "fire" if pdmg.get("element") == 1 else "physical",
                            "radius": 0.6, "knockback": round(min(1.5, pdmg.get("push", 15) / 20), 2), "forward": 1.6,
                            "comment": f"HELLDIVERS 2 {cfg['name']} {gun['entity'].split('/')[-1]}: projectile {pdmg['damage']} x{dmg_scale:g}"})
            spray = gun.get("kind") == "spray"
            mag = int(cfg.get("magazine", mag))
            weapon_cfg = {"rpm": float(cfg.get("rpm", 300 if spray else gun["rpm"])), "burst": int(cfg.get("burst", 8 if spray else min(5, mag))),
                          "burst_delay": float(cfg.get("burst_delay", 1.5 if spray else 3.2)),
                          "magazine": mag, "spread_mrad": float((gun.get("spread_mrad") or [150])[0]),
                          "pellets": int(gun["projectile"].get("count") or 1),
                          "speed": gun["projectile"]["speed"], "gravity": gun["projectile"]["gravity"], "drag": gun["projectile"]["drag"],
                          "lifetime": gun["projectile"]["lifetime"] or 6.0, "aim_time": game["ai"]["combat"]["aim_time"],
                          "tracer": [255, 140, 30, 200, 0.45] if spray else [255, 70, 30, 235, 0.07],
                          "impact": strikes[-1]["clips"][0], **muzzle_of(src, cfg.get("muzzle_joint") or gun.get("attach") or "attach_r_hand",
                                                                         float(cfg.get("muzzle_reach", 0.6)))}
        if nade and not ((nade.get("explosion") or {}).get("damage")):  # a throwable without a damage record (smoke): no grenade
            nade = None
        if nade:
            ex = nade["explosion"]
            tiers = []
            for k, f in enumerate((1.0, 0.55, 0.25)):  # inner radius full damage, falling off to the outer
                name = f"hd2_{key}_grenade_{k}"
                strikes.append({"name": name, "kind": "melee", "clips": [f"Strike{''.join(w.title() for w in name.split('_'))}"],
                                "start": 0.0, "end": 0.1, "damage_nr": round(ex["damage"]["damage"] * f * dmg_scale), "element": "fire",
                                "radius": 0.9, "knockback": round(min(3.0, ex["damage"].get("push", 40) / 15 * f), 2), "forward": 1.6,
                                "comment": f"HELLDIVERS 2 {cfg['name']} HE grenade: {ex['damage']['damage']} x{f:g} x{dmg_scale:g}"})
                tiers.append(strikes[-1]["clips"][0])
            grenade_cfg = {"fuse": nade.get("fuse_s", 5.0), "radii": [ex["inner_radius"], ex["outer_radius"]], "impacts": tiers,
                           "interval": float(cfg.get("grenade_interval", 25)), "range": [8.0, 30.0], "chance": 0.35,
                           "release": round(float(cfg.get("grenade_release", 1.05)), 3), "throw_speed": 12.0}

        # Native gun fire (2026-11-07, owner: "the lasers look awful"): every shot is a native bullet carrying HD2's bolt
        # as an FXR (hd2_fx.py), fired by TAE events on "fire" variants of the aim / combat-walk clips, so the bots
        # shoot while standing, advancing, strafing or backing off (HD2 bots fire on the move). The DLL picks the fire
        # variant of whatever it is doing for the burst's length; the shots come from dummies at the gun's real muzzle.
        bullet_rows, native_fire, fx_report = [], None, {"family": None}
        import hd2_fx
        rockets = (body_rockets(cfg) or mounted_rockets(cfg, weapons)) if "Aim" in clip else None
        wants_flare = cfg.get("flare", True) and any("flare" in w_["entity"] for w_ in weapons) and "Aim" in clip
        wants_nade = bool(grenade_cfg) and "Grenade" in clip and not cfg.get("overlay_grenades")
        wants_landing = "SpawnLanding" in clip
        death_scale = 1.0 if size == "human" else 2.0
        jetpack = next((w_ for w_ in weapons if w_.get("kind") == "throwable" and ("jumppack" in w_["entity"] or "jetpack" in w_["entity"])), None)
        wants_jet = bool(jetpack) and "Leap" in clip
        # the red eyes: a glow on the eye joint for each clip but the death (one effect per distinct clip length, as the
        # RoR2 body effects - a resident SpEffect's midst effect never drew in Nightreign)
        skel_ = json.loads((src / "skeleton.json").read_text())["bones"]
        eye_bone = next((i_ for i_, b_ in enumerate(skel_) if b_["name"] == "attach_fx_eye"), None)
        # one short glow (EYE_LIFE) re-spawned every EYE_STEP seconds through each clip: an interrupted clip leaves at
        # most one overlapping copy (clip-long copies stacked up in game, 2026-11-07)
        eye_clips = {}
        if eye_bone is not None and not cfg.get("no_eye_glow"):
            eye_clips = {cid_: EYE_LIFE for cid_, m_ in meta.items() if m_["name"] != "Death" and float(m_.get("duration") or 0) > 0}
        eye_scale = 1.0 if size == "human" else 1.8
        # every unit gets at least its death sparks / smoke, so the effect binder is always built
        fx_report = hd2_fx.stage(key, dst, gun if (gun and weapon_cfg and not cfg.get("overlay_bolts")) else None, work, b,
                                 grenade=grenade_cfg["radii"][1] if wants_nade else None, flare=wants_flare,
                                 rocket={"radius": rockets["explosion"]["outer_radius"], "colours": rockets["colours"]} if rockets else None,
                                 landing=wants_landing, death=death_scale, jet=jetpack["explosion"]["outer_radius"] if wants_jet else None,
                                 eyes=sorted(set(eye_clips.values())), eye_scale=eye_scale, bolt_style=cfg.get("bolt_style", "trail"))
        if eye_clips:
            import numpy as np_
            m4 = np_.eye(4)
            chain, k_ = [], eye_bone
            while k_ >= 0:  # bind world of the eye joint (Nightreign model space) from the skeleton's locals
                chain.append(k_)
                k_ = skel_[k_]["parent"]
            for k_ in reversed(chain):
                b_ = skel_[k_]
                x, y, z, w = b_["r"]
                r_ = np_.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
                l_ = np_.eye(4)
                l_[:3, :3] = r_ * np_.asarray(b_["s"][:3])
                l_[:3, 3] = b_["t"][:3]
                m4 = m4 @ l_
            model["dummies"].append({"id": 153, "name": "Eyes", "bone": eye_bone, "position": [round(float(v_), 4) for v_ in m4[:3, 3]],
                                     "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
            model["dummy_names"]["Eyes"] = 153
            # (the TAE events go on every clip just before packing, derived fire / throw / flare / rocket clips included)
        if gun and weapon_cfg and not cfg.get("overlay_bolts"):
            muzzles = gun_muzzles(key, cfg, gun) or [[-weapon_cfg["muzzle_right"], weapon_cfg["muzzle_height"], -weapon_cfg["muzzle_forward"]]]
            muzzle_ids = []

            def level_dir(m, cross):  # off-centre / twin guns: toed in to cross the centre line `cross` m out
                if len(muzzles) > 1 or abs(m[0]) > 0.25:
                    vx, vz = -m[0], -cross - m[2]
                    n_ = math.hypot(vx, vz)
                    return [vx / n_, 0.0, vz / n_]
                return [0.0, 0.0, -1.0]
            # distance bands (aim_bands): tall guns only; a hand-held flamer's dummy follows the hand (no bands)
            bands_ = [] if gun.get("kind") == "spray" or cfg.get("aim_bands") is False else \
                aim_bands(max(m_[1] for m_ in muzzles[:2]), cap=int(cfg.get("aim_band_cap", 5)))
            band_ids = [[] for _ in bands_]
            for i, m in enumerate(muzzles[:2]):
                did = 120 + i
                # pitched down to cross chest height (1.2 m) 15 m out: the bullets' pitch homing aimed at the player's
                # feet (the character origin) and the bolts struck the ground at them (in game 2026-11-07); homing in
                # pitch is now weak (terrain height only) and the shot itself carries the aim. (The old 2 m drop clamp
                # is gone: it sent tall guns' shots metres over the player.)
                fwd = pitched(level_dir(m, 10.0), m[1], 15.0)
                for k_, band_ in enumerate(bands_):
                    bd_ = BAND_DUMMY + 2 * k_ + i
                    model["dummies"].append(launch_dummy(bd_, f"Muzzle{i}Band{k_}", m, pitched(level_dir(m, band_["aim"]), m[1], band_["aim"]), cfg))
                    model["dummy_names"][f"Muzzle{i}Band{k_}"] = bd_
                    band_ids[k_].append(bd_)
                hand_ = gun.get("attach") if gun.get("kind") == "spray" else None
                bone_ = next((i_ + 0 for i_, b_ in enumerate(json.loads((src / "skeleton.json").read_text())["bones"]) if b_["name"] == hand_), 0) if hand_ else 0
                bm_ = gun_muzzle_bind(key, cfg, gun) if bone_ else None
                if bone_ and bm_:
                    model["dummies"].append({**launch_dummy(did, f"Muzzle{i}", bm_[0], bm_[1], cfg), "bone": bone_})
                else:
                    model["dummies"].append(launch_dummy(did, f"Muzzle{i}", m, fwd, cfg))
                model["dummy_names"][f"Muzzle{i}"] = did
                muzzle_ids.append(did)
            # flamers: three bullets per HD2 shot (a third of the damage each), each carrying a flame tongue - at 5 bullets / s
            # the fire was isolated blobs (in game 2026-11-07); the controller's burst counts the sub-shots
            sub_ = 3 if gun.get("kind") == "spray" else 1
            interval = 60.0 / max(1.0, weapon_cfg["rpm"]) / sub_
            if sub_ > 1:
                weapon_cfg["burst"] = int(weapon_cfg["burst"]) * sub_
            fire_judge = 20
            fire_clips = {}
            manifest_path = clip_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text())

            def make_fire_clip(name, cid, fid, dummies_, label_):
                # vehicles: the base's recoil clip (turret kick / salvo shake, hd2_extract.procedural) fires instead
                src_cid = clip.get(f"{name}Recoil", cid)
                c = json.loads((clip_dir / f"{src_cid}.json").read_text())
                c.update(anim_id=fid, nr_name=f"a000_{fid:06d}")
                (clip_dir / f"{fid}.json").write_text(json.dumps(c))
                entry = next(e for e in manifest["clips"] if e["anim_id"] == cid)
                manifest["clips"].append({**entry, "anim_id": fid})
                meta[fid] = {**meta[cid], "name": label_, "loop": True, "events": []}
                dur = float(meta[cid]["duration"])
                evs = events.setdefault(fid, [])
                k = 0
                # walking fire variants: the controller switches walk <-> fire walk only at the loop seam (both start on
                # the same frame: no stride hitch - owner 2026-11-08 "they stop their walking animation for a moment"),
                # so a moving variant shoots just the burst from its start, not the whole cycle
                burst_n = int(weapon_cfg["burst"])
                cap_ = burst_n if name != "Aim" and burst_n * interval < dur - 0.02 else 64
                while k * interval < dur - 0.02 and k < min(64, cap_):  # one shot per RPM interval
                    t = round(k * interval, 4)
                    dmy = dummies_[k % len(dummies_)]
                    evs.append({"type": 2, "start": t, "end": round(t + 0.05, 4), "set": [{"offset": 0, "i32": dmy}, {"offset": 8, "i32": fire_judge}]})
                    if fx_report.get("ids", {}).get("muzzle"):
                        evs.append({"type": 96, "start": t, "end": round(min(dur, t + 0.08), 4),
                                    "set": [{"offset": 0, "i32": fx_report["ids"]["muzzle"]}, {"offset": 4, "i32": dmy}, {"offset": 13, "u8": 1}]})
                    k += 1
            band_clips = [{} for _ in bands_]
            for name in FIRE_BASES:
                if name not in clip:
                    continue
                cid = clip[name]
                # the default variant (base + 100, chest at 15 m) and one per aim band (base + 300 + 100 k)
                for k_b, (fid, dummies_, label_) in enumerate([(cid + FIRE_OFFSET, muzzle_ids, f"Fire{name}")] +
                                                              [(cid + BAND_OFFSET + BAND_STEP * kb_, band_ids[kb_], f"Fire{name}Band{kb_}")
                                                               for kb_ in range(len(bands_))]):
                    make_fire_clip(name, cid, fid, dummies_, label_)
                    if k_b == 0:
                        fire_clips[name] = fid
                    else:
                        band_clips[k_b - 1][name] = fid
            manifest_path.write_text(json.dumps(manifest))
            clip = {v["name"]: k_ for k_, v in meta.items()}
            spray = gun.get("kind") == "spray"
            p = gun["projectile"]
            speed = float(cfg.get("native_speed", 27.0 if spray else p["speed"]))
            reach = float(cfg.get("native_range", 7.0 if spray else 150.0))
            if key == "shotgun_trooper":
                reach = speed * p["lifetime"]
            if spray or key == "shotgun_trooper":
                weapon_cfg["range_m"] = reach
            spread_deg = math.degrees(float((gun.get("spread_mrad") or [150])[0]) / 1000.0) / 2.0 * float(cfg.get("spread_factor", 0.6))
            dmg = round(p["damage"]["damage"] * dmg_scale * float(cfg.get("hit_damage_factor", 0.5 if spray else 1.0)) / sub_)
            native_fire = {"judge": fire_judge, "speed": speed, "reach": reach, "spread_deg": round(spread_deg, 2), "damage": dmg,
                           "pellets": int(p.get("count") or 1), "spray": spray, "fx": fx_report.get("ids", {}),
                           "radius": 0.6 if spray else (0.25 if fx_report.get("family") == "heavy" else 0.14),
                           "push": p["damage"].get("push", 15)}
            weapon_cfg.update(native=True, fire_clips={k_: v for k_, v in fire_clips.items()}, shot_interval=round(interval, 4),
                              muzzles=muzzles, fx=fx_report.get("ids", {}), family=fx_report.get("family"),
                              **({"fire_bands": [{**b_, "clips": c_} for b_, c_ in zip(bands_, band_clips)]} if bands_ else {}))

        # Native grenade / flare (clips: Grenade + 189 + band = 3200.. per throw band, FireFlare = 3210 from Aim)
        native_gn, native_fl = None, None
        manifest_path = clip_dir / "manifest.json"

        def clip_copy(src_name, fid, new_name):
            cid = clip[src_name]
            c = json.loads((clip_dir / f"{cid}.json").read_text())
            c.update(anim_id=fid, nr_name=f"a000_{fid:06d}")
            (clip_dir / f"{fid}.json").write_text(json.dumps(c))
            man = json.loads(manifest_path.read_text())
            man["clips"].append({**next(e for e in man["clips"] if e["anim_id"] == cid), "anim_id": fid})
            manifest_path.write_text(json.dumps(man))
            meta[fid] = {**meta[cid], "name": new_name, "events": []}
            return float(meta[cid]["duration"])
        if wants_nade and fx_report.get("ids", {}).get("explosion"):
            release, hand = throw_release(key, cfg, float(meta[clip["Grenade"]]["duration"]))
            if cfg.get("grenade_release"):
                release = float(cfg["grenade_release"])
            hand = hand or [-0.3, 1.7, -0.3]
            grenade_cfg["release"] = release
            th = math.radians(GRENADE_PITCH)
            model["dummies"].append(launch_dummy(130, "GrenadeHand", hand, [0.0, math.sin(th), -math.cos(th)], cfg))
            model["dummy_names"]["GrenadeHand"] = 130
            bands, lo = [], float(grenade_cfg["range"][0])
            for b_, hi in enumerate(GRENADE_BANDS):
                mid = (lo + hi) / 2
                fid = 3200 + b_
                clip_copy("Grenade", fid, f"Grenade{b_}")
                meta[fid]["loop"] = False
                events.setdefault(fid, []).append({"type": 2, "start": round(release, 4), "end": round(release + 0.05, 4),
                                                   "set": [{"offset": 0, "i32": 130}, {"offset": 8, "i32": 21 + b_}]})
                v_ = throw_speed(mid, max(0.5, hand[1]))
                vy_ = v_ * math.sin(th)
                flight_ = (vy_ + math.sqrt(vy_ * vy_ + 2 * 9.81 * max(0.5, hand[1]))) / 9.81
                bands.append({"max": hi, "clip": fid, "judge": 21 + b_, "range": round(mid, 1), "speed": round(v_, 2), "flight": round(flight_, 2)})
                lo = hi
            flight = 2 * math.sin(th) * max(b_["speed"] for b_ in bands) / 9.81
            native_gn = {"bands": bands, "radii": grenade_cfg["radii"], "damage": round(nade["explosion"]["damage"]["damage"] * dmg_scale),
                         "fuse_left": round(max(1.0, float(grenade_cfg["fuse"]) - release - flight), 2)}
            grenade_cfg.update(native=True, bands=[{"max": x["max"], "clip": x["clip"], "flight": x["flight"]} for x in bands],
                               fuse_left=native_gn["fuse_left"])
        if wants_flare and fx_report.get("ids", {}).get("flare_rise"):
            hand = posed_joint(key, cfg, "Aim", "attach_l_hand", 0.25) or [0.3, 1.4, -0.3]
            model["dummies"].append(launch_dummy(128, "FlareGun", hand, [0.0, 0.9659, -0.2588], cfg))
            model["dummy_names"]["FlareGun"] = 128
            clip_copy("Aim", 3210, "FireFlare")
            meta[3210]["loop"] = False
            events.setdefault(3210, []).append({"type": 2, "start": 0.25, "end": 0.3, "set": [{"offset": 0, "i32": 128}, {"offset": 8, "i32": 26}]})
            native_fl = {"judge": 26}
        if fx_report.get("ids", {}).get("death"):  # the bot going down: sparks + smoke from the chest
            chest = model["dummy_names"].get("Chest", model["dummy_names"].get("Head", 100))
            events.setdefault(clip["Death"], []).append({"type": 96, "start": 0.0, "end": 0.1,
                                                         "set": [{"offset": 0, "i32": fx_report["ids"]["death"]}, {"offset": 4, "i32": chest}, {"offset": 13, "u8": 1}]})
        if wants_landing and fx_report.get("ids", {}).get("landing"):  # bot drop: dust where the feet hit
            model["dummies"].append({"id": 150, "name": "Ground", "bone": 0, "position": [0.0, 0.05, 0.0], "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
            model["dummy_names"]["Ground"] = 150
            events.setdefault(clip["SpawnLanding"], []).append({"type": 96, "start": 0.0, "end": 0.1,
                                                                "set": [{"offset": 0, "i32": fx_report["ids"]["landing"]}, {"offset": 4, "i32": 150}, {"offset": 13, "u8": 0}]})
        native_jet, leap_cfg = None, None
        if wants_jet and fx_report.get("ids", {}).get("jet"):
            bones_ = json.loads((src / "skeleton.json").read_text())["bones"]
            bi = next((i_ for i_, b_ in enumerate(bones_) if b_["name"] == "attach_backpack"), 0)
            pack = posed_joint(key, cfg, "Idle", "attach_backpack", 0.0) or [0.0, 1.4, 0.3]
            model["dummies"].append({"id": 152, "name": "Jetpack", "bone": bi, "position": pack, "forward": [0.0, 0.0, 1.0], "up": [0.0, 1.0, 0.0]})
            model["dummies"].append(launch_dummy(151, "FallenPack", [0.0, 0.3, 0.8], [0.0, 0.0, -1.0], cfg))
            model["dummy_names"].update(Jetpack=152, FallenPack=151)
            # thrust while airborne in HD2's Rocket_Jump (the pelvis leaves the ground ~0.5 s in, lands ~2.3 s)
            events.setdefault(clip["Leap"], []).append({"type": 96, "start": 0.5, "end": 0.6,
                                                        "set": [{"offset": 0, "i32": fx_report["ids"]["jet"]}, {"offset": 4, "i32": 152}, {"offset": 13, "u8": 1}]})
            # dying: the jetpack's 3 s fuse starts where the body lies, then it explodes (HD2 conscript_jumppack)
            dd_ = float(meta[clip["Death"]]["duration"])
            t_fall = round(max(0.0, dd_ - 1.6), 3)
            events.setdefault(clip["Death"], []).append({"type": 2, "start": t_fall, "end": round(t_fall + 0.05, 3),
                                                         "set": [{"offset": 0, "i32": 151}, {"offset": 8, "i32": 29}]})
            ex_ = jetpack["explosion"]
            native_jet = {"judge": 29, "fuse": max(0.5, float(jetpack.get("fuse_s", 3.0))),
                          "radii": [ex_["inner_radius"], ex_["outer_radius"]], "blast": round(ex_["damage"]["damage"] * dmg_scale),
                          "push": ex_["damage"].get("push", 40)}
            leap_cfg = {"clip": "Leap", "range": [12.0, 35.0], "cooldown": [6.0, 11.0], "chance": 0.6,  # estimate: HD2 has no jump-AI data in the files read; Jet Brigade jet in often
                        "death_explode_s": round(t_fall + native_jet["fuse"], 3)}
        native_rk, rockets_cfg = None, None
        if rockets and fx_report.get("ids", {}).get("rocket"):
            pods = [posed_joint(key, cfg, "Aim", j_, 0.0) for j_ in rockets["pods"]]
            if rockets.get("weapon"):  # a launcher with its own model (Barrager turret): leave from its muzzle
                pods = gun_muzzles(key, cfg, rockets["weapon"]) or pods
            pods = [p_ for p_ in pods if p_] or [[0.0, 2.3, -0.4]]
            pod_ids = []
            # lobbed bombs: homing bullets fly the homing line, not an arc - the Firebomber's bombs flew straight on into
            # the distance (owner 2026-12-13). Like the grenades: no homing, gravity, a fixed launch angle and one clip +
            # bullet speed per distance band, picked by the controller (rockets.bands)
            lob_pitch_ = float(cfg.get("lob_pitch", 60.0 if cfg.get("lob_high") else 35.0))
            for i_, p_ in enumerate(pods[:2]):
                # pitched to cross chest height 15 m out, as the gun muzzles (level from 2.5 m they flew over the player)
                pp_ = math.atan2(max(0.0, p_[1] - CHEST), 15.0)  # (the old 2 m drop clamp sent tall pods' rockets over the player)
                if rockets.get("gravity"):  # a lobbed bomb (Firebomber, Barrager): a fixed lob angle, each band its own speed
                    pp_ = -math.radians(lob_pitch_)
                model["dummies"].append(launch_dummy(140 + i_, f"RocketPod{i_}", [p_[0], p_[1], p_[2] - 0.2], [0.0, -math.sin(pp_), -math.cos(pp_)], cfg))
                model["dummy_names"][f"RocketPod{i_}"] = 140 + i_
                pod_ids.append(140 + i_)
            salvo = int(cfg.get("rocket_salvo", 6))
            gap = 60.0 / max(1.0, rockets["rpm"])
            dur = clip_copy("Aim", 3220, "FireRockets")
            meta[3220]["loop"] = False
            if 0.25 + (salvo - 1) * gap > dur - 0.1:  # a TAE event past the clip's end never fires: the Firebomber (30 RPM x 3
                # in a 1 s clip) threw 1 bomb of 3, the Factory Strider 4 rockets of 6 - the salvo is packed into the clip
                gap = max(0.12, (dur - 0.35) / max(1, salvo - 1)) if salvo > 1 else gap
                print(f"{key}: rocket salvo packed into the {dur:.2f} s clip ({gap:.2f} s apart)", flush=True)
            for k_ in range(salvo):
                t_ = round(0.25 + k_ * gap, 4)
                events.setdefault(3220, []).append({"type": 2, "start": t_, "end": round(t_ + 0.05, 4),
                                                    "set": [{"offset": 0, "i32": pod_ids[k_ % len(pod_ids)]}, {"offset": 8, "i32": 28}]})
            if 0.25 + (salvo - 1) * gap > dur:
                print(f"WARNING {key}: rocket salvo {0.25 + salvo * gap:.2f} s outlasts the Aim clip ({dur:.2f} s)", flush=True)
            lob_bands_ = []
            if rockets.get("gravity"):
                g_ = float(rockets["gravity"])
                th_ = math.radians(lob_pitch_)
                h_ = max(0.3, max(p_[1] for p_ in pods[:2]))
                r_lo, r_hi = (float(x) for x in cfg.get("rocket_range", [10.0, 60.0]))
                # Bound the range error to half a band on level ground.
                spacing = max(2.0, rockets["explosion"]["outer_radius"] / 2)
                n_b = int(cfg.get("lob_bands", math.ceil((r_hi - r_lo) / spacing)))
                if not 1 <= n_b <= 60:
                    raise ValueError("lob clips must fit between 3230 and 3289")
                edges_ = [r_lo + (r_hi - r_lo) * i / n_b for i in range(n_b + 1)]
                for b_ in range(n_b):
                    mid_ = (edges_[b_] + edges_[b_ + 1]) / 2
                    band_pods, distances = [], []
                    for i_, p_ in enumerate(pods[:2]):
                        pos = [p_[0], p_[1], p_[2] - 0.2]
                        travel, direction = lob_aim(pos, mid_, lob_pitch_)
                        did = 400 + 2 * b_ + i_
                        name = f"RocketPod{i_}Band{b_}"
                        model["dummies"].append(launch_dummy(did, name, pos, direction, cfg))
                        model["dummy_names"][name] = did
                        band_pods.append(did)
                        distances.append(travel)
                    v_ = throw_speed(sum(distances) / len(distances), h_, lob_pitch_, g_)
                    vy_ = v_ * math.sin(th_)
                    flight_ = (vy_ + math.sqrt(vy_ * vy_ + 2 * g_ * h_)) / g_
                    fid_ = 3230 + b_
                    clip_copy("Aim", fid_, f"FireRockets{b_}")
                    meta[fid_]["loop"] = False
                    for k_ in range(salvo):
                        t_ = round(0.25 + k_ * gap, 4)
                        events.setdefault(fid_, []).append({"type": 2, "start": t_, "end": round(t_ + 0.05, 4),
                                                            "set": [{"offset": 0, "i32": band_pods[k_ % len(band_pods)]}, {"offset": 8, "i32": 60 + b_}]})
                    lob_bands_.append({"max": round(edges_[b_ + 1], 2) if b_ < n_b - 1 else 999.0, "clip": f"FireRockets{b_}",
                                       "judge": 60 + b_, "range": round(mid_, 1), "speed": round(v_, 2), "flight": round(flight_, 2)})
            native_rk = {"judge": 28, "speed": rockets["projectile"]["speed"], "damage": round(rockets["projectile"]["damage"]["damage"] * dmg_scale),
                         "spread_deg": round(math.degrees(rockets["spread_mrad"] / 1000) / 2, 2),
                         "radii": [rockets["explosion"]["inner_radius"], rockets["explosion"]["outer_radius"]],
                         "blast": round(rockets["explosion"]["damage"]["damage"] * dmg_scale), "push": rockets["explosion"]["damage"].get("push", 40),
                         "gravity": rockets.get("gravity", 0.0), **({"bands": lob_bands_} if lob_bands_ else {})}
            rockets_cfg = {"clip": "FireRockets", "salvo": salvo, "magazine": int(rockets["magazine"]), "cooldown": float(cfg.get("rocket_cooldown", 7.0)),
                           "range": list(cfg.get("rocket_range", [10.0, 60.0])), "chance": float(cfg.get("rocket_chance", 0.6)), "first": 0.25,
                           "reload": float(cfg.get("rocket_reload", 0.0 if key == "rocket_devastator" else 6.0)),
                           "gap": round(gap, 4), "speed": rockets["projectile"]["speed"],
                           **({"bands": [{k2_: b2_[k2_] for k2_ in ("max", "clip", "flight")} for b2_ in lob_bands_]} if lob_bands_ else {})}
        clip = {v["name"]: k_ for k_, v in meta.items()}

        # footfalls: Nightreign's floor-determined effect (TAE 112, the surface's own dust / splash, as native walkers) at
        # each foot plant of the walk / run clips (+ their fire variants) - the bots' weight on the ground
        skel_f = json.loads((src / "skeleton.json").read_text())["bones"]
        feet = {f_: next((i_ for i_, b_ in enumerate(skel_f) if b_["name"] == f_), None) for f_ in ("l_foot", "r_foot")}
        if all(v_ is not None for v_ in feet.values()) and not cfg.get("no_footfalls"):
            for did_, (f_, bi_) in zip((160, 161), feet.items()):
                pos_ = posed_joint(key, cfg, "Idle", f_, 0.0) or [0.0, 0.05, 0.0]
                model["dummies"].append({"id": did_, "name": f"Foot{f_[0].upper()}", "bone": bi_, "position": pos_, "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
                model["dummy_names"][f"Foot{f_[0].upper()}"] = did_
            steps_ = {}
            for cid_, m_ in meta.items():
                nm_ = re.sub(r"Band\d+$", "", m_["name"])  # aim-band fire variants step as their base
                base_ = nm_[4:] if nm_.startswith("Fire") and nm_[4:] in FIRE_BASES else nm_
                if base_ not in ("Walk", "WalkF", "WalkB", "WalkL", "WalkR", "Run") or base_ not in cfg["clips"]:
                    continue
                if base_ not in steps_:
                    d_ = float(meta[clip[base_]]["duration"])
                    steps_[base_] = [(t_, 160) for t_ in foot_contacts(key, cfg, base_, d_, "l_foot")] + \
                                    [(t_, 161) for t_ in foot_contacts(key, cfg, base_, d_, "r_foot")]
                for t_, did_ in steps_[base_]:
                    events.setdefault(cid_, []).append({"type": 112, "start": t_, "end": round(t_ + 0.1, 3),
                                                        "set": [{"offset": 0, "i32": 0}, {"offset": 4, "i32": did_}]})
            report["footfalls"] = {k_: len(v_) for k_, v_ in steps_.items()}
        if eye_clips:  # the eye glow on every clip but the death (derived clips share their base clip's length)
            fx_id = fx_report.get("ids", {}).get(f"eyes:{EYE_LIFE}")
            for cid_, m_ in meta.items():
                dur_ = float(m_.get("duration") or 0)
                if m_["name"] == "Death" or dur_ <= 0 or not fx_id:
                    continue
                t_ = 0.0
                while t_ < dur_ - 0.02:
                    events.setdefault(cid_, []).append({"type": 96, "start": round(t_, 3), "end": round(min(dur_, t_ + 0.05), 3),
                                                        "set": [{"offset": 0, "i32": fx_id}, {"offset": 4, "i32": 153}, {"offset": 13, "u8": 1}]})
                    t_ += EYE_STEP
        nr_clips = work / "nr_clips"
        b.nr("nr-anims", clip_dir, dst, nr_clips)
        donor = work / "donor"
        for name in (f"{sek.CHR_DONOR}.chrbnd", f"{sek.CHR_DONOR}.anibnd", f"{sek.CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = sek.BEHAVIOR_DONOR[size]
        if bdonor not in (sek.CHR_DONOR, "c4350"):
            b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{sek.TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{sek.TEMPLATE_DONOR[size]}.tae"
        dchr = donor / f"{sek.CHR_DONOR}.chrbnd.dcx.unpacked"
        danim = donor / f"{sek.CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", sek.CHR_DONOR, dst, stage)
        b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]
        # bone-attached dummies follow their bones (eyes, feet, jetpack); without it Nightreign keeps them at the bind spot
        model["dummy_follow"] = True
        if cfg.get("euler_tolerance"):
            model["euler_tolerance"] = float(cfg["euler_tolerance"])
        if float(cfg.get("lift_m", 0) or 0):  # flyers: root-attached launch dummies hover with the lifted model
            for dm_ in model["dummies"]:
                if dm_.get("bone", 0) == 0:
                    dm_["position"] = [dm_["position"][0], round(dm_["position"][1] + float(cfg["lift_m"]), 4), dm_["position"][2]]
        (work / "model.json").write_text(json.dumps(model))
        b.nr("unity-model", work / "model.json", src / "textures", donor / f"{sek.CHR_DONOR}.chrbnd.dcx", work, dst)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "skeleton.json", dst, work / "skeleton.hkx")
        physics = "fitted-capsules"
        shutil.copy2(src / "skeleton.json", work / "skeleton.json")
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", work, work / "ragdoll_source.json", allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{sek.CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx", work / "physics.hkx", allow_fail=True).returncode
        if not ok:
            physics = "native-preview"
            b.nr("nr-physics-preview", dchr / f"{sek.CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["physics"] = physics
        b.run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{sek.CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        # The Barrager lacks a chest or gun dummy. Its centre-line hull socket is at 1.44 m.
        lock = model["dummy_names"].get("Chest") or (110 if key == "barrager_tank" else 100)
        (work / "dummy_copies.json").write_text(json.dumps({"copies": {"220": lock}}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
        # TAE 16 'Blend' on every clip: native Nightreign clips start with one (0.17-0.33 s; the graph's default
        # transition has duration 0 and takes the TAE blend). Without it every HD2 clip change was a hard cut (owner
        # 2026-12-13: "the transitions between animations is not there at all its abrupt"; the MHW import found it)
        report["blends"] = {}
        for cid_, m_ in meta.items():
            sec_ = blend_seconds(m_["name"], cfg)
            dur_ = float(m_.get("duration") or 0)
            if sec_ > 0 and dur_ > 0:
                sec_ = round(min(sec_, dur_ * 0.4), 3)
                events.setdefault(cid_, []).insert(0, {"type": 16, "start": 0.0, "end": sec_})
                report["blends"][str(cid_)] = sec_
        tae_events = {"animations": {str(c["anim_id"]): {"events": events.get(c["anim_id"], [])} for c in manifest}}
        (work / "tae_events.json").write_text(json.dumps(tae_events, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        if native_states:
            donor_tae = bdir / f"{bdonor}.tae"
            if not donor_tae.exists():
                donor_tae = template_tae
            lengths = sek.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
            for s in native_states:
                dl = lengths.get(s["native_animation"], 0)
                s["time_scale"] = round(min(4.0, max(0.05, meta[s["animation"]]["duration"] / dl)), 4) if dl > 0 else 1.0
                s["event_types"] = [0, 67]
            native_states = [s for s in native_states if s["native_animation"] in lengths]
            (work / "native_states.json").write_text(json.dumps({"states": native_states}, indent=2))
            if native_states:
                b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [v for v in (loco["idle"], loco["walk"], loco["run"], loco["death"], loco["hurt"]) if v is not None]
        graph = {"comment": "Generated by build_hd2_enemy.py: native roles -> HELLDIVERS 2 clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # params: HD2 main health x hp scale; no native flinch per hit (the controller staggers on heavy hits)
        hp = round(game["health"]["main"] * hp_scale)
        cfg_r2 = {**cfg, "hp_scale": 1.0, "turn_speed_deg": 240, "poise": 999,
                  "capsule": {"radius": float(cfg.get("capsule_radius", 0.4)), "height": float(cfg.get("capsule_height", 1.85))}}
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": hp}, "projectiles": {}}, sources, 1.0)
        for row in rows:
            if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                row["set"].update(isSkipWeakDamageAnim=1)
                # hit material: metal plate (the Crucible Knight's NpcParam 25000000 set) - hits clang and spark as on
                # HD2's bots instead of the donor's flesh (109); roster "hit_material": false keeps the donor's
                if cfg.get("hit_material", True):
                    row["set"].update(METAL_HIT)
        if native_fire:
            rows += native_bullet_rows(cfg, info["variation"], native_fire)
            report["native_fire"] = {**native_fire, "family": fx_report.get("family"), "source": fx_report.get("source")}
        if native_jet:
            rows += jetpack_rows(cfg, info["variation"], native_jet, fx_report.get("ids", {}))
            report["native_jetpack"] = native_jet
        if native_rk:
            rows += rocket_rows(cfg, info["variation"], native_rk, fx_report.get("ids", {}))
            report["native_rockets"] = native_rk
        if native_gn or native_fl:
            rows += grenade_flare_rows(cfg, info["variation"], native_gn, native_fl, fx_report.get("ids", {}))
            report["native_grenade"], report["native_flare"] = native_gn, native_fl
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")

        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing}")
        zones = []
        # hit shares: half the body's real proportions (fitted capsule areas), half the regional shares (Nightreign's
        # blows land mostly at torso height, so pure area let the long legs take half of a Devastator's hits)
        region_w = zone_weights(game["health"]["zones"])
        area_w = capsule_weights(work, game["health"]["zones"])
        weights = {k_: round(0.5 * v_ + 0.5 * area_w[k_], 4) for k_, v_ in region_w.items()} if area_w else region_w
        for z in game["health"]["zones"]:
            zones.append({"name": z["name"], "health": round(z["health"] * hp_scale), "main_share": z["main_share"], "fatal": z["fatal"],
                          "weight": weights[id(z)], "gun_arm": z["name"] == cfg.get("gun_arm", "right_arm"),
                          "armor": z["armor"], "actors": z["actors"]})
        ai = game["ai"]
        controller = {"comment": "Generated by build_hd2_enemy.py from the unit's HELLDIVERS 2 entity data (hd2_gameplay.json).",
                      "unit": key, "clips": {m["name"]: cid for cid, m in meta.items()},
                      "speeds": {m["name"]: m["travel_mps"] for cid, m in meta.items() if m.get("travel_mps")},
                      "loco": {"idle": "Idle", "combat_idle": "CombatIdle", "aim": "Aim", "walk": "Walk", "walk_forward": "WalkF",
                               "walk_back": "WalkB", "walk_left": "WalkL", "walk_right": "WalkR", "run": "Run", "reload": "Reload",
                               "grenade": "Grenade", "death": "Death", "flare": "Aim"},
                      "health": {"main": hp, "zones": zones},
                      "weapon": weapon_cfg or {"magazine": 0}, **({"grenade": grenade_cfg} if grenade_cfg else {}),
                      "melee": {"clips": melee_clips, "range": float(cfg.get("melee_range", 2.4)), "cooldown": 1.0,
                                **({"strikes": melee_strikes} if melee_strikes else {})},
                      "player_ap": 3,
                      "stagger": {"fraction": float(cfg.get("stagger_fraction", 0.2)), "clips": {"back": "StaggerB", "front": "StaggerF", "left": "StaggerL", "right": "StaggerR"}},
                      "ai": {"sight": ai["sight_range"], "hearing": ai["hearing_range"], "fov": 120, "notice": 8,
                             "engage_min": float(cfg.get("engage_min", ai["combat"]["engage"][0])),
                             "engage_max": float(cfg.get("engage_max", ai["combat"]["engage"][1])),
                             "run_beyond": 30, "strafe_interval": ai["combat"]["reposition"]["interval"],
                             "turn_deg_s": float(cfg.get("turn_deg_s", 240))},
                      "corpse_s": 8, "source_ai": ai}
        if "SpawnFalling" in clip and "SpawnLanding" in clip:
            controller["drop"] = {"falling": "SpawnFalling", "landing": "SpawnLanding", "height": float(cfg.get("drop_height", 4.0))}
        shield_unit = next((a_["unit"] for a_ in cfg.get("attachments", []) if a_["unit"].split("/")[-1].endswith("_shield")), None)
        if shield_unit:  # Heavy Devastator: the held shield's own HealthComponent (soldier_shield: 800, armour 4)
            import hd2_gameplay as hg_
            sh_ = hg_.health(shield_unit, {})
            if sh_ and sh_.get("main"):
                controller["shield"] = {"health": round(sh_["main"] * hp_scale), "armor": max((z_["armor"] for z_ in sh_.get("zones", [])), default=0),
                                        "arc_deg": 70, "unit": shield_unit}
        if leap_cfg:
            controller["leap"] = leap_cfg
        if cfg.get("stationary"):  # turrets / emplacements: never move, the whole emplacement turns to aim
            controller["stationary"] = True
        if cfg.get("factory"):  # Factory Strider: deploys a squad from its factory bay every interval in combat
            controller["factory"] = cfg["factory"]
        if cfg.get("carrier"):  # Gunship: flies in, drops a squad, flies off (never fights)
            controller["carrier"] = cfg["carrier"]
        if native_rk:
            controller["rockets"] = rockets_cfg
        turns = {n: {"clip": n, "rate": meta[clip[n]].get("turn_deg_s", 0), "length": meta[clip[n]]["duration"]}
                 for n in ("TurnL", "TurnR", "TurnLFast", "TurnRFast") if n in clip and meta[clip[n]].get("turn_deg_s")}
        if turns:
            controller["turns"] = turns
        if cfg.get("flare", True) and any("flare" in w["entity"] for w in weapons):
            controller["flare"] = {"chance": float(cfg.get("flare_chance", 0.5)), "delay": 4.0, "aim_s": 1.2, "global_cooldown": 45,
                                   "summons": {"ids": cfg.get("reinforcements", [f"hd2.{key}"]), "min": cfg.get("reinforcement_count", [2, 4])[0],
                                               "max": cfg.get("reinforcement_count", [2, 4])[1], "radius": 6,
                                               "comment": "bot drop squad: a weighted mix (repeats = weight); HD2's dropships bring mixed squads"}}
            if native_fl:
                controller["flare"]["clip"] = "FireFlare"
        if strikes:
            controller["impacts"] = {s["name"]: s["clips"][0] for s in strikes}
        animations = [{"id": cid, "name": f"HELLDIVERS 2 {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1)} for cid, m in sorted(meta.items())]
        boss = {"id": f"hd2.{key}", "display_name": cfg["name"], "source_game": "HELLDIVERS 2", "kind": cfg["kind"], "origin": "import",
                "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"], "test_arena": {"spawn_distance_m": cfg.get("spawn_distance_m", 18.0)},
                "source": {"unit": cfg["unit"], "entity": game["entity"], "game": "HELLDIVERS 2 (Steam build, prod_slim)"},
                "controller": {"type": "hd2", "config": "hd2.json"},
                "pipeline": {"tool": "tools/hd2/build_hd2_enemy.py", "size": size, "physics": report.get("physics"),
                             "critical": "none", "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"]},
                "spawn_difficulty": cfg["spawn_difficulty"],
                "notes": f"HELLDIVERS 2 {cfg['name']}: the game's own model, baked LUT material and clips ({len(meta)}); its entity data "
                         f"(health zones, weapon, grenade, melee, AI settings) drives the hd2 controller (DLL). Gameplay testing by user pending."}
        if cfg.get("flight"):  # invasion ships: the flight is in the clips (hd2_ai.cpp "flight")
            controller["flight"] = {k_: cfg["flight"][k_] for k_ in ("height", "in_s", "hover_s", "out_s")}
        # what an install would write, for streams that stage the unit elsewhere (tools/daybreak/invasion_stream.py)
        (work / "definition.json").write_text(json.dumps({"boss": boss, "controller": controller, "animations": animations}, indent=1))
        report.update(status="staged", hp=info["hp"], requestable=len(requests))
        if install:
            import hd2_audio
            try:
                extra = {}
                if native_rk:
                    extra["rocket_fire"] = hd2_audio.weapon_event(cfg["entity"])
                    extra["rocket_explode"] = rockets["explosion"].get("audio")
                if native_jet:
                    extra["jet_explode"] = jetpack["explosion"].get("audio")
                controller["sounds"] = hd2_audio.build(key, cfg, meta, controller["clips"], game, extra, strikes=melee_strikes)
            except Exception as error:  # sounds are optional: the unit still works silent
                print(f"WARNING {key}: audio: {error}", flush=True)
            import build_valheim_enemy as vh
            if strikes and vh.ensure_host_strikes(strikes):
                print("impact host: new HELLDIVERS 2 strikes -> rebuilding minecraft.impact", flush=True)
                subprocess.run([sys.executable, str(ROOT / "tools/minecraft/mc_impact_host.py")], check=True)
                subprocess.run([sys.executable, str(ROOT / "tools/minecraft/build_minecraft_enemy.py"), "impact", "--install"], check=True)
            install_package(key, cfg, stage, work, boss, controller, animations)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str))
        print(work, report["status"], flush=True)
    return work


def install_package(key, cfg, stage, work, boss, controller, animations):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    dst = cfg["dst"]
    backup = ROOT / "backups/hd2_roster" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    for path in sorted((work / "sfx").glob(f"sfxbnd_{dst}*")) if (work / "sfx").exists() else []:  # native weapon effects
        target = ROOT / "mod/sfx" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/Helldivers2" / cfg["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "hd2.json").write_text(json.dumps(controller, indent=1) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "HELLDIVERS 2", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["unit"],
              "identity_review": "reviewed", "evidence": [f"Built by build_hd2_enemy.py ({work.name})"], "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == boss["id"]), None)
    if entry:
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--extract", action="store_true")
    a = p.parse_args()
    build(a.key, a.install, a.extract)
