"""Read original DS1 expansion evidence into extracted/ds1_expansion/source.

Inspection only: no conversion, builds, installed assets, processes, or tests.
The Lua reader and NrTool tae-dump only decode source files. Generated original
game data stays under extracted; do not commit it.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/convert"))
from ds1_combat_export import row_dict
from ds1_bullet_dependencies import collect
from ds1_texture_deps import discover
from lua50_dis import main as disassemble
from soulstruct.containers import Binder
from soulstruct.darksouls1r.params import GameParamBND
from soulstruct.havok.fromsoft.darksouls1r import AnimationHKX

MODELS = (5390, 5220, 3320, 4510, 3471, 2930, 2950, 2270, 2280)
if len(sys.argv) > 1:  # inspect_expansion_source.py c5280 c5320 ...: only these models (2026-11-16 roster import)
    MODELS = tuple(int(x.lstrip('cC')) for x in sys.argv[1:])


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def main():
    installation = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
    out = ROOT / "extracted/ds1_expansion/source"
    out.mkdir(parents=True, exist_ok=True)
    game = GameParamBND.from_path(installation / "param/GameParam/GameParam.parambnd.dcx")
    goals = set()
    for model in MODELS:
        chr_id = f"c{model:04}"
        folder = out / chr_id
        folder.mkdir(exist_ok=True)
        npcs = {str(i): {"name": r.Name, **row_dict(r)} for i, r in game.Characters.items() if model * 100 <= i < model * 100 + 100}
        think = {str(i): {"name": r.Name, **row_dict(r)} for i, r in game.AI.items() if model * 100 <= i < model * 100 + 100}
        goals.update(int(r["battleGoalID"]) for r in think.values())
        variation = npcs[str(model * 100)]["behaviorVariationId"]
        behaviors = {str(i): row_dict(r) for i, r in game.NonPlayerBehaviors.items() if 200000000 + variation * 1000 <= i < 200000000 + (variation + 1) * 1000}
        attacks, missing_attacks = {}, []
        for behavior in behaviors.values():
            if behavior["refType"] != 0:
                continue
            attack_id = behavior["refId"]
            try:
                attacks[str(attack_id)] = row_dict(game.NonPlayerAttacks[attack_id])
            except KeyError:
                missing_attacks.append(attack_id)
        bullets = collect([b["refId"] for b in behaviors.values() if b["refType"] == 1], lambda i: row_dict(game.Bullets[i]), lambda i: row_dict(game.NonPlayerAttacks[i]))
        effect_ids = {int(v) for a in [*attacks.values(), *bullets["attacks"].values(), *bullets["bullets"].values()] for k, v in a.items() if k.lower().startswith("speffect") and isinstance(v, (int, float)) and v > 0}
        effects = {}
        for effect_id in effect_ids:
            try:
                effects[str(effect_id)] = row_dict(game.SpecialEffects[effect_id])
            except KeyError:
                pass
        write(folder / "combat.json", {"npc": npcs[str(model * 100)], "npc_variants": npcs, "think_variants": think, "behaviors": behaviors, "attacks": attacks, "missing_attacks": sorted(set(missing_attacks)), "projectile_dependencies": bullets, "status_effects": effects})
        anibnd = installation / "chr" / f"{chr_id}.anibnd.dcx"
        binder = Binder.from_path(anibnd)
        clips = []
        for entry in binder.entries:
            name = entry.name.replace("\\", "/").split("/")[-1]
            match = re.fullmatch(r"a(\d\d)_(\d{4})\.hkx", name, re.I)
            if not match:
                continue
            clip = {"id": int(match[1]) * 10000 + int(match[2]), "entry": name, "sha256": hashlib.sha256(entry.data).hexdigest()}
            try:
                hkx = AnimationHKX.from_bytes(entry.data)
                container = hkx.animation_container
                clip.update(duration=float(container.hkx_animation.duration), tracks=container.hkx_animation.numberOfTransformTracks)
                try:
                    samples = container.get_reference_frame_samples()
                    clip["root_motion_delta"] = [float(v) for v in samples[-1] - samples[0]]
                except (ValueError, AttributeError, IndexError, TypeError) as error:
                    clip["root_motion_note"] = str(error)
            except Exception as error:
                clip["inspection_error"] = str(error)
            clips.append(clip)
        write(folder / "clips.json", sorted(clips, key=lambda c: c["id"]))
        write(folder / "textures.json", discover(installation, chr_id))
        # Read-only source timeline dump; never invoke param-check or converters.
        result = subprocess.run([str(ROOT / "tools/NrTool/bin/out/NrTool.exe"), "tae-dump", str(anibnd), "DS1", "--json", str(folder / "tae.json")], cwd=ROOT / "tools/smithbox", capture_output=True, text=True)
        (folder / "tae.txt").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            write(folder / "tae_inspection_error.json", {"exit": result.returncode})
        print(f"Read {chr_id}: {len(clips)} clips, {len(behaviors)} behavior rows, {len(bullets['bullets'])} source bullets", flush=True)
    for path in sorted((installation / "script").glob("*.luabnd.dcx")):
        for entry in Binder.from_path(path).entries:
            name = entry.name.replace("\\", "/").split("/")[-1]
            if name not in {f"{g:06}_battle.lua" for g in goals}:
                continue
            target = out / name
            if target.exists() and target.read_bytes() != entry.data:
                target = out / f"{path.stem}_{name}"
            target.write_bytes(entry.data)
            disassemble(str(target), str(target.with_suffix(".txt")))
    write(out / "inspection.json", {"source_installation": str(installation), "models": list(MODELS), "purpose": "Static source inspection only; no build, conversion, validation or gameplay testing."})


if __name__ == "__main__":
    main()
