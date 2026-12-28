"""Minecraft sounds for one mob: the game's own sound events (assets sounds.json, launcher asset objects) converted to
WAV for the Boss Lab audio module (mod/audio/<dst>/audio.json).

    from mc_audio import build
    sounds = build(cfg, clips_meta, clip_ids)   # -> {"ambient": {"files": [...], "volume": 1, "pitch": [0.8, 1.2]}, ...}

Event names per mob come from data/minecraft_roster.json "sounds" (role -> sound event, e.g. "ambient":
"entity.zombie.ambient"). Mob voices play at pitch (r1 - r2) * 0.2 + 1 (Mob.getVoicePitch, adult) and volume 1
(Mob.getSoundVolume); footsteps at 0.15 volume, one per block travelled (Entity.move / playStepSound).
Clip events: footsteps on the travelling clips. Controller sounds (ambient / hurt / death / attack ...) are
registered as "samples" and played by the minecraft controller.
"""
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mc_env import ENV, ROOT  # noqa: E402

VGMSTREAM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
STEP_VOLUME = 0.15


def sound_table():
    return json.loads(ENV.asset("minecraft/sounds.json").read_text(encoding="utf-8"))


def resolve(table, event, depth=0):
    """Sound files of an event: [(name, volume, pitch, weight)], following "type": "event" references."""
    out = []
    for s in table.get(event, {}).get("sounds", []):
        entry = {"name": s} if isinstance(s, str) else s
        if entry.get("type") == "event" and depth < 4:
            out += resolve(table, entry["name"], depth + 1)
        else:
            out.append((entry["name"], float(entry.get("volume", 1.0)), float(entry.get("pitch", 1.0)), int(entry.get("weight", 1))))
    return out


def convert(name, target_dir):
    """minecraft:mob/zombie/say1 -> <dir>/mob_zombie_say1.wav (decoded by vgmstream)."""
    stem = name.split(":")[-1]
    wav = target_dir / (stem.replace("/", "_") + ".wav")
    if not wav.exists():
        src = ENV.asset(f"minecraft/sounds/{stem}.ogg")
        subprocess.run([str(VGMSTREAM), "-o", str(wav), str(src)], check=True, capture_output=True)
    return wav.name


def build(cfg, clips_meta, clip_ids):
    dst = cfg["dst"]
    out = ROOT / "mod/audio" / dst
    out.mkdir(parents=True, exist_ok=True)
    table = sound_table()
    roles = {}
    for role, event in cfg.get("sounds", {}).items():
        files = resolve(table, event)
        if not files:
            print(f"WARNING sound event {event} not found", flush=True)
            continue
        names = []
        for name, volume, pitch, weight in files:
            names += [convert(name, out)] * max(1, weight)  # weighted pick = repeated entries
        base_volume = files[0][1]
        voice = role not in ("step",)
        roles[role] = {"event": event, "files": names, "volume": round(base_volume * (1.0 if voice else STEP_VOLUME), 3),
                       "pitch": [0.8, 1.2] if voice else [1.0, 1.0]}
        # sounds the game plays at a fixed pitch / volume (Creeper fuse at 0.5, explosions at 0.7 +- 20 %)
        if role in cfg.get("sound_pitch", {}):
            roles[role]["pitch"] = cfg["sound_pitch"][role]
        if role in cfg.get("sound_volume", {}):
            roles[role]["volume"] = cfg["sound_volume"][role]
    clips = {}
    step = roles.get("step")
    if step:
        for name, cid in clip_ids.items():
            meta = clips_meta.get(cid) or clips_meta.get(str(cid))
            travel = float(meta.get("travel_mps", 0)) if meta else 0.0
            if travel <= 0:
                continue
            every = 1.0 / travel  # one step per block
            t, events = every * 0.5, []
            while t < meta["duration"]:
                events.append({"t": round(t, 3), "event": step["event"], "files": step["files"], "volume": step["volume"]})
                t += every
            clips[str(cid)] = events
    samples = sorted({f for r in roles.values() for f in r["files"]})
    (out / "audio.json").write_text(json.dumps({"model": dst, "game": "Minecraft", "clips": clips, "samples": samples,
                                               "events": roles}, indent=1))
    return roles
