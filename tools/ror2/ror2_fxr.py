"""Risk of Rain 2 effects as native Nightreign effects (FXR) for one character (used by build_ror2_enemy.py).

    report = stage(key, cfg, model, ror2, vfx_data, plan, durations, events, work, runner)

Source: extracted/ror2/<key>/vfx/fx_ir.json + fxtex/ (ror2_vfx.py -> unity_fx IR of every effect prefab the character's
states, projectiles and body reference). Each *use* of an effect becomes one FXR (tools/fx/fxr_build.mjs) at the scale it is
used at - body-sized (muzzle flashes, charge glows: the RoR2 body's size) or world-sized (explosions, projectiles, beams:
RoR2's player-relative size; EffectComponent.applyScale effects x the blast radius):
  - step effects (charge / muzzle flash / swing / explosion / laser) -> TAE event 96 on the step's clips at the state's
    times, on the source dummy (ChildLocator muzzle), following it unless the source leaves it in the world (explosions)
  - projectiles -> the native bullet carries them: Bullet sfxId_Bullet = ghost prefab, sfxId_Hit / sfxId_Flick = impact
    (the visual is the gameplay projectile, no separately simulated overlay copy); hitscan tracers ride the bullet as a streak
  - body particle systems (wisp flames, Titan eye glow, Magma Worm glow) -> resident SpEffect (TAE event 66 on every clip but
    death) whose SpEffectVfxParam midst effect is the FXR on the body dummy: one living copy, never stacked per animation
Converted events are marked "native" in ror2.json / vfx.json; the Boss Lab overlay only draws what stays dynamic (beams
aimed at the live target position, Clay Dunestrider legs reaching the ground, effects placed at the aim point).
Textures: one 5-digit id per RoR2 material for the whole roster (data/ror2_fx_textures.json, 98100..99999; Nightreign
resolves effect textures only by 5-digit ids, native ids end at 89877, Sekiro / Ogre use 90000..98019), BC7 DDS in TPFs.
"""
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess

import ror2_controller

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "extracted/ror2"
REGISTRY = ROOT / "data/ror2_fx_textures.json"
TEX_FIRST, TEX_LAST = 98100, 99999
NATIVE_VFX = ROOT / "extracted/build/c5370-20261005-121429-200198/native_vfx"
TEMPLATE_BINDER = NATIVE_VFX / "template_binder/sfxbnd_c7500.ffxbnd.dcx"
NATIVE_BINDER = NATIVE_VFX / "source_binder/sfxbnd_commoneffects.ffxbnd.dcx"
BUILD_JS = ROOT / "tools/fx/fxr_build.mjs"
SPEFFECT_DONOR, SPEFFECT_VFX_DONOR = 1710, 199565   # the DS1 Gwyn resident flame pattern (bosses/DarkSouls1/Gwyn/params.json)


def finite(o):
    """JSON-safe copy: Unity stores unbounded values as Infinity (e.g. max particle size), which JSON.parse rejects."""
    if isinstance(o, float):
        return o if math.isfinite(o) else (1e9 if o > 0 else -1e9)
    if isinstance(o, dict):
        return {k: finite(v) for k, v in o.items()}
    if isinstance(o, list):
        return [finite(v) for v in o]
    return o


def effect_id(dst, n):
    if n >= 1000:
        raise ValueError("RoR2 effect id allocation overflow")
    return 870000000 + (int(dst[1:]) - 8200) * 1000 + n


def speffect_id(dst, n):
    return 96000000 + (int(dst[1:]) - 8200) * 100 + n


def _materials(node, out):
    for kind in ("particles", "line", "trail", "mesh"):
        part = node.get(kind)
        m = part and part.get("material")
        if m and m.get("tex") and not m.get("skip"):
            out.add(m["tex"])
    for c in node.get("children", []):
        _materials(c, out)
    return out


def allocate_textures(names):
    reg = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {"comment": "RoR2 effect texture ids (ror2_fxr.py)", "next": TEX_FIRST, "ids": {}}
    for n in sorted(names):
        if n not in reg["ids"]:
            if reg["next"] > TEX_LAST:
                raise ValueError("RoR2 effect texture id range exhausted")
            reg["ids"][n] = reg["next"]
            reg["next"] += 1
    REGISTRY.write_text(json.dumps(reg, indent=1) + "\n")
    return {n: reg["ids"][n] for n in names}


def write_bc7(png, dds):
    """RGBA PNG -> BC7_UNORM DDS with mips (the format of Nightreign's own _a effect textures)."""
    import etcpak
    from PIL import Image
    import ror2_extract
    img = Image.open(png).convert("RGBA")
    w, h = img.size
    w4, h4 = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)
    if (w4, h4) != (w, h):
        img = img.resize((w4, h4), Image.LANCZOS)
    data, levels, cur = b"", 0, img
    while True:
        cw, ch = cur.size
        data += etcpak.compress_bc7(cur.tobytes("raw", "RGBA"), cw, ch, None)
        levels += 1
        if cw <= 4 or ch <= 4:
            break
        cur = cur.resize((max(4, cw // 2), max(4, ch // 2)), Image.LANCZOS)
    Path(dds).write_bytes(ror2_extract._dds(w4, h4, levels, 98, 16) + data)


TELEGRAPH_TEX = "telegraph_dot.png"


def write_telegraph_dot(path):
    """Soft white dot: the sprite of the telegraph ring."""
    from PIL import Image
    import numpy as np
    r = np.linspace(-1, 1, 64)
    d = np.clip(1 - np.sqrt(r[None, :] ** 2 + r[:, None] ** 2), 0, 1) ** 1.2
    img = np.dstack([np.ones_like(d), np.ones_like(d), np.ones_like(d), d])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((img * 255).astype("uint8"), "RGBA").save(path)


def stage(key, cfg, model, ror2, vfx_data, plan, durations, events, work, runner):
    dst = cfg["dst"]
    src = SRC / key / "vfx"
    ir_path = src / "fx_ir.json"
    report = {"status": "skipped", "jobs": 0}
    if not ir_path.exists():
        report["reason"] = "no fx_ir.json (re-run ror2_vfx.py)"
        return report
    ir = json.loads(ir_path.read_text())["effects"]
    fx_src = json.loads((src / "effects.json").read_text())
    unit = float(model.get("nr_scale", 1.0))
    world = ror2_controller.WORLD
    names = model.get("dummy_names", {})
    fallback_dummy = names.get("Chest") or names.get("Head") or next(iter(names.values()), 100)
    jobs, order = {}, []

    lasers = {}

    def job(name, k, duration=None, persistent=False, beam=None, laser=None):
        if name not in ir:
            return None
        key_ = (name, round(k, 4), None if duration is None else round(duration, 3), persistent, None if beam is None else round(beam, 2))
        if laser:
            lasers[key_] = laser
        if key_ not in jobs:
            jobs[key_] = effect_id(dst, len(jobs))
            order.append(key_)
        return jobs[key_]

    next_judge = [max([src_["judge"] for src_ in plan["sources"]] + [100]) + 1]

    def aim_line(e, step, sname, fx, k, length, clips):
        """An aiming laser that must end at the live target (RoR2 Golem / Wisp: LineRenderer from the muzzle along the
        aim ray): short-lived non-damaging bullets fired at the target every 0.1 s carry the line effect, so the engine
        aims it and it follows the target as RoR2's damped aim does. Width grows in three steps over the charge; the
        last 0.5 s fire every 1/15 s with 1/30 s lives (RoR2's 30 Hz strobe)."""
        dur = float(e.get("duration") or 1.0)
        if not clips or dur < 0.3:
            return False
        w = float(e.get("width") or 0.02)
        grow = bool(e.get("grow"))
        dummy = int(e.get("dummy", -1))
        first = []
        phases = ([(0.0, (dur - 0.5) / 3, 0.35), ((dur - 0.5) / 3, 2 * (dur - 0.5) / 3, 0.7), (2 * (dur - 0.5) / 3, dur - 0.5, 1.0)]
                  if grow else [(0.0, dur, 1.0)])
        for t0, t1, f in phases:
            laser = {"width": w * f, "color": e.get("color"), "grow": False, "aim": True}
            ffx = job(fx, k, duration=0.15, beam=length, laser=laser)
            if not ffx:
                return False
            first.append(ffx)
            j = next_judge[0]
            next_judge[0] += 1
            plan["sources"].append({"judge": j, "kind": "aimline", "damage": 0, "state": step["state"] + ".AimLine", "clip": clips[0],
                                    "fields": {}, "fx_bullet": ffx, "life": 0.13, "dummy": dummy})
            t = t0
            while t < t1 - 1e-3:
                for c in clips:
                    events.setdefault(c, []).append({"type": 2, "start": round(t, 4), "end": round(t + 0.05, 4),
                                                     "set": [{"offset": 0, "i32": dummy if dummy >= 0 else fallback_dummy}, {"offset": 8, "i32": j}],
                                                     "sample": {"anim": 3024, "judge": 301}})
                t += 0.1
        if grow:  # strobe: on for 1/30 s every 1/15 s
            laser = {"width": w, "color": e.get("color"), "grow": False, "aim": True}
            ffx = job(fx, k, duration=1 / 30, beam=length, laser=laser)
            j = next_judge[0]
            next_judge[0] += 1
            plan["sources"].append({"judge": j, "kind": "aimline", "damage": 0, "state": step["state"] + ".AimStrobe", "clip": clips[0],
                                    "fields": {}, "fx_bullet": ffx, "life": 1 / 30, "dummy": dummy})
            t = dur - 0.5
            while t < dur - 1e-3:
                for c in clips:
                    events.setdefault(c, []).append({"type": 2, "start": round(t, 4), "end": round(t + 0.03, 4),
                                                     "set": [{"offset": 0, "i32": dummy if dummy >= 0 else fallback_dummy}, {"offset": 8, "i32": j}],
                                                     "sample": {"anim": 3024, "judge": 301}})
                t += 1 / 15
        e["native"], e["aim_line"], e["ffx"] = True, True, first[0]
        return True

    def tae96(clip, t, ffx, dummy, follow):
        end = durations.get(clip, t + 0.1)
        events.setdefault(clip, []).append({"type": 96, "start": round(max(0.0, min(t, end - 0.02)), 4), "end": round(min(end, t + 0.1), 4),
                                             "set": [{"offset": 0, "i32": ffx}, {"offset": 4, "i32": dummy if dummy >= 0 else fallback_dummy},
                                                     {"offset": 13, "u8": 1 if follow else 0}]})

    # blast radii of the character's states (EffectComponent.applyScale explosions scale with them)
    radius_of = {s["state"].rsplit(".", 1)[-1]: float(s.get("radius") or s.get("blast") or 0) for s in plan["sources"]}
    source_of = {}
    for s in plan["sources"]:
        source_of.setdefault(s["state"].rsplit(".", 1)[-1], []).append(s)
        if s["state"].count(".") >= 2:  # derived sources ("...SwitchStance.Meatballs"): also under "SwitchStance.Meatballs"
            source_of.setdefault(".".join(s["state"].rsplit(".", 2)[-2:]), []).append(s)
    converted, overlay = 0, 0
    for sname, skill in ror2["skills"].items():
        for step in skill["steps"]:
            clips = [c for c in (step.get("clip", -1), step.get("move_clip", -1)) if c is not None and c >= 0]
            for e in step.get("vfx", []):
                kind, fx = e["type"], e.get("fx", "")
                if kind in ("attach", "flash", "blast", "beam") and clips and not e.get("at_target") and fx in ir:
                    k = world if e.get("world") else unit
                    if ir[fx].get("apply_scale") and radius_of.get(step["state"]):
                        k *= radius_of[step["state"]]
                    if kind == "attach":
                        ffx = job(fx, k, duration=e.get("duration") or None)
                    elif kind == "beam":
                        drivers = [d for d in ror2["drivers"] if d.get("skill") == sname and d.get("max_gap", 1e9) < 1e8]
                        reach = max([d["max_gap"] for d in drivers] + [12.0]) + 2.0
                        if aim_line(e, step, sname, fx, k, min(60.0, reach), clips):
                            converted += 1
                            continue
                        laser = {"width": e.get("width"), "color": e.get("color"), "grow": False}
                        ffx = job(fx, k, duration=e.get("duration") or 1.0, beam=min(60.0, reach), laser=laser)
                    else:
                        ffx = job(fx, k)
                    if ffx:
                        for c in clips:
                            tae96(c, float(e.get("t", 0.0)), ffx, int(e.get("dummy", -1)), follow=kind != "blast")
                        e["native"], e["ffx"] = True, ffx
                        converted += 1
                        continue
                if kind in ("projectile", "tracer"):
                    srcs = [s for name_, group in source_of.items() if name_ == step["state"] or name_.startswith(step["state"] + ".")
                            for s in group if s["kind"] in ("projectile", "bullet")]  # incl. secondary sprays (".Meatballs")
                    ghost = e.get("ghost") if kind == "projectile" else fx
                    impact = e.get("impact") or ""
                    gid = job(ghost, world, persistent=True, beam=2.5 if kind == "tracer" else None) if ghost else None
                    hk = world * (radius_of.get(step["state"]) or 1.0 if impact in ir and ir[impact].get("apply_scale") else 1.0)
                    hid = job(impact, hk) if impact else None
                    if srcs and (gid or hid):
                        for s in srcs:
                            s["fx_bullet"], s["fx_hit"] = gid or -1, hid or -1
                        e["native"], e["ffx"] = True, gid or hid
                        converted += 1
                        continue
                overlay += 1
    # Area telegraphs (user request 2026-10-12: a large visible circle where a big blast will deal damage - Vagrant
    # nova, Grandparent): a ground ring at the damage radius from the start of the skill until the blast, and around
    # the Grandparent's sun while it burns. Big = 8 m+ (melee slams stay as they are).
    rings = {}

    def ring_job(radius, duration):
        key_ = ("__telegraph__", round(radius, 2), round(duration, 2), False, None)
        if key_ not in jobs:
            jobs[key_] = effect_id(dst, len(jobs))
            order.append(key_)
            rings[key_] = {"radius": radius, "duration": duration, "tex": TELEGRAPH_TEX}
        return jobs[key_]

    def telegraph(clip, t, radius, duration, state):
        if clip is None or clip < 0 or duration <= 0.2:
            return False
        ffx = ring_job(radius, duration)
        j = next_judge[0]
        next_judge[0] += 1
        plan["sources"].append({"judge": j, "kind": "telegraph", "damage": 0, "state": state + ".Telegraph", "clip": clip,
                                "fields": {}, "fx_bullet": ffx, "life": round(duration, 3), "dummy": fallback_dummy})
        events.setdefault(clip, []).append({"type": 2, "start": round(max(0.0, t), 4), "end": round(max(0.0, t) + 0.05, 4),
                                            "set": [{"offset": 0, "i32": fallback_dummy}, {"offset": 8, "i32": j}],
                                            "sample": {"anim": 3024, "judge": 301}})
        return True
    telegraphs = 0
    for sname, skill in ror2["skills"].items():
        start, first = 0.0, None
        for step in skill["steps"]:
            clip_ = step.get("clip", -1)
            if first is None and clip_ is not None and clip_ >= 0:
                first = (clip_, start)
            for src_ in source_of.get(step["state"].rsplit(".", 1)[-1], []):
                if src_["kind"] == "blast" and float(src_.get("radius") or 0) * world >= 8 and first is not None:
                    hit = min((e["start"] for e in events.get(clip_, []) if e["type"] == 1), default=0.0)
                    telegraphs += telegraph(first[0], 0.0, float(src_["radius"]) * world, start + hit - first[1], step["state"])
                if src_.get("sun") and clip_ is not None and clip_ >= 0:
                    sun = src_["sun"]
                    t_sun = min((e["start"] for e in events.get(clip_, []) if e["type"] == 2), default=0.0)
                    telegraphs += telegraph(clip_, t_sun, float(sun.get("radius", 25.0)) * world, float(sun.get("life", 12.0)), step["state"])
            start += float(step.get("duration") or 0.0)
    # Death effects (RoR2 death state prefabs) on the clip the DLL plays at death (death clip, else the hurt clip)
    death_clip = ror2.get("death", -1) if ror2.get("death", -1) >= 0 else ror2.get("hurt", -1)
    for d in ror2.get("death_fx", []):
        if death_clip is None or death_clip < 0:
            break
        ffx = job(d["fx"], unit)
        if ffx:
            tae96(death_clip, 0.0, ffx, fallback_dummy, follow=False)
            d["ffx"] = ffx
            converted += 1
    # Body particle systems (Wisp flames, Magma Worm fire, Vagrant glow): one copy per clip, spawned by TAE 96 at the
    # clip start, following its dummy and lasting the clip (+0.25 s overlap, so a loop or the next clip continues it
    # without a gap). The resident SpEffect midst effect used before never drew in Nightreign (Boss Lab tests
    # 2026-10-11: Wisp a bare mask, worm fire only from its TAE breach effect).
    speffects, residents = [], []
    for p in vfx_data.get("persistent", []):
        if p.get("type") != "attach" or p.get("fx") not in ir:
            continue
        residents.append({"fx": p["fx"], "dummy": p.get("dummy", fallback_dummy), "p": p})
        p["native"] = True
    if residents:
        death = {ror2.get("death", -1)}
        for clip, dur in durations.items():
            if clip in death or dur <= 0:
                continue
            for r in residents:
                ffx = job(r["fx"], unit, duration=round(dur + 0.25, 2))
                if ffx:
                    tae96(clip, 0.0, ffx, int(r["dummy"]), follow=True)
                    r["p"].setdefault("ffx", ffx)
    report.update(converted_events=converted, overlay_events=overlay, residents=len(residents), telegraphs=telegraphs)
    if not jobs:
        report["status"] = "no effects"
        return report
    # textures + FXR conversion
    fxdir = work / "fx"
    fxdir.mkdir(parents=True, exist_ok=True)
    pngs = set()
    for key_ in order:
        if key_ in rings:
            pngs.add(TELEGRAPH_TEX)
            continue
        for n in ir[key_[0]]["nodes"]:
            _materials(n, pngs)
    if TELEGRAPH_TEX in pngs:
        write_telegraph_dot(src / "fxtex" / TELEGRAPH_TEX)
    tex_ids = allocate_textures(pngs)
    jobs_json = {"jobs": [{"id": jobs[key_], "ring": rings[key_], "out": str(fxdir / f"f{jobs[key_]:09}.fxr"), "textures": tex_ids,
                           "source": "telegraph"} if key_ in rings else
                          {"id": jobs[key_], "ir": ir[key_[0]], "out": str(fxdir / f"f{jobs[key_]:09}.fxr"), "scale": key_[1], "duration": key_[2],
                           "persistent": key_[3], "beam": key_[4], "laser": lasers.get(key_), "textures": tex_ids, "source": key_[0]}
                          for key_ in order]}
    (fxdir / "jobs.json").write_text(json.dumps(finite(jobs_json)))
    r = subprocess.run(["node", str(BUILD_JS), str(fxdir / "jobs.json"), str(fxdir / "fxr_report.json")], cwd=ROOT, capture_output=True, text=True)
    (fxdir / "fxr_build.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"fxr_build failed: {(r.stdout + r.stderr)[-1500:]}")
    built = json.loads((fxdir / "fxr_report.json").read_text())
    ok = {e["id"]: e for e in built["effects"] if e["status"] == "ok"}
    # an effect that converted to nothing (e.g. only screen distortion) falls back to the overlay
    for skill in ror2["skills"].values():
        for step in skill["steps"]:
            for e in step.get("vfx", []):
                if e.get("native") and e.get("ffx") not in ok:
                    e["native"] = False
    for p in vfx_data.get("persistent", []):
        if p.get("native") and p.get("ffx") not in ok:
            p["native"] = False
    speffects = [r for r in speffects if r["param"] != "SpEffectVfxParam" or r["set"]["midstSfxId"] in ok]
    live = {r["id"] for r in speffects if r["param"] == "SpEffectVfxParam"}
    speffects = [r for r in speffects if r["id"] in live]
    for clip, evs in events.items():
        evs[:] = [ev for ev in evs if ev["type"] != 66 or ev["set"][0]["i32"] in live or ev["set"][0]["i32"] < 96000000]
    for clip, evs in events.items():
        evs[:] = [ev for ev in evs if ev["type"] != 96 or ev["set"][0]["i32"] in ok]
    for s in plan["sources"]:
        for f in ("fx_bullet", "fx_hit"):
            if s.get(f, -1) not in ok:
                s[f] = -1
    textures, used = [], set()
    for e in ok.values():
        used.update(e["textures"])
    by_id = {v: k for k, v in tex_ids.items()}
    for tid in sorted(used):
        dds = fxdir / f"s{tid:05}_a.dds"
        write_bc7(src / "fxtex" / by_id[tid], dds)
        textures.append({"dds": str(dds), "name": f"s{tid:05}_a"})
    pack = {"textures": textures, "effects": [{"input": str(fxdir / f"f{i:09}.fxr"), "id": i, "textures": [f"s{t:05}_a" for t in e["textures"]]}
                                              for i, e in sorted(ok.items())]}
    (fxdir / "pack.json").write_text(json.dumps(pack, indent=1))
    binder = work / "package" / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"
    runner.nr("fx-pack-dds", TEMPLATE_BINDER, fxdir / "pack.json", binder, fxdir / "pack_report.json", NATIVE_BINDER)
    report.update(status="ok", jobs=len(ok), textures=len(textures), binder=str(binder), speffects=speffects,
                  effects={str(i): {"source": jobs_json["jobs"][[j["id"] for j in jobs_json["jobs"]].index(i)]["source"], **{k: v for k, v in e.items() if k in ("particles", "lights", "lines", "trails", "skipped")}}
                           for i, e in ok.items()})
    return report
