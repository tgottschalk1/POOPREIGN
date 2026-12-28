"""RoR2 controller + effect schedule for one character (used by build_ror2_enemy.py).

    ror2, vfx, derived = build(cfg, gameplay, clips, loco, model, plan, src, clip_dir, sounds)

ror2.json (DLL lab/ror2_ai.cpp, a port of RoR2's BaseAI):
  drivers   the master's AISkillDrivers in priority order (+ reviewed extras): skill, distance band, HP band, movement
            type (chase / strafe / flee / stop), move input scale, sprint, no-repeat, max times, update-timer override
  skills    SkillDef cooldown + stock and the activation state's chain: one step per entity state (or replayed fire clip)
            with the state's duration. Clips the state plays with a playbackRate parameter are retimed to that duration
            (Unity stretches them); Gesture-layer states use the extractor's additive composites (over idle / over the
            run cycle) and keep moving, Body-layer states stop the AI (root motion of the clip moves the body).
  loco      idle (breathing composite when the rig has an additive idle layer), forward/back/left/right run cycles
vfx.json (DLL lab/vfx.cpp): the character's RoR2 effects (tools/ror2/ror2_vfx.py), dummy tracks of every clip the
controller plays, and per step: charge / muzzle / laser / tracer / projectile / explosion events at the state's times.
Derived clips (retimed copies, attack-only copies of idle) are written into clip_dir with their TAE events, dummy tracks
and sounds.
"""
import copy
import json
import math
from pathlib import Path

import source_rules

SLOTS = {0: "primary", 1: "secondary", 2: "utility", 3: "special"}
WORLD = 1.0                 # RoR2 metres per Nightreign metre for player-relative distances (the RoR2 player ~ a Nightreign player)
SPEED = 0.64                # RoR2 projectile speeds -> Nightreign (0.85 player-relative x0.75: owner 2026-12-14 "projectiles a bit fast")
SPRINT = 1.45               # RoR2 CharacterBody.sprintingSpeedMultiplier
PLAYER_RADIUS_ROR2 = 0.5    # RoR2 survivor capsule radius (AISkillDriver distances are centre to centre)
SURVIVOR_MASS = 100.0       # RoR2 survivor CharacterMotor mass (attack force / mass = launch speed)
SURVIVOR_FRICTION = 80.0    # RoR2 survivor ground acceleration (m/s^2): how fast a shove decays on the ground
MOVES = {0: "stop", 1: "chase", 2: "strafe", 3: "flee"}
DURATION_FIELDS = ("baseDuration", "duration", "baseChargeDuration", "chargeDuration", "baseExitDuration", "baseEntryDuration")
MOVE_STATES = ("Run", "Walk", "WalkForward", "Fly", "Movement", "Locomotion")
DIRS = {"forward": (0.0, -1.0), "back": (0.0, 1.0), "left": (1.0, 0.0), "right": (-1.0, 0.0)}  # Nightreign root motion axes
DIR_ORDER = ("forward", "back", "left", "right")  # DLL Ror2Step.moveClips order
REFERENCE = Path(__file__).resolve().parents[2] / "data" / "reference" / "ror2"
ROSTER_BY_MASTER = {m["master"]: f"ror2.{k}" for k, m in json.loads(
    (Path(__file__).resolve().parents[2] / "data" / "ror2_roster.json").read_text(encoding="utf-8"))["models"].items()}


def measured_lines(key):
    """Line renderers seen on the original at runtime (aiming lasers): {prefab name: {width_max, color, length_median}}."""
    path = REFERENCE / f"{key}.json"
    if not path.exists():
        return {}
    lines = json.loads(path.read_text(encoding="utf-8")).get("lines", {})
    return {name.replace("(Clone)", "").rsplit("_", 1)[0] if name.rsplit("_", 1)[-1].isdigit() else name.replace("(Clone)", ""): v
            for name, v in lines.items()}


def load_reference(key):
    """Measured behaviour of the original character (RoR2 reference lab, tools/reflab/ror2): per entity state the
    runtime duration, displacement and its direction. {} when the character has not been captured yet."""
    path = REFERENCE / f"{key}.json"
    if not path.exists():
        return {}
    ref = json.loads(path.read_text(encoding="utf-8"))
    return {name.split("/", 1)[-1]: st for name, st in ref.get("states", {}).items()}


def body_state(clips, names):
    """First Body-layer animator state among names: (state, clip ids)."""
    for name in names:
        for lname, ids, st in clips.by_state.get(name, []):
            if lname == "Body":
                return st, ids
    return None, []


def playback_rate(st, move_speed):
    """Unity plays a state at its speed x its multiplier parameter. RoR2: walkSpeed = CharacterBody.moveSpeed (motor-driven
    bodies), mainRootPlaybackRate = moveSpeed / baseMoveSpeed = 1 at base speed (root-motion bodies: Beetle, Golem).
    Some controllers' name tables lack the walkSpeed hash: a slow state (< 0.5) without a resolved parameter is one."""
    if st is None:
        return 1.0
    speed = float(st.get("speed") or 1.0)
    if st.get("speed_param") == "walkSpeed" or (st.get("speed_param") is None and speed < 0.5):
        return max(0.1, speed * move_speed)
    return max(0.1, speed)


def set_root_motion(c, vx, vz, until=None, pulse=False):
    """Linear root motion (Nightreign metres per second in the body's frame: forward -Z, left +X) over the whole clip, or
    only until `until` seconds. The engine moves the character controller by it, so collision and ground stay native.
    pulse: swimmers (Jellyfish) thrust once per cycle - speed v (1 - cos 2 pi t / T), same mean speed."""
    n = max(2, int(c["spline"]["numFrames"]))
    duration = float(c["duration"])
    samples = []
    for i in range(n):
        t = duration * i / (n - 1)
        t = min(t, until) if until is not None else t
        if pulse and duration > 0.2:
            t = t - duration / (2 * math.pi) * math.sin(2 * math.pi * t / duration)
        samples.append([vx * t, 0.0, vz * t, 0.0])
    c["root_motion"] = {"up": [0.0, 1.0, 0.0, 0.0], "forward": [0.0, 0.0, 1.0, 0.0], "duration": duration, "samples": samples}
    return c


def root_motion_length(c):
    rm = c.get("root_motion")
    if not rm or not rm.get("samples"):
        return 0.0
    last = rm["samples"][-1]
    return math.hypot(last[0], last[2])


def knockback_distance(force):
    """RoR2 attack force on a grounded survivor: launch speed force / mass, decelerated by the survivor's ground
    acceleration -> distance v^2 / 2a (Nightreign AtkParam knockbackDist, applied by the engine with collision)."""
    v = force / SURVIVOR_MASS
    return round(min(6.0, max(0.5, v * v / (2 * SURVIVOR_FRICTION) * WORLD)), 2)


def _num(f, names, default=None):
    for n in names:
        v = f.get(n)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    return default


def retime_clip(c, k, new_id):
    c = copy.deepcopy(c)
    c["duration"] *= k
    sp = c["spline"]
    sp["blockDuration"] *= k
    sp["blockInverseDuration"] /= k
    sp["frameDuration"] *= k
    if c.get("root_motion"):
        c["root_motion"]["duration"] *= k
    c["anim_id"] = new_id
    c["nr_name"] = f"a{new_id // 1000000:03d}_{new_id % 1000000:06d}"
    return c


def projectile_waves(fields):
    """FireMissiles' source clock, including the recovery after its last wave.

    The animator clip is restarted by the source for each wave; its short length
    is not the lifetime of the entity state (Voidling: five waves, then 3 s).
    """
    count = int(fields.get("numWaves") or 0)
    interval = float(fields.get("baseDelayBetweenWaves") or 0)
    if count <= 0 or interval <= 0:
        return None
    initial = float(fields.get("baseInitialDelay") or 0)
    duration = initial + interval * (count - 1) + float(fields.get("baseEndDelay") or 0)
    return duration, [initial + i * interval for i in range(count)]


def repeat_clip(c, duration, new_id):
    """Loop a sampled pose without slowing it or restarting the entity state."""
    from hk_spline_encode import encode_clip
    from hk_spline import decode_clip

    fps = 30
    n = max(2, round(duration * fps) + 1)
    period = float(c["duration"])
    source_frames = int(c["spline"]["numFrames"])
    decoded = {}
    frames = []
    for i in range(n):
        t = i / fps
        f = min(source_frames - 1, round((t % period) / period * (source_frames - 1)))
        if f not in decoded:
            decoded[f] = list(decode_clip(c, f).values())
        frames.append(decoded[f])
    binding = c.get("binding", {})
    motion = None
    samples = (c.get("root_motion") or {}).get("samples")
    if samples:
        motion = []
        for i in range(n):
            t = i / fps
            cycle = int(t / period)
            at = min(len(samples) - 1, round((t % period) / period * (len(samples) - 1)))
            motion.append([samples[at][j] + cycle * (samples[-1][j] - samples[0][j]) for j in range(4)])
    result = encode_clip(frames, fps, new_id, binding.get("originalSkeletonName", ""), root_motion=motion,
                         track_bones=binding.get("transformTrackToBoneIndices"))
    # Non-frame-aligned budgets still have exactly the source state's duration.
    return retime_clip(result, duration / result["duration"], new_id)


def build(cfg, gameplay, clips, loco, model, plan, src, clip_dir, sounds, tracks_path=None):
    unit = float(model.get("nr_scale", 0.65))  # body size: RoR2 -> Nightreign metres for this character
    dist = WORLD                    # player-relative distances (AI bands, pulls, teleports) stay RoR2's
    speed_scale = SPEED             # projectile speeds relative to the player
    r_ror2 = float((gameplay.get("capsule") or {}).get("radius", 0.5))
    # Body travel speed: the RoR2 move speed at this body's size, so the legs (played at RoR2's playback rate) and the
    # travel agree (a rat-sized Beetle trots at ~1.2 m/s as its own RunForwardRM does, it does not glide at 5 m/s).
    base_move = float(gameplay["stats"].get("baseMoveSpeed") or 0.0)
    ground = base_move * unit
    if cfg.get("worm") or cfg.get("strider_walk"):  # the baked travel wave carries the worm / the baked Voidling gait
        rm = clips.meta.get(loco["walk"], {}).get("root_motion_m")
        if rm and clips.meta[loco["walk"]].get("duration"):
            ground = math.hypot(rm[0], rm[2]) / clips.meta[loco["walk"]]["duration"]

    def gap(d, default):
        """RoR2 centre distance -> Nightreign surface gap (the DLL compares the distance between the two bodies)."""
        if not isinstance(d, (int, float)) or not math.isfinite(d) or abs(d) > 1e30:
            return default
        return round(max(0.0, (float(d) - r_ror2 - PLAYER_RADIUS_ROR2) * dist), 3)
    measured = load_reference(Path(src).name)
    lines_measured = measured_lines(Path(src).name)
    composites = json.loads((src / "composites.json").read_text()) if (src / "composites.json").exists() else {"gestures": {}}
    tracks_path = tracks_path or src / "dummy_tracks.json"
    tracks_src = json.loads(Path(tracks_path).read_text()) if Path(tracks_path).exists() else {"rest": {}, "clips": {}}
    fx_src = json.loads((src / "vfx" / "effects.json").read_text()) if (src / "vfx" / "effects.json").exists() else {"effects": {}, "projectiles": {}}
    effects, projectiles = fx_src["effects"], fx_src["projectiles"]
    fx_sounds, nse_sounds = fx_src.get("sounds", {}), fx_src.get("hit_sounds", {})
    events = plan["events"]
    dummy_names = model["dummy_names"]
    next_id = [max(clips.meta) + 1]
    tracks = dict(tracks_src["clips"])
    used_clips = set()

    def new_clip(src_id, k, label, motion=None, loop_duration=None, event_source=None):
        """Copy of clip src_id with time scale k (events, dummy track, sounds follow). motion: (vx, vz, until) linear root
        motion for the copy; None keeps the source's (retimed with the clip)."""
        nid = next_id[0]
        next_id[0] += 1
        c = json.loads((clip_dir / f"{src_id}.json").read_text())
        c = repeat_clip(c, loop_duration, nid) if loop_duration else retime_clip(c, k, nid)
        if motion is not None:
            set_root_motion(c, *motion)
        (clip_dir / f"{nid}.json").write_text(json.dumps(c))
        mf = json.loads((clip_dir / "manifest.json").read_text())
        mf["clips"].append({"anim_id": nid, "duration": c["duration"], "source_entry": label, "status": "ok"})
        (clip_dir / "manifest.json").write_text(json.dumps(mf, indent=1))
        clips.meta[nid] = {**clips.meta[src_id], "name": label, "duration": c["duration"]}
        clock_source = src_id if event_source is None else event_source
        events[nid] = [{**e, "start": round(e["start"] * k, 4), "end": round(e["end"] * k, 4)} for e in events.get(clock_source, [])]
        if str(src_id) in tracks:
            tracks[str(nid)] = {d: {"dt": t["dt"] * k, "p": t["p"]} for d, t in tracks[str(src_id)].items()}
            if loop_duration:
                for d, track in tracks_src["clips"].get(str(src_id), tracks[str(src_id)]).items():
                    points, interval = track["p"], track["dt"]
                    period = float(clips.meta[src_id]["duration"])
                    tracks[str(nid)][d] = {"dt": 1 / 30, "p": [points[min(len(points) - 1, round((i / 30 % period) / interval))]
                        for i in range(round(loop_duration * 30) + 1)]}
        sounds.extend([(nid, t * k, ev, vol) for (cid, t, ev, vol) in list(sounds) if cid == clock_source])
        return nid

    def dummy_for(muzzles):
        for m in muzzles:
            if m in dummy_names:
                return dummy_names[m]
        for m in ("Head", "MuzzleMouth", "Chest", "Muzzle"):
            if m in dummy_names:
                return dummy_names[m]
        return next(iter(dummy_names.values()), -1) if dummy_names else -1

    def gesture(st, clip):
        return any(layer and layer.startswith("Gesture") and clips.state(name, layer) == clip for layer, name in st["anims"])

    def step_vfx(st, duration, times, k, first=True):
        f = st["fields"]
        obj = {key: v["object"] for key, v in f.items() if isinstance(v, dict) and v.get("object")}
        obj_fields = [(key, v) for key, v in f.items() if isinstance(v, dict) and v.get("object")]

        def visual_fallback(p):
            """A projectile without a ghost (damage zones, ground predictors) or an object the state spawns: the visual
            is the spawned object (Grandparent sunPrefab, False Son lunarRainPrefab), else the state's tracer beam
            (Voidling multi-beam finale) with its explosion as the impact."""
            impact = p.get("impact") or next((n for key, n in obj.items() if "explosion" in key.lower() and n in effects), "")
            spawned = next((n for key, n in obj.items() if key.lower().endswith("prefab") and n in effects and not any(
                w in key.lower() for w in ("effect", "muzzle", "flash", "charge", "indicator", "warning", "hand", "tracer", "vfx"))), None)
            if spawned:
                return spawned, impact
            tracer_ = next((n for key, n in obj.items() if "tracer" in key.lower() and n in effects), "")
            return tracer_, impact
        muzzle = dummy_for(st["muzzles"])
        kind = st["kind"]
        fired = bool(times)  # this step's clip carries the state's attack (the main phase)
        times = sorted({round(t * k, 4) for t in times}) or ([0.05] if kind else [])
        out = []
        tracer = next((n for key, n in obj.items() if "tracer" in key.lower() and n in effects), None)
        hit = next((n for key, n in obj.items() if any(w in key.lower() for w in ("hiteffect", "impacteffect", "explosioneffect", "blasteffect"))
                    and n in effects), None)
        for key, name in obj.items():
            lk = key.lower()
            if "projectile" in lk:
                continue
            if name not in effects:
                continue
            if "laser" in lk:
                ml = lines_measured.get(name, {})
                # measured on the original: runtime width (Golem 0.02 m, not the C# default 0.2) and vertex colour
                width = float(ml.get("width_max") or (float(f.get("laserMaxWidth") or 0) * unit))
                out.append({"t": 0.0, "type": "beam", "fx": name, "dummy": muzzle, "duration": round(duration, 3),
                            "width": width, "color": ml.get("color"), "grow": "Golem" in name or bool(f.get("laserMaxWidth")),
                            "world": True})
            elif "beam" in lk and any(w in lk for w in ("vfx", "prefab")) and "charge" not in lk and "impact" not in lk:
                # the beam itself (Voidling beamVfxPrefab: 250 m cylinders on EyeMuzzle) rides the muzzle for the whole
                # state at RoR2's world size; it sweeps with the dummy (it was missing - the spin beam had no visual)
                out.append({"t": 0.0, "type": "attach", "fx": name, "dummy": muzzle, "duration": round(duration, 3), "world": True})
            elif "charge" in lk or (kind is None and any(w in lk for w in ("effect", "vfx", "prefab"))):
                out.append({"t": 0.0, "type": "attach", "fx": name, "dummy": muzzle, "duration": round(duration, 3)})
            elif name == tracer:
                for t in times:
                    out.append({"t": t, "type": "tracer", "fx": name, "dummy": muzzle, "impact": hit or "", "world": True})
            elif name == hit:
                if not tracer and kind == "blast":  # melee hit sparks only appear on a hit in RoR2
                    for t in times:
                        out.append({"t": t, "type": "blast", "fx": name, "dummy": muzzle, "world": True})
            elif "blink" in lk and lk.endswith("prefab"):
                # Imp Overlord BlinkState: blinkPrefab where it vanishes, blinkDestinationPrefab where it reappears
                # The destination flash warns of the actual impact, even when the clip has a long recovery.
                at_ = (times[0] if fired else round(max(0.0, duration - 0.05), 4)) if "destination" in lk else 0.0
                out.append({"t": at_, "type": "flash", "fx": name, "dummy": muzzle, "world": True})
            elif "flamethrower" in lk:
                if not fired:
                    continue  # the flame belongs to the main phase only (no flame in the prep / exit clips)
                # Flamebreath: one flamethrower effect on the muzzle for the whole flame (ScaleParticleSystemDuration
                # newDuration = flamethrowerDuration), not one per damage tick
                span = _num(f, ("baseFlamethrowerDuration", "flamethrowerDuration")) or (duration - times[0])
                # Start the stream at phase entry. Delaying it with the first damage tick erased the windup.
                out.append({"t": 0.0, "type": "attach", "fx": name, "dummy": muzzle, "duration": round(min(duration, float(span)), 3), "aim": True})
            elif any(w in lk for w in ("muzzle", "flash", "effectprefab", "swing", "bite", "slash", "trail", "fire")):
                for t in times:
                    out.append({"t": t, "type": "flash", "fx": name, "dummy": muzzle})
        ov = st.get("override", {})
        markers = clips.meta.get(clip_of_step[0], {}).get("markers") or {}
        for ev in ov.get("vfx", []):  # reviewed effects of body-driven states (Magma Worm breach / impact)
            e = {k: v for k, v in ev.items() if k not in ("marker", "muzzle")}
            e["t"] = round(float(markers.get(ev["marker"], ev.get("t", 0.0)) if ev.get("marker") else ev.get("t", 0.0)) * k, 4)
            e["dummy"] = dummy_for([ev["muzzle"]]) if ev.get("muzzle") else muzzle
            if e["type"] == "projectile":
                p = dict(projectiles.get(ev.get("projectile", ""), {}))
                if not p.get("ghost"):
                    p["ghost"], p["impact"] = visual_fallback(p)
                e.setdefault("ghost", p.get("ghost", ""))
                e.setdefault("impact", p.get("impact", ""))
                e["speed"] = round(float(ev.get("speed") or p.get("speed") or 20.0) * speed_scale, 2)
                e.setdefault("life", float(p.get("lifetime") or 6.0))
            if e["type"] != "projectile" and e.get("fx") not in effects:
                continue
            out.append(e)
        if kind == "projectile":
            pname = None
            pref = f.get("projectilePrefab") or f.get("projectilePrefabs")
            if isinstance(pref, dict):
                pname = pref.get("object")
            if not pname or pname not in projectiles:  # waveProjectileLeftPrefab, fistProjectilePrefab, ...
                pname = next((v["object"] for key, v in obj_fields if "projectile" in key.lower() and v["object"] in projectiles), pname)
            src_attack = next((s for s in plan["sources"] if s["state"] == st["state"]), {})
            pname = src_attack.get("projectile") or pname
            p = dict(projectiles.get(pname or "", {}))
            if not p.get("ghost"):
                p["ghost"], p["impact"] = visual_fallback(p)
            count, spread = (src_attack.get("fan") or (1, 0))
            spd = float(src_attack.get("speed") or p.get("speed") or 40.0) * speed_scale
            for t in times[:16]:
                out.append({"t": t, "type": "projectile", "ghost": p.get("ghost", ""), "impact": p.get("impact", ""), "dummy": muzzle,
                            "speed": round(spd, 2), "life": float(p.get("lifetime") or 6.0), "count": int(count), "spread": float(spread),
                            "homing": bool(src_attack.get("homing")), "world": True})
        kept = [e for e in out if not (e["type"] == "projectile" and not e.get("ghost") and not e.get("impact"))]
        if kind is not None and not ov.get("vfx"):
            # A state playing several clips (prep / main / exit) shows its effects once, as RoR2 does: entry effects
            # (charge glows) on the state's first clip, firing effects on the clip that fires. Every clip of the chain
            # used to repeat all of them (Titan FireFist: three fist ghosts, two of them without a hit).
            if not fired:
                kept = [e for e in kept if first and e["type"] == "attach"]
            elif not first:
                kept = [e for e in kept if not (e["type"] == "attach" and "charge" in str(e.get("fx", "")).lower())]
        for e in out:
            if e not in kept:  # no visual exists for it (tethers, invisible damage zones): the gameplay bullet stays
                limitations.append(f"{st['state'].rsplit('.', 1)[-1]}: projectile without a RoR2 ghost or impact effect - no visual")
        return kept

    comps = gameplay.get("projectiles", {})
    by_judge = {s_["judge"]: s_ for s_ in plan["sources"]}

    def strike_name(judge):
        return f"ror2_{cfg['dst']}_{judge}"

    def strike_clip(judge):
        return f"StrikeRor2{cfg['dst'].upper()}J{judge}"

    def projectile_motion(s_):
        """RoR2's own projectile motion (ProjectileSimple / ProjectileSteerTowardTarget / Rigidbody / impact explosion),
        player-relative speeds as the rest of the import (SPEED)."""
        p_ = comps.get(s_.get("projectile") or "", {})
        simple = p_.get("ProjectileSimple", {})
        hitscan = s_["kind"] == "bullet" and not s_.get("projectile")
        speed = float(s_.get("speed") or simple.get("desiredForwardSpeed") or (400.0 if hitscan else 40.0)) * SPEED
        expl = p_.get("ProjectileImpactExplosion") or p_.get("ProjectileExplosion") or {}
        life = float(simple.get("lifetime") or expl.get("lifetime") or 5.0)
        blast = s_.get("blast") or expl.get("blastRadius")
        steer = p_.get("ProjectileSteerTowardTarget", {})
        homing = float(steer.get("rotationSpeed") or 0.0)
        # RoR2's own ProjectileSteerTowardTarget wins; a reviewed roster homing only fills projectiles without component
        # data (several were native-bullet aim workarounds)
        if not p_ and isinstance(s_.get("homing"), (int, float)) and not isinstance(s_.get("homing"), bool):
            homing = float(s_["homing"])
        rb = p_.get("Rigidbody") or {}
        count, spread = s_.get("fan") or (1, 0)
        m = {"speed": round(speed, 3), "life": round(min(life, 20.0), 3), "homing": round(homing, 2),
             # RoR2 Physics.gravity (globalgamemanagers PhysicsManager) is -30 m/s^2; speeds are player-relative (SPEED), so
             # the arc keeps its shape with accelerations scaled by SPEED^2
             "gravity": round(30.0 * SPEED * SPEED, 3) if rb.get("useGravity") and not rb.get("isKinematic") else 0.0,
             "radius": round(float((p_.get("SphereCollider") or {}).get("radius") or 0.0) * WORLD, 3),
             "blast": round(float(blast) * WORLD, 3) if blast else 0.0, "count": int(count), "spread": float(spread),
             "range": round(float(s_.get("range") or 80.0) * WORLD, 2), "hitscan": hitscan,
             "at_target": bool(s_.get("at_target")), "single": "ProjectileSingleTargetImpact" in p_}
        if expl.get("falloffModel") is not None:
            m["falloff"] = int(expl["falloffModel"])  # BlastAttack.FalloffModel: 0 none, 1 linear, 2 sweet spot
        # RoR2 ground waves (ProjectileCharacterController: sunder, Mithrix slam waves) run along the floor
        m["ground"] = "ProjectileCharacterController" in p_
        if s_.get("at_target"):  # born at the target's feet, erupts after its fuse (Titan FireFist pre-fist projectile)
            m["fuse"] = round(float(s_.get("fuse", 1.0)), 3)
            m["blast"] = m["blast"] or 5.0
        if s_.get("sun"):  # stationary damaging hazard (Grandparent's sun): hits every interval within its radius
            sun = s_["sun"]
            m.update(sun_life=float(sun.get("life", 12.0)), sun_radius=round(float(sun.get("radius", 25.0)) * WORLD, 2),
                     sun_interval=float(sun.get("interval", 1.0)))
        fields = dict(s_.get("fields") or {})
        if not fields:  # secondary sprays (".Meatballs") carry no fields: the state's own configuration
            base_state = s_["state"].rsplit(".", 1)[0] if s_["state"].count(".") > 2 else s_["state"]
            for k_, v_ in ((gameplay.get("configs") or {}).get(base_state) or {}).items():
                try:
                    fields[k_] = float(v_)
                except (TypeError, ValueError):
                    pass
        # Trajectory lobs: the state solves the launch so the blob lands on the aim point at a horizontal speed
        # (Trajectory.CalculateInitialYSpeed with Physics.gravity): Beetle Queen FireSpit projectileHSpeed, Grandparent
        # GroundSwipe projectileHorizontalSpeed, Clay Dunestrider FireBombardment the projectile's own velocity
        hs = fields.get("projectileHSpeed") or fields.get("projectileHorizontalSpeed")
        if not hs and s_["state"].endswith("FireBombardment"):
            hs = simple.get("velocity") or simple.get("desiredForwardSpeed")
        if hs:
            m["lob"] = round(float(hs) * SPEED, 3)
            m["gravity"] = m["gravity"] or round(30.0 * SPEED * SPEED, 3)
        if hitscan:  # BulletAttack.radius (thick bullets: Elder Lemurian flame breath 3 m) and its spread cone
            m["radius"] = round(float(fields.get("radius") or fields.get("bulletRadius") or 0.0) * WORLD, 3)
            if m["count"] <= 1 and fields.get("maxSpread"):
                m["spread"] = round(2.0 * float(fields["maxSpread"]), 3)
        if m["count"] > 1 and fields.get("baseFireDuration") and fields.get("projectileCount"):
            # FireMegaFireball-style volleys: shot i leaves at i x fireDuration / count (FloorToInt(age / fireDuration x n))
            m["interval"] = round(float(fields["baseFireDuration"]) / m["count"], 4)
        return m

    HIT_FX = ("hitEffectPrefab", "impactEffectPrefab", "beamImpactEffectPrefab")
    BLAST_FX = ("slamImpactEffect", "blastEffectPrefab", "explosionEffect", "fissureExplosionEffectPrefab", "explosionEffectPrefab")

    def state_fx(fields, names):
        for n in names:
            v = (fields or {}).get(n)
            if isinstance(v, dict) and v.get("object") in effects:
                return v["object"]
        return ""

    def step_hits(clip_id, k, vfx_list, state=None, first=True, fields=None):
        """source_attacks: RoR2's own attack classes for the DLL hit runtime (lab::Ror2Controller). Every TAE hit event
        of the step's clip becomes the attack RoR2 runs - OverlapAttack hit boxes (the HitBoxGroup's box ends, tracked
        per clip), BlastAttack sphere, beam / hitscan BulletAttack, or a projectile flying RoR2's motion - on the step's
        clock. Damage is delivered natively by the shared impact host's strike for that attack (its AtkParam values),
        so rolls, guards and i-frames stay the engine's. The step's projectile ghosts ride on their projectile hits."""
        out = []
        ghosts = sorted((e_ for e_ in vfx_list if e_["type"] == "projectile"), key=lambda e_: e_["t"])
        for e in sorted(events.get(clip_id, []), key=lambda e_: e_["start"]):
            if e["type"] not in (1, 2):
                continue
            j = next((x["i32"] for x in e.get("set", []) if x["offset"] == 8), None)
            s_ = by_judge.get(j)
            if s_ is None or s_["kind"] in ("telegraph", "aimline") or s_["state"].endswith(".Close"):
                continue  # .Close: the native point-blank sphere for thick bullets; the capsule test covers point-blank
            if state and s_["state"] != state and not s_["state"].startswith(state + "."):
                continue  # another state replaying this clip (Clay Templar MinigunSpinDown on the minigun loop) fires nothing
            h = {"t": round(e["start"] * k, 4), "end": round(max(e["end"], e["start"] + 1 / 30) * k, 4), "strike": strike_clip(j), "judge": j}
            # RoR2 spawns the attack's hitEffectPrefab on what it hits (OverlapAttack / BulletAttack): on the strike
            if state_fx(fields, HIT_FX):
                h["hit_fx"] = state_fx(fields, HIT_FX)
            # OverlapAttack.impactSound / bullet hit NetworkSoundEventDef: RoR2 plays it where the attack lands
            for f_, v_ in (fields or {}).items():
                if "sound" in f_.lower() and isinstance(v_, dict) and nse_sounds.get(v_.get("object")):
                    h["sound"] = nse_sounds[v_["object"]]
                    break
            if e["type"] == 1 and s_["kind"] == "melee":
                h["kind"] = "melee"
                h["boxes"] = [{"a": b_["dummies"][0], "b": b_["dummies"][1], "r": round(float(b_["radius"]), 3)} for b_ in s_.get("hitbox") or []]
                if not h["boxes"]:
                    h["boxes"] = [{"a": s_.get("dummy", -1), "b": -1, "r": round(1.2 * WORLD, 3)}]
            elif e["type"] == 1 and s_["kind"] == "blast":
                h.update(kind="blast", dummy=s_.get("dummy", -1), radius=round(float(s_.get("radius", 3.0)) * WORLD, 3),
                         at_target=bool(s_.get("at_target")))
                if state_fx(fields, BLAST_FX):  # the slam / blast effect where the BlastAttack fires (Mithrix slam impact)
                    h["fx"] = state_fx(fields, BLAST_FX)
            elif e["type"] == 1 and s_["kind"] == "beam":
                h.update(kind="beam", dummy=s_.get("dummy", -1), dummy2=s_.get("dummy2", -1), radius=round(float(s_.get("radius", 1.0)) * WORLD, 3))
            elif e["type"] == 2:
                h.update(kind="hitscan" if s_["kind"] == "bullet" and not s_.get("projectile") else "projectile",
                         dummy=next((x["i32"] for x in e["set"] if x["offset"] == 0), s_.get("dummy", -1)), **projectile_motion(s_))
                g_ = min(ghosts, key=lambda e_: abs(e_["t"] - h["t"]), default=None)
                if g_ is not None and abs(g_["t"] - h["t"]) < 0.2:
                    h["ghost"], h["impact"] = g_.get("ghost", ""), g_.get("impact", "")
                    if g_.get("count", 1) > 1 and h["count"] <= 1:
                        h["count"], h["spread"] = g_["count"], g_.get("spread", 0.0)
                elif s_.get("projectile") in projectiles:  # RoR2's ghost / impact of that projectile (secondary sprays)
                    h["ghost"] = projectiles[s_["projectile"]].get("ghost", "")
                    h["impact"] = projectiles[s_["projectile"]].get("impact", "")
                if h.get("sun_life") and not first:
                    continue  # one sun per channel: the replayed channel clips do not spawn more
            else:
                continue
            out.append(h)
        return out

    skills = {}
    limitations = []
    clip_of_step = [None]
    for slot, sub in plan["chains"].items():
        sdef = plan["skill_defs"].get(slot, {})
        steps = []
        dashed = set()  # a state's dash is baked once per skill (its later clips in the chain are its recovery)
        prev_state = None
        for st, clip, is_main, hold in sub:
            clip_of_step[0] = clip
            first_of_state = st["state"] != prev_state
            prev_state = st["state"]
            f = st["fields"]
            ov = st.get("override", {})
            base = clips.meta.get(clip, {})
            semantic_clip = plan["aliases"].get(clip, clip)
            clip_len = float(base.get("duration", 0.5))
            dur_field = _num(f, DURATION_FIELDS)
            waves = projectile_waves(f)
            if waves:
                dur_field = waves[0]
            if ov.get("step_duration"):
                dur_field = float(ov["step_duration"])
            k = 1.0
            own = clip != loco["idle"] and (clip not in plan["aliases"] or clip in plan.get("animation_aliases", set())) and hold is None
            stretched = any(name in st.get("rate_anims", []) and clips.state(name, layer) == semantic_clip
                            for layer, name in st["anims"])
            seg = (st.get("seg_durations") or {}).get(clip)
            if waves and clip_len > 0:
                duration = waves[0]
                k = duration / clip_len
            elif is_main and st.get("loop_span") is not None:
                # A sustained state's budget is shared by its clip replays. Each
                # replay keeps the source cadence instead of lasting a full state.
                duration = st["loop_span"]
            elif seg:  # measured clip chain segment (RoR2 animator transition times)
                duration = seg
            elif hold is not None:
                duration = hold
            elif own and stretched and dur_field and clip_len > 0.05 and abs(dur_field / clip_len - 1) > 0.05:
                k = dur_field / clip_len
                duration = dur_field
            else:
                duration = max(clip_len, dur_field or 0) if own else (dur_field or clip_len)
            if not is_main and f.get("entryDuration") and "prep" in base.get("name", "").lower():
                duration = float(f["entryDuration"])
                k = duration / clip_len
            step_clip, move_clip, dir_clips = clip, -1, None
            loop_duration = duration if is_main and st.get("loop_span") else None
            if loop_duration:
                step_clip = new_clip(clip, 1, f"{base.get('name', clip)} (loop for {duration:g}s)", loop_duration=loop_duration)
            elif k != 1.0:
                step_clip = new_clip(clip, k, f"{base.get('name', clip)} (x{k:.2f} {st['state'].rsplit('.', 1)[-1]})")
            scrub = (composites.get("scrubbed") or {}).get(st["state"].rsplit(".", 1)[-1])
            if scrub is not None and is_main:
                # the parameter-scrubbed layer (Voidling's head spin) is baked into this composite (ror2_extract
                # scrubbed_layers); the source clip's own events (sounds) ride along
                step_clip = new_clip(scrub, 1.0, clips.meta.get(scrub, {}).get("name", str(scrub)), event_source=clip)
            is_gesture = own and gesture(st, semantic_clip) and scrub is None
            if is_gesture:
                ci, cr = composites["gestures"].get(f"{semantic_clip}:idle"), composites["gestures"].get(f"{semantic_clip}:run")
                if ci is not None:
                    step_clip = new_clip(ci, k, f"{base.get('name', clip)} over idle", loop_duration=loop_duration, event_source=clip)
                if cr is not None:
                    # the legs keep running under the gesture: forward root motion at the body's travel speed
                    move_clip = new_clip(cr, k, f"{base.get('name', clip)} over run", motion=(0.0, -ground, None),
                                         loop_duration=loop_duration, event_source=clip)
                    # RoR2 keeps the Body layer's blend tree under every gesture: the same attack over the back / left /
                    # right cycles, so a strafing body walks sideways while it attacks (DLL: the motor holds the
                    # travel of the copy it plays; no copy for a direction = the body stands for the attack)
                    dir_clips = [move_clip]
                    for d_ in DIR_ORDER[1:]:
                        cd_ = composites["gestures"].get(f"{semantic_clip}:run_{d_}")
                        dir_clips.append(new_clip(cd_, k, f"{base.get('name', clip)} over run {d_}",
                                                  motion=(DIRS[d_][0] * ground, DIRS[d_][1] * ground, None),
                                                  loop_duration=loop_duration, event_source=clip) if cd_ is not None else -1)
            fire = plan["fire"].get((st["state"], clip), [])
            first_fire = min([t * k for t in fire], default=None)
            vfx_list = step_vfx(st, duration, fire, k, first_of_state)
            # RoR2 AnimationEvents.CreateEffect / CreatePrefab: the clip spawns its event's prefab at the named child
            # (the Parent's slam impact at "SlamZone" - its GroundSlam state never spawns slamImpactEffect itself)
            for ev in clips.meta.get(clip, {}).get("events") or []:
                if ev.get("function") in ("CreateEffect", "CreatePrefab") and ev.get("object"):
                    t_ = round(float(ev["time"]) * k, 4)
                    if t_ <= duration + 1e-3 and not any(v_.get("fx") == ev["object"] and abs(v_.get("t", -9) - t_) < .05 for v_ in vfx_list):
                        vfx_list.append({"t": t_, "type": "flash", "fx": ev["object"], "world": True,
                                         "dummy": dummy_names.get(ev.get("string") or "", dummy_for([]))})
            if hold is not None and clip == loco["idle"]:
                # wind-up without its own animation: the body keeps its current pose / locomotion - unless the state shows
                # effects (Golem laser charge): then a copy of the idle stretched over the wind-up carries their TAE events
                idle_src = composites.get("idle_loop") or loco["idle"]
                if vfx_list and idle_src is not None and clips.meta.get(idle_src, {}).get("duration", 0) > 0.1:
                    step_clip = new_clip(idle_src, max(1.0, duration / clips.meta[idle_src]["duration"]), f"Idle hold ({st['state'].rsplit('.', 1)[-1]})")
                else:
                    step_clip = -1
            if cfg.get("source_attacks"):
                hits = step_hits(step_clip if step_clip >= 0 else clip, 1.0 if step_clip >= 0 else k, vfx_list, st["state"], first_of_state, f)
                # the projectile ghosts fly with their hits (one motion, one impact); other effects stay as they are
                vfx_list = [e_ for e_ in vfx_list if e_["type"] != "projectile" or not any(h_.get("ghost") == e_.get("ghost") for h_ in hits)]
            else:
                hits = None
            machine = sdef.get("machine") or "Body"
            step = {"state": st["state"].rsplit(".", 1)[-1], "clip": step_clip, "move_clip": move_clip, "duration": round(duration, 3),
                    "root": bool(own and not is_gesture and machine == "Body"),
                    "track": round(first_fire + 0.05, 3) if first_fire is not None and st["kind"] == "melee" else round(duration, 3),
                    "vfx": vfx_list, **({"hits": hits} if hits is not None else {})}
            if dir_clips and any(c_ >= 0 for c_ in dir_clips[1:]):
                step["move_clips"] = dir_clips
            # RoR2 runs the Body and Weapon state machines side by side: a Weapon-machine attack (Wisp embers, Golem
            # laser) never stops the body. Its clip gets one copy per travel direction carrying the body's travel as
            # root motion (the DLL picks the copy for the driver's movement; reference lab: a kited Lesser Wisp moves
            # 94% of the time while attacking every 4 s).
            # A Weapon-machine gesture with no run composite (the Planetarium Voidling's eye blasts / beams play "over
            # idle"): the same moving copies - a clip without root motion left the body standing for the whole attack
            # (the engine applied no motor travel during it: owner 2026-11-20 "voidling just sits there")
            if own and machine != "Body" and step_clip >= 0 and ground > 0 and not step.get("move_clips") and                     (not is_gesture or move_clip < 0):
                step["move_clips"] = [new_clip(step_clip, 1.0, f"{base.get('name', clip)} (moving {d_})",
                                               motion=(DIRS[d_][0] * ground, DIRS[d_][1] * ground, None)) for d_ in DIR_ORDER]
            # InterruptPriority: after durationBeforePriorityReduces another ready skill may cut the state short (RoR2
            # Mithrix chains slam -> bash -> slide this way: measured 0.75 s bash / 2.27 s slam of 4 s states).
            before = _num(f, ("durationBeforePriorityReduces",))
            short_ = st["state"].rsplit(".", 1)[-1]
            ms = measured.get(short_)
            if before and before < duration:  # state time (the clip stretch k is already part of the state's timing)
                step["interrupt_after"] = round(before, 3)
            elif ms and ms.get("count", 0) >= 2 and ms.get("duration_median") and ms["duration_median"] < 0.8 * duration:
                step["interrupt_after"] = round(float(ms["duration_median"]), 3)
            if is_main and ov.get("effects"):
                step["effects"] = [{**e, **({"distance": e["distance"] * dist} if "distance" in e else {}),
                                    **({"strength": e["strength"] * dist} if "strength" in e else {})} for e in ov["effects"]]
            # Code-driven dashes (RoR2 sets the motor velocity in these states; the clips are in place): baked as root
            # motion of the step's clip, so the engine moves the body with collision instead of the DLL teleporting it.
            short = st["state"].rsplit(".", 1)[-1]
            dash_dir = next((d_ for w_, d_ in (("Left", "left"), ("Right", "right"), ("Backward", "back"), ("Back", "back"))
                             if w_ in short), "forward")
            dash = None
            ms = measured.get(short)
            # code-driven body motion: slides, dashes, lunges and blinks (RoR2 Imp BlinkState lerps the body 25 m along
            # the move input in 0.3 s) - calibrated by the measured distance / time when the state was captured
            teleports = any(e_.get("kind") == "teleport" for e_ in ov.get("effects", []))  # true blinks (Imp Overlord, worm)
            is_dash = machine == "Body" and not teleports and any(w_ in short for w_ in ("Slide", "Dash", "SprintBash", "Lunge", "Blink"))
            # A later clip of an already dashed state is its run-out: RoR2's slide is 0.3 s (BaseSlideState), then the
            # body is back in normal movement and keeps running. Mithrix's 0.8 s run-out on the run clip played in place
            # ("keeps running in place for a second", owner 2026-10-22): it travels at run speed instead.
            run_out = short in dashed and is_dash and (short, step_clip) not in dashed
            if run_out:
                dash = (ground, step["duration"])
            elif short in dashed or not is_dash:
                dash = None
            elif ms and (ms.get("displacement_median") or 0) > 1.0 and (ms.get("duration_median") or 0) > 0.05:
                # calibrated by the original game: the state's distance / time (reference lab), at this body's size
                dash = (float(ms["displacement_median"]) / float(ms["duration_median"]) * unit, step["duration"])
            elif "Slide" in short:  # SlideIntro/SlideForward: a short burst (RoR2 slides at ~2x move speed)
                dash = (ground * 2.0, min(step["duration"], 0.5))
            elif any(w_ in short for w_ in ("Dash", "SprintBash", "Lunge")):  # sprinting attack
                dash = (ground * SPRINT, min(step["duration"], 1.2))
            if dash and dash[0] > 0 and step_clip >= 0:
                dashed.update({short, (short, step_clip)})
                dx_, dz_ = DIRS[dash_dir]
                src_clip = step_clip
                step["clip"] = step_clip = new_clip(src_clip, 1.0, f"{base.get('name', clip)} ({short} dash)",
                                                    motion=(dx_ * dash[0], dz_ * dash[0], dash[1]))
                step["root"] = True
                if "Slide" in short or "Blink" in short:
                    # RoR2 SlideIntroState picks Slide{Forward,Backward,Left,Right} from the move input: one copy per
                    # direction, chosen by the DLL from the driver's travel (strafe -> left / right, flee -> back)
                    step["move_clips"] = [step_clip if d_ == dash_dir else
                                          new_clip(src_clip, 1.0, f"{base.get('name', clip)} (Slide {d_})",
                                                   motion=(DIRS[d_][0] * dash[0], DIRS[d_][1] * dash[0], dash[1])) for d_ in DIR_ORDER]
            # RoR2 attack forces on the target become the attack's native knockback (AtkParam knockbackDist): the engine
            # shoves the player with collision. (The DLL used to write the player's position: through walls.)
            fire_k = [t * k for t in fire]
            knock = None
            if "idealDistanceToPlaceTargets" in f and st["kind"]:
                knock = round(min(6.0, float(f["idealDistanceToPlaceTargets"]) * dist), 2)
            elif st["kind"]:
                force = _num(f, ("pushAwayForce", "forceMagnitude", "weaponForce", "blastAttackForce", "force", "fistForce", "bonusForce"))
                if force and force / SURVIVOR_MASS >= 2.0:
                    knock = knockback_distance(force)
            if knock:
                for s_ in plan["sources"]:
                    if s_["state"] == st["state"]:
                        s_["knockback"] = max(knock, s_.get("knockback", 0.0))
            ms_sum = (measured.get(short) or {}).get("summons")
            if is_main and ms_sum:
                step["effects"] = [e_ for e_ in step.get("effects", []) if e_.get("kind") != "summon"]  # measured wins
                # measured in the original: which master the state spawns and when (Beetle Queen eggs -> Beetle Guards)
                for master_, info in ms_sum.items():
                    rid = ROSTER_BY_MASTER.get(master_)
                    if not rid:
                        print(f"summon: {short} spawns {master_} - not in the roster, skipped")
                        continue
                    for t_ in info["times"]:
                        step.setdefault("effects", []).append({"kind": "summon", "id": rid, "count": 1, "at": round(float(t_), 3)})
            if is_main and cfg.get("heal") and st["state"].endswith(cfg["heal"]["state"]):
                step.setdefault("effects", []).append({"kind": "heal", "at": cfg["heal"].get("at", 1.0), "amount": cfg["heal"]["amount"]})
            # every copy the DLL can play needs its dummy tracks (vfx.json): the directional / slide copies were missing,
            # so effects during them fell back to the rest pose (Lesser Wisp embers, Mithrix slides, Imp Overlord spikes)
            for c_ in (step_clip, move_clip, step["clip"], *step.get("move_clips", [])):
                if c_ is not None and c_ >= 0:
                    used_clips.add(c_)
            steps.append(step)
        if steps:
            # reviewed SkillDef tuning (roster skill_overrides by skill def name: Mithrix phase 4 shards fire one 12-shard
            # burst per recharge instead of 12 stocks x 12 shards back to back)
            sov = (cfg.get("skill_overrides") or {}).get(sdef.get("name") or "", {})
            skills[slot] = {"cooldown": float(sov.get("cooldown", sdef.get("cooldown") or 0)),
                            "stock": int(sov.get("stock", sdef.get("stock") or 1)), "steps": steps}

    source_rules.source_hits(cfg, skills)
    source_rules.signatures(cfg, skills)
    drivers = []
    for k_, extra in enumerate(cfg.get("extra_attacks", [])):  # skills RoR2 swaps in at runtime (reviewed): highest priority
        drivers.append({"name": extra["state"].rsplit(".", 1)[-1], "skill": f"extra{k_}", "min_gap": gap(extra.get("min", 0.0), 0.0),
                        "max_gap": gap(extra.get("max", 60.0), 1e9), "min_hp": -1, "max_hp": extra.get("below_hp", 2.0), "move": "chase"})
    current = {slot: (sdef.get("skill_name"), sdef.get("name")) for slot, sdef in plan["skill_defs"].items()}
    def body_ranged(sub):
        kinds = [(st["kind"], any("tracer" in k.lower() for k in st["fields"])) for st, _, _, _ in sub if st["kind"]]
        if any(k in ("projectile", "bullet") or tracer for k, tracer in kinds):
            return False
        return any(k in ("melee", "blast") for k, _ in kinds)
    melee_slots = {slot for slot, sub in plan["chains"].items() if body_ranged(sub)}

    def melee_gap(d, default):
        """Melee reach scales with the attacker's body (its hit boxes did); a floor keeps tiny bodies (Beetle) in reach."""
        if not isinstance(d, (int, float)) or not math.isfinite(d) or abs(d) > 1e30:
            return default
        return round(max(0.35, (float(d) - r_ror2 - PLAYER_RADIUS_ROR2) * unit), 3)
    # RoR2 pairs bands: "Slam 0-10 m while ready, else strafe 0-10 m, chase 10-25 m". A boundary that equals a melee
    # driver's boundary is the same distance in RoR2 and must scale the same way, or the pair breaks (Beetle Guard:
    # slam shrank to 2.2 m, strafe stayed 8 m -> it strafed at 5.6 m forever and never slammed).
    melee_bounds = {round(float(d_[k_]), 3) for d_ in gameplay["ai"] if SLOTS.get(d_["skillSlot"]) in melee_slots
                    for k_ in ("minDistance", "maxDistance") if isinstance(d_[k_], (int, float)) and math.isfinite(d_[k_]) and d_[k_] > 0}

    def band(d_, slot_, default):
        # a boundary within 20 % of a melee driver's is the same distance in RoR2's design (Imp: Slash 0-9 m while ready,
        # StrafeBecausePrimaryIsntReady 0-10 m) - scaled apart, the Imp strafed at 4.5-5.5 m forever and never slashed
        near = isinstance(d_, (int, float)) and math.isfinite(d_) and any(abs(float(d_) - b_) <= 0.2 * b_ for b_ in melee_bounds)
        if slot_ in melee_slots or near:
            return melee_gap(d_, default)
        return gap(d_, default)
    for d in gameplay["ai"]:
        slot = SLOTS.get(d["skillSlot"])
        if d["skillSlot"] >= 0 and slot not in skills:
            continue
        if d.get("requiredSkill") and d["requiredSkill"] not in current.get(slot, ()):
            continue  # RoR2 selects it only while that slot holds the required SkillDef (another phase's kit)
        inf = lambda v, dflt: v if isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 1e30 else dflt
        drivers.append({"name": d.get("customName") or "", "skill": slot if d["skillSlot"] >= 0 else "",
                        "min_gap": band(d["minDistance"], slot, 0.0) if d["minDistance"] else 0.0,
                        "max_gap": gap(d["maxDistance"], 1e9) if source_rules.ranged(d, slot, skills, bool(cfg.get("worm"))) else band(d["maxDistance"], slot, 1e9),
                        **source_rules.sight(d),
                        "abstain": d.get("buttonPressType") == 1, "aim_confirm": bool(d.get("activationRequiresAimConfirmation", 0)),
                        "next": d.get("nextHighPriorityOverride") or "",
                        "min_hp": inf(d["minUserHealthFraction"], -1.0), "max_hp": inf(d["maxUserHealthFraction"], 2.0),
                        "ready": bool(d.get("requireSkillReady", 1)) if d["skillSlot"] >= 0 else False,
                        "move": MOVES.get(d.get("movementType"), "chase"), "move_scale": float(d.get("moveInputScale") or 1.0),
                        "sprint": bool(d.get("shouldSprint", 0)), "no_repeat": bool(d.get("noRepeat", 0)),
                        "max_times": int(d.get("maxTimesSelected", -1) if d.get("maxTimesSelected") is not None else -1),
                        "hold": float(d.get("driverUpdateTimerOverride") or -1)})
        # reviewed AI tuning per driver name (roster driver_overrides: {"PotsAndStrafe": {"move_scale": 0.6}, ...})
        for k_, v_ in ((cfg.get("driver_overrides") or {}).get(d.get("customName") or "", {})).items():
            drivers[-1][k_] = v_

    # Locomotion (blend tree of the Body layer's run/walk state). The engine moves the body by each clip's root motion
    # (character controller: collision, ground, no teleporting); the DLL only picks the clip and turns the body.
    blend = {}
    run_state, _ = body_state(clips, MOVE_STATES)
    for name in MOVE_STATES:
        for lname, ids, st in clips.by_state.get(name, []):
            if lname != "Body":
                continue
            # A clip named for one direction beats a diagonal (Beetle Guard: RunLeftForward came first and became the
            # forward cycle - it ran at the player diagonally); diagonals only fill a direction without its own cycle.
            ranked = []
            for cid in ids:
                n = clips.meta[cid]["name"].lower().rsplit("|", 1)[-1]
                hits = {key for key, words in (("forward", ("forward",)), ("back", ("backward", "back")), ("left", ("left",)), ("right", ("right",)))
                        if any(w in n for w in words)}
                ranked += [(len(hits), key, cid) for key in hits]
            for _, key, cid in sorted(ranked, key=lambda x: x[0]):
                blend.setdefault(key, cid)
        if blend:
            break
    fwd = blend.get("forward", loco["walk"])
    glide = fwd is not None and "Glide" in str(clips.meta.get(fwd, {}).get("name", ""))
    rate = playback_rate(run_state, base_move)
    if cfg.get("strider_walk"):  # baked gait (ror2_strider_walk): its own travel speed at playback 1, feet stay planted
        blend, fwd, glide, rate = {}, loco["walk"], False, 1.0
    sprint_state, sprint_ids = body_state(clips, ("Sprint",))
    sprint_src = next((c_ for c_ in sprint_ids if clips.meta[c_]["duration"] > 0.1), None)
    sets_needed = {(1.0, False): set(DIRS)}
    for d in drivers:
        if d.get("move", "chase") == "stop":
            continue
        key_ = (round(float(d.get("move_scale", 1.0)), 2), bool(d.get("sprint")))
        sets_needed.setdefault(key_, set()).update({"chase": {"forward"}, "strafe": {"left", "right"}, "flee": {"back"}}[d.get("move", "chase")])
    loco_sets = []
    loco_set = {"forward": fwd, "back": fwd, "left": fwd, "right": fwd}
    root_motion_body = False  # RoR2 CharacterBody.rootMotionInMainState: the legs' own travel moves the body
    if fwd is not None and ground > 0 and not cfg.get("worm"):
        for (scale_, sprint_), dirs in sorted(sets_needed.items()):
            entry = {"scale": scale_, "sprint": sprint_}
            for dname in sorted(dirs):
                src_id = fwd if glide else blend.get(dname) or (fwd if dname == "forward" else None)
                if src_id is None:
                    continue  # no own cycle in that direction: the DLL turns the body and runs forward
                if sprint_ and dname == "forward" and sprint_src is not None:
                    src_id, k_rate, v = sprint_src, playback_rate(sprint_state, base_move * SPRINT), ground * SPRINT
                else:
                    k_rate = rate * (SPRINT if sprint_ else max(scale_, 0.5))
                    v = ground * scale_ * (SPRINT if sprint_ else 1.0)
                src_c = json.loads((clip_dir / f"{src_id}.json").read_text())
                own = run_state is not None and run_state.get("speed_param") == "mainRootPlaybackRate" and root_motion_length(src_c) > 0.05
                root_motion_body |= own
                dx_, dz_ = DIRS[dname]
                label = f"{clips.meta[src_id]['name']} ({dname} x{scale_}{' sprint' if sprint_ else ''}, root motion {v:.2f} m/s)"
                # root-motion bodies (Beetle, Golem) keep the clip's own travel; motor-driven bodies travel at the move speed
                entry[dname] = new_clip(src_id, 1.0 / k_rate, label, motion=None if own else (dx_ * v, dz_ * v, None, bool(cfg.get("swim_pulse"))))
            if scale_ == 1.0 and not sprint_:
                loco_set = {k: entry.get(k, -1) for k in DIRS}
            else:
                loco_sets.append(entry)
    elif cfg.get("worm"):
        loco_set = {"forward": fwd, "back": -1, "left": -1, "right": -1}
    idle = composites.get("idle_loop") or loco["idle"]
    stats = gameplay["stats"]
    # RoR2 CharacterDirection: yaw SmoothDampAngle(smoothTime 360 / turnSpeed x 0.25) toward the move vector (the aim
    # while the body aims). driveFromRootRotation bodies (Beetle Queen, Grandparent) turn by their TurnLeft / Right
    # 45 / 90 / 135 clips' root rotation, picked by the angle to the move vector (CharacterDirection.PickIndex); the DLL
    # plays the clip and turns the body along its yaw curve (ror2_extract turn_yaw), so the engine gets no root rotation.
    direction = gameplay.get("direction") or {}
    turn_speed = float(direction["turnSpeed"]) if direction.get("turnSpeed") is not None else float(stats.get("turnSpeed") or 360.0)
    if not direction.get("driveFromRootRotation") and turn_speed <= 0:
        turn_speed = 360.0
    # The port locks moving gesture clips to the body's heading. A reviewed override
    # can compensate for source turn rates that relied on independent motor steering.
    turn_speed = float(cfg.get("turn_speed_deg", turn_speed))
    # RoR2's Body layer leaves the run through a stop transition (Lemurian WalkToIdle = RunToWalk, Elder Lemurian /
    # Clay Templar / Mithrix IdleIn = RunToIdle, Void Jailer WalkToIdle): played once when the motor body stops, instead
    # of the walk cycle running in place and popping to the idle pose
    stop_clip = -1
    for sname in ("WalkToIdle", "RunToIdle", "IdleIn"):
        st_, ids_ = body_state(clips, (sname,))
        if ids_ and ids_[0] != loco["idle"] and "to" in clips.meta[ids_[0]]["name"].rsplit("|", 1)[-1].lower():
            stop_clip = new_clip(ids_[0], 1.0 / max(0.1, float((st_ or {}).get("speed") or 1.0)), f"{clips.meta[ids_[0]]['name']} (stop)",
                                 motion=(0.0, 0.0, None))
            used_clips.add(stop_clip)
            break
    turns = []
    if direction.get("driveFromRootRotation"):
        for cid, meta in sorted(clips.meta.items()):
            yaw = meta.get("turn_yaw")
            if not yaw or abs(yaw[-1]) < 0.2:
                continue
            path = clip_dir / f"{cid}.json"
            c_ = json.loads(path.read_text())
            c_.pop("root_motion", None)
            path.write_text(json.dumps(c_))
            # root-motion yaw is the opposite sign of the DLL's facing (game::SetYaw): checked against the old
            # extraction, whose bones still carried the turn - TurnRight90 turned the head +90 deg in DLL yaw while its
            # root yaw ends at -90 deg (2026-11-19)
            yaw = [-y for y in yaw]
            turns.append({"clip": cid, "angle": round(math.degrees(yaw[-1]), 1), "duration": round(float(meta["duration"]), 4),
                          "yaw": yaw, "dt": round(float(meta["duration"]) / max(1, len(yaw) - 1), 5)})
            used_clips.add(cid)
    hurt = stats.get("hurt")
    cap = plan["capsule"]
    move_speed = ground
    # Horizontal reach of the body (95th percentile of the skinned mesh's distance from the body axis): its hurt / ragdoll
    # capsules meet the player there, long before the body capsule does (Golem fists 1.4 m vs a 0.59 m capsule). The
    # approach stops at it, so the engine does not shove the player with the body every step.
    pts = [p_ for m_ in model.get("meshes", []) for p_ in m_["positions"]]
    reach = sorted(math.hypot(p_[0], p_[2]) for p_ in pts)[int(len(pts) * 0.95)] if pts else cap["radius"]
    # death effects: the effect prefabs of the body's CharacterDeathBehavior state (Wisp burst, Golem explosion, ...)
    death_fx = []
    dstate = gameplay["stats"].get("death_state")
    for field, value in (gameplay.get("configs", {}).get(dstate) or {}).items() if dstate else []:
        if isinstance(value, dict) and value.get("object") in effects and "projectile" not in field.lower():
            death_fx.append({"fx": value["object"], "field": field})
    death_clip = loco["death"] if loco["death"] not in (None, loco["idle"]) else -1
    if death_fx and death_clip < 0:
        # no death animation of its own (RoR2 ragdolls it): a dedicated copy of the hurt / idle pose carries the death
        # effects, so a flinch never fires them
        pose = loco["hurt"] if loco.get("hurt") not in (None, loco["idle"]) else idle
        if pose is not None:
            death_clip = new_clip(pose, 1.0, "Death (RoR2 ragdolls; carries the death effects)")
            used_clips.add(death_clip)
    ror2 = {"comment": "Generated by tools/ror2/build_ror2_enemy.py (ror2_controller.py) from the character's AISkillDrivers, SkillDefs and entity states.",
            "death_fx": death_fx, "limitations": sorted(set(limitations)),
            # RoR2 EffectManager plays an effect prefab's EffectComponent.soundName / AkEvents where it spawns: the
            # DLL plays these (audio pack "events") whenever it spawns the effect (slams, impacts, muzzle flashes)
            "fx_sounds": {k: v for k, v in fx_sounds.items() if k in effects},
            "move_speed": round(move_speed, 3), "root_motion": True,
            # RoR2 CharacterMotor.PreMove: velocity = MoveTowards(velocity, moveDirection x walkSpeed, acceleration x dt),
            # at the body's size (the same factor as the move speed). The DLL drives the body's Havok proxy with this
            # velocity (lab::arena2d::SetNpcVelocity) instead of the clip's root motion; root-motion bodies (RoR2
            # rootMotionInMainState: Beetle, Golem) and the worm keep the clips' own travel.
            "acceleration": round(float(gameplay["stats"].get("baseAcceleration") or 30.0) * (ground / base_move if base_move > 0 else unit), 3),
            "motor": not root_motion_body and not cfg.get("worm"),
            # RigidbodyMotor flyers (wisps, Vagrant, Jellyfish, the Planetarium Voidling): no legs, so weapon skills never
            # stop the travel (RoR2 runs them on the Weapon state machine while the AI keeps steering the body)
            "flyer": bool(cfg.get("flyer") or cfg.get("hover_m")), "swimmer": bool(cfg.get("swim_pulse")),
            # no CharacterDirection + an AimAnimator with full yaw (the Planetarium Voidling): RoR2 never turns the body
            # toward the target - the head / eye does (+-180 deg); the body only drifts toward its travel
            "aim_full_yaw": bool(gameplay.get("direction") is None and int((gameplay.get("aim_animator") or {}).get("fullYaw") or 0) == 1),
            # BaseAI.UpdateBodyAim: the aim (projectile / bullet direction) smooth-damps toward the target's bullseye
            "aim": {"damp": float((gameplay.get("base_ai") or {}).get("aimVectorDampTime", 0.2)),
                    "max_speed": float((gameplay.get("base_ai") or {}).get("aimVectorMaxSpeed", 6.0))}, "reach": round(max(reach, cap["radius"]), 3),
            "turn_speed": turn_speed, "sprint": SPRINT, "radius": cap["radius"], "turns": turns, "stop": stop_clip,
            "always_move": bool(cfg.get("worm")),
            # RoR2 StriderLegController (Clay Dunestrider): procedural world-planted feet drawn as bezier lines by the DLL
            "strider_legs": model.get("strider_legs"),
            "hurt_fraction": float(hurt["threshold"]) if hurt and hurt.get("hitstun") else 99.0,
            "idle": idle, "death": death_clip, "spawn": loco["spawn"] if loco["spawn"] is not None else -1,
            # hit reactions on RoR2's additive Flinch/Impact layers play as their composite over the idle pose
            "hurt": composites["gestures"].get(f"{loco['hurt']}:idle", loco["hurt"]) if loco["hurt"] not in (loco["idle"], loco["walk"]) else -1,
            "target_radius": 0.4,
            "loco": loco_set, "loco_sets": loco_sets, "skills": skills, "drivers": drivers,
            "transitions": [{"below_hp": float(t), "clips": [c for c in (clips.find(n) if isinstance(n, str) else n for n in names) if c is not None]}
                            for t, names in cfg.get("phase_transitions", {}).items()],
            "scale": {"body": unit, "world": dist, "speed": speed_scale, "playback": round(rate, 3)}}
    for c_ in [idle, *loco_set.values(), *(v for s_ in loco_sets for k, v in s_.items() if k in DIRS), ror2["death"], ror2["spawn"], ror2["hurt"]]:
        if c_ is not None and c_ >= 0:
            used_clips.add(c_)
    # always-on body particle systems on RoR2's own particle runtime (export_effects.body_effects): the DLL controller
    # attaches them to their dummies on every body; the old sprite overlay (no depth, drew over the HUD) skips them
    world_fx = src / "effects" / "world.json"
    source_names = set(json.loads(world_fx.read_text()).get("effects", {})) if world_fx.exists() else set()
    persistent = [dict(e) for e in fx_src.get("persistent", [])]
    body_fx = []
    for e in persistent:
        if e.get("type", "attach") == "attach" and e.get("fx") in source_names:
            e["source"] = True
            body_fx.append({"fx": e["fx"], "dummy": e.get("dummy", -1)})
    ror2["body_fx"] = body_fx
    vfx = {"scale": unit, "world": dist, "effects": effects, "rest": tracks_src["rest"], "persistent": persistent,
           "dummies": {k: v for k, v in tracks.items() if int(k) in used_clips}}
    return ror2, vfx, sorted(used_clips)
