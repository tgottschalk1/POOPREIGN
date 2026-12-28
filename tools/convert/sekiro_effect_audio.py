"""Resolve source FXR activation sounds to animation-timed source FMOD cues.

Only initial, zero-delay nodes are routed here. Impact timing and repeating emitters
need runtime projectile hooks, which the data-only audio path cannot provide.
"""
import json
from pathlib import Path


def activation_sounds(node):
    if not isinstance(node, dict):
        return set()
    sounds = set()
    for config in node.get("configs", []):
        if (config.get("nodeAttributes") or {}).get("delay", 0) != 0:
            continue
        action = config.get("nodeAudio") or {}
        if action.get("type") == 75 and action.get("sound", 0) > 0:
            sounds.add(action["sound"])
    for child in node.get("nodes", []):
        sounds |= activation_sounds(child)
    return sounds


def events(chr_id, tae, work, source_table, with_limits=False):
    audits = {int(p.stem.split("_")[1]): json.loads(p.read_text())
              for p in Path(work).glob("audit_*.json")}
    sounds = {i: activation_sounds(a["definition"]["root"]) for i, a in audits.items()}
    number = int(chr_id[1:])
    variations = {n["behaviorVariationId"] for i, n in source_table("NpcParam").items()
                  if number * 10000 <= i < (number + 1) * 10000}
    behaviors = {}
    for b in source_table("BehaviorParam").values():
        if b.get("refType") == 1 and b.get("variationId") in variations:
            behaviors[b["behaviorJudgeId"]] = b["refId"]
    cues = set()
    for a in tae:
        for event in a["events"]:
            params = event["params"]
            ids = []
            stop = event["end"]
            if event["type"] == 96:
                ids = [int(params.get("FFX ID", -1))]
            elif event["type"] == 2:
                judge = int(str(params.get("Behavior Judge ID", -1)).split("(")[0])
                bullet = source_table("Bullet").get(behaviors.get(judge), {})
                ids = [bullet.get("sfxId_Bullet", -1)]
                stop = event["start"] + max(0.1, bullet.get("life", 0))
            for fid in ids:
                for sound in sounds.get(fid, set()):
                    cue = (a["id"], event["start"], f"s{sound:09d}", 0)
                    cues.add((*cue, stop) if with_limits else cue)
    return sorted(cues)
