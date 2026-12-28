"""Reproduce a configured DSR boss package from installed games, without cached intermediates.

    tools/.venv/Scripts/python.exe tools/convert/build_boss.py bosses/DarkSouls1/TaurusDemon --stage-only

Stage mode converts one character beneath extracted and emits its row delta.
Combined-roster installations must use build_sekiro_regulation.py; the legacy
vanilla-regulation installer is refused once a combined roster exists.
Source assets stay local. Set DS1_GAME_DIR / NR_GAME_DIR to override installation paths.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from build_params import collect_spec
from ds1_combat_coverage import summarize as combat_coverage
from controller_schema import required_animations, native_reactions
from mission_scope import check_new_import

ROOT = Path(__file__).resolve().parents[2]
STEAM = Path("C:/Program Files (x86)/Steam/steamapps/common")
DSR = Path(os.environ.get("DS1_GAME_DIR", STEAM / "DARK SOULS REMASTERED"))
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def read_config(path):
    # boss.json historically permits whole-line // comments. Other configuration files use strict JSON.
    return json.loads(re.sub(r"^\s*//.*$", "", Path(path).read_text(encoding="utf-8"), flags=re.M))


def local(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f"Output/configuration must stay in the repository: {path}")
    return path


def main(folder, skip_tool_build=False, resume=None, stage_only=False, catalog_path=None):
    os.chdir(ROOT)
    folder = local(folder)
    definition = read_config(folder / "boss.json")
    source, build = definition["source"], definition["import"]
    src, dst, donor = source["chr"], definition["spawn"]["model"], build["donor"]
    behavior_donor = build.get("behavior_donor", donor)
    if not stage_only and "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"],text=True).lower():
        raise RuntimeError("Nightreign is running; character build refused")
    if catalog_path and not stage_only:
        raise ValueError("An isolated source catalog is restricted to staging")
    if not stage_only and any((ROOT / "extracted/sekiro/roster_specs").glob("c*.json")):
        raise ValueError("Combined-roster DS1 builds require --stage-only; install reviewed rows through build_sekiro_regulation.py")
    catalog = read_config(local(catalog_path) if catalog_path else ROOT / "data/enemies.json")
    record = next((e for e in catalog["entries"] if e["id"] == definition["id"]), None)
    check_new_import(ROOT, src, existing=bool(record and record.get("definition")))
    if not record or record.get("identity_review") not in ("reviewed", "reviewed_absent"):
        raise ValueError("Review and register this character's identity before importing")
    if record.get("equivalent_to") or record.get("status") == "DUPLICATE":
        raise ValueError("This character maps to an existing enemy; do not build a duplicate")
    if any(e.get("model") == dst and e.get("origin") == "existing" for e in catalog["entries"]):
        raise ValueError(f"Destination {dst} collides with a shipped character")
    if catalog_path:
        sys.path.insert(0,str(ROOT / "tools/poopreign"))
        from universal_pools import definitions
        owners = [id_ for id_,d in definitions().items() if d.get("spawn",{}).get("model")==dst and id_!=definition["id"] and
                  not (d.get("source_chr")==src or (isinstance(d.get("source"),dict) and d["source"].get("chr")==src))]
        if owners:
            raise ValueError("Isolated destination collides with registered content: " + ", ".join(owners))
    if not all(re.fullmatch(r"c\d{4}", x) for x in (src, dst, donor, behavior_donor)):
        raise ValueError("Character ids must have the form cNNNN")
    if definition["source_game"] != "Dark Souls Remastered":
        raise ValueError("This pipeline currently supports DSR only")
    work = local(resume) if resume else local(ROOT / "extracted/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S-%f}")
    if resume:
        if not work.is_relative_to(ROOT / "extracted/build"):
            raise ValueError("Resume must use a generated build workspace")
        previous = read_config(work / "build_report.json")
        commands = [step['command'] for step in previous['steps'] if step['exit'] == 0]
        verified = any(any(str(a).endswith('verify_nr_anims.py') for a in command) for command in commands)
        matching_donor = any(command[1] == 'clone-chr' and command[2:4] == [donor, dst] for command in commands)
        matching_source = any(command[1] == 'ds1-model' and command[2] == str(DSR / 'chr' / f'{src}.chrbnd.dcx') for command in commands)
        if previous['boss'] != definition['id'] or not verified or not matching_donor or not matching_source:
            raise ValueError("Resume provenance/source/model/verified animations mismatch; use a fresh build")
        for asset in [work/'skeleton.hkx', work/'nr_anims', work/'anims/manifest.json',
                      work/'package/chr'/f'{dst}.chrbnd.dcx', work/'package/chr'/f'{dst}.anibnd.dcx']:
            if not asset.exists(): raise FileNotFoundError(asset)
        shutil.copy2(work / 'build_report.json', work / f'previous_report-{datetime.now():%H%M%S-%f}.json')
        report = {**previous, 'status': 'building', 'resumed': True}
        report.pop('error', None)
    else:
        work.mkdir(parents=True)
        report = {"boss": definition["id"], "steps": [], "status": "building"}
    env = {k.upper(): v for k, v in os.environ.items()}  # avoid duplicate Path/PATH in MSBuild
    env["PYTHONIOENCODING"] = "utf-8"
    env["NR_RAGDOLL_CHAINS"] = "1" if build.get("exceptions", {}).get("ragdoll_chains", False) else "0"
    env["NR_RAGDOLL_KEEP_SHAPES"] = "1" if build.get("exceptions", {}).get("donor_shapes", False) else "0"

    def run(*args, output=None):
        command = [str(a) for a in args]
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace")
        name = f"{len(report['steps']):02}-{Path(command[0]).stem}-{command[1] if len(command) > 1 and '/' not in command[1] and chr(92) not in command[1] else 'run'}"
        name = re.sub(r"[^\w.-]", "_", name)
        (work / (name + ".log")).write_text(result.stdout + result.stderr, encoding="utf-8")
        report["steps"].append({"command": command, "exit": result.returncode, "log": name + ".log"})
        if output: Path(output).write_text(result.stdout, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"{name} failed ({result.returncode}):\n{(result.stdout + result.stderr)[-2500:]}")
        print(f"OK {name}", flush=True)
        return result.stdout

    def py(script, *args, **kwargs): return run(sys.executable, ROOT / "tools/convert" / script, *args, **kwargs)
    def nr(*args): return run(TOOL, *args)
    def config(key, default):
        path = local(folder / build.get(key, default))
        if not path.is_file(): raise FileNotFoundError(path)
        return path

    try:
        for required in (DSR / "chr" / f"{src}.chrbnd.dcx", DSR / "chr" / f"{src}.anibnd.dcx"):
            if not required.is_file(): raise FileNotFoundError(required)
        if not skip_tool_build:
            run("dotnet", "build", ROOT / "tools/NrTool/NrTool.csproj", "-c", "Release", "-o", TOOL.parent, "--no-restore")
        # Validate every imported row before expensive asset conversion.
        if stage_only:
            combat, spec = work / f"{dst}_combat.json", work / "params_spec.json"
            py("ds1_combat_export.py",source["npc_param"],source["behavior_variation"],combat)
            py("ds1_params_spec.py",combat,config("params","params.json"),spec)
        else:
            spec = collect_spec(ROOT, work, py)
        nr("param-check", spec)
        donor_dir = work / "donor"
        chr_unpacked = donor_dir / f"{donor}.chrbnd.dcx.unpacked"
        anim_unpacked = donor_dir / f"{donor}.anibnd.dcx.unpacked"
        behavior_skeleton = (anim_unpacked if behavior_donor == donor else work / "behavior_donor" / f"{behavior_donor}.anibnd.dcx.unpacked") / "skeleton.hkx"
        stage = work / "package"
        anibnd, chrbnd, behbnd = [stage / "chr" / f"{dst}.{kind}.dcx" for kind in ("anibnd", "chrbnd", "behbnd")]
        if not resume:
            donor_dir = work / "donor"
            for name in (f"{donor}.chrbnd", f"{donor}.anibnd", f"{donor}.behbnd", f"{donor}_div00.anibnd"):
                nr("extract", f"/chr/{name}.dcx", donor_dir)
            chr_unpacked = donor_dir / f"{donor}.chrbnd.dcx.unpacked"
            anim_unpacked = donor_dir / f"{donor}.anibnd.dcx.unpacked"
            behavior_skeleton = anim_unpacked / "skeleton.hkx"
            if behavior_donor != donor:
                behavior_dir = work / "behavior_donor"
                nr("extract", f"/chr/{behavior_donor}.anibnd.dcx", behavior_dir)
                behavior_skeleton = behavior_dir / f"{behavior_donor}.anibnd.dcx.unpacked" / "skeleton.hkx"
            stage = work / "package"
            nr("clone-chr", donor, dst, stage)
            if behavior_donor != donor:
                nr("clone-beh", behavior_donor, dst, stage)
            # Keep only required binders. Fresh stage contains no user files.
            for path in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"): path.unlink()
            model_args = ["ds1-model", DSR / "chr" / f"{src}.chrbnd.dcx", DSR / "chr" / f"{src}.chrtpfbdt", donor_dir / f"{donor}.chrbnd.dcx", work, dst]
            if build.get("texture_sources"):
                textures = []
                for texture_chr in build["texture_sources"]:
                    if isinstance(texture_chr, dict) and set(texture_chr) == {"tpf"}:
                        texture_path = (DSR / texture_chr["tpf"]).resolve()
                        if not texture_path.is_relative_to(DSR.resolve()) or not texture_path.name.endswith((".tpf", ".tpf.dcx")):
                            raise ValueError("Invalid source texture path")
                        if not texture_path.is_file(): raise FileNotFoundError(texture_path)
                        textures.append({"tpf": str(texture_path)})
                        continue
                    if not re.fullmatch(r"c\d{4}", texture_chr): raise ValueError("Invalid texture character id")
                    textures.append({"binder":str(DSR / "chr" / f"{texture_chr}.chrbnd.dcx"), "bdt":str(DSR / "chr" / f"{texture_chr}.chrtpfbdt")})
                (work / "texture_sources.json").write_text(json.dumps(textures))
                model_args.append(work / "texture_sources.json")
            nr(*model_args)
            for lod in ("h", "l"): shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")
            anibnd, chrbnd, behbnd = [stage / "chr" / f"{dst}.{kind}.dcx" for kind in ("anibnd", "chrbnd", "behbnd")]
            py("ds1_skeleton_export.py", DSR / "chr" / f"{src}.anibnd.dcx", work / "skeleton_ds1.json")
            nr("nr-skeleton", anim_unpacked / "skeleton.hkx", work / "skeleton_ds1.json", dst, work / "skeleton.hkx")
            py("ds1_ragdoll_export.py", DSR / "chr" / f"{src}.chrbnd.dcx", work / "ragdoll_ds1.json")
            nr("nr-ragdoll", chr_unpacked / f"{donor}.hkx", work / "ragdoll_ds1.json", work / "skeleton.hkx", work / "ragdoll.hkx")
            py("hk_fix_relarrays.py", work / "ragdoll.hkx", work / "ragdoll_fixed.hkx", chr_unpacked / f"{donor}.hkx")
            nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
            nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "ragdoll_fixed.hkx")
            nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "ragdoll.hkxpwv")
            nr("binder-remove", chrbnd, 700, 1200)
            nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
            nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
            py("ds1_anim_inventory.py", DSR / "chr" / f"{src}.anibnd.dcx", work / "anim_inventory.json")
            py("ds1_anim_export.py", DSR / "chr" / f"{src}.anibnd.dcx", work / "anims")
            nr("nr-anims", work / "anims", dst, work / "nr_anims")
            py("verify_nr_anims.py", DSR / "chr" / f"{src}.anibnd.dcx", work / "nr_anims", output=work / "verify_nr_anims.txt")
            nr("pack-anims", donor_dir / f"{donor}_div00.anibnd.dcx", anim_unpacked / f"{donor}_div00.blf", anibnd, work / "nr_anims", dst, stage / "chr")
            nr("nr-tae", DSR / "chr" / f"{src}.anibnd.dcx", anim_unpacked / f"{donor}.tae", ROOT / build.get("event_map", "tools/convert/tae_event_map_ds1_nr.json"), dst, anibnd, work / "tae_report.json")
        else:
            # Rebuild mutable graph/events from native donors; reuse only the
            # source model/physics and previously verified converted clips.
            if not behavior_skeleton.is_file():
                nr("extract", f"/chr/{behavior_donor}.anibnd.dcx", work / "behavior_donor")
            nr("clone-beh", behavior_donor, dst, stage)
            nr("nr-tae", DSR / "chr" / f"{src}.anibnd.dcx", anim_unpacked / f"{donor}.tae", ROOT / build.get("event_map", "tools/convert/tae_event_map_ds1_nr.json"), dst, anibnd, work / "tae_report.json")
        if build.get("lossless_skin_indices"):
            if not stage_only:
                raise ValueError("DS1 lossless skin repair requires staged combined-roster installation")
            py("ds1_model_repair.py", DSR / "chr" / f"{src}.chrbnd.dcx",
               donor_dir / f"{donor}.chrbnd.dcx", chrbnd, work / "skin_repair")
            report['skin_indices'] = read_config(work / "skin_repair/skin_indices.json")
        nr("nr-rig-retarget", behbnd, behavior_skeleton, work / "skeleton.hkx", config("rig_map", "rig_map.json"), work / "rig_report.json")
        required = None
        graph_path = config("graph_map", "graph_map.json")
        if build.get("required_animations") == "controller":
            ai = read_config(folder / definition["controller"]["config"])
            required = required_animations(ai)
            if native_reactions(ai) - {c["anim_id"] for c in read_config(work / "anims/manifest.json")["clips"]}:
                raise RuntimeError("Native reaction conversion is incomplete")
            graph = read_config(graph_path); graph['request_priority'] = sorted(required)
            graph_path = work / 'graph_map.json'
            graph_path.write_text(json.dumps(graph,indent=2))
        nr("nr-graph-remap", behbnd, graph_path, work / "nr_anims", work / "graph_report.json")
        requests = read_config(work / "anim_requests.json")
        manifest = read_config(work / "anims/manifest.json")
        converted = {c['anim_id'] for c in manifest['clips']}
        requestable = {int(i) for i in requests}
        if not (required if required is not None else converted).issubset(requestable) or any(c["status"] != "ok" for c in manifest["clips"]):
            raise RuntimeError("Animation conversion or requestable graph coverage is incomplete")
        report['animations'] = {'converted':len(converted),'requestable':len(requestable),
                                'unrequestable':sorted(converted-requestable),'required':sorted(required) if required is not None else 'all'}
        py("ds1_anim_list.py", work / "anim_inventory.json", work / "anims/manifest.json", config("animation_purposes", "anim_purposes.json"), work / "animations.json", work / "anim_requests.json")
        if build.get("native_states"):
            nr("tae-native-states", anibnd, behavior_skeleton.parent / f"{behavior_donor}.tae",
               config("native_states", "native_states.json"), work / "native_states_report.json")
            report['native_states'] = read_config(work / "native_states_report.json")
        if build.get("blade_vfx"):
            nr("tae-blade-vfx", anibnd, behavior_skeleton.parent / f"{behavior_donor}.tae", config("blade_vfx", "blade_vfx.json"),
               work / "animations.json", work / "blade_vfx_report.json")
            report['blade_vfx'] = read_config(work / "blade_vfx_report.json")
        if build.get("resident_ffx"):
            nr("tae-ffx", anibnd, behavior_skeleton.parent / f"{behavior_donor}.tae",
               config("resident_ffx", "resident_ffx.json"), work / "animations.json", work / "resident_ffx_report.json")
            report['resident_ffx'] = read_config(work / "resident_ffx_report.json")
        if build.get("resident_speffects"):
            nr("tae-speffect", anibnd, behavior_skeleton.parent / f"{behavior_donor}.tae",
               config("resident_speffects", "resident_speffects.json"), work / "animations.json", work / "resident_speffects_report.json")
            report['resident_speffects'] = read_config(work / "resident_speffects_report.json")
        if build.get("projectile_events"):
            nr("tae-projectiles", DSR / "chr" / f"{src}.anibnd.dcx",
               behavior_skeleton.parent / f"{behavior_donor}.tae",
               config("projectile_events", "projectile_events.json"), anibnd,
               work / "projectile_events_report.json")
            report['projectile_events'] = read_config(work / "projectile_events_report.json")
        if build.get("dummy_copies"):
            # Extra native-convention dummies (e.g. 300+ weapon enchant points) copied from reviewed source dummies.
            nr("flver-dummies", chrbnd, config("dummy_copies", "dummy_copies.json"))
        if build.get("native_vfx"):
            fx_config = config("native_vfx", "native_vfx.json")
            fx = read_config(fx_config)
            binders = []
            for key in ("template_binder", "source_binder"):
                vfs_path = fx[key]
                if not re.fullmatch(r'/sfx/sfxbnd_[a-zA-Z0-9_]+\.ffxbnd\.dcx', vfs_path):
                    raise ValueError("Native VFX source must be a reviewed sfx binder path")
                out_dir = work / "native_vfx" / key
                nr("extract", vfs_path, out_dir)
                binders.append(out_dir / Path(vfs_path).name)
            nr("fx-subset", *binders, fx_config, stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx", work / "native_vfx_report.json")
            report['native_vfx'] = read_config(work / "native_vfx_report.json")
        # Rebuild all configured imported combat rows together, so building boss #2 preserves boss #1's params.
        if not stage_only:
            nr("param-build", spec, stage / "regulation.bin")
        critical = read_config(config("params", "params.json")).get("critical", {})
        if critical:
            report['critical'] = {**critical, 'runtime_status': 'PENDING',
                                  'limitations': 'Native rows and graph configuration only; parry/riposte/backstab runtime sequence not certified.'}
        report['combat'] = combat_coverage(read_config(work / f'{dst}_combat.json'),
                                          read_config(config("params", "params.json")))
        report['events'] = read_config(work / 'tae_report.json')
        if source.get("battle_goal"):
            py("ds1_ai_export.py", DSR, source["battle_goal"], work / "battle.lua")
            py("lua50_dis.py", work / "battle.lua", work / "battle_dis.txt")
        # Preserve the previous generated package before replacing only this boss's required files.
        backup = work / "previous_package"
        package_files = [] if stage_only else list((stage / "chr").glob(f"{dst}*")) + [stage / "regulation.bin"]
        if build.get("native_vfx") and not stage_only:
            package_files.append(stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx")
        for path in package_files:
            target = local(ROOT / "mod" / path.relative_to(stage))
            if target.exists():
                saved = backup / path.relative_to(stage); saved.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(target, saved)
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, target)
        if not stage_only:
            shutil.copy2(work / "animations.json", folder / "animations.json")
        report["status"] = "staged" if stage_only else "built"
        report["outputs"] = {str(p.relative_to(stage)): hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.rglob("*") if p.is_file()}
        print(f"BUILT {definition['id']}: {work}", flush=True)
    except Exception as error:
        report["status"] = "failed"
        report["error"] = str(error)
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boss_folder")
    parser.add_argument("--skip-tool-build", action="store_true")
    parser.add_argument("--resume", help="Reuse verified model/physics/clips in a matching generated workspace; rebuild graph/events/params")
    parser.add_argument("--stage-only", action="store_true", help="Build isolated character assets/rows beneath extracted only; no regulation or installation")
    parser.add_argument("--catalog", help="Reviewed isolated source catalog (staging only)")
    args = parser.parse_args()
    main(args.boss_folder, args.skip_tool_build, args.resume, args.stage_only, args.catalog)
