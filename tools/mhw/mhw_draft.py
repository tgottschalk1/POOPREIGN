"""Draft a build_mhw_enemy.MONSTERS entry for a new MONSTER HUNTER: WORLD monster from its reference-lab recordings
(extracted/mhw/reflab/<em>_actions.json, tools/mhw/reflab/summarize.py) and its LMT banks. Prints a Python dict to
paste into build_mhw_enemy.MONSTERS and tune (ranges, weights, follow-ups); see docs/MHW_IMPORT_PIPELINE.md.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_draft.py em007 --dst c6710 --name Diablos [--names em007]
"""
import argparse
import json
import math
from pathlib import Path
import pprint
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_clips  # noqa: E402
import mhw_lmt  # noqa: E402

DROP = re.compile(r"(^|_)(RIDE|CHARMMOUNT|GRAPPLE|PREDATOR|EAT|DRINK|SLEEP|SUNBATH|SNIFF|MARKING|PEEP|PANIC|CLIMB|TRAP|IVY|"
                  r"CATCH|ESCAPE|MOVE_AREA|AREA|NAVI|TURF|NUSHI|DAMAGE|DEAD|DOWN|STUN|PARALYSE|SLINGER|CLAG|TIRED|"
                  r"FALL|ANGRY_|EXHAUST|SHOCK|FLASH|SONIC|NO_USE|DEBUG|TEST|DUMMY|IDLE|WALK|TURN|GLIDE_COMBAT|COMBAT|NO_HIT|"
                  r"TIGHT|TUNNEL|JUMP|THREAT_FLY|WAIT)(_|$)")
ATTACK = re.compile(r"(^|_)(BITE|BREATH|KICK|TAIL|ATTACK|DASH|CHARGE|RUSH|SCRATCH|NAGIHARAI|BODY|CLAW|PUNCH|SLAM|STAMP|"
                    r"TACKLE|PRESS|HEAD|HORN|BEAM|SPIT|THREAT|ROAR|SWIPE|SPIN|ROLL)(_|$)")
RANGES = [(r"THREAT|ROAR", (14, 45, 1)), (r"BREATH|BEAM|SPIT|SHOT", (10, 30, 3)), (r"DASH|CHARGE|RUSH|TACKLE", (12, 30, 3)),
          (r"TAIL|SPIN|ROLL", (0, 10, 3)), (r"BACK_STEP", (0, 7, 2)), (r"BITE|HEAD|HORN", (4, 9, 4)),
          (r"KICK|STAMP|CLAW|PUNCH|SLAM|SWIPE|SCRATCH|PRESS", (2, 9, 2))]


def root_yaw(motion):
    tracks = {t.usage % 3: t for t in motion.tracks if t.bone == -1}
    if 0 not in tracks:
        return 0.0
    q = lambda f: mhw_clips.nr_quat(tuple(mhw_lmt.sample(tracks[0], f)))
    return math.degrees(mhw_clips.yaw_of(q(motion.frames)) - mhw_clips.yaw_of(q(0)))


def draft(em, dst, name, variant="00"):
    actions = json.loads((ROOT / f"extracted/mhw/reflab/{em}_actions.json").read_text())
    banks = {}
    for path in (ROOT / "extracted/mhw/files/em" / em / variant / "mot").glob(f"{em}_[0-9][0-9]/{em}_[0-9][0-9].lmt"):
        banks[int(path.stem[-2:])] = mhw_lmt.read(path)[1]
    by_name = {v["name"]: (int(k), v) for k, v in actions.items()}

    def first(action_name):
        rec = by_name.get(action_name)
        seq = rec and [s for s in rec[1]["sequence"] if s["action"] == rec[0]]
        return (seq[0]["bank"], seq[0]["motion"]) if seq else None

    loco = {"idle": first("IDLE"), "walk": first("WALK_COMBAT") or first("WALK"), "run": first("DASH_COMBAT") or first("RUN"),
            "death": first("DEAD"), "hurt": first("DAMAGE_SMALL") or first("DAMAGE_MIDDLE")}
    # loops win for idle / walk / run: the recording can start on a transition clip
    for key, want in (("idle", "IDLE"), ("walk", "WALK"), ("run", "DASH")):
        rec = by_name.get(want if key != "walk" else "WALK_COMBAT") or by_name.get(want)
        if rec:
            loops = [(s["bank"], s["motion"]) for s in rec[1]["sequence"] if s["action"] == rec[0]
                     and s["motion"] in banks.get(s["bank"], {}) and banks[s["bank"]][s["motion"]].loop_frame >= 0]
            if loops:
                loco[key] = loops[0]
    if loco["idle"] is None:  # first stationary loop of bank 0
        for m, mo in sorted(banks.get(0, {}).items()):
            tr = {t.usage % 3: t for t in mo.tracks if t.bone == -1}
            if mo.loop_frame >= 0 and 1 in tr and abs(mhw_lmt.sample(tr[1], mo.frames)[2] - mhw_lmt.sample(tr[1], 0)[2]) < 50:
                loco["idle"] = (0, m)
                break
    turns = {}
    near_turns = set()
    for nm, (aid, rec) in by_name.items():
        if "TURN" in nm and "FLY" not in nm:
            for s_ in rec["sequence"]:
                if s_["action"] == aid:
                    near_turns.update((s_["bank"], s_["motion"] + d) for d in range(-3, 4))
    b0 = banks.get(0, {})
    turning = [(m, root_yaw(b0[m])) for b, m in sorted(near_turns) if b == 0 and m in b0 and b0[m].loop_frame < 0]
    for key, target in (("left90", -90), ("right90", 90), ("left180", -180), ("right180", 180)):  # Nightreign yaw: negative = left
        best = min(turning, key=lambda x: abs(x[1] - target), default=None)
        if best and abs(best[1] - target) < 20:
            turns[key] = (0, best[0])
    attacks, air = {}, []
    takeoff = by_name.get("TAKE_OFF", (None,))[0]
    landing = by_name.get("LANDING", (None,))[0]
    for aid_s, rec in actions.items():
        nm = rec["name"]
        if not ATTACK.search(nm) or DROP.search(nm):
            continue
        aid = int(aid_s)
        if "_FLY" in nm and takeoff is not None and landing is not None:
            air.append([takeoff, aid, landing])
            continue
        rng = next((r for rx, r in RANGES if re.search(rx, nm)), (3, 12, 2))
        attacks[aid] = rng
    # angle-variant families, turn windows, blends and flight altitude: automatic at build time (mhw_turns.py)
    sound = em if (ROOT / f"extracted/mhw/files/sound/em/{em}.wwev").exists() else None
    return {em: {"key": re.sub(r"\W+", "_", name.lower()), "name": name, "dst": dst, "folder": re.sub(r"\W+", "", name),
                 "size": "large", "hp": 30000, "poise": 999, "damage": 60, "spawn_distance_m": 14.0, "turn_speed_deg": 120.0,
                 "sound_set": sound or "TODO: sound/em/<set>.wwev used by this monster", "loco": loco, "turn": turns,
                 "attacks": attacks, "follow": {}, "air_chains": air, "explicit_chains": [],
                 "spawn_difficulty": {"rating": None, "role": "boss", "weight": 1, "confidence": "estimated",
                                      "source_progression": "TODO", "basis": "TODO"}}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em")
    ap.add_argument("--dst", required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    pprint.pprint(draft(a.em, a.dst, a.name), width=120, sort_dicts=False)
