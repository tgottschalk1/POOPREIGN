"""Granny's sounds for the Granny controller (mod/granny/sounds, local only: source-game assets are never committed).

    tools/.venv/Scripts/python.exe tools/granny/gr_audio.py

AudioClips are decoded by UnityPy (FMOD) from the owner's install. Roles: GrannySounds.Glaugh (her voice lines 1-7,
the order the component holds them) and skratt (laugh, clip 6), GrannyFootstep (W1_3-W5_3), the hunt music
(FadeHuntMusic: GrannyHuntMusic1), the background (IG_Musik3 / BackgroundNoice1-2), and the catch stingers
(playerCaught's SoundEffects: GrannyJumpscare, GrannyHitJumpscare, GrannyJumpscare3, hitCamera).
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gr_unity as g  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "mod/granny/sounds"
ROLES = {
    "voice": ["2", "1", "4", "5", "6", "3", "7"],  # GrannySounds.Glaugh
    "laugh": ["6"],                                # GrannySounds.skratt
    "footstep": ["W1_3", "W2_3", "W3_3", "W4_3", "W5_3"],
    "hunt_music": ["GrannyHuntMusic1"],
    "background": ["IG_Musik3", "BackgroundNoice1", "BackgroundNoice2"],
    "jumpscare": ["GrannyJumpscare", "GrannyHitJumpscare", "GrannyJumpscare3", "hitCamera"],
}


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    want = {n for names in ROLES.values() for n in names}
    found = {}
    env = g.load()
    for o in env.objects:
        if o.type.name == "AudioClip":
            n = o.peek_name()
            if n in want and n not in found:
                found[n] = o
    files = {}
    for n, o in sorted(found.items()):
        samples = o.read().samples
        if not samples:
            print(f"WARNING {n}: no samples")
            continue
        data = next(iter(samples.values()))
        path = OUT / f"{n}.wav"
        path.write_bytes(data)
        files[n] = path.relative_to(ROOT / "mod").as_posix()
    missing = sorted(want - set(files))
    if missing:
        print("missing:", missing)
    roles = {role: [files[n] for n in names if n in files] for role, names in ROLES.items()}
    (OUT / "sounds.json").write_text(json.dumps(roles, indent=1))
    print({r: len(v) for r, v in roles.items()})
    return roles


if __name__ == "__main__":
    build()
