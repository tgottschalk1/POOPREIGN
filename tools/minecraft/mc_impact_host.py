"""Synthesize the source folder of the Minecraft impact host (roster key "impact", c8519) for build_minecraft_enemy.py.

Why: a DLL-driven NPC's native bullets leave along a launch direction the controller cannot steer (2026-10-18:
skeleton arrows hit only when they happened to fly the way the first shot went, homing never engaged), so Minecraft
projectiles fly in the DLL (lab::mc_fx, the game's own physics) and their damage is delivered natively where they
meet the player: an invisible host body is set down there and plays the projectile's strike clip, whose TAE attack
window carries that projectile's AtkParam (rolls, guards and i-frames still work - no HP writes).

The host reuses the zombie extract's skeleton (the native pipeline needs a rig, collision and the locomotion clips)
with every vertex collapsed onto one point: nothing is drawn. Strike clips are copies of its Idle clip, one per
projectile type in the roster's impact "attacks" (StrikeArrow, StrikeBolt, ...).

    tools/.venv/Scripts/python.exe tools/minecraft/mc_impact_host.py [roster key: impact | impact_ror2]
"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mc_env import OUT, ROOT  # noqa: E402

BASE = "zombie"
KEEP = {"Idle", "Walk", "Chase", "Death", "Hurt"}


def main(key="impact"):
    roster = json.loads((ROOT / "data/minecraft_roster.json").read_text())["mobs"]
    cfg = roster[key]
    src, dst = OUT / BASE, OUT / key
    if not (src / "model.json").exists():
        raise SystemExit(f"extract {BASE} first: tools/minecraft/mc_extract.py {BASE}")
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "clips").mkdir(parents=True)
    shutil.copytree(src / "textures", dst / "textures")
    shutil.copy2(src / "skeleton.json", dst / "skeleton.json")
    model = json.loads((src / "model.json").read_text())
    for mesh in model["meshes"]:  # zero-area triangles at the body's centre: rendered as nothing
        mesh["positions"] = [[0.0, 1.0, 0.0] for _ in mesh["positions"]]
    (dst / "model.json").write_text(json.dumps(model))

    meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}
    manifest = json.loads((src / "clips" / "manifest.json").read_text())
    keep = {cid: m for cid, m in meta.items() if m["name"] in KEEP}
    clips = [c for c in manifest["clips"] if c["anim_id"] in keep]
    idle = next(cid for cid, m in keep.items() if m["name"] == "Idle")
    def write(cid, clip):
        clip["binding"]["originalSkeletonName"] = cfg["dst"]
        (dst / "clips" / f"{cid}.json").write_text(json.dumps(clip))

    for cid in keep:
        write(cid, json.loads((src / "clips" / f"{cid}.json").read_text()))
    for i, atk in enumerate(cfg["attacks"]):
        cid = 3100 + i
        name = atk["clips"][0]
        clip = json.loads((src / "clips" / f"{idle}.json").read_text())
        clip.update(anim_id=cid, nr_name=f"a000_{cid:06d}")
        write(cid, clip)
        keep[cid] = {**meta[idle], "name": name, "loop": False, "travel_mps": 0.0, "events": []}
        clips.append({**next(c for c in manifest["clips"] if c["anim_id"] == idle), "anim_id": cid, "source_entry": name})
    for cid, m in keep.items():  # nothing walks: the host is set down where it strikes
        m["travel_mps"] = 0.0
    (dst / "clips" / "manifest.json").write_text(json.dumps({**manifest, "clips": clips}, indent=1))
    (dst / "clips.json").write_text(json.dumps({str(k): v for k, v in sorted(keep.items())}, indent=1))
    print(dst, len(keep), "clips")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "impact")
