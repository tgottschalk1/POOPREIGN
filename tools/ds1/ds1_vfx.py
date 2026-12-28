"""Original DARK SOULS (Remastered) visual effects (FXR1, 64-bit "wide") as native Nightreign effects for one DS1 model.

Sources (owner's own DSR install, read-only):
    extracted/ds1/fx1/<binder>/f00NNNNN.xml   every sfx/FRPG_SfxBnd_*.ffxbnd.dcx effect, dumped by the local-only
                                              FXR1 reader extracted/tooling/Fxr1Dump (SoulsFormatsNEXT FXR1 sources)
    extracted/ds1/fx_tex/sNNNNN.dds           every effect texture (NrTool bb-tpf over the same binders)
Run `ds1_vfx.py extract` to (re)make both.

DS1's FXR1 is the format DS2's DLsE grew out of: the same effect tree (template calls 2101 / 2023 / 2032 / 2117 whose
arguments are action calls; transform 35; child lists 14 / 79 / 87) and the same action numbers. The positional
template arguments are therefore read by tools/ds2/ds2_vfx.py's Effect.call unchanged; what differs is that DSR's
appearance / emitter / movement actions carry *named* ActionData (Duration, TextureID, Scale1X, Color2A, ...), which
the FX1Effect methods below read instead of DS2's parameter positions.

Field values: ConstFloat = value; FloatSequence = keys over the particle's life (seconds); FieldType25 = a random value
Base * (Min + rand * Max) (RotZ 0.01745 x (0 + rand * 720) = any angle; Scale 5 x (0.75 + rand * 0.5) = 5 +-25%).
Colour = Color1 (constant) x Color2 (over life) x the DSR ColorMod RGBA x ColorModMult (HDR boost).

Converted: cluster billboards (71, sprite sheets), multi-texture billboards (70, shape texture), single billboards
(59), with cone / box / sphere / circle emitters and acceleration / follow / wobble movement. Not converted (listed in
the report): model particles (108 / 61), tracers (40), distortion (43), radial blur (107), point sprites (27).

Ids: effects 850000000 + 1000 * (model number mod 10000) + n; textures one 5-digit id per DS1 texture for the whole
roster (data/ds1_fx_textures.json, block 90000..95999, free in the native binders; NrTool fx-pack-dds refuses any clash with a native name).
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ds2"))
import ds2_vfx  # noqa: E402
from ds2_vfx import BLEND, ORIENT, color_keys, norm_curve, seq_keys  # noqa: E402

FX_DIR = ROOT / "extracted/ds1/fx1"
TEX_DIR = ROOT / "extracted/ds1/fx_tex"
DUMPER = ROOT / "extracted/tooling/Fxr1Dump/bin/Fxr1Dump.exe"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
DSR = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
REGISTRY = ROOT / "data/ds1_fx_textures.json"
TEX_FIRST, TEX_LAST = 90000, 95999
EFFECT_BASE = 850000000
BUILD_JS = ROOT / "tools/fx/fxr_build.mjs"
XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"
DS3_TAE_TEMPLATE = ROOT / "extracted/ds3/src/c5110/files/c5110.anibnd.dcx"   # as tools/ds2/build_ds2_enemy.py


def read_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write_json(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(data, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ sources

def extract():
    """Dump every DSR effect binder (XML) and its textures (DDS) under extracted/ds1."""
    binders = sorted((DSR / "sfx").glob("FRPG_SfxBnd_*.ffxbnd.dcx"))
    if not binders:
        raise FileNotFoundError(f"no DSR effect binders under {DSR / 'sfx'}")
    for b in binders:
        name = b.name[len("FRPG_SfxBnd_"):-len(".ffxbnd.dcx")]
        subprocess.run([str(DUMPER), str(b), str(FX_DIR / name)], check=True, capture_output=True)
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(TOOL), "bb-tpf", str(TEX_DIR), *map(str, binders)], check=True, capture_output=True)
    index.cache_clear() if hasattr(index, "cache_clear") else None


_INDEX = None


def index():
    """effect id -> XML path. The patch binder overrides, then character binders, common effects, map binders."""
    global _INDEX
    if _INDEX is None:
        if not FX_DIR.exists():
            raise RuntimeError("DS1 effects not extracted: run tools/.venv/Scripts/python.exe tools/ds1/ds1_vfx.py extract")
        rank = lambda d: (0 if d.name == "Patch" else 1 if d.name.startswith("c") else 2 if d.name == "CommonEffects" else 3, d.name)
        _INDEX = {}
        for d in sorted((p for p in FX_DIR.iterdir() if p.is_dir()), key=rank):
            for f in d.glob("f*.xml"):
                _INDEX.setdefault(int(f.stem[1:]), f)
    return _INDEX


def _field(el):
    """ActionData field -> value dict (None for Empty)."""
    t = el.get(XSI)
    if t is None:
        if len(el):     # nested data block (DS1RData)
            return {c.tag: _field(c) for c in el}
        txt = (el.text or "").strip()
        try:
            return float(txt) if "." in txt or "e" in txt.lower() else int(txt)
        except ValueError:
            return txt
    if t == "Empty":
        return None
    if t == "ConstFloat":
        return {"f": float(el.get("Value"))}
    if t == "FieldType25":
        return {"b": float(el.get("Base")), "lo": float(el.get("Min")), "hi": float(el.get("Max"))}
    ticks = el.find("Ticks")
    if ticks is not None:
        out = []
        for k in ticks:
            if k.get("Value") is not None:
                out.append([float(k.get("Time")), float(k.get("Value"))])
            elif k.get("X") is not None:
                out.append([float(k.get("Time")), float(k.get("X"))])
        return {"seq": out}
    return {"raw": t}


_SHARED = {}   # IndexedEffectNode Type -> the root's Container1 / Container2 node list of the effect being loaded


def _node(el):
    t = el.get(XSI) or ""
    if t == "IndexedEffectNode":   # a reference to a node the root effect shares (Type 1 / 2 = its Container1 / 2)
        pool = _SHARED.get(int(el.get("Type")), [])
        i = int(el.get("Index"))
        return _node(pool[i]) if i < len(pool) else {"t": -1, "raw": "IndexedEffectNode"}
    if t == "TickNode":
        return {"t": 70, "tick": float(el.get("Tick"))}
    if t == "IntNode":
        return {"t": 1, "i": int(el.get("Value"))}
    if t == "FloatNode":
        return {"t": 7, "f": float(el.get("Value"))}
    if t == "Float2Node":
        return {"t": -2, "ff": [float(el.get("X")), float(el.get("Y"))]}
    if t == "SoundIDNode68":
        return {"t": 68, "sound": int(el.get("SoundID"))}
    box = el.find("Container/FXNodes")
    kids = [_node(c) for c in box] if box is not None else []
    if t == "EffectCallNode":
        return {"t": 37, "effect": int(el.findtext("EffectID")), "params": kids}
    if t == "ActionCallNode":
        data = el.find("Container/ActionData")
        return {"t": 38, "action": int(el.get("ActionType")), "params": kids,
                "data": {c.tag: _field(c) for c in data} if data is not None else None}
    ticks = el.find("Ticks")
    if ticks is not None:
        seq = []
        for k in ticks:
            a = k.attrib
            if "R" in a:
                seq.append([float(a["Time"]), [float(a[c]) for c in "RGBA"]])
            elif "X" in a:
                seq.append([float(a["Time"]), [float(a.get(c, 0)) for c in "XYZ"]])
            else:
                seq.append([float(a["Time"]), float(a["Value"])])
        kind = 20 if t.startswith("Color") else 13 if t.startswith("Float3") else 5 if t.startswith("Int") else 11
        return {"t": kind, "seq": seq}
    return {"t": -1, "raw": t}


_CACHE = {}


def load(effect_id):
    """FXR1 effect -> {"id", "states": [[action]]} in tools/ds2/dlse.py's shape (actions are t38 dicts)."""
    if effect_id in _CACHE:
        return _CACHE[effect_id]
    path = index().get(effect_id)
    if path is None:
        _CACHE[effect_id] = None
        return None
    root = ET.parse(path).getroot()
    creator = root.find("RootFXNode")
    if creator.find("States") is None:   # EffectCreateNode134: level-of-detail variants; the first is the full one
        creator = next(n for n in creator.find("Nodes") if n.find("States") is not None)
    _SHARED.clear()
    for n in (1, 2):
        box = creator.find(f"Container{n}/FXNodes")
        _SHARED[n] = list(box) if box is not None else []
    states = {s.get("XID"): s for s in root.iter("FXState") if s.get("XID")}
    out = []
    for ref in creator.find("States"):
        st = states.get(ref.get("ReferenceXID")) if ref.get("ReferenceXID") else ref
        if st is None:
            continue
        acts = []
        for a in st.find("Actions") if st.find("Actions") is not None else []:
            box = a.find("Container/FXNodes")
            acts.append({"t": 38, "action": int(a.get("ActionType")), "params": [_node(c) for c in box] if box is not None else []})
        out.append(acts)
    e = {"id": effect_id, "states": out}
    _CACHE[effect_id] = e
    return e


# ------------------------------------------------------------------------------------------------ values

def mean(f, default=0.0):
    if f is None:
        return default
    if isinstance(f, (int, float)):
        return float(f)
    if "f" in f:
        return f["f"]
    if "b" in f:
        return f["b"] * (f["lo"] + f["hi"] / 2)
    if f.get("seq"):
        return f["seq"][0][1]
    return default


def span(f):
    """(low, high) of a value."""
    if f is None:
        return 0.0, 0.0
    if "b" in f:
        a, b = f["b"] * f["lo"], f["b"] * (f["lo"] + f["hi"])
        return min(a, b), max(a, b)
    v = mean(f)
    return v, v


def keys(f, default=1.0):
    if f is None:
        return [[0.0, default]]
    if isinstance(f, dict) and f.get("seq"):
        return [list(k) for k in f["seq"]]
    return [[0.0, mean(f, default)]]


def sample(ks, t):
    if t <= ks[0][0]:
        return ks[0][1]
    for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * ((t - t0) / (t1 - t0) if t1 > t0 else 1.0)
    return ks[-1][1]


def colour(d, prefix):
    """[[t, rgba]] of four channel fields <prefix>R/G/B/A."""
    chans = [keys(d.get(prefix + c), 1.0) for c in "RGBA"]
    times = sorted({t for ks in chans for t, _ in ks})
    return [[t, [sample(ks, t) for ks in chans]] for t in times]


def scaled(ks, by):
    return [[t, v * by] for t, v in ks]


# ------------------------------------------------------------------------------------------------ effect

def calls_of(actions):
    """Every effect call (t37, id > 0) under a state's actions, whatever the list action (14 / 79 / 87 / 95 ...)."""
    return [x for a in actions for x in a["params"] if x["t"] == 37 and x["effect"] > 0]


class FX1Effect(ds2_vfx.Effect):
    def __init__(self, tex_ids):
        super().__init__(tex_ids)
        self.stack = []

    def material(self, tex, blend, tint=(1, 1, 1, 1), boost=1.0):
        if tex <= 0 or texture_file(tex) is None:
            return None
        self.textures.add(tex)
        return {"name": f"ds1_s{tex:05}", "tex": f"s{tex:05}.dds", "blend": BLEND.get(blend, "add"),
                "tint": [round(x, 4) for x in tint], "boost": round(boost, 3)}

    def appearance(self, act, wrapper_life):
        a, d = act["action"], act.get("data")
        if not d or a not in (59, 70, 71):
            self.skipped.append(ds2_vfx.UNSUPPORTED.get(a, f"appearance {a}"))
            return None
        if a in (70, 71):
            life = mean(d.get("Duration"), -1) * (mean(d.get("DurationMult"), 1) or 1)
            tex = int(d.get("TextureID1") if a == 70 else d.get("TextureID") or 0)
            w = scaled(keys(d.get("Scale2X"), 1.0), mean(d.get("Scale1X"), 1.0))
            sy = d.get("Scale1Y")
            h = scaled(keys(d.get("Scale2Y"), 1.0), mean(sy if sy is not None else d.get("Scale1X"), 1.0))
            colors = colour(d, "Color2")
            c1 = [mean(d.get("Color1" + c), 1.0) for c in "RGBA"]
            colors = [[t, [v * k for v, k in zip(c, c1)]] for t, c in colors]
        else:
            life = wrapper_life
            tex = int(d.get("TextureID") or 0)
            w, h = keys(d.get("ScaleX"), 1.0), keys(d.get("ScaleY"), 1.0)
            colors = colour(d, "Color")
        if life <= 0:
            life = wrapper_life if wrapper_life > 0 else 1.0
        mode = ORIENT.get(int(d.get("OrientationMode") or 1), "billboard")
        blend = int(d.get("BlendMode") or 0)
        r0, r1 = (math.degrees(x) for x in span(d.get("RotZ")))
        spin = math.degrees(mean(d.get("RotSpeedZ"), 0.0))
        # DSR colour modifier: HDR rgb (up to ~10) x alpha x a multiplier over life -> material tint + boost
        mod = d.get("DS1RData") or {}
        cm = [mean(mod.get("DS1R_ColorMod" + c), 1.0) for c in "RGBA"]
        cm_mult = max(mean(mod.get("DS1R_ColorModMult"), 1.0), 0.0) or 1.0
        level = max(cm[:3]) or 1.0
        boost = max(0.25, min(8.0, level * (cm[3] if cm[3] > 0 else 1.0) * cm_mult))
        tint = [cm[i] / level for i in range(3)] + [1.0]
        mat = self.material(tex, blend, tint, boost)
        if mat is None:
            self.skipped.append(f"appearance {a}: texture {tex} missing")
            return None
        wmax = max(abs(v) for _, v in w) or 1.0
        hmax = max(abs(v) for _, v in h) or wmax
        grad = norm_curve(colors, life)
        p = {"lifetime": {"c": round(life, 4)}, "size": {"c": 1.0},
             "size_life": {"k": [[t, round(abs(v), 4)] for t, v in norm_curve(w, life)], "s": 1.0},
             "color": {"c": [1, 1, 1, 1]}, "color_life": {"g": [[t, *[round(min(1.0, max(0.0, x)), 4) for x in c]] for t, c in grad]},
             "rotation": {"r": [round(r0, 2), round(r1, 2)]} if abs(r1 - r0) > 0.5 else {"c": round(r0, 2)},
             "spin": {"c": round(spin, 2)}, "render": {"mode": mode, "length_scale": 1.0, "velocity_scale": 0.0, "max_size": 1.0, "align": 0},
             "material": mat}
        if abs(hmax / wmax - 1) > 0.05:
            p["size_y"] = {"c": round(hmax / wmax, 4)}
        cols, frames = int(d.get("AnimFrameSliceCountPerRow") or 1), int(d.get("AnimFrameTotalCount") or 1)
        if frames > 1 and cols >= 1:
            tl = keys(d.get("AnimFrameTimeline"), 0.0)
            last = max(1.0, max(v for _, v in tl))
            p["sheet"] = {"tiles": [cols, max(1, math.ceil(frames / cols))], "frames": frames, "row": False, "random_row": False,
                          "cycles": 1, "frame": {"k": [[t, round(min(1.0, v / max(1, frames - 1)), 4)] for t, v in norm_curve(tl, life)] if len(tl) > 1 else [[0, 0], [1, round(min(1.0, last / max(1, frames - 1)), 4)]], "s": 1.0},
                          "start": {"c": 0}}
        return p, life

    def emitter(self, act):
        if act is None or not act.get("data"):
            return {"type": "point", "up": True}, 0.0
        a, d = act["action"], act["data"]
        speed = abs(mean(d.get("EmitterSpeed"), 0.0))
        if a == 28 or a == 45:
            sh = {"type": "cone", "radius": 0.0, "angle": min(180.0, abs(mean(d.get("EmitterDegree"), 0.0)))}
        elif a == 30:
            sh = {"type": "circle", "radius": abs(mean(d.get("EmitterRadius"), 0.0)), "thickness": 1.0}
        elif a == 31:
            sh = {"type": "sphere", "radius": abs(mean(d.get("EmitterRadius"), 0.0)), "volume": True}
        elif a == 32:
            sh = {"type": "box", "box": [abs(mean(d.get("EmitterSize" + c), 0.0)) for c in "XYZ"]}
        elif a == 29:
            s = abs(mean(d.get("EmitterSize"), mean(d.get("EmitterSizeX"), 0.0)))
            sh = {"type": "box", "box": [s, 0.01, s]}
        else:
            sh = {"type": "point"}
        sh["up"] = True
        return sh, speed

    def call(self, c, window, name):
        """DS2's template call, plus FXR1's direct nested calls (2117 -> 2101 / 2023 sit in the arguments themselves,
        not only inside 14 / 79 / 87 child lists)."""
        if not 2000 <= c["effect"] < 2200:   # a call of another whole effect (Nito 17221 -> 17225): inline its roots
            node = {"name": name, "pos": [0.0, 0.0, 0.0], "euler": [0.0, 0.0, 0.0], "scale": 1.0, "children": []}
            if c["effect"] in self.stack or len(self.stack) > 6:
                return node
            e = load(c["effect"])
            if e is None:
                self.skipped.append(f"effect {c['effect']} missing")
                return node
            self.stack.append(c["effect"])
            for i, ch in enumerate(calls_of(e["states"][0] if e["states"] else [])):
                node["children"].append(self.call(ch, window, f"{name}.e{i}"))
            self.stack.pop()
            return node
        node = super().call(c, window, name)
        tracer = next((p for p in c["params"] if p["t"] == 38 and p["action"] == 40 and p.get("data")), None)
        if tracer and "trail" not in node:   # FXR1 tracer (arrow / blade streaks) -> native Tracer ribbon
            d = tracer["data"]
            cm = [mean((d.get("DS1RData") or {}).get("DS1R_ColorMod" + ch), 1.0) for ch in "RGBA"]
            level = max(cm[:3]) or 1.0
            mat = self.material(int(d.get("TextureID") or 0), int(d.get("BlendMode") or 0), [x / level for x in cm[:3]] + [1.0],
                                max(1.0, min(8.0, level * (cm[3] or 1.0))))
            if mat:
                rgba = [mean(d.get("Color" + ch), 1.0) for ch in "RGBA"]
                width = abs(mean(d.get("Scale1Y"), 1.0) * mean(d.get("Scale2Y"), 1.0)) or abs(mean(d.get("Scale1X"), 0.1))
                node["trail"] = {"material": mat, "width": round(max(0.01, width), 4),
                                 "time": round(max(0.05, mean(d.get("TrailMaxTime"), 0.3)), 3),
                                 "color": [[0, *rgba], [1, *rgba[:3], 0.0]]}
                if "tracer" in self.skipped:
                    self.skipped.remove("tracer")
        light = next((p for p in c["params"] if p["t"] == 38 and p["action"] == 24), None)
        if light and "light" not in node:   # FXR1 point light: [0] colour over time (alpha = intensity), [2] radius
            lp = light["params"]
            col = (color_keys(lp[0] if lp else None) or [[0, [1, 1, 1, 1]]])
            peak_a = max(k[1][3] for k in col)
            rgb = col[0][1][:3]
            node["light"] = {"color": [round(min(1.0, x / (max(rgb) or 1)), 4) for x in rgb] + [1.0],
                             "range": round(max(0.5, ds2_vfx.peak(lp[2] if len(lp) > 2 else None, 3.0)), 3),
                             "intensity": round(max(0.2, min(6.0, max(rgb) * max(0.25, peak_a) * 2)), 3)}
        # FXR1 nests calls directly in the arguments (2117 -> 2101) and in further child-list actions (95: 64 slots)
        direct = [x for x in c["params"] if x["t"] == 37 and x["effect"] > 0]
        lists = [x for p in c["params"] if p["t"] == 38 and p["action"] not in ds2_vfx.CHILD_LISTS
                 for x in p["params"] if x["t"] == 37 and x["effect"] > 0]
        for i, ch in enumerate(direct + lists):
            node["children"].append(self.call(ch, window, f"{name}.d{i}"))
        return node

    def movement(self, act):
        if act is None or not act.get("data"):
            return 0.0
        return mean(act["data"].get("Gravity"), 0.0)


def translate(effect_id, window=1.0):
    """DS1 effect -> (IR effect, FX1Effect) or (None, reason)."""
    e = load(effect_id)
    if e is None:
        return None, "not in the DSR effect binders"
    fx = FX1Effect({})
    roots = []
    fx.stack.append(effect_id)
    for st in e["states"][:1]:
        for i, c in enumerate(calls_of(st)):
            roots.append(fx.call(c, window, f"ds1_{effect_id}.{i}"))

    def has_visual(n):
        return bool(n.get("particles") or n.get("light") or n.get("trail")) or any(has_visual(c) for c in n["children"])
    roots = [r for r in roots if has_visual(r)]
    if not roots:
        return None, ("no convertible appearance (" + ", ".join(sorted(set(fx.skipped))) + ")") if fx.skipped else "no appearance"
    ir = {"name": f"ds1_{effect_id}", "duration": round(max(fx.longest, 0.1), 4), "apply_scale": False,
          "nodes": [{"name": f"ds1_{effect_id}", "pos": [0, 0, 0], "euler": [0, 0, 0], "scale": 1.0, "children": roots}]}
    return ir, fx


# ------------------------------------------------------------------------------------------------ ids / packing

def texture_file(tex):
    p = TEX_DIR / f"s{tex:05}.dds"
    return p if p.exists() else None


def texture_ids(tex):
    reg = read_json(REGISTRY) if REGISTRY.exists() else {"comment": "DS1 effect texture ids (tools/ds1/ds1_vfx.py)", "next": TEX_FIRST, "ids": {}}
    for t in sorted(tex):
        if str(t) not in reg["ids"]:
            if reg["next"] > TEX_LAST:
                raise ValueError("DS1 effect texture id range exhausted")
            reg["ids"][str(t)] = reg["next"]
            reg["next"] += 1
    write_json(REGISTRY, reg)
    return {t: reg["ids"][str(t)] for t in tex}


def effect_id(dst, n):
    if n >= 1000:
        raise ValueError("DS1 effect id allocation overflow")
    return EFFECT_BASE + (int(dst[1:]) % 10000) * 1000 + n


def stage(dst, uses, work, sfx_out, nr):
    """uses: [{"source": DS1 effect id, "duration": seconds | None, "persistent": bool}] -> report; report["jobs"] maps
    "source:duration:persistent" -> native effect id. nr(*args) runs NrTool."""
    work = Path(work) / "ds1_vfx"
    work.mkdir(parents=True, exist_ok=True)
    template_binder, native_binder = ds2_vfx.native_binders()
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
    report = {"wanted": len({u["source"] for u in uses}), "converted_sources": len({k.split(":")[0] for k in jobs}),
              "skipped": skipped, "jobs": {}}
    if not jobs:
        write_json(work / "report.json", report)
        return report
    used = set().union(*(i.textures for i in infos.values()))
    ids = texture_ids(used)
    names = {f"s{t:05}.dds": ids[t] for t in used}
    write_json(work / "jobs.json", {"jobs": [{"id": jobs[k], "ir": ir, "out": str(work / f"f{jobs[k]:09}.fxr"), "scale": 1.0,
                                              "duration": u.get("duration"), "persistent": bool(u.get("persistent")), "beam": None,
                                              "textures": names, "source": f"ds1 {u['source']}"} for k, ir, u in order]})
    r = subprocess.run(["node", str(BUILD_JS), str(work / "jobs.json"), str(work / "fxr_report.json")], cwd=ROOT, capture_output=True, text=True)
    (work / "fxr_build.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"fxr_build failed: {(r.stdout + r.stderr)[-1500:]}")
    built = read_json(work / "fxr_report.json")
    ok = {e["id"]: e for e in built["effects"] if e["status"] == "ok"}
    by_id = {v: k for k, v in ids.items()}
    textures = [{"dds": str(texture_file(by_id[t])), "name": f"s{t:05}_a"} for t in sorted({t for e in ok.values() for t in e["textures"]})]
    write_json(work / "pack.json", {"textures": textures, "effects": [{"input": str(work / f"f{i:09}.fxr"), "id": i,
                                                                          "textures": [f"s{t:05}_a" for t in e["textures"]]}
                                                                         for i, e in sorted(ok.items())]})
    if not ok:
        report["empty"] = sorted(jobs)
        write_json(work / "report.json", report)
        return report
    Path(sfx_out).parent.mkdir(parents=True, exist_ok=True)
    nr("fx-pack-dds", template_binder, work / "pack.json", sfx_out, work / "pack_report.json", native_binder)
    report["jobs"] = {k: v for k, v in jobs.items() if v in ok}
    report["empty"] = [k for k, v in jobs.items() if v not in ok]
    report["textures"] = len(textures)
    report["details"] = {k: {"skipped": sorted(set(infos[k].skipped)), "sounds": infos[k].sounds} for k in jobs}
    write_json(work / "report.json", report)
    return report


# ------------------------------------------------------------------------------------------------ build step

FFX_TYPES = {96: "one_shot", 99: "slot", 100: "slot", 108: "span", 109: "span", 101: "one_shot", 116: "span"}


def source_events(src_anibnd, work, nr):
    tae = Path(work) / "source_tae.json"
    if not tae.exists():
        nr("tae-dump", src_anibnd, "DS1", "--json", tae)
    out = []
    for anim in read_json(tae):
        for e in anim["events"]:
            kind = FFX_TYPES.get(e["type"])
            fx = e["params"].get("FFX ID", "0")
            if kind and fx.lstrip("-").isdigit() and int(fx) > 0:
                out.append({"clip": anim["id"], "type": e["type"], "kind": kind, "start": float(e["start"]), "end": float(e["end"]),
                            "fx": int(fx), "dummy": int(e["params"].get("Dummy Poly ID", "-1") or -1)})
    return out


def deaths(animations_json):
    """Death / critical-death clips (DS1 2200-2299, 2511): no resident effect after the body falls."""
    return sorted(a["id"] for a in read_json(animations_json)["animations"] if 2200 <= a["id"] < 2300 or a["id"] == 2511)


def build(config_path, src_anibnd, dst, anibnd, donor_tae, animations_json, work, stage_dir, nr, extra_uses=()):
    """The build_boss.py step: original DS1 effects -> package/sfx/sfxbnd_<dst>.ffxbnd.dcx + TAE events on `anibnd`.

    source_vfx.json: {"resident": [{"fx": id, "dummy": n}], "exclude_effects": [ids], "exclude_animations": [ids],
                      "events": true}
      resident  persistent body / weapon effects (DS1 slot effects started by animation 0); they become looping
                effects spawned for the whole of every animation except exclude_animations (as tae-ffx does)
      events    convert every one-shot (96 / 101) and span (108 / 109 / 116) effect event of the converted clips"""
    cfg = read_json(config_path)
    work = Path(work)
    clips = {a["id"] for a in read_json(animations_json)["animations"]}
    # 15014-15016: DS1's death soul dissipation (the native death mist replaces it); resident effects run all along
    excluded_fx = set(cfg.get("exclude_effects", [15014, 15015, 15016])) | {r["fx"] for r in cfg.get("resident", [])}
    events = []
    if cfg.get("events", True):
        events = [e for e in source_events(src_anibnd, work, nr)
                  if e["clip"] in clips and e["fx"] not in excluded_fx and e["kind"] in ("one_shot", "span")]
    span_of = lambda e: None if e["kind"] == "one_shot" else round(max(0.1, e["end"] - e["start"]), 2)
    uses = [{"source": e["fx"], "duration": span_of(e)} for e in events]
    uses += [{"source": r["fx"], "persistent": True} for r in cfg.get("resident", [])]
    uses += list(extra_uses)   # projectile bullet / hit effects (tools/ds1/install_source_vfx.py)
    if not uses:
        return {"status": "no effects"}
    sfx_out = Path(stage_dir) / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"
    report = stage(dst, uses, work, sfx_out, nr)
    jobs = report["jobs"]
    key = lambda fx, dur=None, p=False: f"{fx}:{dur}:{int(p)}"
    out = {}
    for e in events:
        nid = jobs.get(key(e["fx"], span_of(e)))
        if nid:
            out.setdefault(e["clip"], []).append({"type": 96, "start": e["start"], "end": min(e["end"], e["start"] + 0.1),
                                                  "params": {"FFX ID": str(nid), "Dummy Poly ID": str(e["dummy"]), "Slot ID": "-1",
                                                             "Ignore Dummy Poly Angle": "0", "Follow Dummy Poly": "1",
                                                             "Restrict to Dummy Poly": "0", "Additional Spawn Condition": "0"}})
    vfx = work / "ds1_vfx"
    if out:
        write_json(vfx / "vfx_events.json", [{"id": c, "events": evs} for c, evs in sorted(out.items())])
        nr("tae-synth", DS3_TAE_TEMPLATE, vfx / "vfx_events.json", vfx / "vfx_events_ds3.tae")
        ids = sorted({int(ev["params"]["FFX ID"]) for evs in out.values() for ev in evs})
        write_json(vfx / "vfx_mapping.json", {"effects": {str(i): i for i in ids}, "textures": {}, "models": {}})
        nr("fx-events", vfx / "vfx_events_ds3.tae", donor_tae, vfx / "vfx_mapping.json", anibnd, vfx / "vfx_events_report.json")
    resident = [{"ffx": jobs[key(r["fx"], None, True)], "dummy": r["dummy"]} for r in cfg.get("resident", [])
                if key(r["fx"], None, True) in jobs]
    if resident:
        write_json(vfx / "resident_ffx.json", {"comment": "converted original DS1 persistent effects (tools/ds1/ds1_vfx.py)",
                                               "template_animation": cfg.get("template_animation", 1701),
                                               "template_ffx": cfg.get("template_ffx", 1651),
                                               "template_dummy": cfg.get("template_dummy", 960),
                                               "effects": resident, "exclude_animations": cfg.get("exclude_animations") or deaths(animations_json)})
        nr("tae-ffx", anibnd, cfg.get("resident_template_tae", donor_tae), vfx / "resident_ffx.json", animations_json, vfx / "resident_report.json")
    report.update(tae_events=sum(len(v) for v in out.values()), resident=len(resident),
                  binder=str(sfx_out) if sfx_out.exists() else None,
                  status="ok" if jobs and sfx_out.exists() else "none built")
    write_json(vfx / "report.json", report)
    return report


if __name__ == "__main__":
    if sys.argv[1:2] == ["extract"]:
        extract()
        print("extracted", len(index()), "effects")
    else:  # translate one effect for inspection: ds1_vfx.py <effect id> [window]
        ir, info = translate(int(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)
        print(json.dumps(ir, indent=1)[:5000] if ir else info)
        if ir:
            print("skipped:", sorted(set(info.skipped)), "sounds:", info.sounds, "textures:", sorted(info.textures))
