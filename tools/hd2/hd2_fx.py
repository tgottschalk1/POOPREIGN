"""HELLDIVERS 2 weapon effects as native Nightreign FXR (used by build_hd2_enemy.py).

    tools/.venv/Scripts/python.exe tools/hd2/hd2_fx.py <key>      # print the effect plan of one unit (no build)

Why: the bolts used to be ImGui overlay lines (lab::mc_fx::Beam): flat 2D strokes with no glow, no depth (seen through
walls), no light and no impact. HD2's Automaton fire is a glowing red-orange bolt that lights the ground it passes
over and bursts into sparks where it hits. Now every gun shot is a native Nightreign bullet (BulletParam, fired by TAE
events on the unit's fire clips) carrying these effects - sfxId_Bullet = the bolt, sfxId_Hit / sfxId_Flick = the
impact - and every shot flashes the muzzle (TAE 96 on the muzzle dummy).

Source data (the game's own, read from the install - tools/hd2/hd2_datalib.py, hd2_archive.py):
- ProjectileInfo (filediver datalibrary/projectile_settings.go field order): ParticleThrusterEffectPath (the bolt's
  particle effect), ParticleThrusterEffectLength, DisintegrationParticleEffectPath, SurfaceImpactType.
- The thruster .particles file: its visualisers' colours (float RGB on a 0..255 scale, constant gradients) and HDR
  intensity (4.5), widths: two families exist in the Automaton arsenal -
    light bolt  c75505f2761236a5 (Trooper SMG, Devastator rifle, Heavy Devastator MG, Commissar pistol, shotgun):
                colours (255, 25.65, 15.3) + (255, 20.4, 20.4), billboard width 0.033, tracer width 0.052, length 0.025
    heavy bolt  c5d62d29ca3b2eef (Hulk / Scout Strider cannons, 350 m/s): (255, 0, 0), (255, 44.3, 44.3),
                (255, 45.4, 36.0) + (255, 20.4, 20.4), billboard 0.18 + a 1.0 glow, tracer 0.15, length 0.05
  The bolt sprite itself (texture e50821f14a4df1fc: a 4-frame flickering elongated glow) is the shape the layers
  below reproduce: a white-hot core inside a red-orange glow inside a faint red halo, brightest in the middle.
Nightreign side (lessons in tools/fx/fxr_build.mjs): QuadLine for streaks (axis-aligned billboards never render),
widths ~2x the source (Nightreign blooms far less than HD2's HDR pipeline) plus FXR native bloom; a PointLight per bolt.
Layer sizes are chosen per family from those numbers (the remaining unknown of the particle format is how HD2 maps the
0.025 / 0.05 "thruster length" to metres - read here as seconds of flight, so ~6 m / ~17 m tails, kept shorter
because the core already reads as the bolt).
Ids: effects 860000000 + (dst - 6800) * 1000 + n; textures 56000..56999 (data/hd2_fx_textures.json; free block per
extracted/ds3/fx_texture_ids.json).
"""
import json
import os
import math
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools/ror2"))
OUT = ROOT / "extracted/hd2"
REGISTRY = ROOT / "data/hd2_fx_textures.json"
TEX_FIRST, TEX_LAST = 56000, 56999
EFFECT_BASE = 860000000
BUILD_JS = HERE / "hd2_fxr.mjs"
NATIVE_VFX = ROOT / "extracted/build/c5370-20261005-121429-200198/native_vfx"
TEMPLATE_BINDER = NATIVE_VFX / "template_binder/sfxbnd_c7500.ffxbnd.dcx"
NATIVE_BINDER = NATIVE_VFX / "source_binder/sfxbnd_commoneffects.ffxbnd.dcx"
LIGHT_BOLT, HEAVY_BOLT = 0xc75505f2761236a5, 0xc5d62d29ca3b2eef


def effect_id(dst, n):
    if not 0 <= n < 1000:
        raise ValueError("HD2 effect id allocation overflow")
    return EFFECT_BASE + (int(dst[1:]) - 6800) * 1000 + n


# ---------------------------------------------------------------------------------------------- source data
def projectile_fx(ptype):
    """ProjectileInfo effect fields of one projectile type (offsets: filediver rawProjectileInfo)."""
    import hd2_datalib as dl
    data = dl.blob("projectile_settings")
    off, size = dl.instance(data, "ProjectileSettings")
    arr_off, count = struct.unpack_from("<QQ", data, off)
    base = off + arr_off
    rec = (size - arr_off) // count
    for k in range(count):
        o = base + rec * k
        if struct.unpack_from("<I", data, o)[0] == ptype:
            q = lambda x: struct.unpack_from("<Q", data, o + x)[0]
            f = lambda x: struct.unpack_from("<f", data, o + x)[0]
            return {"thruster": q(72), "thruster_length": round(f(88), 4), "trail": q(96), "disintegration": q(112),
                    "surface_impact": struct.unpack_from("<I", data, o + 172)[0], "calibre_mm": round(f(24), 2), "speed": round(f(32), 2)}
    return None


def particle_colours(h):
    """Constant colour gradients of a .particles file: float RGB triplets on HD2's 0..255 scale repeated 10x."""
    import hd2_archive as ar
    d = ar.DataDir().read(h, "particles")
    out, i = [], 0
    while i + 36 <= len(d):
        c = struct.unpack_from("<3f", d, i)
        if 1 < c[0] <= 300 and all(0 <= x <= 300 for x in c) and c == struct.unpack_from("<3f", d, i + 12) == struct.unpack_from("<3f", d, i + 24):
            if c[0] > 100 and c not in out:
                out.append(tuple(round(x / 255, 4) for x in c))
            i += 120
            continue
        i += 4
    return out


def gun_family(gun):
    """'light' / 'heavy' bolt, 'flame' spray, or None (no gun) + the source facts behind it."""
    if not gun:
        return None, {}
    if gun.get("kind") == "spray":
        return "flame", {"projectile": gun["projectile"]["type"]}
    p = projectile_fx(gun["projectile"]["type"]) or {}
    info = {"projectile": gun["projectile"]["type"], **{k: (f"{v:016x}" if k in ("thruster", "trail", "disintegration") else v) for k, v in p.items()}}
    try:
        info["colours"] = particle_colours(p["thruster"]) if p.get("thruster") else []
    except Exception as error:  # the particle file is optional: the family decides the look
        info["colours_error"] = str(error)
    fam = "heavy" if p.get("thruster") == HEAVY_BOLT or (p.get("thruster_length") or 0) >= 0.045 else "light"
    return fam, info


# ---------------------------------------------------------------------------------------------- looks
NEAR = [1.0, 6.0]   # bolt lines / head glow: hidden within 1 m of the camera, full by 6 m (measured at the line centre: a 5 m heavy line at [0.5, 4] still slabbed the screen)


def bolt_layers(fam, colours, speed=250.0, length_s=0.025, style="trail"):
    """The bolt (persistent on the bullet), HD2's thruster colours / intensity:
    style "line" - QuadLine streaks centred on the bolt (white-hot core / red-orange glow / faint red halo), drawn from
                   the first frame; the effect ends instantly with its bullet (a fading orphan swung sideways);
    style "trail" - Tracer ribbons through the bolt's real path (a segment every 1/60 s), `length_s` seconds long.
    Both: a head glow and a soft red PointLight (a strong one per bolt lit the shooter red through a burst)."""
    c1 = list(colours[0]) if colours else [1.0, 0.1006, 0.06]                 # HD2 visualiser 1 colour
    c2 = list(colours[-1]) if colours else [1.0, 0.08, 0.08]                  # HD2 tracer colour
    k = 1.0 if fam == "light" else 1.8   # heavy: HD2 tracer 0.15 vs 0.052 m; x2.4 filled the screen passing the camera (Hulk test)
    L = 1.0 if fam == "light" else 1.4
    # colour x brightness must keep green / blue under 1 or the bolt clips to yellow-white (in-game test 2026-11-07:
    # the 0.55 x 10 core read as a yellow tube); the white-hot look comes from the native bloom instead
    # in game the 0.2 x 4.5 core tonemapped orange-yellow at the muzzle (2026-11-07 evening): a redder, dimmer core; the
    # pale centre comes from the bloom
    hot = [1.0, 0.13, 0.09] if fam == "light" else [1.0, 0.11, 0.07]
    if style == "trail":
        # Tracer ribbons through the bolt's real path (camera-facing, Travel orientation): they always lie along the
        # flight - the QuadLines took their direction from the effect's frame and could read sideways (owner
        # 2026-11-08). Lengths = HD2's thruster length (s) x speed, at least two frames so the ribbon never flickers.
        d = max(0.035, float(length_s) * 1.4)
        body = [
            {"type": "trail", "width": round(0.05 * k, 3), "duration": round(d * 0.6, 4), "color": hot, "rgb": 2.5, "near": NEAR},
            {"type": "trail", "width": round(0.12 * k, 3), "duration": round(d * 0.85, 4), "color": c1, "rgb": 2.0, "alpha": 0.8, "near": NEAR},
            {"type": "trail", "width": round(0.26 * k, 3), "duration": round(d, 4), "color": c2, "rgb": 1.2, "alpha": 0.3, "near": NEAR},
        ]
    else:
        body = [
            # widths: HD2's tracer is 0.052 (light) / 0.15 m (heavy); the 0.4 x k halo read ~1 m wide passing the camera
            # QuadLines are flat untextured quads: four widths with falling alpha step the edge off, and every line fades
            # to its tail ("tail": end colour alpha), so a bolt passing the camera is no longer a hard-edged slab
            {"type": "line", "width": round(0.045 * k, 3), "length": round(1.6 * L, 2), "color": hot, "rgb": 2.5, "tail": 0.35, "near": NEAR},
            {"type": "line", "width": round(0.10 * k, 3), "length": round(2.6 * L, 2), "color": c1, "rgb": 2.0, "alpha": 0.8, "tail": 0.2, "near": NEAR},   # HD2 intensity 4.5
            {"type": "line", "width": round(0.19 * k, 3), "length": round(3.4 * L, 2), "color": c2, "rgb": 1.3, "alpha": 0.3, "tail": 0.1, "near": NEAR},
            {"type": "line", "width": round(0.34 * k, 3), "length": round(3.8 * L, 2), "color": c2, "rgb": 1.0, "alpha": 0.12, "tail": 0.0, "near": NEAR},
        ]
    return body + [
        {"type": "glow", "size": round(0.32 * k, 3), "color": c1, "rgb": 2.5, "alpha": 0.7, "near": NEAR},
        {"type": "light", "color": [1.0, 0.13, 0.06], "radius": 2.0 if fam == "light" else 3.0, "mult": 0.8 if fam == "light" else 1.0},
    ]


def impact_layers(fam):
    k = 1.0 if fam == "light" else 1.8
    return [
        # a squad's hits stacked these into a red blob on the player (in game 2026-11-07): small, short spark pops
        {"type": "glow", "size": [0.1 * k, 0.3 * k], "life": 0.07, "color": [1.0, 0.2, 0.08], "rgb": 2.2, "hold": 0.2},
        {"type": "glow", "size": [0.08 * k, 0.15 * k], "life": 0.04, "color": [1.0, 0.45, 0.3], "rgb": 2.2, "hold": 0.3},
        {"type": "sparks", "count": int(10 * k), "speed": [3.0, 9.0 * k], "life": [0.12, 0.32], "width": 0.022, "length": 0.2,
         "color": [1.0, 0.42, 0.15], "rgb": 5.0, "spread": 180, "gravity": 9.8},
        {"type": "glow", "count": int(5 * k), "size": 0.06, "life": [0.3, 0.6], "speed": [1.0, 3.0], "gravity": 9.8, "world": True,
         "color": [1.0, 0.3, 0.08], "rgb": 4.0, "spread": 180, "hold": 0.5},
        {"type": "light", "color": [1.0, 0.2, 0.08], "radius": 1.0 * k, "mult": 0.6, "life": 0.07},
    ]


def muzzle_layers(fam):
    k = 1.0 if fam == "light" else 2.0
    return [
        {"type": "glow", "size": [0.32 * k, 0.12 * k], "life": 0.06, "color": [1.0, 0.16, 0.07], "rgb": 3.5, "hold": 0.3},
        {"type": "glow", "size": [0.14 * k, 0.07 * k], "life": 0.04, "color": [1.0, 0.4, 0.25], "rgb": 2.5, "hold": 0.3},
        {"type": "light", "color": [1.0, 0.18, 0.08], "radius": 1.2 * k, "mult": 0.8, "life": 0.05},
    ]


def flame_jet_layers(interval=0.2):
    """The flamer's fire (Pyro Trooper, Hulk Scorcher) as a muzzle burst per shot: fire particles out along the barrel,
    fast then slowing (~8-10 m reach, HD2's flamer), growing and cooling, plus thinner dark smoke over them and the
    muzzle's own light. `interval` = the shot interval: each burst lasts a little longer so bursts overlap."""
    emit = round(interval + 0.06, 3)
    fire = [[0, [1.0, 0.92, 0.65, 0.95]], [0.2, [1.0, 0.6, 0.18, 0.9]], [0.55, [0.95, 0.25, 0.05, 0.6]], [1, [0.25, 0.06, 0.02, 0.0]]]
    smoke = [[0, [0.2, 0.18, 0.17, 0.0]], [0.3, [0.22, 0.2, 0.19, 0.45]], [1, [0.25, 0.24, 0.23, 0.0]]]
    return [
        {"type": "jet", "emit": emit, "interval": 1 / 60, "per": 2, "life": [0.35, 0.55], "speed": [22.0, 4.0], "size": [0.15, 1.5],
         "spread": 5, "gravity": -2.5, "rgb": 3.0, "ramp": fire, "near": [0.3, 2.0]},
        {"type": "jet", "emit": emit, "interval": 1 / 30, "life": [0.7, 1.1], "speed": [16.0, 1.5], "size": [0.4, 2.6],
         "spread": 8, "gravity": -3.0, "rgb": 1.0, "blend": "normal", "ramp": smoke, "near": [0.3, 2.0]},
        {"type": "light", "color": [1.0, 0.45, 0.12], "radius": 4.0, "mult": 1.2, "life": emit},   # 6 x 2.5 blew the flamers' bodies out
    ]


def flame_layers():
    """Flamer bullet (3 per HD2 shot = 15 / s, 20 m/s slowing to ~2 m/s over its 0.6 s): soft fireballs riding it that grow
    and cool over its flight (yellow-white core -> orange body -> red -> dark smoke), so the overlapping bullets billow
    like HD2's flamer. (World-space particle jets did not render in game; flat QuadLine tongues read as shards.)"""
    return [
        {"type": "glow", "size": 0.3, "grow": [[0, 0.25], [0.25, 0.8], [0.6, 1.0]], "rgb": 1.8, "spin": 200, "near": [0.3, 2.0], "tex": "fire",
         "ramp": [[0, [1.0, 0.86, 0.55, 0.95]], [0.15, [1.0, 0.6, 0.2, 0.9]], [0.4, [1.0, 0.32, 0.07, 0.6]], [0.6, [0.8, 0.15, 0.04, 0.0]]]},
        {"type": "glow", "size": 0.5, "grow": [[0, 0.45], [0.3, 1.4], [0.6, 2.1]], "rgb": 1.4, "spin": 140, "near": [0.3, 2.0], "tex": "fire",
         "ramp": [[0, [1.0, 0.55, 0.16, 0.65]], [0.3, [0.95, 0.26, 0.06, 0.5]], [0.6, [0.4, 0.08, 0.03, 0.0]]]},
        {"type": "glow", "size": 0.6, "grow": [[0, 0.5], [0.6, 2.8]], "rgb": 1.0, "spin": 60, "blend": "normal", "bloom": False, "near": [0.3, 2.0], "tex": "smoke",
         "ramp": [[0, [0.2, 0.18, 0.17, 0.0]], [0.3, [0.22, 0.2, 0.19, 0.3]], [0.6, [0.26, 0.25, 0.24, 0.0]]]},
        {"type": "light", "color": [1.0, 0.42, 0.12], "radius": 2.5, "mult": 0.5},
    ]


def flame_hit_layers():
    return [
        {"type": "glow", "count": 4, "size": [0.4, 1.0], "life": [0.2, 0.4], "speed": [0.5, 1.5], "gravity": -2.0, "world": True,
         "color": [1.0, 0.45, 0.12], "rgb": 3.0, "spread": 180, "hold": 0.3},
        {"type": "light", "color": [1.0, 0.4, 0.1], "radius": 3.0, "mult": 2.5, "life": 0.25},
    ]


# HE grenade (conscript_grenade_he, ExplosionInfo 329: ParticleEffectPath 14d9885739b3a77f): its colours are the bots'
# red-tinted fire - (0.8, 0, 0), (1, 0.095, 0.076), (1, 0.32, 0.2) - and warm grey smoke (0.45, 0.377, 0.351)
EXPLOSION_RED, EXPLOSION_ORANGE, EXPLOSION_HOT, SMOKE = [0.8, 0.0, 0.0], [1.0, 0.095, 0.076], [1.0, 0.32, 0.2], [0.45, 0.377, 0.351]


def grenade_layers():
    """The thrown grenade (persistent on its bullet): a small dark body glint + the blinking red fuse light."""
    return [
        {"type": "glow", "size": 0.22, "color": [0.25, 0.22, 0.2], "rgb": 1.0, "alpha": 0.9, "blend": "normal", "bloom": False},
        {"type": "glow", "size": 0.16, "color": [1.0, 0.08, 0.04], "rgb": 7.0, "blink": 0.5},
        {"type": "light", "color": [1.0, 0.1, 0.05], "radius": 2.0, "mult": 2.5, "blink": 0.5},
    ]


def fuse_layers():
    """The grenade lying where it landed until its fuse ends (HD2: blinking faster than in flight)."""
    return [
        {"type": "glow", "size": 0.24, "color": [0.25, 0.22, 0.2], "rgb": 1.0, "alpha": 0.9, "blend": "normal", "bloom": False},
        {"type": "glow", "size": 0.2, "color": [1.0, 0.08, 0.04], "rgb": 8.0, "blink": 0.35},
        {"type": "light", "color": [1.0, 0.1, 0.05], "radius": 2.5, "mult": 3.0, "blink": 0.35},
    ]


def explosion_layers(outer):
    """HE explosion of `outer` metres radius: white-hot flash, red-orange fireball, spark streaks, burning embers,
    warm grey smoke rising, a strong red light (the bots' explosions are red-tinted in HD2's own data)."""
    k = max(0.6, outer / 6.0)
    return [
        {"type": "glow", "size": [1.0 * k, 3.0 * k], "life": 0.12, "color": [1.0, 0.75, 0.5], "rgb": 10.0, "hold": 0.2},
        {"type": "glow", "count": 6, "size": [1.4 * k, 3.6 * k], "life": [0.3, 0.55], "speed": [1.0, 4.0 * k], "gravity": -1.0, "radius": 0.4 * k,
         "color": EXPLOSION_HOT, "rgb": 4.0, "spread": 180, "hold": 0.15, "world": True, "tex": "fire", "spin": 120},
        {"type": "glow", "count": 6, "size": [1.8 * k, 4.2 * k], "life": [0.45, 0.8], "speed": [0.5, 2.5 * k], "gravity": -1.5, "radius": 0.6 * k,
         "color": EXPLOSION_ORANGE, "rgb": 2.6, "spread": 180, "hold": 0.1, "world": True, "tex": "fire", "spin": 90},
        {"type": "sparks", "count": 28, "speed": [8.0, 22.0 * k], "life": [0.25, 0.6], "width": 0.04, "length": 0.5,
         "color": [1.0, 0.45, 0.15], "rgb": 6.0, "spread": 180, "gravity": 9.8},
        {"type": "glow", "count": 14, "size": 0.12, "life": [0.6, 1.4], "speed": [3.0, 9.0], "gravity": 9.8, "world": True,
         "color": EXPLOSION_RED, "rgb": 5.0, "spread": 180, "hold": 0.6},
        {"type": "glow", "count": 8, "size": [1.5 * k, 4.5 * k], "life": [1.6, 2.6], "speed": [0.6, 2.0], "gravity": -0.8, "radius": 0.8 * k,
         "color": SMOKE, "rgb": 1.0, "alpha": 0.7, "spread": 180, "hold": 0.1, "world": True, "blend": "normal", "bloom": False, "fadeIn": True, "delay": 0.05,
         "tex": "smoke", "spin": 40},
        # a rocket salvo is six of these: 14 m x 8 lights stacked flooded the whole field red (in-game 2026-11-07)
        {"type": "light", "color": [1.0, 0.3, 0.1], "radius": round(9.0 * k, 2), "mult": round(1.5 + 1.5 * k, 2), "life": 0.3},
    ]


def flare_rise_layers():
    """The flare going up (conscript_flaregun projectile 333: 40 m/s for 0.5 s): a hot red point with sparks."""
    return [
        {"type": "glow", "size": 0.5, "color": [1.0, 0.1, 0.05], "rgb": 9.0},
        {"type": "trail", "width": 0.14, "duration": 0.06, "color": [1.0, 0.25, 0.12], "rgb": 6.0},
        {"type": "light", "color": [1.0, 0.1, 0.05], "radius": 8.0, "mult": 4.0},
    ]


def flare_hang_layers():
    """The flare burning over the squad while the bot drop is called: a flickering red star, red smoke drifting down
    from it, and a wide red light (HD2's red flare is the "bots incoming" signal)."""
    return [
        {"type": "glow", "size": 1.2, "color": [1.0, 0.08, 0.04], "rgb": 10.0},
        {"type": "glow", "size": 0.45, "color": [1.0, 0.6, 0.45], "rgb": 9.0},
        {"type": "stream", "interval": 0.05, "life": [1.5, 2.5], "size": [0.4, 2.2], "speed": [0.2, 0.6], "gravity": 0.6, "radius": 0.1, "rgb": 2.0,
         "ramp": [[0, [1.0, 0.15, 0.08, 0.6]], [0.3, [0.8, 0.12, 0.08, 0.35]], [1, [0.5, 0.1, 0.08, 0.0]]]},
        {"type": "light", "color": [1.0, 0.08, 0.04], "radius": 30.0, "mult": 5.0},
    ]


def rocket_layers(colours):
    """Rocket Devastator rocket (projectile 250: 45 m/s, thruster colours (255, 78, 22) / (255, 25, 25)): a hot exhaust
    glow, the exhaust flame and a grey smoke ribbon through its real path (Tracers, camera-facing: always along the
    flight), a little light."""
    hot = list(colours[-1]) if colours else [1.0, 0.307, 0.087]
    red = list(colours[0]) if colours else [1.0, 0.098, 0.098]
    return [
        {"type": "glow", "size": 0.45, "color": hot, "rgb": 4.0, "near": NEAR},
        {"type": "trail", "width": 0.14, "duration": 0.05, "color": [1.0, 0.75, 0.4], "rgb": 3.0, "near": NEAR},
        {"type": "trail", "width": 0.3, "duration": 0.09, "color": hot, "rgb": 2.0, "alpha": 0.7, "near": NEAR},
        {"type": "trail", "width": 0.45, "duration": 0.9, "color": [0.42, 0.4, 0.38], "rgb": 1.0, "alpha": 0.45, "blend": "normal",
         "bloom": False, "segments": 64},
        {"type": "light", "color": [1.0, 0.3, 0.1], "radius": 4.0, "mult": 2.0},
    ]


def landing_layers():
    """A dropped bot hitting the ground: a ring of dust thrown out low, a few sparks from the metal feet."""
    return [
        {"type": "glow", "count": 12, "size": [0.5, 2.0], "life": [0.7, 1.3], "speed": [2.0, 5.0], "gravity": -0.2, "radius": 0.3,
         "color": [0.42, 0.38, 0.33], "rgb": 1.0, "alpha": 0.6, "spread": 100, "hold": 0.1, "world": True, "blend": "normal", "bloom": False, "fadeIn": True},
        {"type": "sparks", "count": 8, "speed": [2.0, 6.0], "life": [0.15, 0.35], "width": 0.02, "length": 0.15,
         "color": [1.0, 0.6, 0.3], "rgb": 4.0, "spread": 120, "gravity": 9.8},
    ]


def death_layers(k=1.0):
    """A bot going down: a burst of sparks and a flash from the chassis, then smoke trailing up from it for a few
    seconds (HD2's bots die sparking and smoking; their own death is a ragdoll + these effects)."""
    return [
        {"type": "glow", "size": [0.4 * k, 1.1 * k], "life": 0.12, "color": [1.0, 0.45, 0.15], "rgb": 6.0, "hold": 0.2},
        {"type": "sparks", "count": int(22 * k), "speed": [2.5, 8.0], "life": [0.2, 0.55], "width": 0.025, "length": 0.22,
         "color": [1.0, 0.55, 0.2], "rgb": 5.0, "spread": 180, "gravity": 9.8},
        {"type": "stream", "interval": 0.06, "life": [1.2, 2.0], "size": [0.25 * k, 1.3 * k], "speed": [0.2, 0.6], "gravity": -1.2, "radius": 0.1,
         "rgb": 1.0, "blend": "normal", "ramp": [[0, [0.3, 0.28, 0.27, 0.0]], [0.15, [0.3, 0.28, 0.27, 0.5]], [1, [0.35, 0.33, 0.32, 0.0]]]},
        {"type": "light", "color": [1.0, 0.4, 0.12], "radius": 3.0 * k, "mult": 3.0, "life": 0.2},
    ]


def jet_layers():
    """Jetpack thrust while a Jet Brigade trooper leaps: a hot flame jet leaving a fiery smoke trail, a glow, light."""
    return [
        {"type": "glow", "size": 0.6, "color": [1.0, 0.45, 0.15], "rgb": 7.0, "fade": False},
        {"type": "stream", "interval": round(1 / 50, 4), "life": [0.25, 0.5], "size": [0.3, 1.0], "speed": [0.2, 0.5], "gravity": 1.5,
         "radius": 0.06, "rgb": 3.5, "ramp": [[0, [1.0, 0.85, 0.55, 0.9]], [0.3, [1.0, 0.4, 0.12, 0.7]], [1, [0.3, 0.15, 0.1, 0.0]]]},
        {"type": "light", "color": [1.0, 0.45, 0.15], "radius": 5.0, "mult": 3.5, "life": 1.8},
    ]


def jet_fuse_layers():
    """A dead Jet Brigade trooper's jetpack before it blows (HD2 jumppack ExplosiveComponent: 3 s fuse): sparking,
    blinking red."""
    return [
        {"type": "glow", "size": 0.3, "color": [1.0, 0.1, 0.05], "rgb": 8.0, "blink": 0.3},
        {"type": "stream", "interval": 0.08, "life": [0.6, 1.0], "size": [0.2, 0.8], "speed": [0.2, 0.5], "gravity": -1.0, "radius": 0.08,
         "rgb": 1.0, "blend": "normal", "ramp": [[0, [0.3, 0.28, 0.27, 0.5]], [1, [0.35, 0.33, 0.32, 0.0]]]},
        {"type": "light", "color": [1.0, 0.15, 0.05], "radius": 3.0, "mult": 3.0, "blink": 0.3},
    ]


ROLES = ("bolt", "impact", "muzzle", "grenade", "fuse", "explosion", "flare_rise", "flare_hang", "rocket", "rocket_explosion",
         "landing", "death", "jet", "jet_fuse", "jet_explosion")  # id = base + index


def eye_layers(k=1.0):
    """The Automatons' red eyes (their LUT's emissive row, (0.996, 0, 0)): a steady red glow and a little red light on
    the eye joint for the whole clip."""
    return [
        # 0.2 m x 4 (two copies overlap: a 0.6 s glow every 0.5 s) bloomed into a red blob over the face in game
        {"type": "glow", "size": round(0.12 * k, 3), "color": [1.0, 0.04, 0.02], "rgb": 2.2, "fade": False},
        # no light: in game (2026-11-07) the eye lights stacked over interrupted clips and bathed the metal bodies red
    ]


EYE_BASE = 100  # eye glow jobs: effect index 100 + k (one per distinct clip length)


def plan(dst, fam, grenade=None, flare=False, rocket=None, landing=False, death=None, jet=None, eyes=None, eye_scale=1.0):
    """Effect jobs for one unit: {role: (id, job)}. `grenade` = the explosion's outer radius (None: no grenade)."""
    roles = {}
    if fam == "flame":
        roles.update(bolt=("flame", flame_layers(), True, None), impact=("flame hit", flame_hit_layers(), False, 0.45),
                     muzzle=("flame muzzle", muzzle_layers("light"), False, 0.1))
    elif fam:
        roles.update(bolt=(f"{fam} bolt", None, True, None), impact=(f"{fam} impact", impact_layers(fam), False, 0.6),
                     muzzle=(f"{fam} muzzle flash", muzzle_layers(fam), False, 0.1) if os.environ.get("HD2_FX_TEST") != "explosion"
                     else ("TEST explosion as muzzle", explosion_layers(6.0), False, 2.8))
    if grenade:
        roles.update(grenade=("HE grenade", grenade_layers(), True, None), fuse=("HE grenade fuse", fuse_layers(), True, None),
                     explosion=("HE explosion", explosion_layers(grenade), False, 2.8))
    if jet:
        roles.update(jet=("jetpack thrust", jet_layers(), False, 1.9), jet_fuse=("jetpack fuse", jet_fuse_layers(), True, None),
                     jet_explosion=("jetpack explosion", explosion_layers(jet), False, 2.6))
    if death:
        roles.update(death=("death sparks", death_layers(death), False, 3.0))
    if landing:
        roles.update(landing=("drop landing", landing_layers(), False, 1.4))
    if rocket:
        roles.update(rocket=("rocket", rocket_layers(rocket.get("colours") or []), True, None),
                     rocket_explosion=("rocket explosion", explosion_layers(rocket["radius"]), False, 2.6))
    if flare:
        roles.update(flare_rise=("flare", flare_rise_layers(), True, None), flare_hang=("flare burning", flare_hang_layers(), True, None))
    out = {role: (effect_id(dst, ROLES.index(role)), {"name": f"HELLDIVERS 2 {name}", "layers": layers, "persistent": persistent, "duration": duration})
           for role, (name, layers, persistent, duration) in roles.items()}
    for k, d in enumerate(sorted(eyes or [])):  # "eyes:<seconds>"
        out[f"eyes:{d}"] = (effect_id(dst, EYE_BASE + k), {"name": f"HELLDIVERS 2 eyes {d} s", "layers": eye_layers(eye_scale), "persistent": False, "duration": d})
    return out


# ---------------------------------------------------------------------------------------------- textures / build
def glow_png(path):
    """The soft round glow every billboard uses (gaussian falloff, white: colour comes from the layers)."""
    import numpy as np
    from PIL import Image
    n = 128
    y, x = np.mgrid[0:n, 0:n]
    r = np.hypot(x - (n - 1) / 2, y - (n - 1) / 2) / (n / 2)
    a = np.clip(np.exp(-(r ** 2) * 4.5) * 1.15 - 0.03, 0, 1) * (r < 1)
    img = np.dstack([np.full((n, n), 255), np.full((n, n), 255), np.full((n, n), 255), (a * 255)]).astype(np.uint8)
    Image.fromarray(img, "RGBA").save(path)


def puff_png(path, kind, seed=7):
    """A fire or smoke puff (white RGB, the colour comes from the layers): fractal noise in a soft round mask - fireballs
    and smoke as soft discs read as glowing balls (owner 2026-11-08: "fix the grenade explosions and pyro fire").
    fire: ragged licks, brightness varying with the noise; smoke: billowy, softer."""
    import numpy as np
    from PIL import Image
    n = 128
    rng = np.random.default_rng(seed)
    noise = np.zeros((n, n))
    for octave, amp in ((4, 0.5), (8, 0.27), (16, 0.15), (32, 0.08)):
        g = rng.random((octave, octave))
        noise += amp * np.asarray(Image.fromarray((g * 255).astype(np.uint8)).resize((n, n), Image.BICUBIC), float) / 255
    noise = (noise - noise.min()) / (noise.max() - noise.min())
    y, x = np.mgrid[0:n, 0:n]
    r = np.hypot(x - (n - 1) / 2, y - (n - 1) / 2) / (n / 2)
    if kind == "fire":
        mask = np.clip(1.0 - r ** 1.6, 0, 1)
        a = np.clip(mask * (0.25 + 1.1 * noise) - 0.12 * r, 0, 1) ** 1.2
        lum = np.clip(0.55 + 0.6 * noise * mask, 0, 1)
    else:
        mask = np.clip(1.0 - r ** 2, 0, 1)
        a = np.clip(mask * (0.35 + 0.8 * noise), 0, 1) * 0.9
        lum = np.clip(0.75 + 0.35 * noise, 0, 1)
    c = (lum * 255).astype(np.uint8)
    img = np.dstack([c, c, c, (a * 255).astype(np.uint8)])
    Image.fromarray(img, "RGBA").save(path)


def trail_strip_png(path):
    """The trail ribbon's texture: soft across its width (V: gaussian, a hot core), even along its length (U)."""
    import numpy as np
    from PIL import Image
    w, h = 64, 64
    v = (np.arange(h) - (h - 1) / 2) / (h / 2)
    a = np.clip(np.exp(-(v ** 2) * 5.0) * 1.1 - 0.02, 0, 1)
    img = np.dstack([np.full((h, w), 255), np.full((h, w), 255), np.full((h, w), 255), np.repeat((a * 255)[:, None], w, 1)]).astype(np.uint8)
    Image.fromarray(img, "RGBA").save(path)


def texture_id(name):
    reg = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {
        "comment": "HELLDIVERS 2 effect texture ids (tools/hd2/hd2_fx.py); 5-digit, free block 56000..56999", "next": TEX_FIRST, "ids": {}}
    if name not in reg["ids"]:
        if reg["next"] > TEX_LAST:
            raise ValueError("HD2 effect texture id range exhausted")
        reg["ids"][name] = reg["next"]
        reg["next"] += 1
        REGISTRY.write_text(json.dumps(reg, indent=1) + "\n")
    return reg["ids"][name]


def stage(key, dst, gun, work, runner, grenade=None, flare=False, rocket=None, landing=False, death=None, jet=None, eyes=None, eye_scale=1.0, bolt_style="trail"):
    """Build the unit's effects into <work>/sfx/sfxbnd_<dst>.ffxbnd.dcx; returns {"family", "ids": {role: id},
    "source": facts} or {"family": None} for gunless units."""
    import ror2_fxr
    fam, info = gun_family(gun)
    jobs = plan(dst, fam, grenade, flare, rocket, landing, death, jet, eyes, eye_scale)
    if not jobs:
        return {"family": None}
    fxdir = Path(work) / "fx"
    fxdir.mkdir(parents=True, exist_ok=True)
    tex = texture_id("hd2_glow")
    png = fxdir / "hd2_glow.png"
    glow_png(png)
    trail_tex = texture_id("hd2_trail")
    trail_png = fxdir / "hd2_trail.png"
    trail_strip_png(trail_png)
    fire_tex, smoke_tex = texture_id("hd2_fire"), texture_id("hd2_smoke")
    puff_png(fxdir / "hd2_fire.png", "fire")
    puff_png(fxdir / "hd2_smoke.png", "smoke", seed=11)
    js = []
    for role, (eid, job) in jobs.items():
        if job["layers"] is None:
            job["layers"] = bolt_layers(fam, info.get("colours") or [], info.get("speed") or 250.0, info.get("thruster_length") or 0.025, bolt_style)
            if bolt_style != "trail":
                job["termination"] = "instant"
        elif role == "rocket":
            job["fadeOut"] = 0.5   # the smoke ribbon fades out instead of vanishing at the impact
        elif role == "bolt" and fam == "flame":
            job["termination"] = "instant"   # QuadLine tongues: a fading orphan swings sideways
        js.append({"id": eid, "out": str(fxdir / f"f{eid:09}.fxr"), "texture": tex, "trailTexture": trail_tex,
                   "fireTexture": fire_tex, "smokeTexture": smoke_tex, **job})
    (fxdir / "jobs.json").write_text(json.dumps({"jobs": js}, indent=1))
    r = subprocess.run(["node", str(BUILD_JS), str(fxdir / "jobs.json"), str(fxdir / "fxr_report.json")], cwd=ROOT, capture_output=True, text=True)
    (fxdir / "fxr_build.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"hd2_fxr failed: {(r.stdout + r.stderr)[-1500:]}")
    built = json.loads((fxdir / "fxr_report.json").read_text())
    ok = {e["id"] for e in built["effects"] if e["status"] == "ok"}
    if ok != {j["id"] for j in js}:
        raise RuntimeError(f"hd2_fxr built {sorted(ok)} of {[j['id'] for j in js]}")
    dds = fxdir / f"s{tex:05}_a.dds"
    ror2_fxr.write_bc7(png, dds)
    trail_dds = fxdir / f"s{trail_tex:05}_a.dds"
    ror2_fxr.write_bc7(trail_png, trail_dds)
    puff_dds = {}
    for nm_, id_ in (("hd2_fire", fire_tex), ("hd2_smoke", smoke_tex)):
        puff_dds[id_] = fxdir / f"s{id_:05}_a.dds"
        ror2_fxr.write_bc7(fxdir / f"{nm_}.png", puff_dds[id_])

    def uses(j):
        out = []
        if any(layer["type"] in ("glow", "stream", "jet") and layer.get("tex") not in ("fire", "smoke") for layer in j["layers"]):
            out.append(f"s{tex:05}_a")
        for kind_, id_ in (("fire", fire_tex), ("smoke", smoke_tex)):
            if any(layer.get("tex") == kind_ for layer in j["layers"]):
                out.append(f"s{id_:05}_a")
        if any(layer["type"] == "trail" for layer in j["layers"]):
            out.append(f"s{trail_tex:05}_a")
        return out
    pack = {"textures": [{"dds": str(dds), "name": f"s{tex:05}_a"}, {"dds": str(trail_dds), "name": f"s{trail_tex:05}_a"}] +
                        [{"dds": str(d_), "name": f"s{i_:05}_a"} for i_, d_ in puff_dds.items()],
            "effects": [{"input": j["out"], "id": j["id"], "textures": uses(j)} for j in js]}
    (fxdir / "pack.json").write_text(json.dumps(pack, indent=1))
    binder = Path(work) / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"  # install_package copies it to mod/sfx
    binder.parent.mkdir(parents=True, exist_ok=True)
    runner.nr("fx-pack-dds", TEMPLATE_BINDER, fxdir / "pack.json", binder, fxdir / "pack_report.json", NATIVE_BINDER)
    return {"family": fam, "ids": {role: eid for role, (eid, _) in jobs.items()}, "source": info, "binder": str(binder)}


if __name__ == "__main__":
    key = sys.argv[1]
    cfg = json.loads((ROOT / "data/hd2_roster.json").read_text())["units"][key]
    game = json.loads((OUT / key / "hd2_gameplay.json").read_text())
    gun = next((w for w in game["weapons"] if w.get("kind") in ("projectile", "spray") and "flare" not in w["entity"]), None)
    fam, info = gun_family(gun)
    print(json.dumps({"family": fam, "source": info, "plan": {r: i for r, (i, _) in plan(cfg["dst"], fam).items()}}, indent=1))
