"""Regenerate only the base build RoR2 raid overlays. No install or game process."""
import argparse
import copy
import json
import math
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/streams/ror2"
FOLDERS = {"voidraidcrab": "Voidling", "brother": "Mithrix",
           "brotherhurt": "MithrixPhase4", "falsesonboss": "FalseSon"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")


def steps(cfg):
    return {s["state"]: s for skill in cfg["skills"].values() for s in skill["steps"] if s["hits"]}


def event(name, dummy, t=0, duration=0):
    return dict(fx=name, dummy=dummy, t=t, type="attach" if duration else "flash", duration=duration)


def voidling(cfg, folder, dest):
    # MiniVoidRaidCrabMasterPhase1..3 have the same drivers. Only 2/3 have Special.
    cfg.update(phase_health=True, sweep_end=400)
    sk = cfg["skills"]
    for key in ("primary", "secondary", "utility", "extra0", "extra1"):
        sk[key]["recharge_on_exit"] = True
    sk["extra0"].update(cooldown=12, stock=2)
    sk["extra1"]["cooldown"] = 60
    sk["extra2"]["cooldown"] = 30
    d = {x["skill"]: x for x in cfg["drivers"] if x["skill"]}
    d["extra1"].update(max_hp=.4, max_gap=493.5, move="stop", first_phase=2)
    # Back Up is a no-skill stop with a forced missile followup. Keep the pause only
    # in close quarters and after the ready skills. Gravity and Ward are full-crab
    # variants, available by ror2skill extra0/extra2 but absent on all Mini bodies.
    backup, strafe, chase = [x for x in cfg["drivers"] if not x["skill"]]
    backup.update(max_gap=4, move="flee", hold=1)
    cfg["drivers"] = [d["extra1"], d["utility"], d["secondary"], d["primary"], backup, strafe, chase]
    for s in sk["secondary"]["steps"][1:]:
        for ev in s["vfx"]:
            ev["t"] = 0
        h = s["hits"][0]
        h.update(kind="hitscan", t=0, end=.05, hitscan=True, blast=6, range=400, terrain_cover=True)
        h.pop("ghost", None)
        if s["state"] == "FireMultiBeamFinale":
            # The source's zone lives 45 s and ticks for four times this damage per second. Radius: the beam's own blast.
            h.update(pool_life=45.0, pool_radius=6.0, pool_interval=1.0, pool_strike="StrikeRor2D37M2K10")
    hit = steps(cfg)
    for h in hit["FireMissiles"]["hits"]:
        h["cone"] = 20
    spin = hit["SpinBeamAttack"]
    spin.pop("effects")
    # The clip contains no head rotation. Bake the two source curves into the
    # muzzle/endpoint used by both the line renderer and the capsule. -Z forward.
    vfx = load(folder / "vfx.json")
    track = vfx["dummies"][str(spin["clip"])]
    origin = track["115"]["p"]
    muzzle, end = (track[k]["p"] for k in ("116", "400"))
    assert len(muzzle) == len(end) == len(origin) and len(end) > 2
    for i, head in enumerate(origin):
        u = i / (len(end) - 1)
        yaw, pitch = 4 * math.pi * u, math.atan(-.3 * u)
        direction = (-math.sin(yaw)*math.cos(pitch), math.sin(pitch), -math.cos(yaw)*math.cos(pitch))
        reach = math.dist(head, muzzle[i])
        for points, length in ((muzzle, reach), (end, reach + 80)):
            points[i] = [round(p + length * a, 5) for p, a in zip(head, direction)]
        # The adapted FireSpinBeamLoop puts the eye only 0.48 m above ground.
        # Preserve that height while yawing; clip the downward ray at arena level.
        muzzle[i][1] = track["114"]["p"][i][1]
        end[i][1] = max(.05, end[i][1])
    save(dest / "vfx.json", vfx)
    scale = cfg["scale"]["body"]
    spin["hits"] = [dict(spin["hits"][0], t=i/4, end=(i+1)/4, radius=8*scale) for i in range(32)]
    vac = hit["VacuumAttack"]
    vac["effects"][0].update(distance=1, strength=30*scale, until=10)
    vac["vfx"] = [event("VoidRaidCrabSuckLoopFX", 118, duration=10),
                  event("KillSphereVfxPlaceholder", 118, duration=10)]
    for h in vac["hits"]:
        h.update(dummy=118, terrain_cover=True, radius=50*scale*h["t"]/10)
    # the base build has no fog controller: reserve the inner zone as the safe ward.
    ward = hit["FireWardWipe"]
    ward["hits"][0].update(t=0, end=.05, radius=100, safe_radius=30)
    for ev in ward["vfx"]:
        ev["t"] = 0
    bump = hit["FireGravityBump"]
    bump["hits"][0].update(t=0, end=.05, terrain_cover=True)
    for ev in bump["vfx"]:
        ev["t"] = 0


def mithrix(cfg):
    sk = cfg["skills"]
    # Stock units are complete casts. SkyLeap consumes/recharges five of five.
    sk["special"]["stock"] = 1
    sky = sk["special"]["steps"][-1]
    sky["hits"][0].update(dummy=108, t=0, end=.1, radial=True)
    sky["vfx"][0]["t"] = 0
    # Land at the arena anchor recorded on entry, rather than teleport onto the player.
    sky["effects"] = [dict(kind="return_home", at=0)]
    ult = sk["extra0"]
    ult["cooldown"] = 8
    channel = ult["steps"][1]
    channel["duration"] = 8
    for i, (h, fx) in enumerate(zip(channel["hits"], channel["vfx"], strict=True)):
        fx["t"] = 2*i
        h.update(t=2*i, end=2*i+.1, dummy=108, speed=0, radial=True, ground=True,
                 radius=.9, range=80, life=1, sweep_degrees=20)
    # ExitSkyLeap installs Ult as the contextual special. Select it once after
    # landing in phase 3; it cannot be selected independently every eight seconds.
    sk["extra1"].update(cooldown=6, recharge_on_exit=True)
    sk["extra1"]["steps"] = sk["extra1"]["steps"][:3]  # 12 shots, one stock each
    cfg["transitions"] = [dict(below_hp=.5, clips=[3045, 3046])]
    drivers = {d["skill"]: d for d in cfg["drivers"] if d["skill"].startswith("extra")}
    drivers["extra1"].update(sprint=True, min_gap=15.303)
    cfg["drivers"] = [d for d in cfg["drivers"] if not d["skill"].startswith("extra")]
    idx = next(i for i, d in enumerate(cfg["drivers"]) if not d["skill"])
    cfg["drivers"].insert(idx, drivers["extra1"])
    # Phase 1 leap and Phase 3 leap + ultimate share stock and a movement chain.
    sk["leap_ult"] = dict(sk["special"], steps=sk["special"]["steps"] + ult["steps"])
    leap = cfg["drivers"][0]
    assert leap["skill"] == "special"
    leap.update(min_hp=.5, max_hp=.875)
    cfg["drivers"].insert(0, dict(leap, name="Leap and Ult", skill="leap_ult", min_hp=-1, max_hp=.375))


def hurt(cfg):
    cfg["steal_items"] = True
    cfg["skills"]["primary"]["recharge_on_exit"] = True
    cfg["skills"]["secondary"]["recharge_on_exit"] = True
    slam = steps(cfg)["FistSlam"]
    slam["hits"][1].update(radial=True)


def false_son(cfg):
    sk = cfg["skills"]
    # 3004 / 3005 carry the native death protocol (Death State at 0.05 s): he died at 66 % instead of changing phase
    # (2026-12-24). 3043 / 3044 are the same two clips without events. tools/streams/check_death_clips.py
    for t in cfg["transitions"]: t["clips"] = [{3004: 3043, 3005: 3044}.get(c, c) for c in t["clips"]]
    for key in ("primary", "special", "secondary"):
        sk[key]["stock"] = 1  # SkillDef consumes/replenishes full stock
    for key in ("utility", "secondary"):
        sk[key]["recharge_on_exit"] = True
    sk["extra1"]["cooldown"] = 35
    sk["extra2"]["cooldown"] = 45
    drivers = {d["skill"]: d for d in cfg["drivers"] if d["skill"]}
    drivers["extra0"].update(max_gap=4, no_repeat=True)
    drivers["special"].update(hold=1.8, move_scale=.3)
    drivers["extra1"].update(move="stop", min_gap=0, min_hp=.33, first_phase=2)
    drivers["extra2"]["first_phase"] = 3
    drivers["extra2"].update(move="stop")
    cfg["drivers"] = [drivers[k] for k in ("extra2", "extra1", "extra0", "primary", "utility", "secondary", "special")] + [
        d for d in cfg["drivers"] if not d["skill"]]
    for skill in sk.values():
        for s in skill["steps"]:
            if s["state"] == "FissureSlam" and s["hits"]:
                s["hits"][1].update(dummy=119, ground=True, blast=3, impact="FissureSlamExplosion")
    hit = steps(cfg)
    spike = hit["TaintedOffering"]
    swat = hit["SwatAwayPlayersSlam"]
    swat["hits"][0].update(t=.35*swat["duration"], end=swat["duration"])
    offsets = [(0, 0), (-4, -4), (4, 4), (4, -4), (-4, 4), (0, 8), (0, -8), (8, 0), (-8, 0)]
    spike["hits"] = [dict(spike["hits"][0], t=.775, count=1, spread=0, yaw_offset=y, pitch_offset=p)
                     for y, p in offsets]
    spike["vfx"][0]["t"] = .775
    rain = hit["LunarRain"]
    rain["vfx"] = [event("LunarRainFSBSummonWarningVFX", 116, duration=3)]
    rain["hits"] = [dict(rain["hits"][0], kind="blast", radius=15, t=3.5, end=3.6, fx="LunarRainSummonVFX")]
    # No Meridian node graph here. Use the existing eight drops, each warning
    # fixed on the ground before impact, rather than eight homing missiles.
    for i in range(8):
        rain["hits"].append(dict(rain["hits"][0], t=.075*i, end=.075*i+.05, kind="projectile", count=1,
            speed=0, gravity=0, homing=0, radius=0, blast=6, life=3, fuse=3,
            at_target=True, ground=False, ghost="LightningStrikePredictionEffect", impact="LunarRainImpactVFX",
            drop_angle=i*45, drop_radius=14, fx=""))
    laser = hit["LunarGazeLaserFire"]
    for h in laser["hits"]:
        # 5x per second / two ticks, using the shared impact host's 43.5 base.
        h.update(dummy=121, terrain_cover=True, strike="StrikeRor2D109M2K10")
    for ev in laser["vfx"] + sk["extra1"]["steps"][0]["vfx"]:
        ev["dummy"] = 121
    # The Meridian statue charges while the body jumps. Keep the total charge
    # at four seconds on our single actor and carry the same effect across clips.
    charge = sk["extra1"]["steps"][0]
    jump = dict(charge, state="LunarGazeLeap", clip=3039, duration=2.5, track=2.5)
    charge.update(duration=1.5, track=1.5, vfx=[])
    sk["extra1"]["steps"].insert(0, jump)
    sk["gaze_plus"] = copy.deepcopy(sk["extra1"])
    plus = sk["gaze_plus"]["steps"][2]
    plus["state"] = "LunarGazeLaserFirePlus"
    for h in plus["hits"]:
        h["strike"] = "StrikeRor2D174M3K10"  # 8x / two ticks
    for ev in plus["vfx"]:
        if ev["fx"] == "LunarGazeFireLaser":
            ev["fx"] = "LunarGazePlusFireLaser"
    cfg["drivers"].insert(1, dict(drivers["extra1"], name="LunarGazeLeapPlus", skill="gaze_plus",
                                 first_phase=3, min_hp=-1, max_hp=.33))
    prime = hit["PrimeDevastator"]
    prime.update(duration=5, track=2)
    prime["vfx"] = [event("PrimeDevastatorChargeVFX", 127, 1.2, .8),
                    event("FalseSonLightningStrikeImpactEffect", 119, 2), event("FissureSlamExplosion", 119, 2)]
    orb = prime["hits"][0]
    prime["hits"] = [dict(kind="blast", strike=orb["strike"], dummy=116, radius=10, t=2, end=2.1,
                          fx="PrimeDevastatorBlastVFX")] + [
        dict(orb, t=3.3+i*.5, end=3.4+i*.5, radius=.5, blast=0) for i in range(4)]
    cfg["limitations"] = ["Lunar Rain uses a local ring without Prime Meridian nodes. Skill disable and shrine cleanse unavailable."]


def stage_effects(key, dest):
    from export_effects import export
    import struct
    from PIL import Image
    raw = OUT / "work" / key
    original = load(ROOT / "mod/ror2fx" / key / "world.json")
    world = export(key, folder=dest, out=raw, keep=original["effects"])
    missing = set(original["effects"]) - set(world["effects"])
    # deref logs Unity default-resource spheres even though ref synthesizes them.
    if missing or any("'m_PathID': 10207" not in f or "builtin:Sphere" not in world["meshes"]
                      for f in world["failures"]):
        raise ValueError((key, missing, world["failures"]))
    target = OUT / "files/ror2fx" / key
    (target / "textures").mkdir(parents=True, exist_ok=True)
    for png in (raw / "textures").glob("*.png"):
        with Image.open(png) as im:
            rgba = im.convert("RGBA")
            rgba.thumbnail((4096, 4096))
            (target / "textures" / (png.stem + ".etdi")).write_bytes(
                b"ETDI" + struct.pack("<II", *rgba.size) + rgba.tobytes())
    shutil.copyfile(raw / "world.json", target / "world.json")


def audio(key, cfg, model):
    from ror2_audio import render, txtp_index
    pack = load(ROOT / "mod/audio" / model / "audio.json")
    out = OUT / "files/audio" / model
    out.mkdir(parents=True, exist_ok=True)
    index = txtp_index(pack["banks"])
    cache = OUT / "work/audio"
    cache.mkdir(parents=True, exist_ok=True)
    clips = pack["clips"]
    def cue(clip, name):
        files = render(name, index, cache)
        if not files:
            print("unresolved", model, name)
            return
        for f in files:
            shutil.copyfile(cache / f, out / f)
        clips.setdefault(str(clip), []).append(dict(event=name, files=files, t=0, volume=1))

    if key == "voidraidcrab":
        # Both charges formerly mapped to the same base clip before gesture copies.
        name = "Play_voidRaid_m1_chargeup"
        sample = next(e for events in clips.values() for e in events if e["event"] == name)
        for clip, events in clips.items():
            clips[clip] = [e for e in events if e["event"] != name]
        charge = cfg["skills"]["primary"]["steps"][0]
        for clip in [charge["clip"], *charge["move_clips"]]:
            clips.setdefault(str(clip), []).append(sample)
        cue(3038, "Play_voidRaid_superLaser_end")
        cue(3092, "Play_voidRaid_suck_start")
        cue(3010, "Play_voidRaid_suck_end")
    if key == "brotherhurt":
        cue(3006, "Play_moonBrother_phase4_itemSuck_start")
    if key == "falsesonboss":
        for clip in ("3028", "3075"):
            clips[clip] = [e for i, e in enumerate(clips[clip]) if e not in clips[clip][:i]]
        # Both phases share the loop clip. The laser prefab identifies its own start sound.
        for variant, fx in (("", "LunarGazeFireLaser"), ("plus", "LunarGazePlusFireLaser")):
            name = f"Play_boss_falseson_skill3{variant}_lunarGaze_start"
            cue("laser", name)
            pack["events"][name] = clips.pop("laser")[0]
            cfg["fx_sounds"][fx] = [name]
        clips.pop("3073", None)
    save(out / "audio.json", pack)


def stage(effects=False):
    for key, name in FOLDERS.items():
        rel = Path("bosses/RiskOfRain2") / name
        folder, dest = ROOT / rel, OUT / "root" / rel
        cfg = load(folder / "ror2.json")
        cfg["base_raid"] = True
        if key == "voidraidcrab":
            voidling(cfg, folder, dest)
        else:
            {"brother": mithrix, "brotherhurt": hurt, "falsesonboss": false_son}[key](cfg)
        boss = load(folder / "boss.json")
        if key == "falsesonboss":
            boss["status"] = "IMPLEMENTED_PENDING_USER_TEST"
            boss["notes"] = "the base build Night 2 test candidate. Three HP bands. Meridian stage scripting is not included."
            save(dest / "boss.json", boss)
            save(OUT / "raids.json", {boss["id"]: dict(status=boss["status"], night=2)})
        if key != "brother":
            audio(key, cfg, boss["spawn"]["model"])
        save(dest / "ror2.json", cfg)
        if effects and key in ("voidraidcrab", "falsesonboss"):
            stage_effects(key, dest)
        print("staged", key, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effects", action="store_true", help="re-export missing effect prefabs, stage ETDI textures")
    stage(parser.parse_args().effects)
