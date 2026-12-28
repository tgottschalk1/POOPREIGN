"""Original DARK SOULS III visual effects for one roster model (DS3 counterpart of tools/convert/sekiro_vfx.py).

Every Spawn-One-Shot-FFX (TAE event 96) effect the converted clips use, plus bullet / resident effects and every
nested effect they reference, is read from the DS3 effect binders (frpg_sfxbnd_*_effect: FXR3 v4), converted to the
native Nightreign layout with the pinned game-aware library (tools/ds3/ds3_fx_stage.mjs, Game.DarkSouls3, binary
round trip checked), remapped to collision-free ids, packed with its original DDS textures (frpg_sfxbnd_*_resource;
NrTool fx-pack) and attached to the staged anibnd with the original timings / dummies (NrTool fx-events, which proves
every existing event is preserved).

Ids: effects 880000000 + 20000 * roster ordinal + n; textures one 5-digit id per (DS3 texture, kind) for the whole
roster, from data/ds3_fx_textures.json in the free block 66062..80009 (tools/ds3/fx_texture_ids.py). Effects with
unclassified actions or animated effect-model (anibnd) resources are skipped with everything that references them, and
listed; static effect models are rebuilt as native ones (NrTool fx-model, ids 52100..53999 via data/ds3_fx_models.json).
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import fx_animation

sys.path.insert(0, str(Path(__file__).parent))
from ds3_common import MIRROR, OUT, ROOT, TOOL, read_json, write_json  # noqa: E402

STAGE_JS = ROOT / "tools/ds3/ds3_fx_stage.mjs"
NATIVE = ROOT / "extracted/build/c5370-20261005-121429-200198/native_vfx"
UNPACKED = OUT / "sfx_unpacked"
REGISTRY = ROOT / "data/ds3_fx_textures.json"
TEX_FIRST, TEX_LAST = 66062, 80009
MODEL_FIRST, MODEL_LAST = 52100, 53999
EFFECT_BASE = 880000000
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}
TOOL = Path(os.environ.get("NRTOOL_PATH", str(TOOL)))
_index = None


def index():
    """{entry file name: path} over every DS3 effect binder (unpacked once into extracted/ds3/sfx_unpacked)."""
    global _index
    if _index is not None:
        return _index
    from soulstruct.containers import Binder
    _index = {}
    # Character effects live in the map / DLC binders; commoneffects last so an area's own copy wins.
    binders = sorted((MIRROR / "sfx").glob("frpg_sfxbnd_*.ffxbnd.dcx"), key=lambda p: ("commoneffects" in p.name, p.name))
    for path in binders:
        folder = UNPACKED / path.name.split(".")[0]
        marker = folder / ".done"
        if not marker.exists():
            folder.mkdir(parents=True, exist_ok=True)
            for e in Binder.from_path(path).entries:
                (folder / re.split(r"[\\/]", e.name)[-1]).write_bytes(e.data)
            marker.write_text("ok")
        for f in folder.iterdir():
            _index.setdefault(f.name.lower(), f)
    return _index


def find(name):
    return index().get(name.lower())


def texture_ids(keys):
    """Stable roster-wide 5-digit ids for DS3 textures ('<id>:<kind>')."""
    reg = read_json(REGISTRY) if REGISTRY.exists() else {"comment": "DS3 effect texture ids (tools/ds3/ds3_vfx.py)", "next": TEX_FIRST, "ids": {}}
    used = set(read_json(OUT / "fx_texture_ids.json")["native"]) | set(read_json(OUT / "fx_texture_ids.json")["mod"])
    for k in keys:
        if k in reg["ids"]:
            continue
        while reg["next"] in used:
            reg["next"] += 1
        if reg["next"] > TEX_LAST:
            raise ValueError("DS3 effect texture id range exhausted")
        reg["ids"][k] = reg["next"]
        reg["next"] += 1
    write_json(REGISTRY, reg)
    return {k: reg["ids"][k] for k in keys}


def model_ids(source_ids):
    """Stable roster-wide 5-digit ids for DS3 effect models (free block 52100..53999: no native / imported texture or
    model uses it)."""
    path = ROOT / "data/ds3_fx_models.json"
    reg = read_json(path) if path.exists() else {"comment": "DS3 effect model ids (tools/ds3/ds3_vfx.py)", "next": MODEL_FIRST, "ids": {}}
    for m in source_ids:
        if str(m) not in reg["ids"]:
            if reg["next"] > MODEL_LAST:
                raise ValueError("DS3 effect model id range exhausted")
            reg["ids"][str(m)] = reg["next"]
            reg["next"] += 1
    write_json(path, reg)
    return {m: reg["ids"][str(m)] for m in source_ids}


def _tool(*args):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]}: {(result.stdout + result.stderr)[-1500:]}")
    return result


def shared_check(textures, binders):
    """A texture name another DS3 binder already ships must hold the same original DDS (one id per DS3 texture)."""
    from soulstruct.containers import Binder
    import hashlib
    wanted = {t["name"].lower(): t for t in textures}
    for path in binders:
        for e in Binder.from_path(path).entries:
            name = re.split(r"[\\/]", e.name)[-1].lower()
            if name.endswith(".tpf") and name[:-4] in wanted:
                ours = Path(wanted[name[:-4]]["input"]).read_bytes()
                from_tpf = lambda raw: hashlib.sha256(raw[raw.find(b"DDS "):]).hexdigest()
                if from_tpf(ours) != from_tpf(e.data):
                    raise ValueError(f"DS3 texture {name} differs between {path.name} and this build")


def _node(*args):
    return subprocess.run(["node", str(STAGE_JS), *map(str, args)], cwd=ROOT, capture_output=True, text=True)


def stage(source_anibnd, dst, ordinal, tae, clips, anibnd, template_anibnd, work, sfx_out, extra=(), persistent=()):
    """source_anibnd: the DS3 anibnd (fx-events reads its TAE); tae: tae.json; clips: converted clip ids;
    anibnd: the staged native anibnd (modified in place); extra: further effect ids (bullets, resident effects)."""
    work = Path(work) / "vfx"
    work.mkdir(parents=True, exist_ok=True)
    wanted = sorted({int(e["params"]["FFX ID"]) for a in tae if a["id"] in clips for e in a["events"]
                     if e["type"] == 96 and str(e["params"].get("FFX ID", "")).lstrip("-").isdigit() and int(e["params"]["FFX ID"]) > 0})
    wanted = sorted(set(wanted) | {int(i) for i in extra if int(i) > 0})
    audits, skipped, queue = {}, {}, list(wanted)
    while queue:
        fid = queue.pop()
        if fid in audits or fid in skipped:
            continue
        source = find(f"f{fid:09}.fxr")
        if source is None:
            skipped[fid] = "not in the DS3 effect binders"
            continue
        result = _node(source, work / f"audit_{fid}.fxr", work / f"audit_{fid}.json")
        if result.returncode:
            skipped[fid] = (result.stderr.strip().splitlines() or ["conversion failed"])[-1][:200]
            continue
        audit = read_json(work / f"audit_{fid}.json")
        if audit["resources"]["anibnds"] and not os.environ.get("NR_DS3_ANIMATED_FX"):
            skipped[fid] = "animated effect-model (anibnd) resources need separate conversion"
            continue
        absent = [m for m in audit["resources"]["models"] if m > 0 and find(f"s{m:05}.flver") is None]
        if absent:
            skipped[fid] = f"effect models {absent} not in the DS3 resource binders"
            continue
        audits[fid] = audit
        queue.extend(r for r in audit["references"]["sfx"] if r > 0)
    changed = True
    while changed:
        changed = False
        for fid, audit in list(audits.items()):
            if any(r > 0 and r not in audits for r in audit["references"]["sfx"]):
                skipped[fid] = "references an unconverted nested effect"
                del audits[fid]
                changed = True
    report = {"wanted": len(wanted), "converted": sorted(audits), "skipped": {str(k): v for k, v in skipped.items()}}
    if not audits:
        write_json(work / "report.json", report)
        return report
    ids = sorted(audits)
    if len(ids) >= 20000:
        raise ValueError("VFX id allocation overflow")
    # Effect models (static FLVER particles: Gael's cloak shreds, Pus of Man growths ...): their albedo textures join the
    # effect textures; each model is rebuilt on a native effect model with its own id (NrTool fx-model).
    model_src = sorted({m for a in audits.values() for m in a["resources"]["models"] if m > 0})
    model_tex, emissive_albedo = {}, set()
    for m in model_src:
        info = work / f"model_{m}.json"
        _tool("fx-model-textures", find(f"s{m:05}.flver"), info)
        # the albedo each material draws with (what NrTool fx-model maps): 's11419' or 's04020_a' -> DS3 texture 4020
        model_tex[m] = {}
        for mat in read_json(info)["materials"]:
            albedo = [t for t in mat["textures"] if re.search("diffuse|albedo", t["param"], re.I)] or mat["textures"][:1]
            for t in albedo:
                # 's11419', 's04020_a', or an emissive map drawn as the colour ('s10048_e', Old Demon King model 4051)
                hit = re.fullmatch(r"s(\d{5})(?:_([ae]))?", t["stem"], re.I)
                if not hit:
                    raise ValueError(f"effect model {m}: unexpected albedo name {t['stem']}")
                model_tex[m][t["stem"]] = (int(hit[1]), "a")   # packed as the albedo either way (native names: _a/_n/_r)
                if (hit[2] or "").lower() == "e":
                    emissive_albedo.add(int(hit[1]))
    resources = sorted({(int(t["resource"]), t["type"]) for a in audits.values() for t in a["resources"]["textures"] if int(t["resource"]) > 0}
                       | {tk for ts in model_tex.values() for tk in ts.values()})
    tex = texture_ids([f"{i}:{kind}" for i, kind in resources])
    models = model_ids(model_src)
    mapping = {"effects": {str(i): EFFECT_BASE + ordinal * 20000 + n for n, i in enumerate(ids)}, "textures": tex,
               "models": {str(m): models[m] for m in model_src}, "persistent": sorted(int(i) for i in persistent)}
    write_json(work / "mapping.json", mapping)
    textures, missing = [], []
    for i, kind in resources:
        preferred = find(f"s{i:05}_{kind}.tpf")
        source = preferred or find(f"s{i:05}.tpf") or (find(f"s{i:05}_e.tpf") if kind == "a" and i in emissive_albedo else None)
        if source is None:
            missing.append(f"{i}:{kind}")
            continue
        textures.append({"input": str(source), "name": f"s{tex[f'{i}:{kind}']:05}_{kind}", "source_id": i, "source_kind": kind,
                         "source_unsuffixed": preferred is None})
    if missing:
        raise FileNotFoundError(f"original DS3 effect textures missing: {missing}")
    packed_models, packed_animations = [], []
    template_model = next((NATIVE / "source_binder").rglob("s80201.flver"))  # native S[A] effect model
    for m in model_src:
        albedo = work / f"model_{m}_albedo.json"
        write_json(albedo, {stem: f"s{tex[f'{t}:{k}']:05}_{k}" for stem, (t, k) in model_tex[m].items()})
        out = work / "models" / f"s{models[m]:05}.flver"
        animated = any(m in a["resources"]["anibnds"] for a in audits.values())
        skeleton = None
        if animated:
            source_animation = find(f"s{m:05}.anibnd")
            if source_animation is None:
                raise FileNotFoundError(f"DS3 animated effect model {m}: missing anibnd")
            template_animation = next((NATIVE / "source_binder").rglob("s82120.anibnd"))
            def referenced_clips(node):
                if isinstance(node, dict):
                    if node.get("anibnd") == m and isinstance(node.get("animation"), int):
                        yield node["animation"]
                    for value in node.values():
                        yield from referenced_clips(value)
                elif isinstance(node, list):
                    for value in node:
                        yield from referenced_clips(value)
            wanted_clips = {clip for audit in audits.values() for clip in referenced_clips(audit["definition"])}
            animation, skeleton = fx_animation.convert(source_animation, template_animation, models[m], work / f"animation_{m}", _tool, wanted_clips)
            packed_animations.append({"input": str(animation), "name": f"s{models[m]:05}"})
        _tool("fx-model", find(f"s{m:05}.flver"), template_model, out, models[m], albedo, work / f"model_{m}_report.json",
              *([skeleton] if skeleton else []))
        packed_models.append({"input": str(out), "name": f"s{models[m]:05}", "source_id": m, "animated": animated})
    effects = []
    for i in ids:
        out = work / f"f{mapping['effects'][str(i)]:09}.fxr"
        result = _node(find(f"f{i:09}.fxr"), out, work / f"{i}.json", work / "mapping.json")
        if result.returncode:
            raise RuntimeError(f"effect {i}: {result.stderr[-500:]}")
        used = [m for m in audits[i]["resources"]["models"] if m > 0]
        effects.append({"input": str(out), "id": mapping["effects"][str(i)],
                        "textures": [f"s{tex[f'{int(t['resource'])}:{t['type']}']:05}_{t['type']}"
                                     for t in audits[i]["resources"]["textures"] if int(t["resource"]) > 0]
                                    + [f"s{tex[f'{t}:{k}']:05}_{k}" for m in used for t, k in model_tex[m].values()],
                        "models": [f"s{models[m]:05}" for m in used]})
    # Other DS3 binders are excluded from the collision check: a DS3 texture keeps one roster-wide id, so the same
    # name in two DS3 binders is the same source texture (verified byte for byte below); effect ids are per ordinal.
    ds3_binders = [p for p in (ROOT / "mod/sfx").glob("sfxbnd_c63[0-9][0-9].ffxbnd.dcx") if p.name != f"sfxbnd_{dst}.ffxbnd.dcx"]
    collision = [str(NATIVE / "source_binder/sfxbnd_commoneffects.ffxbnd.dcx"),
                 *[str(p) for p in (ROOT / "mod/sfx").glob("*.ffxbnd.dcx") if p.name != f"sfxbnd_{dst}.ffxbnd.dcx" and p not in ds3_binders]]
    shared_check(textures, ds3_binders)
    write_json(work / "pack.json", {"textures": textures, "models": packed_models, "anibnds": packed_animations, "effects": effects, "collision_binders": collision})
    Path(sfx_out).parent.mkdir(parents=True, exist_ok=True)
    for args in (["fx-pack", NATIVE / "template_binder/sfxbnd_c7500.ffxbnd.dcx", work / "pack.json", sfx_out, work / "pack_report.json"],
                 ["fx-events", source_anibnd, template_anibnd, work / "mapping.json", anibnd, work / "events_report.json"]):
        result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, env=ENV, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"{args[0]}: {(result.stdout + result.stderr)[-1500:]}")
    report["events"] = read_json(work / "events_report.json")
    report["mapping"] = mapping["effects"]
    report["textures"] = len(textures)
    report["models"] = {str(m): models[m] for m in model_src}
    report["animated_models"] = len(packed_animations)
    write_json(work / "report.json", report)
    return report
