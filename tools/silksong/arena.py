"""Bake Silksong boss arenas through the shared Hollow Knight arena extractor.

    tools/.venv/Scripts/python.exe tools/silksong/arena.py seth

Writes extracted/silksong/<key>/scene.json and arena.png (scenery only: the
boss hierarchy and every roster actor are excluded and drawn by the runtime).
Fight settings per boss (hero entry, PlayerData presets) live in
data/silksong_roster.json under "fight".
"""
import argparse
import json
import subprocess
import sys

from sources import DEFAULT, ROOT, Environment, bundle_index

sys.path.insert(0, str(ROOT / "tools/hollow_knight"))
from extract_arena import extract

# Silksong's gameplay camera half width at the play plane matches Hollow
# Knight's 16:9 framing (both use the same 38.1-unit camera distance).
HALF_VIEW = 14.9


def roster():
    return json.loads((ROOT / "data/silksong_roster.json").read_text(encoding="utf-8"))["bosses"]


def bake(boss, index=None):
    fight = boss.get("fight") or {}
    if "hero" not in fight:
        raise ValueError(f"{boss['key']}: data/silksong_roster.json needs fight.hero (source entry position)")
    env = Environment(index=index)
    files = env.load_scene(boss["scene"])
    for additive in boss.get("additive_scenes", []):
        files.update(env.load_scene(additive))
    out = ROOT / "extracted/silksong" / boss["key"]
    # Objects active after one simulated second (TestGameObjectActivator world
    # variants resolved, effects and cutscene art still off).
    active_path = out / "active_at_start.json"
    args = [str(ROOT / "build/RelWithDebInfo/HkSim.exe"), str(out / "world/world.json"), "--seconds", "1", "--hero", *map(str, fight["hero"]),
            "--dump-active", str(active_path)]
    for k, v in fight.get("player_data", {}).items(): args += ["--pd", f"{k}={'true' if v is True else 'false' if v is False else v}"]
    subprocess.run(args, check=True, capture_output=True)
    active = set(json.loads(active_path.read_text()))
    profile = (boss["scene"] + ".unity", None, "spawn", *([tuple(fight["frame"])] if fight.get("frame") else []))
    extract(DEFAULT, "silksong_" + boss["key"], env=env, scene_files=files, profile=profile,
            spawn=tuple(fight["hero"]), out_dir=out, world_json=out / "world/world.json",
            actor_names=tuple(n.lower() for n in fight.get("actors", [])), half_view=HALF_VIEW,
            active_ids=active, max_perspective=1.5)
    scene = json.loads((out / "scene.json").read_text())
    scene["source_game"] = "silksong"
    (out / "scene.json").write_text(json.dumps(scene, indent=2))
    return scene


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    index = bundle_index()
    for boss in roster():
        if boss["key"] in args.keys or "all" in args.keys:
            bake(boss, index)
