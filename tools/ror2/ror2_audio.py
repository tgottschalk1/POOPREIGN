"""Risk of Rain 2 sounds for one character: Wwise events (names from entity-state sound fields and clip animation
events) -> rendered WAV variants -> mod/audio/<dst>/audio.json for the Boss Lab audio player.

Uses wwiser (event -> TXTP, tools/vgmstream/wwiser.pyz) and vgmstream-cli (decode) on the user's installed banks
at build time; nothing from RoR2 is committed. Random containers become separate variants (the player picks one at
random, as Wwise does); looping events are skipped (no stop control); other groups are rendered as one file.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BANKS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Risk of Rain 2\Risk of Rain 2_Data\StreamingAssets\Audio\GeneratedSoundBanks\Windows")
WORK = ROOT / "extracted/ror2/audio"
VGM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
WWISER = ROOT / "tools/vgmstream/wwiser.pyz"


def txtp_index(banks):
    """{event name: [txtp paths]} for a set of banks (cached per bank set)."""
    tag = "+".join(sorted(banks))
    out = WORK / "banks" / f"txtp_{tag}"  # TXTP refer to ../<bank>.bnk
    bank_dir = WORK / "banks"
    bank_dir.mkdir(parents=True, exist_ok=True)
    for b in ["Init", *banks]:
        for ext in (".bnk", ".txt"):
            src = BANKS / f"{b}{ext}"
            if src.exists() and not (bank_dir / src.name).exists():
                shutil.copy2(src, bank_dir / src.name)
    if not out.exists():
        out.mkdir(parents=True)
        subprocess.run([sys.executable, str(WWISER), "-d", "none", "-g", "-go", out.name, "Init.bnk", *[f"{b}.bnk" for b in banks]],
                       cwd=bank_dir, capture_output=True, text=True, check=True)
    index = {}
    for p in out.glob("*.txtp"):
        name = re.split(r"[ .\[{]", p.name, 1)[0]
        index.setdefault(name, []).append(p)
    return index


def render(event, index, cache):
    """WAV variant files for an event (rendered into cache), or [] when unknown/looping."""
    if event not in index or "loop" in event.lower():
        return []
    files = sorted(index[event], key=lambda p: ("material=" in p.name and "dirt" not in p.name, len(p.name)))
    txtp = files[0]
    lines = [l.strip() for l in txtp.read_text(errors="replace").splitlines() if l.strip() and not l.startswith("#")]
    sources = [l for l in lines if ".bnk" in l or ".wem" in l]
    groups = [l for l in lines if l.startswith("group")]
    out = []
    if sources and all("-R" in g for g in groups) and len(groups) <= 1:
        for line in sources:  # random container: each source is a variant
            m = re.match(r"(\S+\.bnk)\s+#s(\d+)", line)
            if not m:
                continue
            bank, sub = m.group(1), m.group(2)
            name = f"{Path(bank).stem}_{sub}.wav"
            target = cache / name
            if not target.exists():
                subprocess.run([str(VGM), "-s", sub, "-o", str(target), str((txtp.parent / bank).resolve())],
                               capture_output=True, text=True)
            if target.exists():
                out.append(name)
    if not out:  # sequences/layers or single sources: the whole event
        name = re.sub(r"[^\w.-]", "_", txtp.stem) + ".wav"
        target = cache / name
        if not target.exists():
            subprocess.run([str(VGM), "-o", str(target), str(txtp)], capture_output=True, text=True)
        if target.exists():
            out.append(name)
    return out


def build(dst, banks, sounds, install=True, named=()):
    """sounds: [(clip id, time, event name, volume)] -> audio.json (+ wavs) for model dst; named: Wwise events the DLL
    plays by name (effect spawns, attack hits) -> audio.json "events" {name: {"files": [...]}}."""
    index = txtp_index(banks)
    cache = WORK / "wav"
    cache.mkdir(parents=True, exist_ok=True)
    clips, unresolved, used = {}, {}, set()
    for clip, t, event, volume in sounds:
        files = render(event, index, cache)
        if not files:
            unresolved[event] = unresolved.get(event, 0) + 1
            continue
        used.update(files)
        clips.setdefault(str(clip), []).append({"t": round(float(t), 4), "event": event, "files": files, "volume": volume})
    events = {}
    for event in sorted(set(named)):
        files = render(event, index, cache)
        if not files:
            unresolved[event] = unresolved.get(event, 0) + 1
            continue
        used.update(files)
        events[event] = {"files": files, "volume": 1.0}
    report = {"model": dst, "game": "Risk of Rain 2", "banks": banks, "clips": clips, "events": events, "unresolved": unresolved,
              "routing": "Wwise events rendered with wwiser + vgmstream from the installed banks"}
    if install:
        dest = ROOT / "mod/audio" / dst
        dest.mkdir(parents=True, exist_ok=True)
        for f in used:
            shutil.copy2(cache / f, dest / f)
        (dest / "audio.json").write_text(json.dumps(report, indent=2))
    return report
