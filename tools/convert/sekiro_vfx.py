"""Original Sekiro visual effects for a roster model (generalized from the Chained Ogre VFX stage).

Every Spawn-One-Shot-FFX (TAE event 96) effect the character's clips use, plus nested effect references, is read
from the user's extracted sfxbnd_commoneffects, converted to the native Nightreign FXR layout with the pinned
game-aware library (sekiro_fx_stage.mjs, binary roundtrip checked), remapped to collision-free IDs, packed with its
original DDS textures (NrTool fx-pack) and attached to the staged anibnd with the original timings/dummies
(NrTool fx-events, which proves every existing attack/reaction event is preserved).
Static effect models are converted on the native effect-model template. Animated models and unclassified actions
are skipped with their dependants. Source activation sounds are routed by sekiro_effect_audio.py.
"""
import json
import os
import re
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOL = Path(os.environ.get("NRTOOL_PATH", str(ROOT / "tools/NrTool/bin/out/NrTool.exe")))
FX = ROOT / "extracted/sekiro/sfx/common/sfxbnd_commoneffects.ffxbnd.dcx.unpacked"
# Character effects also live in Sekiro's map binders (Isshin/Demon of Hatred: m11); searched after commoneffects.
SOURCES = [FX, *sorted((ROOT / "extracted/sekiro/sfx/maps").glob("sfxbnd_m*.ffxbnd.dcx.unpacked"))]


def find(name):
    return next((d / name for d in SOURCES if (d / name).exists()), None)
NATIVE = ROOT / "extracted/build/c5370-20261005-121429-200198/native_vfx"
STAGE_JS = ROOT / "tools/convert/sekiro_fx_stage.mjs"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}
EFFECT_BASE = 865000000  # 860000000 is also used by installed HD2 effects


def texture_id(ordinal, index):
    """Nightreign resolves effect textures only by 5-digit id (native ids end at 89877; 6-digit ids render black):
    roster models get 90100 + 400 * ordinal (the Chained Ogre uses 98000..).
    The first 100 slots stay free: the installed c5370 conversion owns 90000..90051."""
    if index >= 300 or ordinal >= 20:
        raise ValueError("VFX texture id allocation overflow")
    return 90100 + 400 * ordinal + index


def _node(*args):
    return subprocess.run(["node", str(STAGE_JS), *map(str, args)], cwd=ROOT, capture_output=True, text=True)


def _tool(*args):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]}: {(result.stdout + result.stderr)[-1500:]}")
    return result


def stage(chr_id, dst, ordinal, tae, clips, anibnd, template_anibnd, work, sfx_out, extra=(), replace=False,
          replace_ordinal=None, shared_with=(), persistent=()):
    """tae: source tae.json list; clips: converted clip ids; anibnd: staged anibnd (modified in place);
    extra: further source effect ids to convert (e.g. bullet/hit visuals referenced by Bullet rows)."""
    work = Path(work) / "vfx"
    work.mkdir(parents=True, exist_ok=True)
    if chr_id == "c5100":
        # Both ape bodies share Bullet ids in regulation. Their complete source
        # effect set must have identical ids/resources, including standalone spawns.
        import sekiro_params
        roster = json.loads((ROOT / "data/sekiro_roster.json").read_text())["models"]
        ordinal = list(roster).index("c5100")
        shared_with = tuple(set(shared_with) | {"c5100", "c5101"})
        extra = set(extra) | {b[k] for i, b in sekiro_params.table("Bullet").items() if 51000000 <= i < 51010000
                              for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick") if b.get(k, -1) > 0}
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
            skipped[fid] = "not in Sekiro effect binders"
            continue
        result = _node(source, work / f"audit_{fid}.fxr", work / f"audit_{fid}.json")
        if result.returncode:
            skipped[fid] = (result.stderr.strip().splitlines() or ["conversion failed"])[-1][:200]
            continue
        audit = json.loads((work / f"audit_{fid}.json").read_text())
        if audit["resources"]["anibnds"]:
            skipped[fid] = "animated FX resources need separate conversion"
            continue
        absent = [m for m in audit["resources"]["models"] if m > 0 and find(f"s{m:05}.flver") is None]
        if absent:
            skipped[fid] = f"effect models missing: {absent}"
            continue
        audits[fid] = audit
        queue.extend(r for r in audit["references"]["sfx"] if r > 0)
    # Drop effects that (transitively) reference a skipped effect.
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
        (work / "report.json").write_text(json.dumps(report, indent=2))
        return report
    ids = sorted(audits)
    model_src = sorted({m for a in audits.values() for m in a["resources"]["models"] if m > 0})
    model_tex = {}
    for m in model_src:
        info = work / f"model_{m}.json"
        _tool("fx-model-textures", find(f"s{m:05}.flver"), info)
        model_tex[m] = {}
        for mat in json.loads(info.read_text())["materials"]:
            albedo = [t for t in mat["textures"] if re.search("diffuse|albedo", t["param"], re.I)] or mat["textures"][:1]
            for t in albedo:
                hit = re.fullmatch(r"s(\d{5})(?:_([ae]))?", t["stem"], re.I)
                if not hit:
                    raise ValueError(f"effect model {m}: unexpected albedo {t['stem']}")
                model_tex[m][t["stem"]] = (int(hit[1]), "a")
    resources = sorted({(int(t["resource"]), t["type"]) for a in audits.values() for t in a["resources"]["textures"] if int(t["resource"]) > 0}
                       | {tk for ts in model_tex.values() for tk in ts.values()})
    unique = sorted({i for i, _ in resources})
    mapping = {"effects": {str(i): EFFECT_BASE + ordinal * 20000 + n for n, i in enumerate(ids)},
               "textures": {f"{i}:{kind}": texture_id(ordinal, unique.index(i)) for i, kind in resources},
               "models": {str(m): texture_id(ordinal, n) for n, m in enumerate(model_src)}}
    mapping["persistent"] = sorted(persistent)
    if replace:
        mapping["replace_effect_ranges"] = [[base + n * 20000, base + (n + 1) * 20000]
                                            for base in (860000000, EFFECT_BASE)
                                            for n in sorted({ordinal, replace_ordinal if replace_ordinal is not None else ordinal})]
    if len(ids) >= 20000:
        raise ValueError("VFX id allocation overflow")
    (work / "mapping.json").write_text(json.dumps(mapping, indent=2))
    textures = []
    for i, kind in resources:
        preferred = find(f"s{i:05}_{kind}.tpf")
        source = preferred or find(f"s{i:05}.tpf") or (find(f"s{i:05}_e.tpf") if kind == "a" else None)
        if source is None:
            raise FileNotFoundError(f"original texture {i}:{kind}")
        textures.append({"input": str(source), "name": f"s{mapping['textures'][f'{i}:{kind}']:05}_{kind}",
                         "source_id": i, "source_kind": kind, "source_unsuffixed": preferred is None})
    models = []
    template_model = next((NATIVE / "source_binder").rglob("s80201.flver"))
    for m in model_src:
        mid = mapping["models"][str(m)]
        albedo = work / f"model_{m}_albedo.json"
        albedo.write_text(json.dumps({stem: f"s{mapping['textures'][f'{t}:{k}']:05}_{k}"
                                      for stem, (t, k) in model_tex[m].items()}))
        out = work / "models" / f"s{mid:05}.flver"
        _tool("fx-model", find(f"s{m:05}.flver"), template_model, out, mid, albedo, work / f"model_{m}_report.json")
        models.append({"input": str(out), "name": f"s{mid:05}", "source_id": m})
    effects = []
    for i in ids:
        out = work / f"f{mapping['effects'][str(i)]:09}.fxr"
        result = _node(find(f"f{i:09}.fxr"), out, work / f"{i}.json", work / "mapping.json")
        if result.returncode:
            raise RuntimeError(f"effect {i}: {result.stderr[-500:]}")
        used = [m for m in audits[i]["resources"]["models"] if m > 0]
        effects.append({"input": str(out), "id": mapping["effects"][str(i)],
                        "textures": [f"s{mapping['textures'][f'{int(t['resource'])}:{t['type']}']:05}_{t['type']}"
                                     for t in audits[i]["resources"]["textures"] if int(t["resource"]) > 0]
                                    + [f"s{mapping['textures'][f'{t}:{k}']:05}_{k}" for m in used for t, k in model_tex[m].values()],
                        "models": [f"s{mapping['models'][str(m)]:05}" for m in used]})
    collision = [str(NATIVE / "source_binder/sfxbnd_commoneffects.ffxbnd.dcx"),
                 *[str(p) for p in (ROOT / "mod/sfx").glob("*.ffxbnd.dcx")
                   if p.name not in {f"sfxbnd_{d}.ffxbnd.dcx" for d in (dst, *shared_with)}]]
    (work / "pack.json").write_text(json.dumps({"textures": textures, "models": models, "effects": effects, "collision_binders": collision}, indent=2))
    Path(sfx_out).parent.mkdir(parents=True, exist_ok=True)
    for args in (["fx-pack", NATIVE / "template_binder/sfxbnd_c7500.ffxbnd.dcx", work / "pack.json", sfx_out, work / "pack_report.json"],
                 ["fx-events", ROOT / f"extracted/sekiro/{chr_id}/animations/{chr_id}.anibnd.dcx", template_anibnd,
                  work / "mapping.json", anibnd, work / "events_report.json"]):
        result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, env=ENV, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"{args[0]}: {(result.stdout + result.stderr)[-1500:]}")
    report["events"] = json.loads((work / "events_report.json").read_text())
    report["mapping"] = mapping["effects"]
    report["textures"] = len(textures)
    report["models"] = mapping["models"]
    (work / "report.json").write_text(json.dumps(report, indent=2))
    return report
