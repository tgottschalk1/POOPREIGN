"""Read-only DS1 source evidence for the bosses_a roster (Quelaag, Gwyndolin, Pinwheel, Nito).

    tools/.venv/Scripts/python.exe tools/convert/ds1_bosses_a_source.py [--skip-effects] [--only c5320 ...]

Reads the owner's DARK SOULS REMASTERED install (DS1_GAME_DIR overrides) and writes evidence only under
extracted/ds1_expansion/bosses_a/ (gitignored). It never converts, builds, installs or edits catalogs.
Per model: combat rows (NPC/think/behavior/attack/bullet chains/status effects), clip headers with root motion,
TAE dump (NrTool tae-dump, read-only), battle Lua + disassembly, material texture dependencies, critical
eligibility evidence (ThrowParam receivers + TAE parry windows), direct FFX references and FEV sound references.
Per encounter map: decompiled EMEVD and MSB placements/regions of the boss and its actors.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "tools/audio"))
OUT = ROOT / "extracted/ds1_expansion/bosses_a"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"

# Source identities, read from GameParam/MSB (see the report): model -> encounter map and placed entities.
BOSSES = {
    "c5280": {"name": "Chaos Witch Quelaag", "map": "m14_00_00_00"},
    "c5320": {"name": "Dark Sun Gwyndolin", "map": "m15_01_00_00"},
    "c3320": {"name": "Pinwheel", "map": "m13_00_00_00"},
    "c5220": {"name": "Gravelord Nito", "map": "m13_01_00_00"},
}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=True, default=str) + "\n", encoding="utf-8")


def integer(value):
    match = re.match(r"-?\d+", str(value))
    return int(match.group()) if match else None


def status_effect_ids(rows):
    ids = set()
    for row in rows:
        for key, value in row.items():
            low = key.lower()
            if (low.startswith("speffect") or low.startswith("speffectid")) and isinstance(value, (int, float)) and value > 0:
                ids.add(int(value))
    return ids


def combat_rows(game, model, row_dict, collect):
    number = int(model[1:])
    npcs = {i: {"name": r.Name, **row_dict(r)} for i, r in game.Characters.items() if number * 100 <= i < number * 100 + 100}
    think = {i: {"name": r.Name, **row_dict(r)} for i, r in game.AI.items() if number * 100 <= i < number * 100 + 100}
    variations = sorted({int(n["behaviorVariationId"]) for n in npcs.values()})
    behaviors, attacks, missing = {}, {}, []
    for variation in variations:
        for i, r in game.NonPlayerBehaviors.items():
            if 200000000 + variation * 1000 <= i < 200000000 + (variation + 1) * 1000:
                row = row_dict(r)
                behaviors[i] = {"name": r.Name, **row}
                if row["refType"] == 0:
                    try:
                        attacks[row["refId"]] = {"name": game.NonPlayerAttacks[row["refId"]].Name,
                                                 **row_dict(game.NonPlayerAttacks[row["refId"]])}
                    except (KeyError, IndexError):
                        missing.append(row["refId"])
    roots = [b["refId"] for b in behaviors.values() if b["refType"] == 1]
    bullets = collect(roots, lambda i: {"name": game.Bullets[i].Name, **row_dict(game.Bullets[i])},
                      lambda i: {"name": game.NonPlayerAttacks[i].Name, **row_dict(game.NonPlayerAttacks[i])})
    effect_rows = [*npcs.values(), *attacks.values(), *bullets["bullets"].values(), *bullets["attacks"].values()]
    effects = {}
    for effect_id in sorted(status_effect_ids(effect_rows)):
        try:
            effects[effect_id] = {"name": game.SpecialEffects[effect_id].Name, **row_dict(game.SpecialEffects[effect_id])}
        except (KeyError, IndexError):
            effects[effect_id] = None
    # Behaviour rows with refType 2 reference SpEffect rows directly.
    for b in behaviors.values():
        if b["refType"] == 2 and b["refId"] > 0 and b["refId"] not in effects:
            try:
                effects[b["refId"]] = {"name": game.SpecialEffects[b["refId"]].Name, **row_dict(game.SpecialEffects[b["refId"]])}
            except (KeyError, IndexError):
                effects[b["refId"]] = None
    throws = [{"id": i, **row_dict(r)} for i, r in game.Throws.items() if row_dict(r).get("DefChrId") == number]
    return {"npc_variants": npcs, "think_variants": think, "behavior_variations": variations, "behaviors": behaviors,
            "attacks": attacks, "missing_attacks": sorted(set(missing)), "projectile_dependencies": bullets,
            "status_effects": effects, "receiver_throws": throws}


def clip_headers(anibnd):
    from soulstruct.containers import Binder
    from soulstruct.havok.fromsoft.darksouls1r import AnimationHKX
    clips = []
    for entry in Binder.from_path(anibnd).entries:
        name = entry.name.replace("\\", "/").split("/")[-1]
        match = re.fullmatch(r"a(\d\d)_(\d{4})\.hkx", name, re.I)
        if not match:
            continue
        clip = {"id": int(match[1]) * 10000 + int(match[2]), "entry": name, "bytes": len(entry.data),
                "sha256": hashlib.sha256(entry.data).hexdigest()}
        try:
            container = AnimationHKX.from_bytes(entry.data).animation_container
            clip.update(type=type(container.hkx_animation).__name__, duration=float(container.hkx_animation.duration),
                        tracks=int(container.hkx_animation.numberOfTransformTracks))
            try:
                samples = container.get_reference_frame_samples()
                clip["root_motion_delta"] = [round(float(v), 4) for v in samples[-1] - samples[0]]
                # Maximum planar excursion: distinguishes in-place teleports/hops from travelling clips.
                clip["root_motion_max_planar"] = round(max(float((s[0] ** 2 + s[2] ** 2) ** .5) for s in samples), 4)
                clip["root_motion_max_y"] = round(max(float(s[1]) for s in samples), 4)
                clip["root_motion_min_y"] = round(min(float(s[1]) for s in samples), 4)
            except (ValueError, AttributeError, IndexError, TypeError) as error:
                clip["root_motion_note"] = str(error)[:120]
        except Exception as error:  # noqa: BLE001 - evidence only; failures are recorded per clip
            clip["inspection_error"] = f"{type(error).__name__}: {error}"[:200]
        clips.append(clip)
    return sorted(clips, key=lambda c: c["id"])


def critical_evidence(model, tae, throws):
    windows = []
    for animation in tae:
        parries = [e for e in animation["events"] if e["type"] == 0 and integer(e["params"].get("Jump Table ID")) == 5]
        if parries:
            windows.append({"animation": animation["id"], "windows": [[e["start"], e["end"]] for e in parries],
                            "associated_judges": sorted({integer(e["params"]["Behavior Judge ID"])
                                                         for e in animation["events"] if e["type"] == 1})})
    backstab = any(r["throwType"] in (0, 11) for r in throws)
    riposte = any(r["throwType"] in (8, 12) for r in throws)
    parry = bool(windows) and riposte
    mode = "both" if parry and backstab else "parryable" if parry else "backstabbable" if backstab else "neither"
    # Same rule as tools/convert/audit_criticals.py, recorded per receiver type for review.
    return {"source_chr": model, "source_mode": mode, "source_parry_windows": windows, "source_receiver_throws": throws,
            "receiver_throw_types": sorted({r["throwType"] for r in throws}),
            "rule": "tools/convert/audit_criticals.py: backstab = throwType 0/11 receiver, parry = TAE JumpTable5 window AND throwType 8/12 receiver"}


def effect_index(installation):
    from soulstruct.containers import Binder
    effects = {}
    for path in sorted((installation / "sfx").glob("*.ffxbnd.dcx")):
        for entry in Binder.from_path(path).entries:
            name = entry.name.replace("\\", "/").split("/")[-1]
            match = re.fullmatch(r"f(\d+)\.ffx", name, re.I)
            if match:
                effects.setdefault(int(match[1]), []).append({
                    "archive": path.relative_to(installation).as_posix(), "entry": name, "bytes": len(entry.data),
                    "sha256": hashlib.sha256(entry.data).hexdigest(),
                    "version": struct.unpack_from("<H", entry.data, 6)[0] if len(entry.data) >= 8 else None})
    return effects


def effect_references(tae, combat, index):
    timeline = {}
    for animation in tae:
        for event in animation["events"]:
            if event["type"] in (96, 100, 101, 104, 108, 109, 114, 115, 116, 118, 119, 120, 121):
                fx = integer(event["params"].get("FFX ID", "-1"))
                if fx and fx > 0:
                    timeline.setdefault(fx, []).append({"animation": animation["id"], "type": event["type"], "start": event["start"],
                                                        "end": event["end"], "dummy": integer(event["params"].get("Dummy Poly ID", "-1"))})
    bullets = {}
    for bullet_id, bullet in combat["projectile_dependencies"]["bullets"].items():
        for key in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick"):
            if bullet.get(key, -1) > 0:
                bullets.setdefault(int(bullet[key]), []).append({"bullet": int(bullet_id), "field": key})
    wanted = sorted(set(timeline) | set(bullets))
    return {"status": "SOURCE_ONLY_NOT_CONVERTED", "direct_references": wanted,
            "timeline_references": {str(k): v for k, v in sorted(timeline.items())},
            "bullet_references": {str(k): v for k, v in sorted(bullets.items())},
            "resources": {str(i): index.get(i, []) for i in wanted} if index is not None else "not indexed (--skip-effects)",
            "missing": sorted(i for i in wanted if index is not None and i not in index),
            "limitations": "Direct references only. DS1 FFX (version 1) is not readable by the Sekiro/NR FXR adapter; "
                           "nested effects/textures/models are unresolved and nothing was converted."}


def audio_references(installation, model, tae):
    from ds1_fev import parse as read_fev
    names = [f"frpg_{model}", f"fdlc_{model}", "frpg_main", "fdlc_main"]
    banks = {n: read_fev(installation / f"sound/{n}.fev") for n in names if (installation / f"sound/{n}.fev").is_file()}
    resolved, unresolved = [], []
    for animation in tae:
        for event in animation["events"]:
            if event["type"] not in (128, 129):
                continue
            kind, sid = integer(event["params"].get("Sound Type", "-1")), integer(event["params"].get("Sound ID", "-1"))
            prefix = {0: "a", 1: "c", 5: "s", 8: "c"}.get(kind)
            sound = f"{prefix}{sid:09}" if prefix and sid is not None and sid >= 0 else None
            row = {"animation": animation["id"], "at": event["start"], "kind": kind, "id": sid, "event": sound}
            found = next(((b, d["events"][sound]) for b, d in banks.items() if sound and d["events"].get(sound)), None)
            if found:
                row.update(bank=found[0], waves=found[1])
                resolved.append(row)
            else:
                unresolved.append(row)
    return {"status": "SOURCE_ONLY_NOT_INSTALLED", "banks": sorted(banks), "resolved": resolved, "unresolved": unresolved}


def lua_listing(installation, goals, folder):
    from soulstruct.containers import Binder
    from lua50_dis import main as disassemble
    wanted = {f"{g:06}_battle.lua" for g in goals if g > 0}
    found = {}
    for path in sorted((installation / "script").glob("*.luabnd.dcx")):
        for entry in Binder.from_path(path).entries:
            name = entry.name.replace("\\", "/").split("/")[-1]
            if name in wanted:
                found.setdefault(name, []).append((path.name, entry.data))
    report = {}
    for name, copies in sorted(found.items()):
        variants = {hashlib.sha256(d).hexdigest(): (p, d) for p, d in copies}
        report[name] = {"copies": [p for p, _ in copies], "distinct_variants": len(variants)}
        for index, (sha, (archive, data)) in enumerate(sorted(variants.items())):
            target = folder / (name if len(variants) == 1 else f"{Path(archive).stem}_{name}")
            target.write_bytes(data)
            disassemble(str(target), str(target.with_suffix(".txt")))
            report[name].setdefault("files", []).append({"file": target.name, "sha256": sha, "archive": archive})
    report["missing"] = sorted(wanted - set(found))
    return report


def map_evidence(installation, map_name, models, folder):
    from soulstruct.darksouls1r.events import EMEVD
    from soulstruct.darksouls1r.maps import MSB
    evs = folder / f"{map_name}.evs.py"
    evs.write_text(EMEVD.from_path(installation / "event" / f"{map_name}.emevd.dcx").to_evs(), encoding="utf-8")
    msb = MSB.from_path(installation / "map/MapStudio" / f"{map_name}.msb")
    characters = []
    for c in msb.characters:
        model = c.model.name if c.model else None
        if model in models:
            characters.append({"name": c.name, "entity": c.entity_id, "model": model, "npc": c.character_id, "think": c.ai_id,
                               "chara_init": getattr(c, "chara_init_id", None), "talk": getattr(c, "talk_id", None),
                               "position": [round(float(v), 3) for v in c.translate],
                               "rotation_degrees": [round(float(v), 3) for v in c.rotate],
                               "patrol": [getattr(p, "name", None) for p in getattr(c, "patrol_regions", []) if p is not None]})
    regions = [{"name": r.name, "entity": r.entity_id, "type": type(r).__name__,
                "position": [round(float(v), 3) for v in r.translate], "rotation_degrees": [round(float(v), 3) for v in r.rotate]}
               for r in msb.get_regions() if r.entity_id and r.entity_id > 0]
    return {"map": map_name, "evs": evs.name, "characters": characters, "entity_regions": regions}


def main(skip_effects=False, only=None):
    from ds1_combat_export import row_dict
    from ds1_bullet_dependencies import collect
    from ds1_texture_deps import discover
    from soulstruct.darksouls1r.params import GameParamBND
    installation = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
    game = GameParamBND.from_path(installation / "param/GameParam/GameParam.parambnd.dcx")
    index = None if skip_effects else effect_index(installation)
    summary = {"source_installation": str(installation), "purpose": "Static source evidence only; nothing converted/installed.", "models": {}}
    for model, info in BOSSES.items():
        if only and model not in only:
            continue
        folder = OUT / model
        folder.mkdir(parents=True, exist_ok=True)
        combat = combat_rows(game, model, row_dict, collect)
        write(folder / "combat.json", combat)
        anibnd = installation / "chr" / f"{model}.anibnd.dcx"
        clips = clip_headers(anibnd)
        write(folder / "clips.json", clips)
        result = subprocess.run([str(TOOL), "tae-dump", str(anibnd), "DS1", "--json", str(folder / "tae.json")],
                                cwd=ROOT / "tools/smithbox", capture_output=True, text=True, encoding="utf-8", errors="replace")
        (folder / "tae.txt").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"{model}: tae-dump failed {result.returncode}")
        tae = json.loads((folder / "tae.json").read_text(encoding="utf-8-sig"))
        write(folder / "textures.json", discover(installation, model))
        write(folder / "critical_evidence.json", critical_evidence(model, tae, combat["receiver_throws"]))
        write(folder / "effect_resources.json", effect_references(tae, combat, index))
        write(folder / "audio_resources.json", audio_references(installation, model, tae))
        goals = sorted({int(t["battleGoalID"]) for t in combat["think_variants"].values()})
        lua = lua_listing(installation, goals, folder)
        write(folder / "lua_report.json", lua)
        maps = map_evidence(installation, info["map"], {model}, folder)
        write(folder / "map_placements.json", maps)
        summary["models"][model] = {"name": info["name"], "clips": len(clips), "tae_animations": len(tae),
                                    "npc_rows": sorted(combat["npc_variants"]), "think_rows": sorted(combat["think_variants"]),
                                    "behaviors": len(combat["behaviors"]), "attacks": len(combat["attacks"]),
                                    "bullets": len(combat["projectile_dependencies"]["bullets"]),
                                    "battle_goals": goals, "lua_missing": lua["missing"],
                                    "placements": [c["entity"] for c in maps["characters"]]}
        print(f"{model} {info['name']}: {len(clips)} clips, {len(combat['behaviors'])} behaviours, "
              f"{len(combat['projectile_dependencies']['bullets'])} bullets, goals {goals}, placed {summary['models'][model]['placements']}", flush=True)
    write(OUT / "source_summary.json", summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-effects", action="store_true", help="Do not index sfx/*.ffxbnd.dcx (faster)")
    parser.add_argument("--only", nargs="*", choices=sorted(BOSSES))
    args = parser.parse_args()
    main(args.skip_effects, args.only)
