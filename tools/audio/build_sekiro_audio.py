"""Install source-timed Sekiro audio from authenticated FMOD event renders.

    python build_sekiro_audio.py [--chr c1010 --dst c1010] [--install]

Character sound events referenced by the original TAE (types 128/129/131) are rendered headlessly through the
user's installed Sekiro FMOD libraries (render_fmod_events.py, cached in extracted/sekiro/<chr>/sound/rendered),
then installed to mod/audio/<dst>/ with audio.json timing for the Boss Lab player. Unresolved dynamic
voice/surface IDs and shared-bank events are recorded, never replaced with guessed Nightreign sounds.
No source assets or FMOD libraries are committed. Default (no --chr) is the Chained Ogre (c5020).
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
# Source TAE enum: 7 is Voice; 8 is Floor Material Determined. Treating
# type 8 as voice discarded almost all movement sounds. The character bank's
# exact numeric c-event is the source default surface variant; no sample names
# or voices are guessed. Dynamic surface switching remains separately labelled.
PREFIXES = {0: "a", 1: "c", 2: "f", 3: "o", 4: "p", 5: "s", 6: "m", 7: "v", 8: "c", 9: "b", 10: "g"}


def events(tae, ids=None):
    for animation in tae:
        if ids is not None and animation["id"] not in ids:
            continue
        for event in animation["events"]:
            if event["type"] not in (128, 129, 131):
                continue
            params = event["params"]
            kind = int(str(params["Sound Type"]).split("(")[0])
            state = int(str(params.get("State Info", "0")).split("(")[0] or 0) if event["type"] == 129 else 0
            yield animation["id"], event["start"], PREFIXES.get(kind, "?") + f"{int(params['Sound ID']):09d}", state


def main(chr_id, dst, install, fx_work=None):
    def require_closed():
        check=subprocess.run(["tasklist","/FI","IMAGENAME eq nightreign.exe","/FO","CSV","/NH"],capture_output=True,text=True,check=True)
        if '"nightreign.exe"' in check.stdout.lower():
            raise RuntimeError("Close Nightreign before installing sound packs")
    if install:require_closed()
    source = ROOT / "extracted/sekiro" / chr_id
    tae = json.loads((source / "tae.json").read_text())
    cues = list(events(tae))
    cue_ends = {}
    if fx_work:
        sys.path.insert(0, str(ROOT / "tools/convert"))
        import sekiro_effect_audio
        import sekiro_params
        fx_cues = sekiro_effect_audio.events(chr_id, tae, fx_work, sekiro_params.table, with_limits=True)
        cues.extend(c[:4] for c in fx_cues)
        cue_ends = {c[:4]: c[4] for c in fx_cues}
    durations = {c["anim_id"]: c["duration"] for c in json.loads((source / "export/clips/manifest.json").read_text())["clips"] if c["status"] == "ok"}
    rendered = source / "sound/rendered"
    bank = source / f"sound/{chr_id}.fev"
    wanted = sorted({name for _, _, name, _ in cues if re.fullmatch(r"[a-z]\d{9}", name)})
    cached = json.loads((rendered / "render_manifest.json").read_text()) if (rendered / "render_manifest.json").exists() else {}
    retry_loops = fx_work and any("loops or exceeds" in cached.get("failures", {}).get(n, "") for n in wanted)
    if retry_loops or cached.get("source_sha256")!=hashlib.sha256(bank.read_bytes()).hexdigest() or not set(wanted).issubset(set(cached.get("events",{})) | set(cached.get("failures",{}))):
        if not bank.exists():
            raise FileNotFoundError(f"{bank} (run sekiro_extract.py {chr_id})")
        rendered.mkdir(parents=True, exist_ok=True)
        (rendered / "requested.json").write_text(json.dumps(wanted))
        subprocess.run([sys.executable, str(ROOT / "tools/audio/render_fmod_events.py"), str(bank), str(rendered),
                        "--events-json", str(rendered / "requested.json"), "--resume", *(["--bounded-loops"] if fx_work else [])], check=True)
    manifest = json.loads((rendered / "render_manifest.json").read_text())
    clips, unresolved, files = {}, {}, set()
    for anim, start, name, state in sorted(set(cues)):
        samples = manifest["events"].get(name)
        if not samples:
            unresolved[name] = unresolved.get(name, 0) + 1
            continue
        paths = [s["file"] for s in samples]
        files.update(paths)
        limits = {}
        if any(s.get("bounded_loop") for s in samples):
            stop = min(cue_ends.get((anim, start, name, state), durations.get(anim, start + 1)), durations.get(anim, start + 1))
            limits = {"end": max(start + 0.05, stop), "cutoff": True}
        clips.setdefault(str(anim), []).append({"t": start, "event": name, "files": paths, "volume": 1.0, **limits, **({"state": state} if state else {})})
    report = {"source": chr_id, "model": dst, "game": "Sekiro", "clips": clips, "unresolved": unresolved,
              "routing": "original FEV through installed source FMOD library",
              "surface_policy": "Exact source c-event default surface; live terrain-material switching unavailable",
              "limitations": ["Unresolved dynamic voice/loop/shared-bank IDs listed explicitly",
                              "Shared native imported-audio bus; multiplayer routing not verified"]}
    stage = source / "sound/playback"
    stage.mkdir(exist_ok=True)
    for file in sorted(files):
        shutil.copy2(rendered / file, stage / file)
    (stage / "audio.json").write_text(json.dumps(report, indent=2))
    if install:
        require_closed()
        destination = ROOT / "mod/audio" / dst
        destination.mkdir(parents=True, exist_ok=True)
        for path in stage.iterdir():
            shutil.copy2(path, destination / path.name)
    print(f"{chr_id}: {sum(len(v) for v in clips.values())} source-timed sound events / {len(clips)} clips / "
          f"{len(files)} rendered samples; unresolved {sum(unresolved.values())}; {'installed' if install else 'staged'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chr", default="c5020")
    parser.add_argument("--dst")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--fx-work", help="staged Sekiro vfx audit directory (source effect activation sounds)")
    a = parser.parse_args()
    main(a.chr, a.dst or a.chr, a.install, a.fx_work)
