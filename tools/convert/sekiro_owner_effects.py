"""Stage the 2026-12-14 Sekiro visual/status repair without rebuilding AI, physics or movesets.

Default writes extracted/ only plus the authored roster specs. --install <manifest>
is for the coordinator, game closed; it installs only the staged asset files.
Regulation and the preserved native package are installed separately.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

if os.name == "nt":
    import ctypes
    ctypes.windll.kernel32.SetErrorMode(0x8003)  # headless tools report exceptions instead of waiting on Windows crash UI

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("NR_SMITHBOX_DIR", str(ROOT / "tools/smithbox"))
import sekiro_params
import sekiro_status
import sekiro_vfx
from build_sekiro_enemy import resident_effects

DEFAULT = ["c1010", "c1080", "c1300", "c5100", "c5100h", "c7020", "c7100", "c7110"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stage(keys, resume=None):
    roster = json.loads((ROOT / "data/sekiro_roster.json").read_text())["models"]
    work = Path(resume).resolve().parent if resume else ROOT / "extracted/sekiro/owner_effects" / f"stage-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True, exist_ok=bool(resume))
    manifest = json.loads(Path(resume).read_text()) if resume else {"status": "staged_not_installed", "files": [], "models": {}}
    for key in keys:
        cfg = roster[key]
        src, dst = cfg.get("source", key), cfg["dst"]
        if dst in manifest["models"]:
            continue
        out = work / dst
        out.mkdir(exist_ok=True)
        source_spec = ROOT / f"extracted/sekiro/roster_specs/{dst}.json"
        spec = json.loads(source_spec.read_text())
        statuses = sekiro_status.apply(spec["rows"], sekiro_params.table)
        anibnd = out / f"chr/{dst}.anibnd.dcx"
        anibnd.parent.mkdir(exist_ok=True)
        installed_anibnd = ROOT / f"mod/chr/{dst}.anibnd.dcx"
        shutil.copy2(installed_anibnd, anibnd)
        tae = json.loads((ROOT / f"extracted/sekiro/{src}/tae.json").read_text())
        clips = {a["id"] for a in tae}
        # Ape phases share Bullet ids. Both binders must carry the same effects,
        # rather than relying on the phase-one character having been loaded first.
        shared = src == "c5100"
        extra_rows = (json.loads((ROOT / "extracted/sekiro/roster_specs/c5100.json").read_text())["rows"]
                      if shared else spec["rows"])
        extra = {v for r in extra_rows if r["param"] == "Bullet"
                 for k, v in sekiro_params.table("Bullet").get(r["id"] - sekiro_params.ATK_BASE, {}).items()
                 if k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick") and v > 0}
        resident = resident_effects(src, [v["npc"] for v in (roster["c5100"] if shared else cfg)["variants"]])
        extra |= {fx for fx, _ in resident}
        ordinal = list(roster).index("c5100" if shared else key)
        template = ROOT / "extracted/sekiro/build/c1080-20261009-194029/donor/c4600.anibnd.dcx"
        if not template.exists():
            template = next((ROOT / "extracted/sekiro/build").glob("c1080-202610*/donor/c4600.anibnd.dcx"))
        report = sekiro_vfx.stage(src, dst, ordinal, tae, clips, anibnd, template, out,
                                 out / f"sfx/sfxbnd_{dst}.ffxbnd.dcx", extra=extra, replace=True,
                                 replace_ordinal=list(roster).index(key),
                                 shared_with=("c5100", "c5101") if shared else (), persistent={fx for fx, _ in resident})
        mapping = {int(k): v for k, v in report.get("mapping", {}).items()}
        sekiro_status.projectile_visuals(spec["rows"], sekiro_params.table, mapping)
        if resident:
            missing = {fx for fx, _ in resident} - set(mapping)
            if missing:
                raise ValueError(f"{dst}: missing resident FX {missing}")
            animations = json.loads((ROOT / f"extracted/sekiro/{src}/export/clips/manifest.json").read_text())["clips"]
            durations = {c["anim_id"]: c["duration"] for c in animations if c["status"] == "ok"}
            duration_file = out / "durations.json"
            duration_file.write_text(json.dumps({"animations": [{"id": i, "duration": d} for i, d in durations.items()]}))
            excludes = {a["id"] for a in tae if a["id"] % 1000000 in (10000, 10001, 12000, 12001, 12100, 12110, 12120, 12900, 13700)}
            config = {"template_animation": 1701, "template_ffx": 1651, "template_dummy": 960,
                      "effects": [{"ffx": mapping[fx], "dummy": dummy} for fx, dummy in resident],
                      "exclude_animations": sorted(excludes)}
            (out / "resident.json").write_text(json.dumps(config))
            resident_template = next((ROOT / "extracted/sekiro/build").glob("c1080-202610*/donor/c4350.anibnd.dcx.unpacked/c4350.tae"))
            sekiro_vfx._tool("tae-ffx", anibnd, resident_template, out / "resident.json", duration_file,
                             out / "resident_report.json")
        (out / "spec.json").write_text(json.dumps(spec, indent=1))
        sekiro_vfx._tool("param-check", out / "spec.json")
        manifest["models"][dst] = {"work": str(out), "source": src, "statuses": statuses, "vfx": report}
        for folder in ("chr", "sfx"):
            for path in (out / folder).glob("*"):
                target = ROOT / "mod" / folder / path.name
                manifest["files"].append({"source": str(path), "target": str(target), "sha256": digest(path),
                                           "before": digest(target) if target.exists() else None})
        if src == "c1080":
            result = subprocess.run([sys.executable, str(ROOT / "tools/audio/build_sekiro_audio.py"),
                                     "--chr", src, "--dst", dst, "--fx-work", str(out / "vfx")],
                                    cwd=ROOT, capture_output=True, text=True)
            (out / "audio.log").write_text(result.stdout + result.stderr)
            if result.returncode:
                raise RuntimeError(result.stderr[-1500:])
            for path in (ROOT / f"extracted/sekiro/{src}/sound/playback").iterdir():
                target = ROOT / f"mod/audio/{dst}" / path.name
                manifest["files"].append({"source": str(path), "target": str(target), "sha256": digest(path),
                                           "before": digest(target) if target.exists() else None})
        print(dst, len(report["converted"]), "effects;", report["skipped"], flush=True)
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2))
    # Read each spec again at the end: the AI worker can edit aim fields while
    # effects are being converted. Only statuses/visuals are changed here.
    for dst, model in manifest["models"].items():
        path = ROOT / f"extracted/sekiro/roster_specs/{dst}.json"
        spec = json.loads(path.read_text())
        model["statuses"] = sekiro_status.apply(spec["rows"], sekiro_params.table)
        sekiro_status.projectile_visuals(spec["rows"], sekiro_params.table,
                                        {int(k): v for k, v in model["vfx"]["mapping"].items()})
        backup = work / (path.stem + "_previous_spec.json")
        if not backup.exists():
            shutil.copy2(path, backup)
        path.write_text(json.dumps(spec, indent=1))
        (Path(model["work"]) / "spec.json").write_text(json.dumps(spec, indent=1))
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print("STAGED", work / "manifest.json")
    return work


def install(path):
    manifest = json.loads(Path(path).read_text())
    check = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True)
    if '"nightreign.exe"' in check.lower():
        raise RuntimeError("Close Nightreign before installing Sekiro assets")
    for item in manifest["files"]:
        target = Path(item["target"]).resolve()
        if not target.is_relative_to(ROOT / "mod"):
            raise ValueError(f"Target outside mod: {target}")
        if digest(item["source"]) != item["sha256"] or (digest(target) if target.exists() else None) != item["before"]:
            raise RuntimeError(f"File changed since staging; restage before installing: {target}")
    backup = ROOT / "backups/sekiro_owner_effects" / Path(path).parent.name
    for item in manifest["files"]:
        target = Path(item["target"])
        if target.exists():
            old = backup / target.relative_to(ROOT / "mod")
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, old)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item["source"], target)
    print("Installed Sekiro assets; regulation/native package still need their coordinated install")


def materials(path):
    """Add the arm material repair to an existing staged package, leaving its AI/physics untouched."""
    import sekiro_textures
    path = Path(path).resolve()
    manifest = json.loads(path.read_text())
    out = path.parent / "c7020/material"
    out.mkdir(parents=True, exist_ok=True)
    previous = sorted((ROOT / "extracted/sekiro/build").glob("c7020-202610*/build_report.json"))[-1]
    command = next(s["command"] for s in json.loads(previous.read_text())["steps"]
                   if len(s["command"]) > 1 and s["command"][1] == "sekiro-model")
    command[0], command[6] = str(sekiro_vfx.TOOL), str(out)
    subprocess.run(command, cwd=ROOT, check=True)
    config = sekiro_textures.ghost_arm(out, ROOT / "extracted/sekiro/c7020/textures/c7020.texbnd.dcx", sekiro_vfx._tool)
    subprocess.run(command, cwd=ROOT, env={**os.environ, "SEKIRO_GHOST_TEXTURES": str(config)}, check=True)
    chrbnd = out / "c7020.chrbnd.dcx"
    shutil.copy2(ROOT / "mod/chr/c7020.chrbnd.dcx", chrbnd)
    sekiro_vfx._tool("binder-replace", chrbnd, 200, out / "c7020.flver")
    for source in (chrbnd, out / "c7020_h.texbnd.dcx", out / "c7020_l.texbnd.dcx"):
        target = ROOT / "mod/chr" / source.name
        manifest["files"].append({"source": str(source), "target": str(target), "sha256": digest(source), "before": digest(target)})
    manifest["materials"] = json.loads((out / "ghost_material_report.json").read_text())
    path.write_text(json.dumps(manifest, indent=2))
    print("Arm material added to", path)


def audio(path):
    path = Path(path).resolve()
    manifest = json.loads(path.read_text())
    work = Path(manifest["models"]["c1080"]["work"]) / "vfx"
    subprocess.run([sys.executable, str(ROOT / "tools/audio/build_sekiro_audio.py"), "--chr", "c1080",
                    "--dst", "c1080", "--fx-work", str(work)], cwd=ROOT, check=True)
    manifest["files"] = [i for i in manifest["files"] if not Path(i["target"]).is_relative_to(ROOT / "mod/audio/c1080")]
    for source in (ROOT / "extracted/sekiro/c1080/sound/playback").iterdir():
        target = ROOT / "mod/audio/c1080" / source.name
        manifest["files"].append({"source": str(source), "target": str(target), "sha256": digest(source),
                                   "before": digest(target) if target.exists() else None})
    path.write_text(json.dumps(manifest, indent=2))


def repack(path):
    """Re-encode FXRs with their existing map, without touching TAE or authored params."""
    path = Path(path).resolve()
    manifest = json.loads(path.read_text())
    for dst, model in manifest["models"].items():
        work = Path(model["work"]) / "vfx"
        mapping = work / "mapping.json"
        for original, native in model["vfx"]["mapping"].items():
            result = sekiro_vfx._node(sekiro_vfx.find(f"f{int(original):09}.fxr"), work / f"f{native:09}.fxr",
                                      work / f"{original}.json", mapping)
            if result.returncode:
                raise RuntimeError(result.stderr[-1500:])
        sekiro_vfx._tool("fx-pack", sekiro_vfx.NATIVE / "template_binder/sfxbnd_c7500.ffxbnd.dcx", work / "pack.json",
                         Path(model["work"]) / f"sfx/sfxbnd_{dst}.ffxbnd.dcx", work / "pack_report.json")
        print("Repacked", dst, flush=True)
    for item in manifest["files"]:
        item["sha256"] = digest(item["source"])
    path.write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*")
    parser.add_argument("--install", metavar="MANIFEST")
    parser.add_argument("--materials", metavar="MANIFEST")
    parser.add_argument("--resume", metavar="MANIFEST")
    parser.add_argument("--audio", metavar="MANIFEST")
    parser.add_argument("--repack", metavar="MANIFEST")
    args = parser.parse_args()
    if args.repack:
        repack(args.repack)
    elif args.audio:
        audio(args.audio)
    elif args.materials:
        materials(args.materials)
    elif args.install:
        install(args.install)
    else:
        stage(args.models or DEFAULT, args.resume)
