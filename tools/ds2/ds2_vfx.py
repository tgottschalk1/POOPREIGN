"""Original DARK SOULS II visual effects (FFX "DLsE") as native Nightreign effects for one roster model.

Source: Game/sfx/sfx9999.ffxbnd.dcx (+ _Append), every effect read by `NrTool ffx-dlse` into extracted/ds2/fx_dlse
(tools/ds2/dlse.py), textures from sfx9999res.ffxbnd (`NrTool bb-tpf` -> extracted/ds2/fx_tex, DXT1 / DXT5 DDS).
DS2 effects are trees of template calls (Param37 effect ids 2000-2199) whose arguments are particle actions:

    2101  one instance: [0] duration (< 0: until ended), [1] end mode, [2] sound (75), [3] delay, [4] appearance,
          [5] transform (35), [6] node acceleration (1), [7] attached, [8] children (14 list / 79 one / 87 list)
    2032  random spawner: [0] appearance, [1] emitter, [2] movement, [3] transform, [4] node acceleration, [7] count
          range per emission (-1: the multiplier), [8] delay, [9] interval range, [10] count multiplier over time,
          [11] spawn time range (< 0: until ended), [12] attached, [14] max concurrent, [16] forced end, [17] children
    2023  spawner: [0] spawn time (< 0: until ended), [1] forced life, [5] delay, [6] count per emission over time,
          [7] max total (-1 none), [8] interval, [10] max concurrent, [11..15] appearance / emitter / movement /
          transform / node acceleration, [16] attached, [17] children
Appearances (field positions measured over all 1776 DS2 effects; DS1's FFX reference sheets name the shared ones):
    15001 / 70  three-texture billboard: [1..3] textures (shape mask + two scrolling layers), [4] particle life,
                [5] orientation, [6] blend, [19] / [20] width / height over life, [21] (70: [22]) colour over life,
                [25] / [30] / [31] (70: [27] / [32] / [33]) start rotation range / spin deg/s / spin sign range,
                [51] (70: [48]) colour multiplier
    15000 / 71  sprite-sheet billboard: [1] texture, [3] life, [4] orientation, [5] blend, [6] columns, [7] frames,
                [10] / [11] size, [12] colour over life, [16] rotation range, [21] / [22] spin, [39] multiplier
                (15000 in degrees, 71 in radians)
    59          single billboard (life from the 2101 wrapper): [0] texture, [1] / [2] size, [7] blend, [8] colour,
                [21] rotation (radians), [32] multiplier
    11001       point light: [0] colour over time, [2] radius, [10] multiplier (alpha = intensity)
Emitters 28 (point / cone [1]), 45 (point, cone angles [1] / [2]), 29 (square [1]), 30 (circle [1]), 31 (sphere [1]),
32 (box [1..3]); speed = the P82 field (value, random fraction) after the angles. Movement 55 / 84 / 105 = DS3's
ParticleAcceleration family ([0] gravity: positive down, negative up). Transform 35 = StaticNodeTransform
(x, y, z, rotation x, y, z degrees). Times are seconds; sizes metres.
Not converted: model particles (61, 108), tracers (40), distortion (43), radial blur (107); listed in the report.

The translated effect is the engine-neutral effect IR of tools/ror2/unity_fx.py, built into FXR by tools/fx/fxr_build.mjs.
Ids: effects 890000000 + 1000 * (dst - 6400) + n; textures one 5-digit id per DS2 texture for the whole roster
(data/ds2_fx_textures.json, free block 46100..49999).
"""
import json
import math
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import dlse  # noqa: E402
import ds2_fx_extract  # noqa: E402
from ds2_common import OUT, ROOT, read_json, write_json  # noqa: E402

TEXTURES = OUT / "fx_tex"
TEXTURE_DIRS = [TEXTURES, OUT / "fx_tex_5037"]   # sfx9999res + the Ivory King DLC resource binder
REGISTRY = ROOT / "data/ds2_fx_textures.json"
TEX_FIRST, TEX_LAST = 46100, 49999
EFFECT_BASE = 890000000
BUILD_JS = ROOT / "tools/fx/fxr_build.mjs"
# The native FFX binder template and the collision source. The hardcoded build directory below belongs to a workspace
# that no longer exists on this machine, which silently disabled the whole DS2 effect pipeline; it is kept as the
# FIRST candidate so workspaces that still have it keep using exactly the binders they were validated against.
LEGACY_NATIVE_VFX = ROOT / "extracted/build/c5370-20261005-121429-200198/native_vfx"
NATIVE_PARTS = ("template_binder/sfxbnd_c7500.ffxbnd.dcx", "source_binder/sfxbnd_commoneffects.ffxbnd.dcx")


def native_binders():
    """(template binder, native collision binder), from the legacy workspace, any other build's native_vfx, or the
    DS2 cache that tools/ds2/ds2_fx_extract.py fills from the owner's own Nightreign install."""
    for root in [LEGACY_NATIVE_VFX, *sorted((ROOT / "extracted/build").glob("*/native_vfx"))]:
        paths = [root / part for part in NATIVE_PARTS]
        if all(p.exists() for p in paths):
            return paths
    found = ds2_fx_extract.native_binders()
    return [found["template_binder"], found["source_binder"]]


def sources_ready():
    """True when the DS2 effect definitions have been extracted (dlse.load can find anything at all)."""
    return any(d.exists() and any(d.glob("*.xml")) for d in dlse.XML_DIRS)

BILLBOARD3 = {15001: dict(tex=1, life=4, orient=5, blend=6, w=19, h=20, color=21, rot=25, spin=30, spin_sign=31, mult=51, tint=56),
              70: dict(tex=1, life=4, orient=5, blend=6, w=19, h=20, color=22, rot=27, spin=32, spin_sign=33, mult=48, tint=53)}
SHEET = {15000: dict(tex=1, life=3, orient=4, blend=5, cols=6, frames=7, w=10, h=11, color=12, rot=16, spin=21, spin_sign=22, mult=39, deg=True),
         71: dict(tex=1, life=3, orient=4, blend=5, cols=6, frames=7, w=10, h=11, color=12, rot=16, spin=21, spin_sign=22, mult=39, deg=False)}
SINGLE = {59: dict(tex=0, w=1, h=2, blend=7, color=8, rot=21, mult=32)}
EMITTERS = {28: 3, 45: 4, 29: 4, 30: 4, 31: 4, 32: 6}       # action -> index of its speed field
MOVES = (55, 84, 105)
CHILD_LISTS = (14, 79, 87)
UNSUPPORTED = {61: "model particle", 108: "model particle", 40: "tracer", 43: "distortion", 107: "radial blur",
               15002: "unmapped appearance 15002", 27: "point sprite", 66: "lines"}
BLEND = {0: "add", 2: "alpha", 3: "multiply", 4: "add", 5: "alpha", 6: "alpha", 7: "add"}
ORIENT = {1: "billboard", 2: "horizontal", 3: "vertical", 4: "vertical", 6: "billboard"}


# ------------------------------------------------------------------------------------------------ values

def seq_keys(p):
    """[[t, v]] of a sequence-like param (P82 = sequence x random fraction; float3 sequences give x); None if not one."""
    if p is None:
        return None
    if p["t"] == 82:
        return seq_keys(p["p"])
    if "seq" in p:
        out = []
        for k in p["seq"]:
            v = k[1]
            out.append([k[0], v[0] if isinstance(v, list) else v])
        return out or None
    if "f" in p:
        return [[0.0, p["f"]]]
    if "i" in p:
        return [[0.0, float(p["i"])]]
    if "r" in p:
        return [[0.0, sum(p["r"]) / 2]]
    return None


def first(p, default=0.0):
    k = seq_keys(p)
    return k[0][1] if k else default


def peak(p, default=0.0):
    k = seq_keys(p)
    return max(abs(v) for _, v in k) if k else default


def color_keys(p):
    """[[t, rgba]] of a colour sequence / colour / colour range."""
    if p is None:
        return None
    if p["t"] == 21:
        return [[k[0], k[1]] for k in p["seq"]]
    if "seq" in p and p["seq"] and isinstance(p["seq"][0][1], list) and len(p["seq"][0][1]) == 4:
        return [[k[0], k[1]] for k in p["seq"]]
    if "c" in p:
        return [[0.0, p["c"]]]
    if "cc" in p:
        return [[0.0, [(a + b) / 2 for a, b in zip(*p["cc"])]]]
    return None


def tick(p, default=0.0):
    if p is None:
        return default
    if "tick" in p:
        return p["tick"]
    if "ticks" in p:
        return sum(p["ticks"]) / 2
    if "f" in p:
        return p["f"]
    return default


def at(ps, i):
    return ps[i] if i < len(ps) else None


def norm_curve(keys, life):
    """Absolute-time keys -> normalised particle-age keys (0..1); a single key is flat."""
    if not keys:
        return None
    if len(keys) == 1:
        return [[0.0, keys[0][1]], [1.0, keys[0][1]]]
    life = max(life, keys[-1][0], 1e-3)
    return [[round(min(1.0, t / life), 4), v] for t, v in keys]


# ------------------------------------------------------------------------------------------------ appearance

class Effect:
    def __init__(self, tex_ids):
        self.tex_ids = tex_ids        # DS2 texture id -> material file name (filled by the caller)
        self.textures = set()         # DS2 texture ids used
        self.skipped = []
        self.sounds = []              # (sound id, delay) of 75 actions
        self.longest = 0.0

    def material(self, tex, blend, tint=(1, 1, 1, 1), boost=1.0):
        if tex <= 0 or texture_file(tex) is None:
            return None
        self.textures.add(tex)
        return {"name": f"ds2_s{tex:06}", "tex": f"s{tex:06}.dds", "blend": BLEND.get(blend, "alpha"),
                "tint": [round(x, 4) for x in tint], "boost": round(boost, 3)}

    def appearance(self, act, wrapper_life):
        """Appearance action -> (particle fields without emission, particle life) or None."""
        a, ps = act["action"], act["params"]
        if a in BILLBOARD3:
            m = BILLBOARD3[a]
            life = tick(at(ps, m["life"]), -1)
            tex = at(ps, m["tex"]).get("tex", 0)
            tint_p = at(ps, m["tint"])
            tint = tint_p["c"] if tint_p and "c" in tint_p else [1, 1, 1, 1]
            mode = ORIENT.get(at(ps, m["orient"]).get("i", 1), "billboard")
            blend = at(ps, m["blend"]).get("i", 2)
            rot = at(ps, m["rot"])
            rot = rot["r"] if rot and "r" in rot else [0, 0]
            spin = peak(at(ps, m["spin"])) * (0 if (at(ps, m["spin_sign"]) or {}).get("r", [1, 1]) == [-1, 1] else 1)
            radians = False
        elif a in SHEET:
            m = SHEET[a]
            life = tick(at(ps, m["life"]), -1)
            tex = at(ps, m["tex"]).get("tex", 0)
            tint = [1, 1, 1, 1]
            mode = ORIENT.get(at(ps, m["orient"]).get("i", 1), "billboard")
            blend = at(ps, m["blend"]).get("i", 2)
            rot = at(ps, m["rot"])
            rot = rot["r"] if rot and "r" in rot else [0, 0]
            spin = peak(at(ps, m["spin"]))
            radians = not m["deg"]
        elif a in SINGLE:
            m = SINGLE[a]
            life = wrapper_life
            tex = at(ps, m["tex"]).get("tex", 0)
            tint, mode = [1, 1, 1, 1], "billboard"
            blend = at(ps, m["blend"]).get("i", 0)
            rot = at(ps, m["rot"])
            rot = rot["r"] if rot and "r" in rot else [0, 0]
            spin, radians = 0.0, True
        else:
            self.skipped.append(UNSUPPORTED.get(a, f"appearance {a}"))
            return None
        if radians:
            rot, spin = [math.degrees(x) for x in rot], math.degrees(spin)
        mult_keys = color_keys(at(ps, m["mult"])) or [[0, [1, 1, 1, 1]]]
        mult = mult_keys[0][1]
        # DS2 colour multipliers are HDR (rgb up to 10, alpha a separate intensity): the brightest channel x alpha as
        # the material boost, the chroma as the tint
        level = max(mult[:3]) or 1.0
        boost = max(0.25, min(8.0, level * (mult[3] if mult[3] > 0 else 1.0)))
        tint = [tint[i] * mult[i] / level for i in range(3)] + [tint[3]]
        mat = self.material(tex, blend, tint, boost)
        if mat is None:
            self.skipped.append(f"appearance {a}: texture {tex} missing")
            return None
        if life <= 0:
            life = wrapper_life if wrapper_life > 0 else 1.0
        w, h = seq_keys(at(ps, m["w"])) or [[0, 1]], seq_keys(at(ps, m["h"])) or [[0, 1]]
        wmax = max(abs(v) for _, v in w) or 1.0
        hmax = max(abs(v) for _, v in h) or wmax
        colors = color_keys(at(ps, m["color"])) or [[0, [1, 1, 1, 1]]]
        grad = norm_curve(colors, life)
        p = {"lifetime": {"c": round(life, 4)}, "size": {"c": 1.0},
             "size_life": {"k": [[t, round(abs(v), 4)] for t, v in norm_curve(w, life)], "s": 1.0},
             "color": {"c": [1, 1, 1, 1]}, "color_life": {"g": [[t, *[round(x, 4) for x in c]] for t, c in grad]},
             "rotation": {"r": [round(rot[0], 2), round(rot[1], 2)]} if abs(rot[1] - rot[0]) > 0.5 else {"c": round(rot[0], 2)},
             "spin": {"c": round(spin, 2)}, "render": {"mode": mode, "length_scale": 1.0, "velocity_scale": 0.0, "max_size": 1.0, "align": 0},
             "material": mat}
        if abs(hmax / wmax - 1) > 0.05:
            p["size_y"] = {"c": round(hmax / wmax, 4)}
        if a in SHEET:
            cols, frames = max(1, at(ps, m["cols"]).get("i", 1)), max(1, at(ps, m["frames"]).get("i", 1))
            if frames > 1:
                p["sheet"] = {"tiles": [cols, max(1, math.ceil(frames / cols))], "frames": frames, "row": False, "random_row": False,
                              "cycles": 1, "frame": {"k": [[0, 0], [1, 1]], "s": 1.0}, "start": {"c": 0}}
        return p, life

    # -------------------------------------------------------------------------------------------- emission

    def emitter(self, act):
        if act is None or act["action"] not in EMITTERS:
            return {"type": "point", "up": True}, 0.0
        a, ps = act["action"], act["params"]
        speed = abs(first(at(ps, EMITTERS[a])))  # a few rows store it negative; the cone gives the direction
        if a == 28:
            sh = {"type": "cone", "radius": 0.0, "angle": min(180.0, peak(at(ps, 1)))}
        elif a == 45:
            sh = {"type": "cone", "radius": 0.0, "angle": min(180.0, max(peak(at(ps, 1)), peak(at(ps, 2)) / 2))}
        elif a == 29:
            s = peak(at(ps, 1))
            sh = {"type": "box", "box": [s, 0.01, s]}
        elif a == 30:
            sh = {"type": "circle", "radius": peak(at(ps, 1)), "thickness": 1.0}
        elif a == 31:
            sh = {"type": "sphere", "radius": peak(at(ps, 1)), "volume": True}
        else:
            sh = {"type": "box", "box": [peak(at(ps, 1)), peak(at(ps, 2)), peak(at(ps, 3))]}
        sh["up"] = True
        return sh, speed

    def movement(self, act):
        if act is None or act["action"] not in MOVES:
            return 0.0
        return first(at(act["params"], 0))     # m/s^2, positive down (DS3 ParticleAcceleration)

    # -------------------------------------------------------------------------------------------- calls

    def call(self, c, window, name):
        """One template call -> IR node (+ children)."""
        tmpl, ps = c["effect"], c["params"]
        acts = [p for p in ps if p["t"] == 38]
        by = lambda kinds: next((p for p in acts if p["action"] in kinds), None)
        xform = by((35,))
        node = {"name": name, "pos": [0.0, 0.0, 0.0], "euler": [0.0, 0.0, 0.0], "scale": 1.0, "children": []}
        if xform:
            v = [x.get("f", 0.0) for x in xform["params"][:6]]
            node["pos"], node["euler"] = [round(x, 4) for x in v[:3]], [round(x, 3) for x in v[3:6]]
        for snd in (p for p in acts if p["action"] == 75):
            sid = next((x["sound"] for x in snd["params"] if x["t"] == 68), None)
            if sid:
                self.sounds.append(sid)
        light = by((11001,))
        if light:
            lp = light["params"]
            col = (color_keys(at(lp, 0)) or [[0, [1, 1, 1, 1]]])[0][1]
            mult = (color_keys(at(lp, 10)) or [[0, [1, 1, 1, 1]]])[0][1]
            node["light"] = {"color": [round(min(1.0, col[i] * mult[i] / max(mult[:3] or [1])), 4) for i in range(3)] + [1.0],
                             "range": round(max(0.5, peak(at(lp, 2), 3.0)), 3), "intensity": round(max(0.2, min(6.0, max(mult[:3]) * max(0.25, mult[3]))), 3)}
        render = by(tuple(BILLBOARD3) + tuple(SHEET) + tuple(SINGLE) + tuple(UNSUPPORTED))
        # timing per template
        if tmpl == 2101:
            dur, delay, attached = tick(at(ps, 0), -1), tick(at(ps, 3), 0), (at(ps, 7) or {}).get("i", 1)
            spawn = {"kind": "one", "delay": delay}
            wrapper_life = dur if dur > 0 else window
        elif tmpl in (2032, 2034):
            ii = (at(ps, 7) or {}).get("ii", [-1, -1])
            mult = seq_keys(at(ps, 10)) or [[0, 1]]
            count = (sum(ii) / 2) if ii[0] >= 0 else mult[0][1]
            spawn_time = tick(at(ps, 11), -1)
            spawn = {"kind": "rate", "delay": tick(at(ps, 8), 0), "interval": max(1 / 30, tick(at(ps, 9), 1 / 30)),
                     "count": max(1.0, count), "time": spawn_time, "max": max(1, (at(ps, 14) or {}).get("i", 100)), "mult": mult}
            attached = (at(ps, 12) or {}).get("i", 1)
            wrapper_life = window
        elif tmpl == 2023:
            mult = seq_keys(at(ps, 6)) or [[0, 1]]
            spawn = {"kind": "rate", "delay": tick(at(ps, 5), 0), "interval": max(1 / 30, tick(at(ps, 8), 1 / 30)),
                     "count": max(1.0, mult[0][1]), "time": tick(at(ps, 0), -1), "max": max(1, (at(ps, 10) or {}).get("i", 100)),
                     "total": (at(ps, 7) or {}).get("i", -1), "mult": mult}
            attached = (at(ps, 16) or {}).get("i", 1)
            wrapper_life = window
        else:
            spawn = {"kind": "one", "delay": 0.0}
            attached, wrapper_life = 1, window
        if render is not None and (render["action"] in BILLBOARD3 or render["action"] in SHEET or render["action"] in SINGLE):
            got = self.appearance(render, wrapper_life)
            if got:
                p, life = got
                shape, speed = self.emitter(by(tuple(EMITTERS)))
                g = self.movement(by(MOVES))
                p.update({"delay": {"c": round(spawn["delay"], 4)}, "space": "local" if attached else "world", "speed_scale": 1.0,
                          "speed": {"c": round(speed, 4)}, "gravity": {"c": round(g / 9.81, 4)}, "shape": shape, "bursts": [],
                          "rate": {"c": 0.0}, "prewarm": False})
                if spawn["kind"] == "one":
                    p.update(duration=round(life, 4), loop=False, max=1, bursts=[{"t": 0.0, "count": [1, 1], "cycles": 1, "interval": 0.01, "probability": 1.0}])
                    self.longest = max(self.longest, spawn["delay"] + life)
                else:
                    burst = spawn["mult"][0][1] > 1 and spawn["mult"][-1][1] <= 0.5 and len(spawn["mult"]) > 1
                    if burst:   # count falls to 0 over the effect: a burst at the start
                        p.update(duration=round(life, 4), loop=False, max=spawn["max"],
                                 bursts=[{"t": 0.0, "count": [spawn["count"], spawn["count"]], "cycles": 1, "interval": 0.01, "probability": 1.0}])
                        self.longest = max(self.longest, spawn["delay"] + life)
                    else:
                        until = spawn["time"] if spawn["time"] > 0 else window
                        p.update(duration=round(max(0.05, until), 4), loop=spawn["time"] <= 0, max=min(2000, spawn["max"]),
                                 rate={"c": round(spawn["count"] / spawn["interval"], 3)})
                        if spawn.get("total", -1) > 0:
                            p["duration"] = round(min(p["duration"], spawn["total"] * spawn["interval"] / spawn["count"]), 4)
                            p["loop"] = False
                        self.longest = max(self.longest, spawn["delay"] + p["duration"] + life)
                node["particles"] = p
        elif render is not None:
            self.skipped.append(UNSUPPORTED.get(render["action"], f"appearance {render['action']}"))
        for lst in (p for p in acts if p["action"] in CHILD_LISTS):
            for i, ch in enumerate(x for x in lst["params"] if x["t"] == 37 and x["effect"] > 0):
                node["children"].append(self.call(ch, window, f"{name}.{i}"))
        return node


def translate(effect_id, window=1.0):
    """DS2 effect -> (IR effect, Effect info) or (None, reason)."""
    e = dlse.load(effect_id)
    if e is None:
        # Distinguish "the owner's DS2 install does not define this effect" from "nothing was ever extracted", which
        # is what every DS2 build actually hit while reporting the former.
        if not sources_ready():
            raise RuntimeError("the DS2 effect definitions have not been extracted: run "
                               "tools/.venv/Scripts/python.exe tools/ds2/ds2_fx_extract.py")
        return None, "not in the DS2 effect binders"
    fx = Effect({})
    roots = []
    for st in e["states"][:1]:
        for act in st:
            if act["action"] in CHILD_LISTS:
                for i, c in enumerate(x for x in act["params"] if x["t"] == 37 and x["effect"] > 0):
                    roots.append(fx.call(c, window, f"ds2_{effect_id}.{i}"))
    def has_visual(n):
        return bool(n.get("particles") or n.get("light")) or any(has_visual(c) for c in n["children"])
    roots = [r for r in roots if has_visual(r)]
    if not roots:
        return None, "no convertible appearance (" + ", ".join(sorted(set(fx.skipped))) + ")" if fx.skipped else "no appearance"
    ir = {"name": f"ds2_{effect_id}", "duration": round(max(fx.longest, 0.1), 4), "apply_scale": False,
          "nodes": [{"name": f"ds2_{effect_id}", "pos": [0, 0, 0], "euler": [0, 0, 0], "scale": 1.0, "children": roots}]}
    return ir, fx


# ------------------------------------------------------------------------------------------------ ids / packing

def texture_file(tex):
    return next((d / f"s{tex:06}.dds" for d in TEXTURE_DIRS if (d / f"s{tex:06}.dds").exists()), None)


def packable(tex, work):
    """The DS2 DDS as Nightreign takes it: DXT1 / DXT5 as they are, anything else (one DXT3) re-encoded to BC7."""
    src = texture_file(tex)
    if src.read_bytes()[84:88] in (b"DXT1", b"DXT5"):
        return src
    from PIL import Image
    sys.path.insert(0, str(ROOT / "tools/ror2"))
    import ror2_fxr
    png, dds = work / f"s{tex:06}.png", work / f"s{tex:06}_bc7.dds"
    Image.open(src).convert("RGBA").save(png)
    ror2_fxr.write_bc7(png, dds)
    return dds


def texture_ids(tex):
    reg = read_json(REGISTRY) if REGISTRY.exists() else {"comment": "DS2 effect texture ids (tools/ds2/ds2_vfx.py)", "next": TEX_FIRST, "ids": {}}
    for t in sorted(tex):
        if str(t) not in reg["ids"]:
            if reg["next"] > TEX_LAST:
                raise ValueError("DS2 effect texture id range exhausted")
            reg["ids"][str(t)] = reg["next"]
            reg["next"] += 1
    write_json(REGISTRY, reg)
    return {t: reg["ids"][str(t)] for t in tex}


def effect_id(dst, n):
    if n >= 1000:
        raise ValueError("DS2 effect id allocation overflow")
    return EFFECT_BASE + (int(dst[1:]) - 6400) * 1000 + n


def stage(dst, uses, work, sfx_out, runner):
    """uses: [{"source": DS2 effect id, "duration": seconds | None, "persistent": bool}] -> report with
    report["jobs"] = {(source, duration, persistent) as "src:dur:p": native effect id}."""
    work = Path(work) / "vfx"
    work.mkdir(parents=True, exist_ok=True)
    # The prerequisites are rebuilt from the owner's own installs on demand; they used to be assumed to exist.
    sources = ds2_fx_extract.ensure()
    template_binder, native_binder = native_binders()
    jobs, order, skipped, infos = {}, [], {}, {}
    for u in uses:
        key = f"{u['source']}:{u.get('duration')}:{int(bool(u.get('persistent')))}"
        if key in jobs or str(u["source"]) in skipped:
            continue
        ir, info = translate(int(u["source"]), window=float(u.get("duration") or 1.0))
        if ir is None:
            skipped[str(u["source"])] = info
            continue
        jobs[key] = effect_id(dst, len(jobs))
        order.append((key, ir, u))
        infos[key] = info
    # `jobs` is keyed by (source, duration, persistent), so one source effect can produce several native effects.
    # Counting jobs against distinct wanted sources read as "17 of 13 converted"; keep the two numbers separate.
    report = {"wanted": len({u["source"] for u in uses}), "converted_sources": len({k.split(":")[0] for k in jobs}),
              "skipped": skipped, "jobs": {},
              "sources": {"effects": sources["total_effects"], "textures": sources["total_textures"]}}
    if not jobs:
        write_json(work / "report.json", report)
        return report
    used = set().union(*(i.textures for i in infos.values()))
    ids = texture_ids(used)
    names = {f"s{t:06}.dds": ids[t] for t in used}
    jobs_json = {"jobs": [{"id": jobs[k], "ir": ir, "out": str(work / f"f{jobs[k]:09}.fxr"), "scale": 1.0,
                           "duration": u.get("duration"), "persistent": bool(u.get("persistent")), "beam": None,
                           "textures": names, "source": f"ds2 {u['source']}"} for k, ir, u in order]}
    write_json(work / "jobs.json", jobs_json)
    r = subprocess.run(["node", str(BUILD_JS), str(work / "jobs.json"), str(work / "fxr_report.json")], cwd=ROOT, capture_output=True, text=True)
    (work / "fxr_build.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"fxr_build failed: {(r.stdout + r.stderr)[-1500:]}")
    built = read_json(work / "fxr_report.json")
    ok = {e["id"]: e for e in built["effects"] if e["status"] == "ok"}
    by_id = {v: k for k, v in ids.items()}
    textures = [{"dds": str(packable(by_id[t], work)), "name": f"s{t:05}_a"} for t in sorted({t for e in ok.values() for t in e["textures"]})]
    pack = {"textures": textures, "effects": [{"input": str(work / f"f{i:09}.fxr"), "id": i, "textures": [f"s{t:05}_a" for t in e["textures"]]}
                                              for i, e in sorted(ok.items())]}
    write_json(work / "pack.json", pack)
    if not ok:      # every effect translated but none survived fxr_build: there is nothing to pack
        report["empty"] = sorted(jobs)
        report["fxr_build"] = {e["id"]: e.get("status") for e in built["effects"]}
        write_json(work / "report.json", report)
        return report
    runner.nr("fx-pack-dds", template_binder, work / "pack.json", sfx_out, work / "pack_report.json", native_binder)
    report["jobs"] = {k: v for k, v in jobs.items() if v in ok}
    report["empty"] = [k for k, v in jobs.items() if v not in ok]
    report["textures"] = len(textures)
    # The emitted links, so a later pass can check the binder instead of trusting a status string: which FXR each
    # effect came from and which 5-digit native texture ids it references (46100-49999; the engine needs 5 digits).
    report["links"] = {str(i): {"fxr": f"f{i:09}.fxr", "textures": sorted(f"s{t:05}_a" for t in e["textures"])}
                       for i, e in sorted(ok.items())}
    report["pack"] = read_json(work / "pack_report.json") if (work / "pack_report.json").exists() else None
    report["binders"] = {"template": str(Path(template_binder).relative_to(ROOT)),
                         "native": str(Path(native_binder).relative_to(ROOT))}
    report["details"] = {k: {"skipped": sorted(set(infos[k].skipped)), "sounds": infos[k].sounds} for k in jobs}
    write_json(work / "report.json", report)
    return report


if __name__ == "__main__":  # translate one effect for inspection: ds2_vfx.py <effect id> [window]
    ir, info = translate(int(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)
    print(json.dumps(ir, indent=1)[:6000] if ir else info)
    if ir:
        print("skipped:", sorted(set(info.skipped)), "sounds:", info.sounds, "textures:", sorted(info.textures))
