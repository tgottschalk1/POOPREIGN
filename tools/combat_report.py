"""Summarize actual Boss Lab combat evidence from the newest logged session.

python tools/combat_report.py <boss folder> <log> <output.json>
This reports observations; asset checks alone do not prove a complete encounter.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from datetime import datetime


def report(folder, log_path):
    folder = Path(folder)
    definition = json.loads(re.sub(r"^\s*//.*$", "", (folder / "boss.json").read_text(), flags=re.M))
    animations = json.loads((folder / "animations.json").read_text())["animations"]
    known = {a["id"] for a in animations}
    text = Path(log_path).read_text()
    marker = text.rfind("==== Nightreign Boss Lab")
    if marker >= 0:
        text = text[marker:]
    name = re.escape(definition["display_name"])
    decisions = Counter(re.findall(r"ai: " + re.escape(definition["id"]) + r" (\w+) clip (\d+)", text))
    playing = Counter(map(int, re.findall(r"anim: " + name + r" now playing (-?\d+)", text)))
    incoming, commanded = [], []
    kill_pending = False
    for line in text.splitlines():
        if "lab: boss killed" in line:
            kill_pending = True
        match = re.search(r"combat: " + name + r" took (\d+) damage", line)
        if match:
            (commanded if kill_pending else incoming).append(int(match[1]))
            kill_pending = False
    # A single lab session can test several imports. Attribute player damage
    # only while this actor is spawned and alive; other arena actors still
    # require manual attribution review.
    outgoing, outside_spawn_windows = [], 0
    active_boss = None
    for line in text.splitlines():
        spawned = re.search(r"lab: (.+?) spawned:", line)
        if spawned: active_boss = spawned[1]
        despawned = re.search(r"lab: (.+?) despawned", line)
        if despawned and despawned[1] == active_boss: active_boss = None
        if re.search(r"combat: " + name + r".*DEFEATED", line) and active_boss == definition["display_name"]:
            active_boss = None
        damage = re.search(r"combat: player took (\d+) damage", line)
        if damage:
            if active_boss == definition["display_name"]: outgoing.append(int(damage[1]))
            else: outside_spawn_windows += 1
    controller = definition.get("controller", {})
    reaction_ids = set()
    if controller.get("config"):
        ai = json.loads((folder / controller["config"]).read_text())
        reaction_ids = set(ai.get("reactions", []))
    # Correlation is diagnostic evidence, not proof that a hit caused a reaction.
    # Exclude commanded kills and lethal hits; death is a separate observation.
    hit_windows, reaction_events = [], []
    paused = False
    animation_test = False
    test_reactions = Counter()
    kill_pending = False
    current_clip = None
    for line in text.splitlines():
        try:
            at = datetime.strptime(line[:23], "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            continue
        if "boss controller OFF" in line: paused = True
        if "boss controller ON" in line: paused = False
        if "boss controller ON" in line or re.search(r"lab: " + name + r" spawned:", line):
            animation_test = False
            current_clip = None
        if "lab: anim play " in line or "lab: anim loop " in line:
            animation_test = True
        if "lab: boss killed" in line: kill_pending = True
        playing_match = re.search(r"anim: " + name + r" now playing (-?\d+)", line)
        if playing_match:
            current_clip = int(playing_match[1])
            if current_clip in reaction_ids:
                if animation_test:
                    test_reactions[current_clip] += 1
                else:
                    reaction_events.append((at, current_clip))
        hit = re.search(r"combat: " + name + r" took (\d+) damage \((\d+) -> (\d+)\)", line)
        if hit:
            if not kill_pending and int(hit[3]) > 0 and not animation_test:
                hit_windows.append({"at": at, "damage": int(hit[1]),
                                    "controller_paused": paused, "clip_at_hit": current_clip})
            kill_pending = False
    for hit in hit_windows:
        at = hit.pop("at")
        hit["time"] = at.isoformat(timespec="milliseconds")
        hit["reaction_starts_within_1s"] = [clip for started, clip in reaction_events
                                             if 0 <= (started - at).total_seconds() <= 1]
    return {
        "boss": definition["id"], "log": str(log_path),
        "controller_decisions": {f"{phase}:{clip}": count for (phase, clip), count in decisions.items()},
        "playing": dict(playing), "unexpected_animations": sorted(set(playing) - known),
        "boss_damage_observed": incoming, "player_damage_observed": outgoing,
        "player_damage_outside_spawn_windows": outside_spawn_windows,
        "commanded_kill_damage": commanded,
        "reaction_clips_observed": dict(Counter(clip for _, clip in reaction_events)),
        "animation_test_reaction_clips": dict(test_reactions),
        "nonlethal_hit_reactions": hit_windows,
        "damage_both_directions": bool(incoming and outgoing),
        "defeat_observed": bool(re.search(r"combat: " + name + r".*DEFEATED", text)),
        "controller_pauses": text.count("boss controller OFF"),
        "controller_resumes": text.count("boss controller ON"),
        "spawns": len(re.findall(r"lab: " + name + r" spawned:", text)),
        "limitations": "Player damage is attributable to this boss only in an isolated arena. Death via F6 is not a natural kill. Reaction windows record animation starts, can overlap, and do not prove causation or capture reactions already playing. No success certification is inferred.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boss_folder")
    parser.add_argument("log")
    parser.add_argument("output")
    args = parser.parse_args()
    result = report(args.boss_folder, args.log)
    Path(args.output).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
