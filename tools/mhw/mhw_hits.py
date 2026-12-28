"""MHW attack hits -> Nightreign hit points (FLVER dummies on the monster's bones), TAE attack / bullet windows and the
attack sources build_ror2_enemy.param_rows turns into AtkParam / Bullet / BehaviorParam rows.

Timing comes from the reference lab's hit pass (tools/mhw/reflab/record_hits.py: hunter in front of the monster, every
attack forced, each hit logged with its LMT motion and motion frame at 60 fps). Clips keep the source duration
(mhw_clips samples 60 -> 30 fps), so clip seconds = motion frame / 60.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hits.py em002     # refresh extracted/mhw/takes23/em002_hits.json
"""
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
LAB = Path("C:/GameMashups/MHWRefLab/records")
SRC_FPS = 60.0

# Rathalos bones (bind pose, Nightreign model space: head toward -Z). Node index -> dummy id.
DUMMIES = {
    "em002": {"mouth": (13, 100), "head": (17, 101), "muzzle": ("offset", 13, (0.0, 0.8, -1.6), 105), "chest": ("near", (0.0, 3.2, -1.5), 103), "hip": ("near", (0.0, 3.4, 1.5), 104),
              "tail1": (131, 111), "tail2": (132, 112), "tail3": (133, 113), "tail4": (134, 114),
              "foot_l": (106, 120), "foot_r": (122, 121), "wing_l": (33, 130), "wing_r": (72, 131)},
}
# action-name families -> hit shape / element (em001 action table names)
KINDS = [(re.compile(r"BREATH|SHOT|BEAM|SPIT|BULLET"), "fireball"), (re.compile(r"KICK|STAMP|STOMP"), "kick"),
         (re.compile(r"TAIL"), "tail"), (re.compile(r"BITE|HEAD|HORN|BUTT"), "bite"), (re.compile(r"WING"), "wing"),
         (re.compile(r"CLAW|PUNCH|SLAM|SCRATCH|SWIPE|ARM"), "limbs")]
# Nightreign AtkParam dmgLevel (ATKPARAM_DMGTYPE_NEW: 3 long stagger, 4 big launch back, 7 launch back) for the hunter
# reactions MHW plays: a charge / body slam / landing knocks you down, a tail swipe throws you back, bites and talons
# stagger, the roar makes you cover your ears, wind pressure braces you
DMG_LEVEL = {"body": 4, "tail": 7, "bite": 3, "kick": 3, "wing": 3, "limbs": 3}
# ... and from the attack record's own reaction type (fid24, mhw_col.REACTION_CATEGORY): 16 flinch, 17 thrown back, 18 knocked
# down, 19 thrown up, 20 / 21 slammed down, 2 pin. DMG_LEVEL / DAMAGE by name are only the fallback without a record.
HUNTER_REACTION = {0: (1, 0.5), 2: (3, 0.5), 16: (3, 1.0), 17: (4, 3.0), 18: (7, 2.0), 19: (4, 1.5), 20: (7, 1.0), 21: (7, 1.0)}
DAMAGE = {"bite": 1.0, "tail": 1.1, "kick": 0.9, "body": 1.2, "wing": 0.8, "fireball": 1.3, "limbs": 1.0}
POISON = 40           # talon poison build-up per kick hit (Nightreign poison resist ~ 100-300)
FIREBALL = {"speed": 30.0, "blast": 3.5, "range": 60.0, "lead_frames": 12}
# attacks the hit pass recorded no hit for (the hunter was out of reach): ESTIMATED hit frames (60 fps), owner-tunable.
# Back-step breaths fire as the step ends (2:34); the triple fly breath fires three times over its 246 frames.
# 6:256: the three jaw openings (lower jaw b120 <-> head top b242 distance rises at frames ~26, ~80, ~124)
ESTIMATED = {"em002": {"2:34": {"action": "80", "frames": [21]}, "6:256": {"action": "226", "frames": [26, 80, 124]},
                       "2:213": {"action": "98", "frames": [18, 30]},
                       "2:100": {"action": "82", "frames": [72]}},  # BACK_STEP_BREATH_FLY: jaw open at frames 69-78
             # Deviljho's breath is a ~1 s dragon beam (jaw open frames 64-128 / 56-124 of 319, lower jaw <-> head
             # distance): four shots 22 frames apart (clusters merge closer ones) until a beam effect exists
             "em043": {"8:243": {"action": "81", "frames": [64, 86, 108, 130]},
                       "8:241": {"action": "80", "frames": [56, 78, 100, 122]}}}


def bind_world(model):
    from scipy.spatial.transform import Rotation as R
    world = []
    for n in model["nodes"]:
        m = np.eye(4)
        m[:3, :3] = R.from_quat(n["q"]).as_matrix() * np.array(n["s"])
        m[:3, 3] = n["t"]
        world.append(m if n["parent"] < 0 else world[n["parent"]] @ m)
    return world


AUTO_IDS = {"mouth": 100, "head": 101, "muzzle": 105, "chest": 103, "hip": 104, "tail1": 111, "tail2": 112, "tail3": 113,
            "tail4": 114, "foot_l": 120, "foot_r": 121, "hand_l": 122, "hand_r": 123, "wing_l": 130, "wing_r": 131}


def auto_dummies(model):
    """Hit-point bones from the skinned bind pose (Nightreign model space: forward -Z, up +Y) for a monster without a
    reviewed DUMMIES entry. mouth = front-most skinned bone, head = highest skinned bone within 2.5 m of it, tail =
    the back-most bone's ancestor chain (4 evenly spaced), feet = lowest skinned bone per side behind the chest
    (front limbs = lowest per side ahead of it, if they reach the ground), wings = the outermost bones when the span
    exceeds 2.2x the hip width. Review the result in the build report."""
    world = bind_world(model)
    pos = np.array([w[:3, 3] for w in world])
    skinned = set()
    for mesh in model["meshes"]:
        for ids, ws in zip(mesh["bone_indices"], mesh["bone_weights"]):
            skinned.update(i for i, w in zip(ids, ws) if w > 0.3)
    nodes = sorted(skinned) or list(range(1, len(pos)))
    p = pos[nodes]
    height = float(p[:, 1].max())
    pick = lambda i: nodes[int(i)]
    # near the midline: Nergigante's and Xeno'jiiva's wing tips reach further forward than the jaw in the bind pose, and their
    # breath, beams and roar came from a wing (2026-12-24)
    middle = np.abs(p[:, 0]) < 1.0
    mouth = pick(np.argmin(np.where(middle, p[:, 2], np.inf) if middle.any() else p[:, 2]))
    near_mouth = [n for n in nodes if np.linalg.norm(pos[n] - pos[mouth]) < 2.5]
    head = max(near_mouth, key=lambda n: pos[n][1])
    spec = {"mouth": (mouth, AUTO_IDS["mouth"]), "head": (head, AUTO_IDS["head"]),
            "muzzle": ("offset", mouth, (0.0, 0.15 * height, -0.25 * height), AUTO_IDS["muzzle"]),
            "chest": ("near", (0.0, 0.6 * height, float(pos[mouth][2]) * 0.3), AUTO_IDS["chest"]),
            "hip": ("near", (0.0, 0.6 * height, 0.15 * abs(float(pos[mouth][2]))), AUTO_IDS["hip"])}
    back = pick(np.argmax(p[:, 2]))
    if pos[back][2] > 0.8 * abs(pos[mouth][2]) * 0.5:  # a real tail behind the hips
        chain, n = [], back
        parents = [nd["parent"] for nd in model["nodes"]]
        while n >= 0 and pos[n][2] > 0.1 * pos[back][2]:
            chain.append(n)
            n = parents[n]
        chain = chain[::-1]
        for k, name in enumerate(("tail1", "tail2", "tail3", "tail4")):
            spec[name] = (chain[min(len(chain) - 1, round(k * (len(chain) - 1) / 3))], AUTO_IDS[name])
    chest_z = float(pos[mouth][2]) * 0.3
    for side, sign in (("l", 1), ("r", -1)):
        hind = [n for n in nodes if sign * pos[n][0] > 0.05 and pos[n][2] > chest_z]
        if hind:
            spec[f"foot_{side}"] = (min(hind, key=lambda n: pos[n][1]), AUTO_IDS[f"foot_{side}"])
        fore = [n for n in nodes if sign * pos[n][0] > 0.05 and pos[n][2] <= chest_z and pos[n][1] < 0.25 * height]
        if fore:
            spec[f"hand_{side}"] = (min(fore, key=lambda n: pos[n][1]), AUTO_IDS[f"hand_{side}"])
    hip_width = float(np.percentile(np.abs(p[:, 0]), 50)) * 2
    if p[:, 0].max() - p[:, 0].min() > 2.2 * max(hip_width, 0.5) and height > 0:
        spec["wing_l"] = (pick(np.argmax(p[:, 0])), AUTO_IDS["wing_l"])
        spec["wing_r"] = (pick(np.argmin(p[:, 0])), AUTO_IDS["wing_r"])
    return spec


def add_dummies(em, model):
    """Bone-attached hit points + the lock-on / stance points (220 / 230 / 242 at the chest). Returns name -> dummy id."""
    world = bind_world(model)
    pos = np.array([w[:3, 3] for w in world])
    names, out = {}, []
    if em not in DUMMIES:
        DUMMIES[em] = auto_dummies(model)
    for name, spec in DUMMIES[em].items():
        at = None
        if spec[0] == "near":
            node = int(np.argmin(np.linalg.norm(pos - np.array(spec[1]), axis=1)))
            did = spec[2]
            _near_model[(em, name)] = node
        elif spec[0] == "offset":  # a point off a bone (the fireball muzzle ahead of / above the jaw: clears the ground)
            _, node, off, did = spec
            at = pos[node] + np.array(off)
        else:
            node, did = spec
        out.append({"id": did, "name": name, "bone": node, "position": (pos[node] if at is None else at).round(5).tolist(),
                    "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        names[name] = did
    chest = next(d for d in out if d["name"] == "chest")
    for did in (220, 230, 242):
        out.append({**chest, "id": did, "name": f"lock{did}"})
    # Further lock-on points (dummies 22X: each one a target the lock can switch to, like the dragons' head / body):
    # 221 head, 222 the tail's middle - the parts a hunter aims at
    for did, part in ((221, "head"), (222, "tail2")):
        src_ = next((d for d in out if d["name"] == part), None)
        if src_:
            out.append({**src_, "id": did, "name": f"lock{did} {part}"})
    model["dummies"] = out
    model["dummy_names"] = names
    model["dummy_follow"] = True  # FollowAttachBone (else the engine keeps every hit point at its bind spot)
    return names


def summarize_hits(em, out=None):
    """Lab sessions -> {"b:m": {"frames": [...], "actions": {id: count}}} (all hit events of the hit pass)."""
    import mhw_tree
    hits = defaultdict(lambda: {"frames": [], "actions": defaultdict(int)})
    folder = LAB / em if (LAB / em).is_dir() else LAB  # one folder per monster (records/<em>/), else the lab root
    for path in sorted(folder.glob("session-*.jsonl")):
        for e in mhw_tree.resolved(em, path, ("hit",)):
            for b_, m_ in e["keys"]:  # the motion (an animation-tree node: all its leaves)
                h = hits[f"{b_}:{m_}"]
                h["frames"].append(round(float(e["frame"]), 2))
                h["actions"][str(e["action"])] += 1
    result = {k: {"frames": sorted(set(v["frames"])), "actions": dict(v["actions"])} for k, v in sorted(hits.items())}
    out = Path(out or ROOT / f"extracted/mhw/takes23/{em}_hits.json")
    out.write_text(json.dumps(result, indent=1))
    return result


def clusters(frames, gap=10.0):
    out = []
    for f in sorted(frames):
        if out and f - out[-1][1] <= gap:
            out[-1][1] = f
        else:
            out.append([f, f])
    return out


def kind_of(action_name):
    return next((k for rx, k in KINDS if rx.search(action_name)), "body")


# Active windows from the motion itself (MHW attack collision is live for the whole swing, not one frame): a part's
# hit volume is on while that part moves faster than `speed` m/s and is low enough to reach a standing player.
# kind -> ([(part a, part b or None, capsule radius m)], speed threshold m/s, max part height m)
SHAPES = {
    "bite": ([("mouth", "head", 1.7)], 6.0, 3.6),
    "tail": ([("hip", "tail1", 1.9), ("tail1", "tail2", 1.8), ("tail2", "tail3", 1.7), ("tail3", "tail4", 1.7)], 7.0, 4.2),
    "kick": ([("foot_l", None, 1.6), ("foot_r", None, 1.6)], 5.0, 3.6),
    "wing": ([("wing_l", "chest", 1.6), ("wing_r", "chest", 1.6)], 8.0, 3.6),
    "body": ([("mouth", "chest", 2.0), ("chest", "hip", 2.4)], 6.0, 5.0),
    "limbs": ([("hand_l", None, 1.5), ("hand_r", None, 1.5), ("foot_l", None, 1.5), ("foot_r", None, 1.5)], 5.0, 3.6),
}
# actions that never hurt (movement, turns, idles, damage reactions, tired / recovery, part-break reactions)
NO_HIT = ("IDLE", "WALK", "QUICK_TURN", "NORMAL_TURN", "GLIDE_COMBAT", "GLIDE_DIRECT_MOVE", "DASH_NO_HIT", "DASH_TIRED",
          "DAMAGE_", "PARTS_BREAK", "WING_BREAK", "REFRESH", "STEP_BACK_FLY", "STEP_FRONT_FLY", "SNAKE_TURN", "SHORT_BACK_STEP",
          "SHORT_UP_STEP_FLY", "SHORT_DOWN_STEP_FLY", "INTIMIDATION", "DEAD")
ROAR = {"radius": 10.0, "start": 0.55, "end": 1.6}   # THREAT: a stagger burst around the head (MHW: hunters cover ears)
WIND = {"radius": 7.0, "start": 0.35, "end": 0.75}  # TAKE_OFF wind pressure: the first wing beat staggers, no damage
FAN = {"BREATH_NAGIHARAI": (3, 50)}
SHELL_ACTION = re.compile(r"BREATH|LASER|BEAM|SHOT|SPIT|CANNON|BLAST|BOMB|GAS|SCATTER|THROW|FIRE|MISSILE|BULLET|DUST")
NO_SHELL = re.compile(r"^(?:(?:L[24]|FLY)_)*(DISCOVER|THREAT|BIND_VOICE|INTIMIDATION|SEARCH|LOST_SEARCH|SNIFF)")
# Bazelgeuse's scales: MHW's motion timelines spawn them as shells. 設置ウロコ "placed scale" (shells 4 / 40: tackles,
# body press, glides, the bomb glide 8:31), やられウロコ "hit scale" (19: shaken off when hit, toppled, dying), the tail
# scatter spawner (5, 7 per swing), the tail-break scales (22), the predation drop (62), and the bomb glide / glide
# companions without a volume of their own (41, 16). Owner 2026-11-08: "his little bombs he shakes off his body that
# blow up with a delay since thats like his whole thing". Every spawn frame in every imported motion is a scale: it
# drops / is flung / is shaken off, lands, lies glowing on its fuse, then blasts. speed m/s, spread = random yaw (deg).
BOMBS = {"em118": {"shells": {4: "drop", 40: "drop", 41: "drop", 16: "drop", 22: "drop", 62: "drop", 44: "drop", 19: "shed", 20: "shed", 5: "fling"},
                   # blast radii: shell 2 / 39 r 2.25 m, shell 23 (shaken off when hit) r 2 m. Fuse, speed, spread and
                   # scales per release are in the encrypted .shlp: estimates.
                   "fuse": 3.0, "blast": 2.25, "actions": {"HEAD_SCALE_SCATTER": "shake", "BODY_PRESS_START": "press"},
                   "modes": {"drop": {"speed": 1.5, "spread": 60, "per_spawn": 1},
                             "shake": {"speed": 4.5, "spread": 120, "per_spawn": 4},
                             # the slam sets its scales off as they land (brief: source behaviour; 0.15 s is an estimate)
                             "press": {"speed": 4.0, "spread": 160, "per_spawn": 2, "fuse": 0.15},
                             "shed": {"speed": 4.0, "spread": 180, "per_spawn": 1, "blast": 2.0},
                             "fling": {"speed": 7.0, "spread": 160, "per_spawn": 2}}}}
BEAM_STEP, BEAM_TICK, BEAM_SPEED = 8.0, 0.45, 80.0  # beam stream: a shot every 8 frames (60 fps), 45 % damage each
# breath element by monster (MHW elements; Nightreign has no dragon / ice / water: magic / frost / physical stand-ins)
ELEMENT = {"em105": "magic", "em043": "magic", "em103": "physical", "em115": "magic", "em023": "lightning", "em109": "lightning",
           "em042": "magic", "em108": "physical", "em114": "physical", "em007": "physical", "em110": "physical",
           "em101": "physical", "em121": "magic", "em013": "fire", "em027": "fire", "em118": "physical", "em116": "physical", "em100": "fire", "em002": "fire"}
# Fatalis's sustained flames: motion -> (first frame, last frame, near m, far m). Start = the motion's own muzzle shell;
# end = its last repeated shell, or where the jaw closes (jaw bone 102 opening per frame, 2026-12-23) when the flame is one
# long-lived shell. The flame's ground point sweeps from near to far. Every other Fatalis breath clip is one FIREBALL per
# shell release (QUICK / SINGLE / MULTI / HIGH_POWER / FLY): they had been treated as 1 s flame streams of thin plumes.
FLAMES = {"em013": {(7, 440): (145, 392, 8, 26), (7, 451): (148, 404, 8, 26), (7, 471): (84, 150, 10, 40), (7, 493): (102, 170, 3, 12),
                    (7, 507): (138, 440, 8, 32), (8, 341): (139, 360, 8, 26), (8, 343): (139, 360, 8, 26), (8, 314): (83, 300, 8, 28),
                    (8, 188): (111, 220, 4, 20), (8, 194): (64, 225, 8, 28), (8, 181): (61, 130, 3, 14), (7, 323): (103, 190, 2, 12),
                    (7, 325): (103, 180, 2, 12), (8, 253): (95, 109, 16, 18), (8, 254): (0, 100, 14, 46), (8, 255): (0, 37, 46, 30)}}
# Bullet overrides of those flames: MHW's plume is wide and reaches the ground 30+ m out (the shared one ended at 18 m)
PLUME = {"em013": {"numShoot": 3, "shootAngleYMaxRandom": 9.0, "shootAngleXMaxRandom": 3.0, "life": 2.2, "dist": 45.0,
                   "hitRadius": 2.6, "hitRadiusMax": 3.4}}
STAGE_PLUME = {**PLUME["em013"], "numShoot": 6, "shootAngleYMaxRandom": 55.0, "life": 4.0, "dist": 80.0, "hitRadiusMax": 4.5}
STAGE_MOTIONS = {(8, 253), (8, 254), (8, 255)}
AIM_RANGE_EM = {"em013": 18.0}   # his fireballs: he fights from farther out
FIREBALL_BLAST = {"em013": 5.0}
# breath status build-up: Vaal Hazak's effluvium -> scarlet rot (owner 2026-11-06: "poison or scarlet rot whatever one
# is a close number in damage": effluvium drains max HP over time, rot is the closer Nightreign match)
# Owner 2026-12-13 explicitly replaces dragon/effluvium with deathblight. Ice retains frost build-up.
STATUS = {"em115": ("curseAttackPower", 60), "em043": ("curseAttackPower", 60), "em042": ("freezeAttackPower", 60)}
# These monsters have no damaging ranged shells; their burrow/roar/roll dust was converted to fireballs.
NO_PROJECTILES = {"em007", "em114", "em109"}


# shell timeline: track hash of a slot's shell index -> track hash of the bone function that slot releases it from
SHELL_BONE = {3664294741: 3623734440, 2909766595: 2700803134, 879153785: 972270980, 1130488559: 1324653842,
              3708122956: 3499100337, 2852276186: 2811705383}


def shell_releases(em, bank, motion):
    """[(frame, shell index, bone function or None)]: mhw_col.shell_spawns with the bone each slot names."""
    import mhw_col
    import mhw_timl_events
    if not mhw_col.shell_spawns(em, bank, motion):
        return []
    data, motions = mhw_col._lmt(em, bank)
    e = mhw_timl_events.events(data, motions[motion])[mhw_col.SHELL_TYPE]
    out = set()
    for f, i, v in e["fired"]:
        if i is None or not v:
            continue
        keys = e["curves"].get(SHELL_BONE.get(e["slots"][i][0]), [])
        bone = next((k[1] for k in reversed(keys) if k[0] <= f), None)
        out.add((float(f), v, bone))
    return sorted(out, key=lambda r: (r[0], r[1], r[2] or -1))


def projectile_profile(em):
    """Explicit roster mapping: an unknown monster must never silently receive fire."""
    visual = {"em043": "death", "em115": "death", "em042": "ice", "em110": "wind",
              "em116": "rock", "em118": "rock"}.get(em, ELEMENT[em])
    return {"element": ELEMENT[em], "status": STATUS.get(em), "visual": visual}


def stream_frames(em, action, spawns, infos, end_frame, key=None, flame=None):
    """Sustained breaths use an 8-frame stream, discrete spits keep every source release.

    Fatalis shell 16 starts the wide breath at 148; shell 134 repeats through frame 399.
    Its shell COL files are absent, so testing only a Japanese beam name lost almost the entire breath.
    Anjanath's shell 11 is a breath muzzle; 10 is a charge tell, not a flame shot.
    """
    if em in FLAMES:
        span = flame or FLAMES[em].get(key)
        if span:
            return [round(float(f), 1) for f in np.arange(span[0], min(end_frame - 1, span[1]) + 0.1, BEAM_STEP)], True
        return sorted({f for f, _ in spawns}), False
    beam = any(i.get("beam") for i in infos)
    beam |= em == "em100" and bool(re.search(r"BREATH_SHOOT", action))
    frames = sorted({f for f, _ in spawns})
    if beam and frames:
        # A muzzle and its companion explosion can be only two frames apart; that is the START of a
        # breath, not its duration (Anjanath 6:269 shells 11/17 at frames 14/16).
        stop = min(end_frame - 1, max(frames) if frames[-1] - frames[0] >= 30 else frames[0] + 60)
        frames = sorted(set(frames) | {round(f, 1) for f in np.arange(frames[0], stop + 0.1, BEAM_STEP)})
    return frames, beam
_lmt, _skel, _near, _near_model = {}, {}, {}, {}


def _load(em, bank):
    import mhw_lmt
    import mhw_mod3
    base = ROOT / "extracted/mhw/files/em" / em / "00"
    if (em, bank) not in _lmt:
        _lmt[(em, bank)] = mhw_lmt.read(base / "mot" / f"{em}_{bank:02d}" / f"{em}_{bank:02d}.lmt")[1]
    if em not in _skel:
        _skel[em] = mhw_mod3.read(base / "mod" / f"{em}_00.mod3", lods=())[:2]
    return _lmt[(em, bank)], _skel[em]


def _node(em, name):
    """model.json node index of a dummy's bone (skeleton index + 1: Master is node 0)."""
    spec = DUMMIES[em][name]
    if spec[0] == "offset":
        return spec[1]
    if spec[0] != "near":
        return spec[0]
    if (em, name) not in _near and (em, name) in _near_model:
        _near[(em, name)] = _near_model[(em, name)]
    if (em, name) not in _near:
        skel, _ = _skel[em]
        target = np.array(spec[1]) * np.array([1, 1, -1]) * 100  # Nightreign model space -> MHW centimetres
        world = {}
        for b in skel:
            world[b.index] = b.local if b.parent < 0 else b.local @ world[b.parent]
        _near[(em, name)] = min(world, key=lambda i: np.linalg.norm(world[i][3, :3] - target)) + 1
    return _near[(em, name)]


def part_tracks(em, bank, motion, names):
    """Per-frame MHW-world positions (metres, root motion included) of the named dummy bones."""
    import mhw_preview
    banks, (skel, remap) = _load(em, bank)
    mot = banks[motion]
    nodes = {n: _node(em, n) for n in names}
    out = {n: [] for n in names}
    for f in range(int(mot.frames) + 1):
        w = mhw_preview.pose(skel, remap, mot, f)
        for n in names:
            out[n].append(w[nodes[n] - 1][3, :3] / 100.0)
    return {n: np.array(v) for n, v in out.items()}, int(mot.frames)


def active_windows(tracks, frames, parts, speed, height, gap=6, min_len=4):
    used = sorted({p for a, b, _ in parts for p in (a, b) if p})
    on = np.zeros(frames + 1, bool)
    for p in used:
        pos = tracks[p]
        v = np.r_[0.0, np.linalg.norm(np.diff(pos, axis=0), axis=1) * SRC_FPS]
        on |= (v > speed) & (pos[:, 1] < height)
    runs = []
    for f in np.flatnonzero(on):
        if runs and f - runs[-1][1] <= gap:
            runs[-1][1] = int(f)
        else:
            runs.append([int(f), int(f)])
    return [(a, b) for a, b in runs if b - a + 1 >= min_len]



# Aimed fireball muzzles. A DLL-driven NPC's bullet leaves along its dummy's forward axis (no engine target: homing and
# lockShootLimitAng never engage, RoR2 notes) and the jaw bone points anywhere. Each breath clip gets its own muzzle on
# the Master node (it carries the clip's height and pitch / roll; the root turn is the heading): placed where the mouth
# is at the release frame, its forward aimed at a point on the ground `AIM_RANGE` m ahead of the heading reached then
# (aimed clips have turned to the target by their release).
AIM_RANGE = {"NORMAL_BREATH_SHOT": 14.0, "BACK_STEP_BREATH": 11.0, "BREATH_FLY": 13.0, "BREATH_FLY_TRIPLE": 13.0,
             "BREATH_NAGIHARAI_FLY_LOW": 9.0}
AIM_HEIGHT = 0.8   # metres above the ground: the player's hips (the 3.5 m blast does the rest)
MUZZLE_AHEAD = 9.0  # m: shots spawn at least this far ahead of the body's centre (clear of the head / wings)
BALLISTIC = {"aim_height": 1.2, "min_drop": 1.8, "gravity": 40.0, "min_speed": 10.0, "max_speed": 40.0}
AIM_BANDS = (6.0, 10.0, 15.0, 22.0)          # m: aimed copies of every fireball clip ...
AIM_EDGES = (0.0, 8.0, 12.5, 18.5, 999.0)    # ... each played for targets between these distances


def _quat_matrix(q):
    from scipy.spatial.transform import Rotation as R
    return R.from_quat(q).as_matrix()


# Beams that follow the head: (bank, motion) -> source frames of the beam. Start = the shell's release; end = where the head
# stops pointing at the ground (its yaw runs -85 -> +100 deg over 8:17 240-640; read from the pose, no beam end in the data).
BEAM_SWEEP = {"em105": {(8, 17): (230, 640), (8, 18): (230, 640), (8, 164): (210, 640), (8, 163): (210, 640),
                        (8, 36): (150, 690), (8, 37): (150, 690)}}
SWEEP_STEP = 12


def head_aim(em, bank, motion, frame, lift=0.0):
    """(yaw rad towards +X, metres to where the look line meets the ground, mouth position) in the character frame."""
    import mhw_clips
    m = _node(em, "mouth")
    w = mhw_clips.pose_model(em, bank, motion, frame, lift)
    skel = _skel[em][0] if em in _skel else _load(em, bank)[1][0]
    up = lambda n: skel[n - 1].parent + 1  # noqa: E731
    a, b = w[up(up(m))][:3, 3], w[m][:3, 3]
    d = b - a
    flat = float(np.hypot(d[0], d[2]))
    reach = float(b[1]) * flat / max(0.05, float(-d[1])) if d[1] < 0 else 18.0
    return float(np.arctan2(d[0], -d[2])), min(18.0, max(4.0, reach)), b


def aimed_muzzle(em, bank, motion, frame, action, strip_yaw, lift=0.0, aim=None, with_char=False, look=None):
    """(position, forward) in the Master node's bind space (Nightreign model space) for a release at `frame`."""
    import mhw_clips
    import mhw_lmt
    import mhw_preview
    banks, (skel, remap) = _load(em, bank)
    mot = banks[motion]
    tracks = {}
    for t in mot.tracks:
        tracks.setdefault(t.bone, {})[t.usage % 3] = t
    rt = tracks.get(-1, {})

    def root(f):
        pos = np.array(mhw_lmt.sample(rt[1], f)[:3]) if 1 in rt else np.zeros(3)
        rot = tuple(mhw_lmt.sample(rt[0], f)) if 0 in rt else (0.0, 0.0, 0.0, 1.0)
        return pos, rot
    f = min(float(frame), float(mot.frames))
    pos0, rot0 = root(0.0)
    pos, rot = root(f)
    world = mhw_preview.pose(skel, remap, mot, f)
    mouth_world = world[_node(em, "mouth") - 1][3, :3]
    r_mhw = mhw_preview.quat_rows(np.array(rot))          # row-vector root rotation
    mouth_root = (mouth_world - pos) @ r_mhw.T             # mouth in the root's own frame (MHW cm)
    nr = lambda v: np.array([v[0], v[1], -v[2]]) * 0.01   # MHW cm -> Nightreign model metres (mirror Z)
    # the clip's Master rotation (mhw_clips): root rotation with the start heading removed (and the turn, if stripped)
    q = mhw_clips.nr_quat(rot)
    yaw0 = mhw_clips.yaw_of(mhw_clips.nr_quat(rot0))
    qr = mhw_clips.qmul((0.0, -np.sin(yaw0 / 2), 0.0, np.cos(yaw0 / 2)), q)
    if strip_yaw:
        y_ = mhw_clips.yaw_of(qr)
        qr = mhw_clips.qmul((0.0, -np.sin(y_ / 2), 0.0, np.cos(y_ / 2)), qr)
    m = _quat_matrix(qr)
    local = nr(mouth_root)                                 # Master-local position (Master bind = identity)
    height = pos[1] * 0.01 + lift
    travel = np.array(mhw_clips.rotate_y(nr(pos - pos0) * 100 * 0.01, -yaw0))
    rng = aim or next((v for k, v in AIM_RANGE.items() if action.startswith(k)), 13.0)
    # A flying Rathalos tucks its head in (the mouth only 2.6 m ahead of the centre): a shot spawned there burst on
    # its own body and no airborne breath ever hit (agent tests 2026-11-02; 9 m ahead they hit). The shot spawns at
    # the mouth's height, moved forward to MUZZLE_AHEAD (at most 60 % of the aim distance), then aims at the target.
    ahead = -local[2]
    # Only Rathalos needed the old 7.8 m self-clearance workaround. On Dodogama it moved molten spits
    # several metres beyond the jaw; every other monster must emit at its actual animated mouth.
    want = min(MUZZLE_AHEAD, 0.6 * rng) if em == "em002" else ahead
    if ahead < want:
        local = local + m.T @ np.array([0.0, 0.0, -(want - ahead)])
    muzzle_char = m @ local + np.array([0.0, height, 0.0])  # character frame at release (origin = where it stands now)
    target = np.array([0.0, AIM_HEIGHT, -rng]) - np.array([travel[0], 0.0, travel[1]])
    if look:  # (yaw, distance): a sweeping beam goes where the head points
        target = np.array([muzzle_char[0] + np.sin(look[0]) * look[1], AIM_HEIGHT, muzzle_char[2] - np.cos(look[0]) * look[1]])
        rng = look[1] + float(-muzzle_char[2])
    d = target - muzzle_char
    d /= np.linalg.norm(d)
    forward = m.T @ d                                      # into Master-local (bind) space
    if with_char:
        return local.round(4).tolist(), forward.round(5).tolist(), muzzle_char, rng
    return local.round(4).tolist(), forward.round(5).tolist()


def plan(em, cfg, motions, motion_actions, dummy, base_damage, extra_dummies=None, hit_alias=None, lift=None, aim_variants=None,
         aim_bands=None):
    """motions: the attack clips' (bank, motion); motion_actions: (bank, motion) -> em001 action name.
    extra_dummies: list that receives the aimed per-clip muzzles (model.json dummies).
    hit_alias: "b:m" -> "b:m" of a recorded clip whose hit data a clip without its own uses (angle-variant family).
    Clip poses carry no root yaw (mhw_clips: the turn is the heading), so muzzles aim on the yaw-free pose.
    lift: (bank, motion) -> flight altitude added to the clip's Master height (mhw_clips.convert).
    aim_bands: (aim distances, band edges) of the distance-aimed copies (default AIM_BANDS / AIM_EDGES); copies are made
    only for shots fired from high up (a ground shot from ~1.3 m hits at any distance, agent test 2026-11-02), which
    keeps the graph's ~110 forced request slots for the monster's actions.
    Returns (sources, tae events by clip id, report)."""
    muzzle_id = cfg.get("muzzle_id_start", 3000)
    bands, edges = aim_bands or (AIM_BANDS, AIM_EDGES)
    import mhw_clips
    hits_path = ROOT / f"extracted/mhw/takes23/{em}_hits.json"
    hits = json.loads(hits_path.read_text()) if hits_path.exists() else summarize_hits(em)
    for key, est in ESTIMATED.get(em, {}).items():
        hits.setdefault(key, {"frames": est["frames"], "actions": {est["action"]: 1}, "estimated": True})
    sources, events, report = [], defaultdict(list), []
    judge = cfg.get("judge_start", 100)
    bomb_judges = {}  # scale mode -> its shared judge
    for bank, motion in motions:
        action = motion_actions.get((bank, motion), "")
        cid = mhw_clips.clip_id(bank, motion)
        bomb = BOMBS.get(em)
        if bomb:
            releases = shell_releases(em, bank, motion)
            for mode_name, mode in bomb["modes"].items():
                frames_ = [(f, bone) for f, i, bone in releases
                           if i in bomb["shells"] and bomb.get("actions", {}).get(action, bomb["shells"][i]) == mode_name]
                if not frames_:
                    continue
                if mode_name not in bomb_judges:
                    judge += 1
                    bomb_judges[mode_name] = judge
                    sources.append({"judge": judge, "kind": "projectile", "damage": round(base_damage * DAMAGE["fireball"] * 0.7),
                                    "state": f"MHW scale ({mode_name})", "projectile": None, "dmg_level": 4,
                                    "speed": mode["speed"] / 0.85, "range": 40.0, "blast": mode.get("blast", bomb["blast"]), "element": "physical",
                                    "visual": "fire", "status": None, "fields": {},
                                    "dummy": dummy.get("tail2", dummy["chest"]) if mode_name == "fling" else dummy["head"],
                                    "bomb": {"fuse": mode.get("fuse", bomb["fuse"]), "speed": mode["speed"], "spread": mode["spread"],
                                             "per_spawn": mode["per_spawn"]}})
                shared = next(s["dummy"] for s in sources if s["judge"] == bomb_judges[mode_name])
                for f, bone in frames_:
                    at = _col_point(em, bone, (0.0, 0.0, 0.0), extra_dummies) if bone and extra_dummies is not None else None
                    events[cid].append({"type": 2, "start": round(f / SRC_FPS, 4), "end": round(f / SRC_FPS + 0.1, 4),
                                        "set": [{"offset": 0, "i32": at or shared}, {"offset": 8, "i32": bomb_judges[mode_name]}],
                                        "sample": {"anim": 3024, "judge": 301}})
                report.append({"clip": cid, "action": action, "kind": "bomb", "mode": mode_name, "judge": bomb_judges[mode_name],
                               "shots": len(frames_), "source": "mhw shell spawns (scales)"})
        if action == "TAKE_OFF" and not any(r.get("kind") == "wind" for r in report):
            judge += 1
            sources.append({"judge": judge, "kind": "melee", "damage": 0, "reaction_only": True, "state": "MHW TAKE_OFF (wind pressure)",
                            "hitbox": [{"radius": WIND["radius"], "dummies": [dummy["chest"], -1]}], "dummy": dummy["chest"], "knockback": 1.5, "dmg_level": 1})
            events[cid].append({"type": 1, "start": WIND["start"], "end": WIND["end"], "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
            report.append({"clip": cid, "action": action, "kind": "wind", "judge": judge, "windows": [[WIND["start"], WIND["end"]]]})
            continue
        if action in ("TAKE_OFF", "LANDING_WITHOUT_ATTACK") or action.startswith(NO_HIT):
            continue
        kind = "roar" if action.startswith(("THREAT", "BIND_VOICE")) else kind_of(action)  # flying roar, Deviljho's roar
        if kind == "limbs" and not any(k_.startswith("hand") for k_ in dummy):
            kind = "kick"  # a wyvern's "scratch" is its talons (Rathalos SCRATCH_FLY)
        if action == "NORMAL_BREATH":  # the wind-up: its SHOT clip fires (one fireball per breath)
            continue
        cid = mhw_clips.clip_id(bank, motion)
        h = hits.get(f"{bank}:{motion}") or hits.get((hit_alias or {}).get(f"{bank}:{motion}", ""), {})
        if kind == "roar":
            if any(r.get("kind") == "roar" and r.get("action") == action for r in report):
                continue  # one roar burst per roar action (its first clip; a second clip is the hold)
            judge += 1
            # MHW's roar never hurts (owner 2026-11-06: "it shouldnt deal damage it should just maybe stun"): 0 damage
            start, end, radius = roar_window(em, bank, motion)
            sources.append({"judge": judge, "kind": "melee", "damage": 0, "reaction_only": True, "state": "MHW THREAT (roar)",
                            "hitbox": [{"radius": radius, "dummies": [dummy["head"], -1]}], "dummy": dummy["head"], "knockback": 0.5, "dmg_level": 3})
            events[cid].append({"type": 1, "start": start, "end": end, "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
            report.append({"clip": cid, "action": action, "kind": "roar", "judge": judge, "radius_m": radius, "windows": [[start, end]]})
            continue
        # MHW shells (breaths, beams, spat / thrown shots): the timeline's own spawn frames (mhw_col.shell_spawns). The
        # roster had no lab hit pass, so breath clips without recorded frames fired NOTHING (owner test 2026-11-06:
        # Xeno'jiiva / Vaal Hazak / Fatalis "breath does nothing"). Recorded / hand-estimated frames keep priority.
        shell_meta, flame = {}, None
        if em in NO_PROJECTILES:
            kind = "body" if kind == "fireball" else kind
        if kind != "roar" and em not in NO_PROJECTILES:
            import mhw_col
            spawns = mhw_col.shell_spawns(em, bank, motion)
            if not spawns and (hit_alias or {}).get(f"{bank}:{motion}"):
                b_, m_ = (int(x) for x in hit_alias[f"{bank}:{motion}"].split(":"))
                spawns = mhw_col.shell_spawns(em, b_, m_)
            flame = FLAMES.get(em, {}).get((bank, motion))
            if not flame and em in FLAMES:  # its mirrored twin
                import mhw_takes
                flame = next((FLAMES[em][divmod(t, 4096)] for t in mhw_takes.twins(em).get(bank * 4096 + motion, []) if divmod(t, 4096) in FLAMES[em]), None)
            if flame and not spawns:
                spawns = [(float(flame[0]), 0)]  # the hold of a flame an earlier motion's shell started
            spawns = [(f, i) for f, i in spawns if i not in BOMBS.get(em, {}).get("shells", {})]
            # Charge warning / fire leak / bomb companion / landing wind are not independent damaging shots.
            if em == "em100":
                spawns = [(f, i) for f, i in spawns if i not in (6, 10)]
            if em == "em118":
                spawns = []  # all of this monster's damaging ranged kit is handled by the scale chain above
            melee = [w for w in mhw_col.attack_windows(em, bank, motion) if w["category"] == "hit" and not re.search("歩行|マズル", w["name"])]
            # wind pressure / tremor / roar shells are reaction volumes, not shots (added after this clip's own hits); a wind
            # BREATH (Paolumu) stays a shot
            if not (kind == "fireball" or SHELL_ACTION.search(action)):
                spawns = [(f, i) for f, i in spawns if not reaction_shell(em, i)]
            if spawns and (kind == "fireball" or SHELL_ACTION.search(action) or not melee) and not NO_SHELL.search(action):
                infos = [mhw_col.shell_info(em, i) or {"name": "", "radius_m": 1.0, "beam": False} for _, i in spawns]
                frames, beam = stream_frames(em, action, spawns, infos, mhw_clips._lmt(em, "00", bank)[motion].frames, (bank, motion), flame)
                sweep = BEAM_SWEEP.get(em, {}).get((bank, motion))
                if sweep:
                    frames, beam = [float(f) for f in range(sweep[0], sweep[1] + 1, SWEEP_STEP)], True
                h = {"frames": frames, "estimated": True}
                shell_meta = {"beam": beam, "sweep": bool(sweep), "radius": max(i["radius_m"] for i in infos), "shells": [i for _, i in spawns]}
                hurting = [x for _, i in spawns for x in mhw_col.shell_hits(em, i) if x["power"] > 1 and x["reaction"] in HUNTER_REACTION]
                if hurting:
                    shell_meta["record"] = max(hurting, key=lambda x: x["power"])
                if beam and ELEMENT[em] == "fire" and not flame:  # Fatalis: the whole flame burns (0.7 s hit list)
                    shell_meta["damage_frames"] = {a for a, _ in clusters([f for f, _ in spawns], gap=20)}
                kind = "fireball"
        if em in ("em100", "em118") and kind == "fireball" and not shell_meta:
            continue
        dmg = round(base_damage * DAMAGE[kind] * (BEAM_TICK if shell_meta.get("beam") and "damage_frames" not in shell_meta else 1.0))
        if kind == "fireball":
            if not h.get("frames"):
                continue
            judge += 1
            src = {"judge": judge, "kind": "projectile", "damage": dmg, "state": f"MHW {action}", "projectile": None, "dmg_level": 4,
                   "speed": (BEAM_SPEED if shell_meta.get("beam") else FIREBALL["speed"]) / 0.85, "range": FIREBALL["range"],
                   "blast": FIREBALL["blast"] if not shell_meta.get("beam") else 1.5,
                   **projectile_profile(em), "beam": bool(shell_meta.get("beam")), "fields": {}, "dummy": dummy["muzzle"]}
            record = shell_meta.get("record")
            if record:  # the shell's own power, reaction and radius (its speed / life are in an encrypted file: estimates)
                src.update(power=record["power"] * (BEAM_TICK if src["beam"] and "damage_frames" not in shell_meta else 1.0),
                           push=record["push"], dmg_level=HUNTER_REACTION[record["reaction"]][0],
                           knockback=HUNTER_REACTION[record["reaction"]][1], shot_radius=max(0.8, min(3.0, record["radius_m"])))
            if src["beam"] and src["element"] == "fire":
                src.update(visual="flame", speed=12.0 / 0.85, range=24.0)
            fan = next((v for k, v in FAN.items() if action.startswith(k)), None)
            if fan:
                src["fan"] = fan
            if em in FIREBALL_BLAST and not src["beam"]:
                src["blast"] = FIREBALL_BLAST[em]
            if flame:
                src["blast"] = 3.0
                src["plume"] = STAGE_PLUME if (bank, motion) in STAGE_MOTIONS else PLUME[em]
            arcs = {}
            sources.append(src)
            visual_src = None
            if "damage_frames" in shell_meta:
                judge += 1
                visual_src = {**src, "judge": judge, "visual_only": True, "damage": 0}
                sources.append(visual_src)
            # Shots leave along the muzzle's fixed axis (a DLL-driven NPC's bullet homing never engaged: agent tests
            # 2026-11-02, the flying breaths only hit a hunter standing ~13 m away, the aim point). Each fireball clip
            # therefore also gets copies aimed at AIM_BANDS distances; the controller plays the copy for the target's
            # distance (ai.json range_variants).
            high = False  # the base clip's shots come from high up (ballistic): only then distance-aimed copies
            # distance-aimed copies only for recorded / hand-estimated shots: shell-derived ones (the roster) would
            # need graph request slots the monsters do not have (Rathalos 110 / 110)
            copies = aim_variants is not None and extra_dummies is not None and not shell_meta
            for k, aim in [(None, None)] + list(enumerate(bands if copies else [])):
                if k is not None and not high:
                    break
                target_clip = cid if k is None else (k + 2) * 100000 + cid
                releases = sorted(set(h["frames"])) if h.get("estimated") else [a for a, _ in clusters(h["frames"], gap=20)]
                for n0, f0 in enumerate(releases):  # shell releases are distinct; repeated hunter contacts are one shot
                    f0 += FIREBALL["lead_frames"] if h.get("estimated") else 0  # estimates are release frames
                    release = max(0.0, f0 - FIREBALL["lead_frames"])
                    t = release / SRC_FPS
                    shot_src = visual_src if visual_src and release not in shell_meta["damage_frames"] else src
                    muzzle, shot_judge = dummy["muzzle"], shot_src["judge"]
                    if extra_dummies is not None:
                        look = head_aim(em, bank, motion, release)[:2] if shell_meta.get("sweep") else None
                        nfr_ = max(1.0, float(getattr(mhw_clips._lmt(em, "00", bank).get(motion), "frames", 1) or 1))
                        position, forward, mchar, rng = aimed_muzzle(em, bank, motion, release, action, True,
                                                                     mhw_clips.lift_at(lift, (bank, motion), release / nfr_),
                                                                     aim or (flame[2] + (flame[3] - flame[2]) * round(5 * n0 / max(1, len(releases) - 1)) / 5 if flame
                                                                             else AIM_RANGE_EM.get(em)), True, look)
                        up = [0.0, 1.0, 0.0] if abs(forward[1]) < 0.95 else [0.0, 0.0, -1.0]
                        extra_dummies.append({"id": muzzle_id, "name": f"muzzle {target_clip} @{t:.2f}", "bone": 0,
                                              "position": position, "forward": forward, "up": up})
                        if muzzle_id >= 32000:
                            raise ValueError("MHW projectile dummy id exceeds FLVER int16")
                        muzzle, muzzle_id = muzzle_id, muzzle_id + 1
                        # Nightreign launches an NPC's shot level whatever the muzzle's pitch (agent tests 2026-11-02:
                        # a muzzle 1.3 m up hits at any distance, one 5-6 m up passes over the hunter). A shot from
                        # higher up falls onto the aim point instead: its own Bullet row with launch speed and
                        # gravity solved for that drop and distance (bullet gravity measured in m/s^2).
                        drop, ahead = float(mchar[1]) - BALLISTIC["aim_height"], float(-mchar[2])
                        if drop > BALLISTIC["min_drop"]:
                            high = high or k is None
                            span = max(2.0, rng - ahead)
                            g = BALLISTIC["gravity"]
                            v = min(BALLISTIC["max_speed"], max(BALLISTIC["min_speed"], span / math.sqrt(2 * drop / g)))
                            g = 2 * drop * v * v / (span * span)
                            arc = (shot_src["judge"], round(v), round(g)) if flame or look else None
                            if arc in arcs:  # one Bullet row per 1 m/s step: a 5 s flame is 40 releases
                                shot_judge = arcs[arc]
                            else:
                                judge += 1
                                shot_judge = judge
                                if arc:
                                    arcs[arc] = judge
                                sources.append({**shot_src, "judge": judge, "ballistic": (round(v, 2), round(g, 2)),
                                            "state": f"{src['state']} {target_clip} @{t:.2f}"})
                    events[target_clip].append({"type": 2, "start": round(t, 4), "end": round(t + 0.1, 4),
                                                "set": [{"offset": 0, "i32": muzzle}, {"offset": 8, "i32": shot_judge}],
                                                "sample": {"anim": 3024, "judge": 301}})
                if k is not None:
                    aim_variants.setdefault(cid, []).append((target_clip, edges[k], edges[k + 1]))
            report.append({"clip": cid, "action": action, "kind": kind, "judge": judge, "damage": dmg,
                           "shell_radius_m": src.get("shot_radius"), "shots": len(events[cid]), "estimated": bool(h.get("estimated"))})
            continue
        # MHW's own attack collision (2026-11-06): the hit volumes the motion's timeline switches on, at their frames
        # and in their shapes. The motion-speed estimate below is only the fallback for motions without that data
        # (it opened hits on the wind-up: owner test 2026-11-06, Anjanath's kick / bite and Paolumu hit early).
        if extra_dummies is not None:
            alias_key = (hit_alias or {}).get(f"{bank}:{motion}", "")
            col_sources = col_plan(em, bank, motion, action, kind, base_damage, extra_dummies, judge, alias_key)
            if col_sources is not None:
                if not col_sources:
                    report.append({"clip": cid, "action": action, "kind": kind, "source": "mhw collision", "windows": []})
                for src_, wins_ in col_sources:
                    judge = src_["judge"]
                    sources.append(src_)
                    for a, b in wins_:
                        events[cid].append({"type": 1, "start": round(a / SRC_FPS, 4), "end": round(b / SRC_FPS, 4),
                                            "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
                    report.append({"clip": cid, "action": action, "kind": src_["mhw_kind"], "judge": judge,
                                   "damage": src_["damage"], "source": "mhw collision", "groups": src_["groups"], "reach_m": src_.get("reach_m"),
                                   "lunge": src_.get("lunge"),
                                   "windows": [[round(a / SRC_FPS, 2), round(b / SRC_FPS, 2)] for a, b in wins_]})
                continue
        parts, speed, height = SHAPES[kind]
        parts = [(a, b, r) for a, b, r in parts if a in dummy and (b is None or b in dummy)] or SHAPES["body"][0]
        if action.startswith("DASH"):  # a charge hits all the way (its run is ~6.6 m/s)
            speed = 3.0
        names = sorted({p for a, b, _ in parts for p in (a, b) if p})
        tracks, frames = part_tracks(em, bank, motion, names)
        if (lift or {}).get((bank, motion)):  # the flight altitude lifts every part (a ramp over the clip)
            ups_ = np.array([mhw_clips.lift_at(lift, (bank, motion), x / max(1, frames)) for x in range(int(frames) + 1)])
            tracks = {n: v + np.outer(ups_[:len(v)], [0.0, 1.0, 0.0]) for n, v in tracks.items()}
        wins = active_windows(tracks, frames, parts, speed, height)
        if h.get("frames") and not h.get("estimated"):
            # MHW's recorded contacts are live hit time too (flying kick 2:166 hit at 0.15-0.35 s, after the feet slowed
            # down): the windows are the motion's fast parts plus the recorded contacts
            merged = []
            for a, b in sorted(list(wins) + [(max(0, int(a) - 3), int(b) + 4) for a, b in clusters(h["frames"])]):
                if merged and a <= merged[-1][1] + 2:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                else:
                    merged.append((a, b))
            wins = merged
        if not wins:
            continue
        if kind == "body":  # a body slam / charge hits once per clip (the charge's stop clip hit 4x in 1 s)
            wins = [(wins[0][0], wins[-1][1])]
        judge += 1
        boxes = [{"radius": r, "dummies": [dummy[a], dummy[b] if b else -1]} for a, b, r in parts]
        sources.append({"judge": judge, "kind": "melee", "damage": dmg, "state": f"MHW {action}", "hitbox": boxes,
                        "dummy": boxes[0]["dummies"][0], "knockback": 2.5 if kind in ("tail", "body") else 1.5, "poison": kind == "kick",
                        "dmg_level": DMG_LEVEL.get(kind, 3)})
        for a, b in wins:
            events[cid].append({"type": 1, "start": round(max(0, a - 1) / SRC_FPS, 4), "end": round((b + 2) / SRC_FPS, 4),
                                "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
        report.append({"clip": cid, "action": action, "kind": kind, "judge": judge, "damage": dmg,
                       "windows": [[round(a / SRC_FPS, 2), round(b / SRC_FPS, 2)] for a, b in wins]})
    reaction_shells(em, motions, motion_actions, extra_dummies, sources, events, report, judge)
    scale_to_power(sources, report)
    return sources, dict(events), report


def reaction_shell(em, index):
    """The wind / tremor / roar volume a shell is (None: it is something else or its file has no volume)."""
    import mhw_col
    hits = mhw_col.shell_hits(em, index)
    if not hits or any(h["power"] > 0 or h["reaction"] not in (3, 5, 6) for h in hits):
        return None
    return max(hits, key=lambda h: h["radius_m"])


def roar_window(em, bank, motion):
    """(start s, end s, radius m) of a roar: the frame its timeline fires the roar shell and that shell's radius; the radius
    alone from the monster's other roar shells when this motion fires none; else the old estimate."""
    import mhw_col
    shells = [(f, h["radius_m"]) for f, i in mhw_col.shell_spawns(em, bank, motion)
              for h in [reaction_shell(em, i)] if h and h["reaction"] == 5 and f > 0]
    length = ROAR["end"] - ROAR["start"]
    if shells:
        f, r = shells[0]
        return round(f / SRC_FPS, 3), round(f / SRC_FPS + length, 3), r
    live = [w for w in mhw_col.attack_windows(em, bank, motion) if w["category"] == "roar"]
    start = live[0]["start"] / SRC_FPS if live else ROAR["start"]
    known = [h["radius_m"] for i in range(100) for h in [reaction_shell(em, i)] if h and h["reaction"] == 5 and h["radius_m"] >= 8]
    return round(start, 3), round(start + length, 3), min(known, default=ROAR["radius"])  # its smallest full roar; start = estimate


REACTION_SHELL_TIME = 0.2   # s a wind / tremor volume stays (its life is in the encrypted .shlp: estimate)
OTHER_OWNER = {"em118"}     # scale / wind shells of the bomb chain: worker `signature`


def reaction_shells(em, motions, motion_actions, extra_dummies, sources, events, report, judge):
    """Wind pressure and tremors that attack motions fire as shells (slams, landings, wing beats): a stagger without damage, at
    the source frame and radius, on the ground under the monster (the shell's own spawn bone is not readable)."""
    import mhw_clips
    import mhw_col
    if extra_dummies is None or em in OTHER_OWNER:
        return
    made = {}
    for bank, motion in motions:
        action = motion_actions.get((bank, motion), "")
        if action.startswith(NO_HIT) or action.startswith(("THREAT", "BIND_VOICE")) or SHELL_ACTION.search(action):
            continue
        cid = mhw_clips.clip_id(bank, motion)
        for f, index in mhw_col.shell_spawns(em, bank, motion):
            h = reaction_shell(em, index)
            if not h or h["reaction"] == 5:
                continue
            key = (h["reaction"], h["radius_m"])
            if key not in made:
                at = _col_point(em, 0xFFFF, (0.0, 0.0, 0.0), extra_dummies)
                if at is None:
                    return
                judge += 1
                made[key] = judge
                cat = "wind" if h["reaction"] == 6 else "tremor"
                sources.append({"judge": judge, "kind": "melee", "damage": 0, "reaction_only": True, "state": f"MHW {cat} shell {index}",
                                "hitbox": [{"radius": h["radius_m"], "dummies": [at, -1]}], "dummy": at, "mhw_kind": cat, **REACTION[cat]})
            a, b = round(f / SRC_FPS, 4), round(f / SRC_FPS + REACTION_SHELL_TIME, 4)
            events[cid].append({"type": 1, "start": a, "end": b, "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": made[key]}]})
            report.append({"clip": cid, "action": action, "kind": "wind" if h["reaction"] == 6 else "tremor", "judge": made[key],
                           "radius_m": h["radius_m"], "source": "mhw shell", "windows": [[a, b]]})


def scale_to_power(sources, report):
    """Damage in proportion to the source's attack powers. The monster's mean damage stays what it was (balance_stream owns the
    overall scale); sources without a readable power keep their old value."""
    known = [s for s in sources if s.get("power", 0) > 0 and s["damage"] > 0]
    if not known:
        return
    k = sum(s["damage"] for s in known) / sum(s["power"] for s in known)
    for s in known:
        s["damage"] = max(1, round(s["power"] * k))
    by_judge = {s["judge"]: s for s in known}
    for r in report:
        if r.get("judge") in by_judge:
            r["damage"], r["power"] = by_judge[r["judge"]]["damage"], round(by_judge[r["judge"]]["power"], 1)


# --- MHW attack collision (tools/mhw/mhw_col.py) -> Nightreign hit capsules -----------------------------------------
COL_DUMMY_BASE = 400   # FLVER dummy ids of the collision capsule ends (400-899; 100-1xx hit points, 150+ muzzles)
_col_dummies = {}      # (em, bone function, rounded offset) -> dummy id
# group-name words -> damage kind (the action-name kind is the fallback)
GROUP_KIND = [(re.compile(r"尻尾"), "tail"), (re.compile(r"噛"), "bite"), (re.compile(r"キック|蹴|踏|スタンプ"), "kick"),
              (re.compile(r"突進|タックル|体当|ボディ|プレス|のしかか|着地|ダイブ"), "body"), (re.compile(r"翼"), "wing"),
              (re.compile(r"爪|パンチ|腕|拳|ひっかき|引っ掻"), "limbs"), (re.compile(r"頭|角|ヘッド"), "bite")]
REACTION = {"wind": {"dmg_level": 1, "knockback": 0.8}, "tremor": {"dmg_level": 1, "knockback": 0.3},
            "roar": {"dmg_level": 3, "knockback": 0.5}}


def _col_point(em, fn, off, extra_dummies):
    """FLVER dummy id at MHW bone function `fn` + bone-local offset `off` (cm); 0xFFFF = the monster's root."""
    import mhw_mod3
    key = (em, fn, tuple(round(v, 1) for v in off))
    if key in _col_dummies:
        return _col_dummies[key]
    if em not in _skel:
        base = ROOT / "extracted/mhw/files/em" / em / "00"
        _skel[em] = mhw_mod3.read(base / "mod" / f"{em}_00.mod3", lods=())[:2]
    skel, _ = _skel[em]
    by_fn = {b.function: b for b in skel if b.function >= 0}
    if fn == 0xFFFF or fn not in by_fn:
        node, p = 0, np.array(off, float)
    else:
        world = {}
        for b in skel:
            world[b.index] = b.local if b.parent < 0 else b.local @ world[b.parent]
        b = by_fn[fn]
        node = b.index + 1
        p = (np.r_[np.array(off, float), 1.0] @ world[b.index])[:3]
    pos = (np.array([p[0], p[1], -p[2]]) * 0.01).round(5).tolist()
    did = COL_DUMMY_BASE + sum(1 for k in _col_dummies if k[0] == em)
    if did >= 900:
        return None
    _col_dummies[key] = did
    extra_dummies.append({"id": did, "name": f"col b{fn} {key[2]}", "bone": node, "position": pos,
                          "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
    return did


def squeeze(em, bank, motion, frame, groups, most=16, slack=0.35):
    """The groups' shapes with those left out that the others cover at this frame, down to the 16 an attack row holds:
    {(group, index)}, or None when a left-out shape's middle would lie more than `slack` m outside every kept one."""
    import mhw_clips
    import mhw_col
    node = mhw_clips.function_nodes(em)
    world = mhw_clips.pose_model(em, bank, motion, frame)
    point = lambda fn, off: (world[node.get(fn, 0)] @ np.array([off[0] / 100, off[1] / 100, -off[2] / 100, 1.0]))[:3]  # noqa: E731
    left = {}
    for g in groups:
        for i, s in enumerate(mhw_col.shapes(em, g)):
            if s["radius"] > 0:
                fa, fb = s["bones"]
                left[g, i] = (point(fa, s["offsets"][0]), point(fb if fb != 0xFFFF else fa, s["offsets"][1]), s["radius"] / 100)

    def outside(k, by):
        mid = (left[k][0] + left[k][1]) / 2
        a, b, r = left[by]
        d = b - a
        t = float(np.clip(np.dot(mid - a, d) / max(1e-6, float(np.dot(d, d))), 0, 1))
        return float(np.linalg.norm(a + t * d - mid)) - r
    far = {(k, o): outside(k, o) for k in left for o in left if o != k}
    keep, gone = set(left), []
    while len(keep) > most:
        k = min(keep, key=lambda k_: (min(far[k_, o] for o in keep if o != k_), left[k_][2]))
        keep.remove(k)
        gone.append(k)
    return keep if all(min(far[k, o] for o in keep) <= slack for k in gone) else None


def col_plan(em, bank, motion, action, kind, base_damage, extra_dummies, judge, alias_key=""):
    """[(source, [(start frame, end frame), ...]), ...] from MHW's collision windows of the motion, or None when the
    motion has none. Time is split where the set of live groups changes; each distinct set is one AtkParam (MHW's
    capsules as hit0..15). Wind pressure / tremor / roar volumes stagger without damage."""
    import mhw_col
    wins = mhw_col.attack_windows(em, bank, motion)
    if not wins and alias_key:
        b_, m_ = (int(x) for x in alias_key.split(":"))
        wins = mhw_col.attack_windows(em, b_, m_)
    if not wins:
        # a monster with collision data hits only where its timelines switch a volume on: a motion without windows is a
        # lead-in / turn / roar (Anjanath's DISCOVER turn got a 4.6 s estimated body hit, TURN_BITE_NEAR an early one)
        return [] if mhw_col.read(em)["groups"] else None
    cuts = sorted({w["start"] for w in wins} | {w["end"] for w in wins})
    spans = []  # (a, b, frozenset of groups)
    for a, b in zip(cuts, cuts[1:]):
        live = frozenset(w["group"] for w in wins if w["start"] <= a and w["end"] >= b)
        if live:
            if spans and spans[-1][2] == live and spans[-1][1] >= a:
                spans[-1] = (spans[-1][0], b, live)
            else:
                spans.append((a, b, live))
    by_name = {w["group"]: w for w in wins}
    record = lambda live_: max((r for r in (mhw_col.attack(em, g) for g in live_ if by_name[g]["category"] == "hit") if r),
                               key=lambda r: r["power"], default=None)
    # one blow, one hit list: touching spans of the same attack record (a volume that changes shape during the swing) become
    # one judge with the volumes of both - as two judges one Nergigante slam could hit twice
    blows = []
    for a, b, live in spans:
        r = record(live)
        if blows and r and blows[-1][1] >= a and record(blows[-1][2]) is r and \
                (sum(len(mhw_col.shapes(em, g)) for g in blows[-1][2] | live) <= 16
                 or squeeze(em, bank, motion, (blows[-1][0] + b) / 2, blows[-1][2] | live)):
            blows[-1] = (blows[-1][0], b, blows[-1][2] | live)
        else:
            blows.append((a, b, live))
    spans = blows
    out, made = [], {}
    for a, b, live in spans:
        hits = sorted(g for g in live if by_name[g]["category"] == "hit")
        use = hits or sorted(live)
        cat = "hit" if hits else by_name[use[0]]["category"]
        if live not in made:
            boxes = []
            kept = squeeze(em, bank, motion, (a + b) / 2, use) if sum(len(mhw_col.shapes(em, g)) for g in use) > 16 else None
            for g in use:
                for i_, s in enumerate(mhw_col.shapes(em, g)):
                    if s["radius"] <= 0 or kept and (g, i_) not in kept:
                        continue
                    fa, fb = s["bones"]
                    oa, ob = s["offsets"]
                    da = _col_point(em, fa, oa, extra_dummies)
                    same = fa == fb and all(abs(x - y) < 0.5 for x, y in zip(oa, ob))
                    db = -1 if same else _col_point(em, fb if fb != 0xFFFF or fa == 0xFFFF else fa, ob, extra_dummies)
                    if da is None:
                        continue
                    boxes.append({"radius": round(s["radius"] / 100.0, 3), "dummies": [da, db if db is not None else -1]})
            if not boxes:
                continue
            boxes = sorted(boxes, key=lambda x: -x["radius"])[:16]
            names = [by_name[g]["name"] for g in use]
            k = kind
            if cat == "hit":
                k = next((kk for rx, kk in GROUP_KIND for n in names if rx.search(n)), kind)
                if k not in DAMAGE:
                    k = "body"
            judge += 1
            src = {"judge": judge, "kind": "melee", "state": f"MHW {action} {'+'.join(names)}", "hitbox": boxes,
                   "dummy": boxes[0]["dummies"][0], "groups": use, "mhw_kind": k if cat == "hit" else cat}
            if cat == "hit":
                src.update(damage=round(base_damage * DAMAGE[k]), knockback=2.5 if k in ("tail", "body") else 1.5,
                           poison=k == "kick" and em == "em002", dmg_level=DMG_LEVEL.get(k, 3))
                r = record(use)
                if r and r["power"] > 1:
                    level, back = HUNTER_REACTION.get(r["reaction"], (3, 1.5))
                    src.update(power=r["power"], push=r["push"], dmg_level=level, knockback=back)
                elif r:  # power 0 / 1: the volume shoves, it does not hurt
                    src.update(damage=0, reaction_only=True, dmg_level=1, knockback=0.5)
            else:
                src.update(damage=0, reaction_only=True, **REACTION[cat])
            made[live] = (src, [])
            out.append(made[live])
        made[live][1].append((max(0.0, a - 1), b + 1))
        if cat == "hit":  # reach: how far from where the clip started its live volumes get (horizontal, + radius)
            reach = _col_reach(em, bank, motion, (a + b) / 2, [s for g in use for s in mhw_col.shapes(em, g)])
            made[live][0]["reach_m"] = round(max(made[live][0].get("reach_m", 0.0), reach), 2)
            if "lunge" not in made[live][0]:  # the first live window: root travel up to it (leap / lunge scaling)
                made[live][0]["lunge"] = [round(a / SRC_FPS, 3), round(_root_travel(em, bank, motion, a), 2), round(reach, 2)]
    return out or None


def _root_travel(em, bank, motion, frame):
    """horizontal root travel (m) from the motion's first frame to `frame`."""
    import mhw_lmt
    try:
        banks, _ = _load(em, bank)
    except (FileNotFoundError, KeyError):
        return 0.0
    mot = banks[motion]
    rt = {t.usage % 3: t for t in mot.tracks if t.bone == -1}
    if 1 not in rt:
        return 0.0
    p0, p1 = mhw_lmt.sample(rt[1], 0.0), mhw_lmt.sample(rt[1], min(float(mot.frames), frame))
    return float(np.hypot(p1[0] - p0[0], p1[2] - p0[2])) / 100.0


def _col_reach(em, bank, motion, frame, shapes):
    import mhw_preview
    try:
        banks, (skel, remap) = _load(em, bank)
    except (FileNotFoundError, KeyError):
        return 0.0
    mot = banks[motion]
    world = mhw_preview.pose(skel, remap, mot, min(float(mot.frames), frame))
    start = mhw_preview.pose(skel, remap, mot, 0.0)
    by_fn = {b.function: b.index for b in skel if b.function >= 0}
    root0 = start[0][3, :3] if len(start) else np.zeros(3)
    best = 0.0
    for s in shapes:
        for fn, off in zip(s["bones"], s["offsets"]):
            if fn not in by_fn:
                continue
            p = (np.r_[np.array(off, float), 1.0] @ world[by_fn[fn]])[:3]
            best = max(best, float(np.hypot(p[0] - root0[0], p[2] - root0[2])) / 100.0 + s["radius"] / 100.0)
    return best


FIRE_FX = {"bullet": 646612, "hit": 646613, "source": "/sfx/sfxbnd_c4660.ffxbnd.dcx",
           "effects": [646610, 646611, 646612, 646613]}
VISUAL_FX = {
    "fire": FIRE_FX,
    # Native Bullet 4150100 (basilisk curse mist).
    # Only visuals are borrowed; the plain emitter remains the damaging donor.
    "death": {"bullet": 641500, "hit": -1, "source": "/sfx/sfxbnd_c4150.ffxbnd.dcx", "effects": [641500]},
    # Resident common effects: Glintstone Icecrag 10440000, Storm Blade 2060, Rock Sling 10471009,
    # Magma Shot 10480000/10480002. Each FXR was verified in the owner's commoneffects binder.
    "ice": {"bullet": 523032, "hit": 523033}, "wind": {"bullet": 440082, "hit": 440083},
    "physical": {"bullet": 530132, "hit": 530133}, "rock": {"bullet": 524502, "hit": 524504},
    "magic": {"bullet": 523572, "hit": -1}, "lightning": {"bullet": 525502, "hit": 525503},
    "flame": {"bullet": 530405, "hit": 530406},  # resident Dragonfire 10700000 / 10700102, a full flame plume
}


def visual_bundle(sources):
    """One character-scoped native dependency bundle; common effects are already resident."""
    bundles = {fx["source"]: fx for s in sources if s["kind"] == "projectile"
               for fx in [VISUAL_FX[s.get("visual", s.get("element", "physical"))]] if fx.get("source")}
    if len(bundles) > 1:
        raise ValueError("MHW mixed character VFX bundles require an explicit merge")
    return next(iter(bundles.values()), None)
# native fireball + fire blast of Nightreign's c4660 (its Bullet 4660320 / 4660321: 30 m/s, 3.5 m blast), packed into
# the monster's own effect binder sfx/sfxbnd_<dst>.ffxbnd.dcx (effects load with their character)


EMITTER_DONOR = 10301000  # the bullet row every damaging RoR2 shot clones (Lesser Wisp: 3 of 3 hits, 2026-11-01)


def fireball_visuals(rows, sources, atk_id_of):
    """Fireballs: build_ror2_enemy's bullet recipe on the plain emitter donor (the same rows damage the player for the
    RoR2 wisps) with the c4660 fireball / blast effects. Agent test 2026-11-01: clones of the fire-visual donor
    (10030001: isAiInterruptShootNoDamageBullet) and of c4660's own fireball (launch condition, shared hit list) flew
    and burst on the player for 0 damage."""
    shots = {atk_id_of(s["judge"]): s for s in sources if s["kind"] == "projectile"}
    fans = {atk_id_of(s["judge"]) for s in sources if s["kind"] == "projectile" and s.get("fan")}
    ballistic = {atk_id_of(s["judge"]): s["ballistic"] for s in sources if s["kind"] == "projectile" and s.get("ballistic")}
    bombs = {atk_id_of(s["judge"]): s["bomb"] for s in sources if s["kind"] == "projectile" and s.get("bomb")}
    extra_rows = []
    for r in rows:
        if r["param"] != "Bullet":
            continue
        if r["id"] in shots:
            src = shots[r["id"]]
            fx = VISUAL_FX[src.get("visual", src.get("element", "physical"))]
            r["copy_from"] = EMITTER_DONOR
            # Gentle yaw homing for every fireball: the 900 deg/s turn (a 1.9 m circle at 30 m/s) let airborne shots
            # wheel past the hunter - only the fan (15 deg/s) ever hit from the air (agent tests 2026-11-02). The shot
            # is aimed by its muzzle (distance-aimed clip copies); homing only trims it.
            yaw_homing = r["set"].get("homingAngle", 15) if r["id"] in fans else 15
            if r["id"] in fans:  # one hit per sweep (all three balls hit for 165 in the 2026-11-01 agent fight)
                r["set"]["isUseSharedHitList"] = 1
            size = src.get("shot_radius", 2.2)  # the shell's own radius; 2.2 = the old guess
            r["set"].update(sfxId_Bullet=fx["bullet"], sfxId_Hit=fx["hit"], sfxId_Flick=fx["hit"], hitRadius=size,
                            hitRadiusMax=size, homingAngle=yaw_homing, homingAngleX=900, hormingStopRange=3.0,
                            # the launcher's (muzzle's) angle sets the shot's initial direction, pitch included: with
                            # the donor's 0 every shot left level and flying breaths passed over the hunter's head
                            isOwnerOverrideInitAngle=1,
                            bulletSfxDeleteType_byHit=1, bulletSfxDeleteType_byLifeDead=1, bulletSfxDeleteType_byForceErase=1)
            if src.get("beam"):
                r["set"].update(isUseSharedHitList=1, dmgHitRecordLifeTime=0.7, homingAngle=0, homingAngleX=0)
                if src.get("visual") == "flame":
                    r["set"].update(life=1.5, dist=18.0)
            if src.get("plume"):
                r["set"].update(src["plume"])
            if src.get("visual_only"):
                # Denser Anjanath/Fatalis flames are presentation only; preserve their existing damage cadence.
                r["set"].update(atkId_Bullet=-1, HitBulletID=-1)
            if r["id"] in ballistic:  # launched level from the mouth, gravity brings it down (shots never pitch)
                v, g = ballistic[r["id"]]
                r["set"].update(initVellocity=v, maxVellocity=v, minVellocity=v, gravityInRange=g, gravityOutRange=g)
            if r["id"] in bombs:  # a scale: dropped / flung, lands, lies glowing on its fuse, then the blast (child)
                bm = bombs[r["id"]]
                v = bm["speed"]
                r["set"].update(initVellocity=v, maxVellocity=v, minVellocity=v, gravityInRange=9.8, gravityOutRange=9.8,
                                atkId_Bullet=-1, life=5.0, dist=40.0, hitRadius=0.4, hitRadiusMax=0.4,
                                isPenetrateMap=0, isPenetrateChr=0, homingAngle=0, homingAngleX=0,
                                hormingStopRange=0, autoSearchNPCThinkID=0, lockShootLimitAng=0, isOwnerOverrideInitAngle=1,
                                numShoot=bm["per_spawn"], shootAngleYMaxRandom=float(bm["spread"]), shootAngleXMaxRandom=10.0,
                                sfxId_Hit=-1, sfxId_Flick=-1, HitBulletID=r["id"] + 600)
                assert not any(x["param"] == "Bullet" and x["id"] == r["id"] + 600 for x in rows), "scale fuse id taken"
                extra_rows.append({"param": "Bullet", "id": r["id"] + 600, "copy_from": EMITTER_DONOR, "name": "MHW scale fuse",
                             "set": {"atkId_Bullet": -1, "life": round(bm["fuse"] + 0.1, 3), "dist": 0, "initVellocity": 0,
                                     "maxVellocity": 0, "minVellocity": 0, "gravityInRange": 0, "gravityOutRange": 0,
                                     "hitRadius": 0, "hitRadiusMax": -1, "numShoot": 1, "homingAngle": 0, "HitBulletID": -1,
                                     "autoSearchNPCThinkID": 0, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)},
                                     "sfxId_Bullet": FIRE_FX["bullet"], "sfxId_Hit": -1, "sfxId_Flick": -1, "sfxId_ForceErase": -1,
                                     "seId_Bullet1": -1, "seId_Bullet2": -1, "seId_Hit": -1, "seId_Flick": -1, "isHitBothTeam": 0,
                                     "bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1,
                                     "intervalCreateBulletId": r["id"] + 500, "intervalCreateWaitTime": round(bm["fuse"], 3),
                                     "intervalCreateTimeMin": 60, "intervalCreateTimeMax": 60}})
        elif r["id"] - 500 in shots:  # impact blast (child, already on the emitter donor)
            r["copy_from"] = EMITTER_DONOR
            # the native blast's sweep (c4660 4660321: 1 m over 0.5 s, radius 3.5 -> 3.5): a 0-length, 0.15 s blast
            # burst 1-2 m beside the player for 0 damage (agent test 2026-11-01)
            radius = shots[r["id"] - 500].get("blast", FIREBALL["blast"])
            r["set"].update(sfxId_Bullet=-1, life=0.5, dist=1.0, initVellocity=2.0, maxVellocity=2.0, minVellocity=2.0,
                            hitRadius=radius, hitRadiusMax=radius, isPenetrateChr=1)
            if r["id"] - 500 in bombs:  # the scale's own blast effect (its falling shot shows none on landing)
                r["set"].update(sfxId_Bullet=FIRE_FX["hit"], gravityInRange=0, gravityOutRange=0, initVellocity=0, maxVellocity=0,
                                minVellocity=0, dist=0, HitBulletID=-1, intervalCreateBulletId=-1)
    rows.extend(extra_rows)


def poison_rows(rows, sources, atk_id_of):
    """Kick hits build up poison (Rathalos talons): a native poison SpEffect on the kick AtkParam rows."""
    sys.path.insert(0, str(ROOT / "tools/ds3"))
    import build_ds3_enemy as ds3
    effect = ds3.status_effect(-1, {"poizonAttackPower": POISON}, rows)
    kicks = {atk_id_of(s["judge"]) for s in sources if s.get("poison")}
    for r in rows:
        if r["param"] == "AtkParam_Npc" and r["id"] in kicks:
            r["set"]["spEffectId0"] = effect
    # stamina a guard costs: the record's push (15-90, a usual blow 30) instead of the same share for every attack
    push = {atk_id_of(s["judge"]): s["push"] for s in sources if s.get("push") and not s.get("reaction_only")}
    for r in rows:
        if r["param"] == "AtkParam_Npc" and r["id"] in push:
            r["set"]["atkStam"] = max(1, round(r["set"]["atkStam"] * min(2.5, max(0.5, push[r["id"]] / 30))))
    # breath status build-up (STATUS: Vaal Hazak's effluvium -> scarlet rot) on the shots' AtkParam rows
    made = {}
    for src in sources:
        st = src.get("status")
        if not st:
            continue
        if tuple(st) not in made:
            made[tuple(st)] = ds3.status_effect(-1, {st[0]: st[1]}, rows)
        for r in rows:
            if r["param"] == "AtkParam_Npc" and r["id"] == atk_id_of(src["judge"]):
                r["set"]["spEffectId0"] = made[tuple(st)]
    return effect


if __name__ == "__main__":
    em = sys.argv[1] if len(sys.argv) > 1 else "em002"
    r = summarize_hits(em)
    print(f"{len(r)} motions with hits -> extracted/mhw/takes23/{em}_hits.json")
