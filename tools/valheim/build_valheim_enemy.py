"""Build (and optionally install) one Valheim creature from data/valheim_roster.json as a native Nightreign enemy.

    tools/.venv/Scripts/python.exe tools/valheim/build_valheim_enemy.py <key> [--install] [--extract] [--lab]

Source: extracted/valheim/<key>/ (tools/valheim/vh_extract.py: the prefab's own meshes, textures and rig, every clip as
Unity evaluates it in the reference lab, the creature's Humanoid / MonsterAI fields, weapons and AnimatorController).
Native side: the verified NrTool steps of the RoR2 / Minecraft imports (donor clone, unity-model FLVER + texbnd,
nr-skeleton, fitted ragdoll capsules, nr-anims + pack-anims, tae-json attack windows, nr-rig-retarget, nr-graph-remap,
param rows). The DLL drives the body with a port of Valheim's MonsterAI (controller type "valheim", src/lab/vh_ai.*),
configured by bosses/Valheim/<Folder>/valheim.json.

Attacks come from the creature's weapon items (vh_items): the item's attack trigger resolves through the
AnimatorController to the clip it plays, and its OnAttackTrigger / Hit event is when Valheim runs the hit
(Attack.DoMeleeAttack). Melee: a TAE attack window there with an AtkParam capsule along the attack's sphere casts
(origin = feet + attackHeight, length attackRange - rayWidth, radius rayWidth widened by the fan; vertical swings add a
capsule down to the ground). Projectiles fly in the DLL (lab::mc_fx Ballistic: the game's speed, gravity and spread)
and the shared impact host (registry "minecraft.impact", c8519) delivers their native hit.

Scale (data/valheim_roster.json): 1 Unity unit = 1 m (Valheim and Nightreign players are both ~1.8 m), HP x hp_scale,
damage x damage_scale (Valheim player HP ~25-200 by food, Nightreign ~1000).
"""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import ror2_controller  # noqa: E402
from vh_env import OUT, ROOT  # noqa: E402

PHYSICAL = ("m_damage", "m_blunt", "m_slash", "m_pierce")
ELEMENTS = {"m_fire": "fire", "m_lightning": "lightning", "m_spirit": "magic", "m_frost": "magic", "m_poison": "physical"}
HIT_EVENTS = ("OnAttackTrigger", "Hit")
MC_ROSTER = ROOT / "data/minecraft_roster.json"


def roster():
    return json.loads((ROOT / "data/valheim_roster.json").read_text())


def weapon_items(game, cfg):
    """The items the creature fights with (Humanoid.GiveDefaultItems): its default items, the roster pick of the random
    weapons ("random_weapon" index) and of the random sets ("weapon_set"); only attacks aimed at enemies (a shaman heal
    targets hurt friends, of which the lab has none)."""
    w = game["weapons"]
    items = [i for i in w.get("default", []) if i]
    if w.get("random_weapon"):
        items.append(w["random_weapon"][int(cfg.get("random_weapon", 0))])
    sets = w.get("sets", [])
    if sets:
        items += [i for i in sets[int(cfg.get("weapon_set", 0))]["items"] if i]
    return [i for i in items if i and i.get("attack", {}).get("attackAnimation") and (int(i.get("aiTargetType") or 0) == 0 or heal_of(i))]


def heal_of(item):
    """A friend-targeted item that sets down a healing area (Greydwarf_shaman_heal -> shaman_heal_aoe ->
    SE_Greydwarf_shaman_heal): (health over time, duration, tick interval, radius); Valheim's hurt-friend search
    (BaseAI.HaveHurtFriendInRange) includes the caster itself."""
    proj = (item.get("attack") or {}).get("projectile") or {}
    se = proj.get("status_effect") or {}
    if int(item.get("aiTargetType") or 0) != 1 or not se.get("healthOverTime"):
        return None
    return (float(se["healthOverTime"]), float(se.get("healthOverTimeDuration") or se.get("ttl") or 4),
            float(se.get("healthOverTimeInterval") or 0.5), float(proj.get("aoe_radius") or 4))


POISON_SHARE = 0.5  # Valheim poison is a damage-over-time status (SE_Poison); a hit delivers half of it at once


def damage_of(item, scale, poison_share=POISON_SHARE):
    d = dict(item.get("damages") or {})
    d["m_poison"] = float(d.get("m_poison", 0)) * poison_share
    phys = sum(float(d.get(k, 0)) for k in PHYSICAL)
    elem = max(ELEMENTS, key=lambda k: float(d.get(k, 0)))
    elem_v = float(d.get(elem, 0))
    total = phys + sum(float(d.get(k, 0)) for k in ELEMENTS)
    element = ELEMENTS[elem] if elem_v > phys else "physical"
    return round(total * scale), element


def d_poison(item):
    return float((item.get("damages") or {}).get("m_poison", 0)) > 0


def stop_time(meta_clip):
    """CharacterAnimEvent "Stop" (Humanoid.OnStopMoving): the attack stops moving and turning from here on."""
    return next((e["time"] for e in meta_clip["events"] if e["function"] == "Stop"), None)


def hit_time(meta_clip):
    return next((e["time"] for e in meta_clip["events"] if e["function"] in HIT_EVENTS), None)


def ensure_host_strikes(strikes, host_key="impact"):
    """The Valheim projectiles' strike clips on the shared impact host (Minecraft roster "impact"; RoR2 uses its own
    "impact_ror2"); True when the host needs a rebuild (a strike was added or its damage changed)."""
    data = json.loads(MC_ROSTER.read_text())
    host = data["mobs"][host_key]
    changed = False
    for s in strikes:
        cur = next((a for a in host["attacks"] if a["name"] == s["name"]), None)
        if cur is None:
            s["judge"] = max((a["judge"] for a in host["attacks"]), default=9) + 1
            host["attacks"].append(s)
            changed = True
        elif any(cur.get(k) != s.get(k) for k in ("damage_nr", "radius", "knockback", "element", "clips")):
            cur.update({k: v for k, v in s.items() if k != "judge"})
            changed = True
    if changed:
        MC_ROSTER.write_text(json.dumps(data, indent=2) + "\n")
    return changed


def build(key, install=False, reextract=False, relab=False):
    rcfg = roster()
    cfg = rcfg["mobs"][key]
    dst, size = cfg["dst"], cfg["size"]
    src = OUT / key
    if reextract or relab or not (src / "model.json").exists():
        subprocess.run([sys.executable, str(ROOT / "tools/valheim/vh_extract.py"), key] + (["--lab"] if relab else []), check=True)
    work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build(key, work)
    report = {"model": key, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    # scale by biome tier (data/valheim_roster.json "biomes"): Valheim player HP and weapon damage climb with each biome,
    # so a creature keeps the share of the player's health per hit and the hits to kill it it has in its own biome
    sys.path.insert(0, str(ROOT / "tools"))
    from scaling.profile import pipeline_scale
    hp_scale = pipeline_scale("valheim", "hp", biome=cfg.get("biome", ""), override=cfg.get("hp_scale"))
    dmg_scale = pipeline_scale("valheim", "attack", biome=cfg.get("biome", ""), override=cfg.get("damage_scale"))
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((src / "model.json").read_text())
        meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}
        game = json.loads((src / "gameplay.json").read_text())
        char, ai = game["character"], game["ai"]
        clip = {v["name"]: k for k, v in meta.items()}
        names = {**game.get("loco_auto", {}), **cfg.get("loco", {})}
        stagger = next((c for t in game["triggers"].get("stagger", []) for c in t["clips"]), None)
        hurt = clip.get(stagger) if stagger else clip[names["idle"]]
        loco = {"idle": clip[names["idle"]], "walk": clip[names["walk"]], "run": clip.get(names.get("run", "")) or clip[names["walk"]],
                "death": clip["Death"], "hurt": hurt, "stun": hurt, "spawn": None}
        graph_roles, native_states = r2.roles(loco, size, "none")

        # clips: root motion on the locomotion cycles (forward -Z at the blend tree's forward_speed for the clip)
        clip_dir = work / "clips"
        shutil.copytree(src / "clips", clip_dir)
        for cid, m in meta.items():
            if m.get("travel_mps", 0) > 0:
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                d = m.get("travel_dir", [0.0, -1.0])
                ror2_controller.set_root_motion(c, d[0] * float(m["travel_mps"]), d[1] * float(m["travel_mps"]))
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))
            elif m.get("root_motion"):  # the clip's own root motion (generic rigs: Eikthyr's charge, ...); turns stay with the AI
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                c["root_motion"] = {"up": [0.0, 1.0, 0.0, 0.0], "forward": [0.0, 0.0, 1.0, 0.0], "duration": float(c["duration"]),
                                    "samples": [[r[0], 0.0, r[2], 0.0] for r in m["root_motion"]]}
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))

        # ---- attacks from the weapon items
        events, sources, attacks, strikes = {}, [], [], []
        next_dummy, judge = 110, 10
        projectile_models = None
        for item in weapon_items(game, cfg):
            a = item["attack"]
            trig = a["attackAnimation"]
            point = game.get("attack_points", {}).get(item["prefab"])
            if point is None or point["clip"] not in clip:
                print(f"WARNING {key}: {item['prefab']} trigger {trig} has no clip", flush=True)
                continue
            clip_name = point["clip"]
            cid = clip[clip_name]
            t_hit = point["hit_time"]
            if t_hit is None:
                print(f"WARNING {key}: {clip_name} has no hit event", flush=True)
                continue
            ox, oy, oz = point["origin"]  # model space at the hit: the attackOriginJoint bone, else the feet
            dmg, element = damage_of(item, dmg_scale)
            kb = round(min(3.0, max(0.3, float(item.get("attackForce") or 20) / 40)), 2)
            entry = {"name": item["prefab"], "trigger": trig, "clip": clip_name, "hit_time": round(t_hit, 4),
                     "range": float(item.get("aiAttackRange") or 2), "range_min": float(item.get("aiAttackRangeMin") or 0),
                     "interval": float(item.get("aiAttackInterval") or 2), "max_angle": float(item.get("aiAttackMaxAngle") or 15),
                     "prioritized": bool(item.get("aiPrioritized")), "speed_factor": float(a.get("speedFactor", 0.2)),
                     "speed_factor_rotation": float(a.get("speedFactorRotation", 0.2)), "damage": dmg,
                     # BaseAI.CanUseAttack / Humanoid.EquipBestWeapon conditions
                     "when_flying": bool(item.get("aiWhenFlying", 1)), "when_walking": bool(item.get("aiWhenWalking", 1)),
                     "max_health": float(item.get("aiMaxHealthPercentage") or 1), "min_health": float(item.get("aiMinHealthPercentage") or 0),
                     "invert_angle": bool(item.get("aiInvertAngleCheck")), "prioritized_if_angle": bool(item.get("aiPrioritizedIfAngleCheckValid")),
                     "fly_altitude": [float(item.get("aiWhenFlyingAltitudeMin") or 0), float(item.get("aiWhenFlyingAltitudeMax") or 999999)],
                     "toggle_flying": bool(a.get("toggleFlying"))}
            if stop_time(meta[cid]) is not None:
                entry["stop_time"] = round(stop_time(meta[cid]), 4)
            if clip_name in game.get("flight", {}).get("attacks", {}):
                entry["fly_clip"] = game["flight"]["attacks"][clip_name]
            heal = heal_of(item)
            if heal:  # the heal area on the caster: health over time to it (and friends) inside the radius
                amount, duration, tick, radius = heal
                entry.update(kind="heal", heal={"amount": round(amount * hp_scale), "duration": duration, "interval": tick, "radius": radius})
                attacks.append(entry)
                continue
            atype = int(a.get("attackType", 0))
            if atype == 3:  # AttackType.None: the clip only (taunts, screams)
                entry.update(kind="none")
                attacks.append(entry)
                continue
            proj_ = a.get("projectile") or {}
            spawn = proj_.get("spawn")
            if spawn:
                ids = [rcfg.get("summons", {}).get(n) for n in spawn["prefabs"]]
                spawn = {"ids": [i for i in ids if i], "min": int(spawn.get("min") or 1), "max": int(spawn.get("max") or 1),
                         "max_spawned": int(spawn.get("max_spawned") or 8), "radius": float(spawn.get("radius") or 2),
                         "at_target": bool(spawn.get("at_target"))}
                if not spawn["ids"]:
                    print(f"WARNING {key}: {item['prefab']} spawns {proj_['spawn']['prefabs']} - none imported", flush=True)
                    spawn = None
            if atype == 2 and spawn and not proj_.get("gravity") and not proj_.get("rayRadius"):
                # the attack sets down a SpawnAbility (spawn_roots): creatures round the target at the hit
                entry.update(kind="spawn", spawn=spawn)
                attacks.append(entry)
                continue
            if atype == 2 and (a.get("projectile") or {}).get("aoe_radius"):
                # an Aoe the attack sets down (bonemass_aoe): hits every hitInterval while the player is inside;
                # poison per hit = its share of the damage-over-time per second of exposure
                proj = a["projectile"]
                dmg, element = damage_of(item, dmg_scale, poison_share=0.1)
                strike = f"vh_{proj.get('prefab', item['prefab']).lower()}"
                strikes.append({"name": strike, "kind": "melee", "clips": [f"Strike{''.join(w.title() for w in strike.split('_'))}"],
                                "start": 0.0, "end": 0.1, "damage_nr": dmg, "element": element, "radius": 0.7, "knockback": 0.0,
                                "forward": 1.6, "comment": f"Valheim {item['prefab']} ({cfg['name']}) area: x{dmg_scale:g} per hit"})
                entry.update(kind="aoe", damage=dmg, projectile={
                    "impact": strike, "aoe_radius": float(proj["aoe_radius"]), "aoe_ttl": float(proj.get("aoe_ttl") or 10),
                    "aoe_interval": float(proj.get("aoe_interval") or 1), "color": [0.45, 0.7, 0.25] if d_poison(item) else [0.8, 0.8, 0.9],
                    "height": float(a.get("attackHeight") or 0), "forward": float(a.get("attackRange") or 0),
                    "offset": float(a.get("attackOffset") or 0), "origin": [round(-ox, 4), round(oy, 4), round(-oz, 4)]})
                attacks.append(entry)
                continue
            if atype == 2:  # projectile: flown by the DLL, struck by the impact host
                proj = a.get("projectile") or {}
                if projectile_models is None:
                    import vh_fx
                    projectile_models = vh_fx.projectiles(cfg["prefab"])
                strike = f"vh_{proj.get('prefab', item['prefab']).lower()}"
                strikes.append({"name": strike, "kind": "melee", "clips": [f"Strike{''.join(w.title() for w in strike.split('_'))}"],
                                "start": 0.0, "end": 0.1, "damage_nr": dmg, "element": element, "radius": max(0.65, float(proj.get("rayRadius") or 0.5)),
                                "knockback": kb, "forward": 1.6, "comment": f"Valheim {item['prefab']} ({cfg['name']}): weapon damage x{dmg_scale:g}"})
                entry.update(kind="projectile", projectile={
                    "model": projectile_models.get(proj.get("prefab"), ""), "impact": strike, "vel": float(a.get("projectileVel") or 10),
                    "vel_min": float(a.get("projectileVelMin") or 0), "random_velocity": bool(a.get("randomVelocity")),
                    "accuracy": float(a.get("projectileAccuracy") or 0), "gravity": float(proj.get("gravity") or 0),
                    "drag": float(proj.get("drag") or 0), "radius": float(proj.get("rayRadius") or 0.1), "ttl": float(proj.get("ttl") or 4),
                    "height": float(a.get("attackHeight") or 1), "forward": float(a.get("attackRange") or 0),
                    "offset": float(a.get("attackOffset") or 0), "launch_angle": float(a.get("launchAngle") or 0),
                    "origin": [round(-ox, 4), round(oy, 4), round(-oz, 4)], "projectiles": int(a.get("projectiles") or 1),
                    **({"spawn": spawn} if spawn else {}),
                    "bursts": int(a.get("projectileBursts") or 1), "burst_interval": float(a.get("burstInterval") or 0),
                    "spin_deg_s": 360.0})
                attacks.append(entry)
                continue
            # melee: capsule(s) along the sphere casts, model space (feet at the origin, forward -Z), on the root bone
            h, rng, rw = float(a.get("attackHeight") or 1), float(a.get("attackRange") or 2), float(a.get("attackRayWidth") or 0)
            ang = math.radians(min(180.0, float(a.get("attackAngle") or 0)) / 2)
            off = float(a.get("attackOffset") or 0)
            sx, sy, sz = ox - off, oy + h, oz  # cast origin: joint / feet + up x attackHeight + right x attackOffset (right = -X)
            if atype == 4:  # AttackType.Area: one overlap sphere attackRange in front of the origin
                cz = sz - rng
                segs, radius = [((sx, sy, cz), None)], max(0.5, rw)
            else:
                # Attack.DoMeleeAttack: sphere casts (radius attackRayWidth, length attackRange - width) every 4 deg across
                # attackAngle - yawed for Horizontal, pitched (positive = down) for Vertical; a cast into the ground stops
                # there (m_hitTerrain). Here: one capsule per ray, enough rays that neighbours overlap at full reach.
                length = max(0.1, rng - rw)
                radius = max(0.5, rw)
                n = 1 if ang <= 0 else min(9, max(3, math.ceil(2 * ang * length / (2 * radius)) + 1))
                if n > 1 and 2 * ang * length / (n - 1) > 2 * radius:
                    radius = ang * length / (n - 1)  # 9 rays cannot cover the arc: widen them until they touch
                segs = []
                for k in range(n):
                    p = -ang + 2 * ang * k / (n - 1) if n > 1 else 0.0
                    if atype == 1:
                        t = length if p <= 0 else min(length, max(0.1, (sy - 0.3) / math.sin(p)))
                        end = (sx, sy - t * math.sin(p), sz - t * math.cos(p))
                    else:  # Horizontal: right = -X in model space
                        end = (sx - length * math.sin(p), sy, sz - length * math.cos(p))
                    segs.append(((sx, sy, sz), end))
            boxes, points = [], {}  # the rays share their origin dummy
            for p0, p1 in segs:
                ids = []
                for p in (p0, p1):
                    if p is None:
                        ids.append(-1)
                        continue
                    pos = tuple(round(c, 4) for c in p)
                    if pos not in points:
                        if next_dummy >= 200:
                            raise RuntimeError(f"{key}: attack dummies reach 200 (lock-on / native range)")
                        model["dummies"].append({"id": next_dummy, "name": f"Attack{next_dummy}", "bone": 0, "position": list(pos),
                                                 "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
                        model["dummy_names"][f"Attack{next_dummy}"] = next_dummy
                        points[pos] = next_dummy
                        next_dummy += 1
                    ids.append(points[pos])
                boxes.append({"radius": round(radius, 3), "dummies": ids})
            events.setdefault(cid, []).append({"type": 1, "start": round(t_hit, 4), "end": round(t_hit + 0.1, 4),
                                               "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
            for v in point.get("variants", []):  # the random alternatives carry the same attack at their own hit
                if v["clip"] in clip:
                    events.setdefault(clip[v["clip"]], []).append({"type": 1, "start": round(v["hit_time"], 4), "end": round(v["hit_time"] + 0.1, 4),
                                                                   "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
            if point.get("variants"):
                entry["variants"] = [{**v, **({"stop_time": round(stop_time(meta[clip[v["clip"]]]), 4)} if stop_time(meta[clip[v["clip"]]]) is not None else {})}
                                     for v in point["variants"] if v["clip"] in clip]
            sources.append({"judge": judge, "kind": "melee", "state": f"Valheim {cfg['name']} {item['prefab']}", "damage": dmg,
                            "dummy": boxes[0]["dummies"][0], "knockback": kb, "radius": radius, "hitbox": boxes, "element": element})
            entry.update(kind="melee", judge=judge)
            judge += 1
            attacks.append(entry)
        if not attacks:
            raise RuntimeError(f"{key}: no usable attacks")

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
        lock = model["dummy_names"].get("Chest") or 100
        copies = {"220": lock, **({"230": lock, "242": lock} if size == "large" else {})}
        (work / "dummy_copies.json").write_text(json.dumps({"copies": copies}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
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
        graph = {"comment": "Generated by build_valheim_enemy.py: native roles -> Valheim clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        cap = game["capsule"]
        # Valheim creatures do not flinch per hit: they stagger when the hits' stagger damage reaches
        # staggerDamageFactor x max health (the controller plays the stagger clip); native poise stays out of the way
        hover = float(cfg.get("hover_m", 0.0))  # a flyer drawn above its ground capsule: the capsule reaches up to its body
        cfg_r2 = {**cfg, "hp_scale": 1.0, "turn_speed_deg": float(char.get("runTurnSpeed") or char.get("turnSpeed") or 180), "poise": 999,
                  "capsule": {"radius": float(cap.get("radius") or 0.5), "height": float(cap.get("height") or 1.8) + hover}}
        hp = round(float(char["health"]) * hp_scale)
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": hp}, "projectiles": {}}, sources, 1.0)
        for row in rows:
            if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                row["set"].update(isSkipWeakDamageAnim=1)
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")

        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing}")
        head = next((d for d in model["dummies"] if d["name"] == "Head"), None)
        controller = {"comment": "Generated by build_valheim_enemy.py; Valheim MonsterAI / Humanoid fields (gameplay.json).",
                      "mob": key, "clips": {m["name"]: cid for cid, m in meta.items()},
                      "speeds": {m["name"]: m["travel_mps"] for cid, m in meta.items() if m.get("travel_mps")},
                      "loco": names, "stagger": stagger, "character": char, "ai": ai, "attacks": attacks,
                      **({"flight": game["flight"]} if game.get("flight") else {}), "hp_scale": hp_scale,
                      "hover_m": hover,
                      "eye_height": round(head["position"][1], 3) if head else round(float(cap.get("height") or 1.8) * 0.9, 3),
                      "radius": float(cap.get("radius") or 0.5), "height": float(cap.get("height") or 1.8),
                      **({"life_s": game["timed_destruction"]} if game.get("timed_destruction") else {})}
        if strikes:
            controller["impacts"] = {s["name"]: s["clips"][0] for s in strikes}
        animations = [{"id": cid, "name": f"Valheim {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1)} for cid, m in sorted(meta.items())]
        boss = {"id": f"valheim.{key}", "display_name": cfg["name"], "source_game": "Valheim", "kind": cfg["kind"], "origin": "import",
                "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"] if cfg.get("health_bar", True) else "", "test_arena": {"spawn_distance_m": cfg.get("spawn_distance_m", 10.0)},
                "source": {"prefab": cfg["prefab"], "version": "Valheim (Unity 6000.0.75f1)"},
                "controller": {"type": "valheim", "config": "valheim.json"},
                "pipeline": {"tool": "tools/valheim/build_valheim_enemy.py", "size": size, "physics": report.get("physics"),
                             "critical": "none", "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"]},
                "notes": f"Valheim {cfg['name']}: the game's own model, textures and clips ({len(meta)}, sampled by the reference lab), "
                         f"MonsterAI port (DLL). Gameplay testing by user pending."}
        report.update(status="staged", hp=info["hp"], requestable=len(requests), attacks=[a["name"] for a in attacks])
        if install:
            import vh_audio
            controller["sounds"] = vh_audio.build(cfg, meta, controller["clips"], attacks)
            if strikes and ensure_host_strikes(strikes):
                print("impact host: new Valheim strikes -> rebuilding minecraft.impact", flush=True)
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
    backup = ROOT / "backups/valheim_roster" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/Valheim" / cfg["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "valheim.json").write_text(json.dumps(controller, indent=1) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "Valheim", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["prefab"],
              "identity_review": "reviewed", "evidence": [f"Built by build_valheim_enemy.py ({work.name})"], "notes": boss["notes"]}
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
    p.add_argument("--lab", action="store_true", help="re-sample the animations in the reference lab")
    a = p.parse_args()
    build(a.key, a.install, a.extract, a.lab)
