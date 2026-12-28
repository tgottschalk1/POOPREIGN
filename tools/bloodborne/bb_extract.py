"""Extract everything one roster boss needs from the owner's dump into extracted/bloodborne/src/<chr>/ (read-only on the
source; run bb_identify.py first so the battle goal and map area are known).

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_extract.py <key> [--game-dir DIR] [--roster FILE]

Per source character (main model, variants, phase models):
    files/       verbatim copies of chrbnd / anibnd / _2.tpf / hks / sound banks (+ sha256 in extract_report.json)
    textures/    every texture as a PC DDS (PS4 tiling removed, NrTool bb-tpf) + textures.json
    export/      skeleton.json + clips/<anim id>.json (bb_anim_export.py, lossless spline payloads)
    tae.json     every TAE animation and event, decoded with Smithbox's TAE template (BB; DS3 for the fixture)
Per boss:
    ai/          the battle goal's compiled Lua + disassembly (aicommon or the boss's map-area AI binder)
    effects.json effect ids the TAE and params reference, and the effect container format found in the dump
    sounds.json  sound ids the TAE plays and whether the character's FMOD banks define them
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import bb_anim_export  # noqa: E402
from bb_common import (OUT, PY, ROOT, characters, is_fixture, locate, model, nrtool, read_json, sha256,  # noqa: E402
                       write_json)
from soulstruct.containers import Binder  # noqa: E402

EFFECT_EVENTS = {95, 96, 99, 100, 101, 108, 109, 110, 112, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 10096}
SOUND_EVENTS = {128, 129, 130, 131, 132}


def find(data, rel):
    """Case-insensitive lookup of a dictionary path inside the dump."""
    direct = data / rel
    if direct.exists():
        return direct
    folder = data / Path(rel).parent
    if folder.is_dir():
        for f in folder.iterdir():
            if f.name.lower() == Path(rel).name.lower():
                return f
    return None


def copy_sources(chr_id, data, dst):
    files = dst / "files"
    files.mkdir(parents=True, exist_ok=True)
    rows = {}
    for rel in (f"chr/{chr_id}.chrbnd.dcx", f"chr/{chr_id}.anibnd.dcx", f"chr/{chr_id}_2.tpf.dcx",
                f"action/script/{chr_id}.hks", f"sound/sprj_{chr_id}.fev", f"sound/sprj_{chr_id}.fsb",
                f"sound/sprj_{chr_id}_eng.fsb"):
        src = find(data, rel)
        if src is None:
            continue
        shutil.copyfile(src, files / src.name)
        rows[rel] = {"sha256": sha256(src), "size": src.stat().st_size}
    return rows


def first_param(params, *names):
    for n in names:
        if n in params:
            return params[n]
    return None


def event_value(event, *names):
    for n in names:
        v = event["params"].get(n)
        if v is not None:
            try:
                return int(str(v).split("(")[0].strip())
            except ValueError:
                return None
    return None


def extract_ai(goal, data, area, out):
    """Find '<goal>_battle.lua' in aicommon or the map-area AI binders; copy + disassemble it."""
    if goal is None or goal < 0:
        return {"status": "NO_GOAL"}
    out.mkdir(parents=True, exist_ok=True)
    candidates = [find(data, "script/aicommon.luabnd.dcx")]
    candidates += sorted((data / "script").glob(f"m{area}_*.luabnd.dcx")) if area else []
    candidates += sorted(p for p in (data / "script").glob("m*.luabnd.dcx") if p not in candidates)
    pattern = re.compile(rf"(^|[\\/]){goal:06d}_(battle|logic)\.lua$|(^|[\\/]){goal}_(battle|logic)\.lua$", re.I)
    found = []
    for binder_path in [c for c in candidates if c]:
        for e in Binder.from_path(binder_path).entries:
            if pattern.search(e.name):
                name = re.split(r"[\\/]", e.name)[-1]
                (out / name).write_bytes(e.data)
                dis = out / (Path(name).stem + "_dis.txt")
                result = subprocess.run([PY, ROOT / "tools/convert/lua50_dis.py", out / name, dis], capture_output=True, text=True)
                found.append({"file": name, "binder": binder_path.name, "disassembly": dis.name if result.returncode == 0 else None,
                              "error": result.stderr.strip().splitlines()[-1] if result.returncode else None})
        if any(f["file"].endswith("_battle.lua") for f in found):
            break
    return {"status": "FOUND" if found else "NOT_FOUND", "goal": goal, "files": found}


def effect_format(data):
    """Magic of the effect files in the always-loaded effect binder (FXR = DS3-style, DLsE/FFX = DS1-style)."""
    bnd = find(data, "sfx/frpg_sfxbnd_commoneffects.ffxbnd.dcx")
    if bnd is None:
        return {"status": "NOT_PRESENT"}
    kinds = Counter()
    for e in Binder.from_path(bnd).entries:
        kinds[(Path(e.name).suffix.lower(), e.data[:4].decode("latin1"))] += 1
    return {"status": "READ", "binder": bnd.name, "entries": {f"{ext} {magic!r}": n for (ext, magic), n in kinds.most_common()}}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("--game-dir")
    p.add_argument("--roster")
    a = p.parse_args()
    title, data = locate(a.game_dir)
    fixture = is_fixture(title)
    m = model(a.key, a.roster)
    template = m.get("tae_template", "BB")
    identity_file = OUT / ("fixture/identity.json" if fixture else "identity.json")
    identity = read_json(identity_file)["models"].get(m["key"], {}) if identity_file.exists() else {}
    src_root = OUT / "fixture/src" if fixture else OUT / "src"  # fixture output never mixes with the owner's data
    report = {"key": m["key"], "fixture": fixture, "source": str(data), "identity": identity.get("status", "NOT_RUN"), "characters": {}}
    tae_all = {}
    for c in characters(m):
        if find(data, f"chr/{c}.chrbnd.dcx") is None:
            report["characters"][c] = {"status": "ABSENT"}
            continue
        dst = src_root / c
        info = {"files": copy_sources(c, data, dst)}
        textures = [dst / "files" / n for n in (f"{c}.chrbnd.dcx", f"{c}_2.tpf.dcx") if (dst / "files" / n).exists()]
        try:
            nrtool("bb-tpf", dst / "textures", *textures, log=dst / "bb-tpf.log")
            rows = read_json(dst / "textures/textures.json")
            info["textures"] = {"count": len(rows), "platforms": dict(Counter(r["platform"] for r in rows))}
        except RuntimeError as ex:
            info["textures"] = {"status": "failed", "error": str(ex)}
        anim = bb_anim_export.export(dst / "files" / f"{c}.anibnd.dcx", dst / "export")
        info["animations"] = {"clips": len(anim["clips"]), "ok": sum(r["status"] == "ok" for r in anim["clips"]),
                              "layouts": dict(Counter(r.get("layout") for r in anim["clips"] if r.get("layout"))),
                              "skeleton_bones": anim["skeleton_bones"]}
        nrtool("tae-dump", dst / "files" / f"{c}.anibnd.dcx", template, "--json", dst / "tae.json", log=dst / "tae-dump.log")
        tae = read_json(dst / "tae.json")
        tae_all[c] = tae
        info["tae"] = {"animations": len(tae), "events": sum(len(x["events"]) for x in tae),
                       "unnamed_event_types": sorted({e["type"] for x in tae for e in x["events"] if not e["name"]})}
        report["characters"][c] = info
        print(f"{c}: {info['animations']['ok']}/{info['animations']['clips']} clips, {info['textures'].get('count', 0)} textures, "
              f"{info['tae']['animations']} TAE animations", flush=True)
    area = identity.get("map", "")[1:3] if identity.get("map") else None
    report["ai"] = extract_ai(identity.get("battle_goal"), data, area, src_root / m["source"]["chr"] / "ai")
    effects, sounds = Counter(), Counter()
    for tae in tae_all.values():
        for anim in tae:
            for e in anim["events"]:
                if e["type"] in EFFECT_EVENTS:
                    fx = event_value(e, "FFX ID", "SFX ID", "FFXID", "Effect ID")
                    if fx is not None and fx > 0:
                        effects[fx] += 1
                elif e["type"] in SOUND_EVENTS:
                    sid = event_value(e, "Sound ID")
                    kind = event_value(e, "Sound Type")
                    if sid is not None and sid >= 0:
                        sounds[f"{kind}:{sid}"] += 1
    main_dir = src_root / m["source"]["chr"]
    write_json(main_dir / "effects.json", {"tae_effect_ids": dict(sorted(effects.items())), "container": effect_format(data)})
    write_json(main_dir / "sounds.json", {"tae_sound_ids": dict(sorted(sounds.items()))})
    report["effects"] = {"distinct_tae_effects": len(effects), "container": effect_format(data).get("entries")}
    report["sounds"] = {"distinct_tae_sounds": len(sounds)}
    write_json(main_dir / "extract_report.json", report)
    print(f"AI {report['ai']['status']}; {len(effects)} effect ids, {len(sounds)} sound ids -> {main_dir}")


if __name__ == "__main__":
    main()
