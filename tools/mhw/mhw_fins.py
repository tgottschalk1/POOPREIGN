"""Bake em100's independent part layer and route phase two through the normal AI phase table."""
import copy
import json
from pathlib import Path
import numpy as np

LAYERS = Path(__file__).resolve().parents[2] / "extracted/mhw/owner_fx_20261214/anjanath_fin_layers.json"
OFFSET = 10000
OPEN = 29001


def bake(folder, cid, poses, root, fps, idle):
    from hk_spline_encode import encode_clip
    data = json.loads(LAYERS.read_text())
    assert data["em"] == "em100" and fps == 30
    for state in (["loop", "open"] if cid == idle else ["loop"]):
        layer = data["layers"][state]
        new = OPEN if state == "open" else cid + OFFSET
        count = 1 + layer["source_frames"] // 2 if state == "open" else len(poses)
        assert count <= len(poses) and len(layer["tracks"]) == 12
        frames = [pose.copy() for pose in poses[:count]]
        for track in layer["tracks"]:
            node = track["model_node"]
            values = track["nr_local_rotations"]
            for i, frame in enumerate(frames):
                # At 30 fps sample every other 60 fps source tick. The loop
                # wraps at its last key (frame 150), not the extra end sample.
                tick = i*2 if state == "open" else i*2 % (layer["source_frames"]-1)
                q = np.array(values[tick])
                t, _, s = frame[node]
                frame[node] = (t, tuple(q/np.linalg.norm(q)), s)
        clip = encode_clip(frames, fps, new, "em100", root_motion=root[:count])
        clip["source_entry"] = f"em100 {cid} + fin {state}"
        (folder / f"{new}.json").write_text(json.dumps(clip))


def attach(folder, meta, events, turns, idle):
    for cid, info in list(meta.items()):
        new = cid + OFFSET
        assert new not in meta and (folder/f"{new}.json").exists()
        meta[new] = dict(info, name=info["name"]+"_fins")
        if cid in turns:
            turns[new] = turns[cid]
        events[new] = copy.deepcopy(events.get(cid, []))
    clip = json.loads((folder/f"{OPEN}.json").read_text())
    meta[OPEN] = dict(meta[idle], name="em100_fin_open", duration=clip["duration"], loop=False)
    events[OPEN] = [{"type": 16, "start": 0.0, "end": .1}]


def phase(ai, tables):
    # BossController keeps root MHW state, action keys and think VM across
    # the generic HP phase swap. Only the active table's clip refs change.
    rage = copy.deepcopy(ai)
    config = rage.pop("mhw")
    for key in ("idle", "walk", "run", "death"):
        rage[key] += OFFSET
    for key in rage["turn"]:
        rage["turn"][key] += OFFSET
    for key in ("step_back", "strafe_left", "strafe_right", "leave"):
        rage["reposition"][key] += OFFSET
    for attack in rage["attacks"].values():
        attack["animation"] += OFFSET
        for v in attack.get("variants", []) + attack.get("range_variants", []):
            v["animation"] += OFFSET
    for cid, value in config["lunges"].items():
        ai["mhw"]["lunges"][str(int(cid)+OFFSET)] = value
    tables["ai_fins.json"] = rage
    # Generic phases use strict <, MHW uses <= (float32). Include exactly 70%.
    hp = np.float32(config["rage"]["phase_hp"])
    ai["phases"] = [{"below_hp": float(np.nextafter(hp, np.float32(1))),
                     "transition": [OPEN], "config": "ai_fins.json"}]
