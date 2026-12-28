"""DARK SOULS II effect definitions (FFX "DLsE") read from the XML that `NrTool ffx-dlse` writes.

    effect = load(effect_id)  -> {"id", "pl1": [param], "pl2": [param], "states": [[action]]}
    action = {"t": 38, "action": <action id>, "params": [param]}
    param  = {"t": <Param class number>, ...}

Param classes (SoulsFormats FFXDLSE; the numbers are the same node tags as DS1's FXR1):
    1 int {"i"}            7 float {"f"}            70 tick (seconds) {"tick"}      40 texture {"tex"}
    81 float range {"r": [a, b]}     85 tick range {"ticks": [a, b]}     79 int pair {"ii": [a, b]}
    44 argument reference {"arg": index into the calling effect's argument list}
    37 effect call {"effect": id, "params": [...]}   38 action call {"action": id, "params": [...]}
    68 sound {"sound"}   15 colour {"c": rgba}   83 colour range {"cc": [rgba, rgba]}
    5 / 6 int sequence, 9 / 11 / 12 float sequence {"seq": [[tick, value]]}; 13 float3 sequence {"seq": [[tick, [x, y, z]]]}
    17 / 19 / 20 colour sequence {"seq": [[tick, rgba]]}; 21 colour-range sequence {"seq": [[tick, rgba, rgba]]}
    82 sequence x scalar {"p": param, "f"}
Unknown classes keep their raw attributes / children ({"raw"}).
"""
from functools import lru_cache
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
# the append binder overrides; the DLC binders (/sfx/sfx5035-5037.ffxbnd.dcx in the archives: Sunken / Iron / Ivory
# King effects 8xxx) add their own ids
XML_DIRS = [ROOT / "extracted/ds2/fx_dlse_append", ROOT / "extracted/ds2/fx_dlse",
            *(ROOT / f"extracted/ds2/fx_dlse_{n}" for n in (5035, 5036, 5037))]
XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"


def _rgba(e):
    return [float(e.find(c).text) for c in "RGBA"]


def _seq(e, kind):
    out = []
    holder = next(iter(e), None)
    if holder is None:
        return out
    for k in holder:
        t = float(k.get("Tick", 0))
        if kind == "f":
            out.append([t, float(k.get("Float"))])
        elif kind == "i":
            out.append([t, int(k.get("Int"))])
        elif kind == "f3":
            out.append([t, [float(k.find(f"Float{i}").text) for i in (1, 2, 3)]])
        elif kind == "c":
            out.append([t, _rgba(k.find("Color"))])
        elif kind == "c2":
            out.append([t, _rgba(k.find("Color1")), _rgba(k.find("Color2"))] + ([_rgba(k.find("Color3"))] if k.find("Color3") is not None else []))
    return out


def param(e):
    t = int(e.get(XSI)[5:])
    a = e.attrib
    if t == 1:
        return {"t": t, "i": int(a["Int"])}
    if t == 7:
        return {"t": t, "f": float(a["Float"])}
    if t == 70:
        return {"t": t, "tick": float(a["Tick"])}
    if t == 40:
        return {"t": t, "tex": int(a["TextureID"])}
    if t == 81:
        return {"t": t, "r": [float(a["Float1"]), float(a["Float2"])]}
    if t == 85:
        return {"t": t, "ticks": [float(a["Tick1"]), float(a["Tick2"])]}
    if t == 79:
        return {"t": t, "ii": [int(a["Int1"]), int(a["Int2"])]}
    if t == 44:
        return {"t": t, "arg": int(a["ArgIndex"]), "unk": int(a.get("Unk04", 0))}
    if t == 68:
        return {"t": t, "sound": int(a["SoundID"])}
    if t in (37, 38):
        pl = e.find("ParamList")
        params = [param(p) for p in pl.find("Params")] if pl is not None else []
        return {"t": t, ("effect" if t == 37 else "action"): int(a["EffectID" if t == 37 else "ActionID"]), "params": params}
    if t == 15:
        return {"t": t, "c": _rgba(e.find("Color"))}
    if t == 83:
        return {"t": t, "cc": [_rgba(e.find("Color1")), _rgba(e.find("Color2"))]}
    if t in (5, 6):
        return {"t": t, "seq": _seq(e, "i")}
    if t in (9, 11, 12):
        return {"t": t, "seq": _seq(e, "f")}
    if t == 13:
        return {"t": t, "seq": _seq(e, "f3")}
    if t in (17, 19, 20):
        return {"t": t, "seq": _seq(e, "c")}
    if t == 21:
        return {"t": t, "seq": _seq(e, "c2")}
    if t == 82:
        return {"t": t, "p": param(e.find("Param")), "f": float(e.find("Float").text)}
    return {"t": t, "raw": dict(a), "xml": ET.tostring(e, encoding="unicode")[:2000]}


@lru_cache(maxsize=None)
def load(effect_id):
    for d in XML_DIRS:
        path = d / f"{effect_id}.xml"
        if path.exists():
            break
    else:
        return None
    eff = ET.parse(path).getroot().find("Effect")
    pl = lambda name: [param(p) for p in eff.find(name).find("Params")]
    states = []
    for st in eff.find("StateMap").find("States"):
        states.append([{"t": 38, "action": int(ac.get("ID")), "params": [param(p) for p in ac.find("ParamList").find("Params")]}
                       for ac in st.find("Actions")])
    return {"id": int(eff.get("ID")), "pl1": pl("ParamList1"), "pl2": pl("ParamList2"), "states": states}


def all_ids():
    ids = set()
    for d in XML_DIRS:
        ids |= {int(p.stem) for p in d.glob("*.xml") if p.stem.isdigit()}
    return sorted(ids)


def walk(node):
    """Every param / action node below node (depth first)."""
    if isinstance(node, dict):
        yield node
        for p in node.get("params", []):
            yield from walk(p)
        if "p" in node:
            yield from walk(node["p"])
    elif isinstance(node, list):
        for x in node:
            yield from walk(x)


def effect_refs(effect):
    """Ids of other effect definitions an effect calls (Param37 ids that exist as files and are not the effect itself)."""
    ids = set()
    for st in effect["states"]:
        for n in walk(st):
            if n.get("t") == 37 and n["effect"] > 0:
                ids.add(n["effect"])
    return ids


def effect_sounds(effect_id):
    """Sound ids an effect plays (its 75 actions' Param68; FMOD event s<id:09d>: Demon of Song 1903, Mytha's magic 5010)."""
    e = load(effect_id)
    if e is None:
        return []
    return sorted({n["sound"] for st in e["states"] for n in walk(st) if n.get("t") == 68 and n["sound"] > 0})
