"""Build (and optionally install) a MONSTER HUNTER: WORLD monster as a Nightreign boss. First monster: Rathalos (c6700).

    tools/.venv/Scripts/python.exe tools/mhw/build_mhw_enemy.py em002 [--install]

Inputs (MHW_IMPORT_PROGRESS.md): the owner's MHW files through tools/mhw/mhw_chunk.py, our own readers
(mhw_mod3 / mhw_lmt / mhw_tex), and the reference lab's per-action motion sequences
(extracted/mhw/reflab/<em>_actions.json: which motions every AI action plays, in order, with frame spans).
Native side: the verified NrTool steps of the Granny / Valheim / TUNG imports.

Version 1 drives the monster with the generic `import-table` controller: every attack is the recorded clip chain of a
Rathalos action (air chains included: flight height is baked into the poses). The THK interpreter that runs
Rathalos's own think tables replaces this table later; hitboxes / shells / effects / sounds follow.
"""
import argparse
from collections import defaultdict
from datetime import datetime
import json
import math
import re
import statistics
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/ror2"))
sys.path.insert(0, str(ROOT / "tools/convert"))
sys.path.insert(0, str(ROOT / "tools/mhw"))
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import mhw_clips  # noqa: E402
import mhw_extract  # noqa: E402
import mhw_hits  # noqa: E402
import mhw_turns  # noqa: E402
import mhw_lmt  # noqa: E402

from mhw_roster import SKIP_COMMON  # noqa: E402  (think-mode actions every monster drops)

MONSTERS = {
    "em043": {
        "key": "deviljho", "name": "Deviljho", "dst": "c6701", "folder": "Deviljho", "size": "large", "hp": 34000, "poise": 999,
        "damage": 70, "spawn_distance_m": 16.0, "turn_speed_deg": 100.0,
        "sound_set": "em043",
        # Action names: the lab's `dumpactions` (MHW class names, Leviathon only lists group 1 for em043):
        # Leviathon/common/ActionDumps/em043_lab.txt. Recordings: quest 63108 (Arena, solo Deviljho), only motions
        # announced by the animation hook (em043_actions.json; raw: em043_actions_raw.json).
        # locomotion: IDLE 0:4 (loop), WALK 0:10 (loop, 21 m), DASH 0:36 (loop, 32 m), DIE 3:50, DAMAGE_LOW 3:1.
        # Turns: 0:13 / 0:14 (-90 / +90) and 0:15 / 0:16 (-180 / +180): walking turns with their own root turn.
        "loco": {"idle": (0, 4), "walk": (0, 10), "run": (0, 36), "death": (3, 50), "hurt": (3, 1)},
        "turn": {"left90": (0, 13), "right90": (0, 14), "left180": (0, 15), "right180": (0, 16)},
        # Turns play in place (the 9-13 m root travel of these walking turns carried him past a close target, the
        # bearing flipped and he alternated left / right turns forever: agent test 2026-11-02)
        "turn_in_place": True,
        # The recorder moved on after a short sample for several attacks (NEW_DEMPSEY_BITE3 0.13 s): a chain's last
        # motion plays to its end (clip mode decides the next action just before the last frame).
        "full_last_segment": True,
        "attacks": {
            21: (0, 8, 4), 22: (4, 10, 2), 23: (0, 8, 2), 32: (8, 22, 2), 33: (0, 7, 1), 34: (8, 20, 2), 37: (10, 24, 1),
            39: (0, 6, 1), 40: (0, 8, 2), 51: (6, 18, 2), 52: (0, 30, 1), 56: (3, 10, 2), 57: (0, 6, 2), 58: (0, 6, 2),
            59: (0, 9, 2), 60: (0, 9, 1), 61: (0, 10, 2), 64: (0, 10, 2), 70: (0, 10, 1), 77: (0, 12, 2), 79: (0, 10, 1),
            80: (8, 30, 1), 81: (4, 25, 2), 82: (6, 25, 1), 83: (0, 8, 1), 84: (0, 8, 1), 86: (0, 10, 1),
        },
        # engine follow-ups of a think action (recorded as their own actions): the round / turn bites' second bite,
        # the large bites' chomp
        "follow": {23: (25, 26), 24: (25, 26), 27: (29, 30), 78: (79,)},
        # chains the recorder cut short (NEW_DEMPSEY_BITE_3 0.13 s): stitched from the recordings of their follow-ups
        # (TO_SEARCH_BYTE_1..3: 8:366 / 8:371 chomps, 8:372 recovery) and of the opener's own longest play
        "explicit_chains": [
            ("NEW_DEMPSEY_BITE_3", [(8, 361, 0.42), (8, 366, 0.4), (8, 372, 3.77)], 0, 99, 1),
            ("NEW_DEMPSEY_BITE_5", [(8, 361, 0.42), (8, 366, 0.4), (8, 371, 0.47), (8, 366, 0.4), (8, 372, 3.77)], 0, 99, 1),
            ("LARGE_BITE", [(8, 327, 1.29), (8, 329, 5.75)], 0, 99, 1),  # recorded inside the BACK_TURN session
            ("DASH_BITE", [(2, 137, 0.63), (2, 87, 1.39)], 0, 99, 1),     # DASH_TO_BITE's lunge + bite
        ],
        # MHW's own AI (think mode, 2026-11-05, as Rathalos v8): Deviljho's .thk tables pick every action. Rage /
        # stamina from em043.dtt_agr / .dtt_sta, parts from poedb (mhw_poedb.py), both filled in by build().
        "think": {
            "rank": 1, "contexts": [0, 1, 3, 7, 9, 10], "entry_nodes": {}, "transient": [1, 3, 7, 9, 10], "start": [3, 1],
            "moves": {"WALK": "walk", "DASH": "run", "FOX_WALK": "walk", "ANGER_SEARCH_WALK": "walk", "TIRED_WALK": "walk",
                      "TIRED_DASH": "walk"},
            "turns": ["QUICK_TURN", "NORMAL_TURN", "BACK_TURN"],
            "waits": ["WAIT", "IDLE"],
            "skip": SKIP_COMMON + r"|^(HOLD_EM|IN_GROUND|SEARCH$|ANGER_SEARCH$|COMBAT_SEARCH$|THREAT_FLY|RETURN_FALL_FLOOR|"
                                  r"JUMP_ATTACK_WALL)",
            "alias": {"DISCOVER": "THREAT_SHORT", "COUNTER_ATTACK": "COUNTER_ATTACK_PUMP_UP",
                      "JUMP_ATTACK_2_DOWN": "JUMP_ATTACK_2"},
            "explicit": {"NEW_DEMPSEY_BITE_3": 64, "NEW_DEMPSEY_BITE_5": 66, "LARGE_BITE": 76, "DASH_BITE": 31},
            "reactions": {"flinch": "DAMAGE_LOW", "topple": "DAMAGE_DOWN", "head_break": "DAMAGE_HEAD_BREAK",
                          "tail_break": "DAMAGE_TAIL_BREAK"},
            "topple_clip": (3, 14), "poise": 100, "parts": "poedb",
            # 0x103 p1=0 = pumped up (Global #69: FRONT_STEP_BREATH / BACK_STEP_BREATH, the dragon breath; #134
            # COUNTER_ATTACK_PUMP_UP; BIND_VOICE_PUMP_UP): unknown -> false, so the breath never came (owner 2026-11-20:
            # "every move or different state"; sim 0 breaths / 1476 picks). MHW's Deviljho is pumped up (red veins) when
            # enraged; rage here is the permanent second phase at 70 % HP, so the state flips there too.
            "modes": [{"fn": 0x103, "initial": 1, "hp_below": 0.7, "hp_value": 0}],
        },
        "spawn_difficulty": {
            "rating": 7.0, "role": "boss", "weight": 1, "confidence": "estimated",
            "source_progression": "MHW High Rank: optional 6-7 star quests and the Special Assignment 'The Food Chain "
                                  "Dominator' (Hunter Rank 13); a free title update monster that invades any High Rank "
                                  "locale",
            "basis": "Progression: mid-to-late High Rank of the base game (6.5). Combat pressure +0.5: relentless "
                     "aggression, long bite strings, dragon breath and a high damage profile. Editorial estimate, not "
                     "measured Nightreign difficulty.",
            "progression_rating": 6.5, "challenge_adjustment": 0.5, "evidence_scope": "individual_or_encounter",
            "research_date": "2026-11-02",
            "source_urls": "https://www.rpgsite.net/feature/6963-monster-hunter-world-deviljho-guide-everything-you-need-to-know-about-the-deviljho-update"
                           + chr(10) + "https://monsterhunterworld.wiki.fextralife.com/Deviljho",
        },
    },
    "em002": {
        "key": "rathalos", "name": "Rathalos", "dst": "c6700", "folder": "Rathalos", "size": "large", "hp": 30000, "poise": 999,
        "damage": 60, "spawn_distance_m": 14.0, "turn_speed_deg": 120.0,
        # locomotion (bank, motion): LMT loop flags + reference-lab recordings (IDLE 0:1, WALK_COMBAT 0:112,
        # DASH_COMBAT 0:23, DEAD 3:30, DAMAGE_SMALL 3:1). Turns: QUICK_TURN 0:28 / 0:29 (90 deg), 0:30 / 0:31
        # (180 deg); MHW turns them in place (the root track's 20 m travel is not applied in game) -> in_place.
        "sound_set": "em001",  # Rathalos shares Rathian's sound set (sound/em/em001.wwev, em001_se / em001_vo banks)
        "loco": {"idle": (0, 1), "walk": (0, 112), "run": (0, 23), "death": (3, 30), "hurt": (3, 1)},
        "turn": {"left90": (0, 28), "right90": (0, 29), "left180": (0, 30), "right180": (0, 31)},
        # attack chains: recorded action id -> (min m, max m, weight). Ranges from Combat_Main's distance bands
        # (400 / 700 / 1200 / 2500 cm).
        "attacks": {
            83: (4, 9, 4), 86: (8, 20, 3), 75: (0, 10, 3), 76: (0, 10, 3), 103: (2, 9, 2),
            77: (10, 32, 3), 80: (0, 7, 2), 81: (0, 7, 1), 60: (14, 45, 1),
            104: (0, 10, 1),  # VERTICAL_KICK_FLY: a jump kick from the ground (lab: world height 0 throughout)
        },
        # recorded follow-up actions that belong to a chain (breath -> shot, kick start -> kick)
        "follow": {77: (78,), 93: (94,), 80: (147, 148, 149), 81: (), 226: (), 8: (), 11: ()},
        # chains the lab could not record whole (the arena stopped them): (name, [(bank, motion, play s)], min, max, weight)
        # CHARGE = DASH_TIGHT: start 4:55 (3.6 m) -> run 4:56 (loop, 35.8 m / 5.4 s, hits all the way) -> stop 4:57
        # elements: a recorded action id (its recorded segments) or (bank, motion, play s). Names starting "AIR " belong
        # to the flight table.
        "explicit_chains": [("CHARGE (DASH_TIGHT)", [(4, 55, 0.62), (4, 56, 5.4), (4, 57, 1.25)], 12, 30, 3),
                            # TAKE_OFF 1:26 -> 1:28 (root rises to 4.2 m): its last clip switches to the flight table
                            ("TAKE_OFF", [(1, 26, 0.88), (1, 28, 0.6)], 0, 45, 1),
                            # GLIDE_CHARGE: its run-up 0:68 is in no em002 / em001 bank; the dive (2:151, 26.7 m loop)
                            # and its pull-up (2:155) are
                            ("AIR GLIDE_CHARGE", [(2, 151, 0.98), (2, 155, 1.7)], 10, 24, 1),
                            # DOUBLE_KICK_FLY2 -> DOUBLE_KICK_FLY_END: dives and lands (2:212 ends on the ground)
                            ("AIR DOUBLE_KICK_FLY (lands)", [(2, 213, 0.35), (2, 212, 1.67)], 0, 10, 1)],
        # MHW's charge runs through the hunter (knocking them down) and only pulls up once past them: no character
        # capsule collision during it (TAE jump table 50), and the run loop ends 6 m past the target (pass_by)
        "pass_through": [(4, 55), (4, 56), (4, 57)],
        "pass_by": {(4, 56): 6.0},
        # Flight (MHW keeps Rathalos airborne between take-off and landing and runs its flight actions there; the lab
        # recorded them all at world height ~4 m): own idle / moves / turns / attacks, switched by take-off and landing.
        "air": {
            # IDLE_WAIT_FLY, STEP_FRONT_FLY_SHORT (6 m), the flight-bank glide loop 1:104 (19.5 m/s, wings spread; it was
            # 0:33, the GROUND glide run: "when its flying around it actually just does its running animation", owner
            # 2026-11-06), STEP_BACK_FLY
            "loco": {"idle": (1, 1), "walk": (1, 11), "run": (1, 104), "back": (1, 37)},
            "turn": {"left90": (1, 23), "right90": (1, 24), "left180": (1, 23), "right180": (1, 24)},  # SNAKE_TURN_STEP_FLY
            "run_distance": 22.0,
            "attacks": {90: (8, 25, 3), 226: (10, 30, 1), 92: (4, 14, 2), 82: (0, 10, 1), 93: (4, 14, 3), 100: (3, 12, 1),
                        88: (3, 12, 2), 85: (0, 8, 1), 105: (0, 9, 1), 106: (0, 9, 1), 63: (10, 40, 1),
                        11: (0, 99, 0)},  # LANDING: only as the flight table's timed exit (MHW stays up 25-45 s)
            "landing": ("LANDING", "AIR DOUBLE_KICK_FLY (lands)"),
        },
        # MHW's own AI (think mode, 2026-11-05): the think tables (em002 .thk, High Rank path) choose every action, as in
        # MHW; the hand-made distance bands, flight timer and cooldowns above are not used. tools/mhw/mhw_think.py,
        # src/lab/mhw_think.cpp, docs/MHW_MONSTER_AI.md.
        "think": {
            "rank": 1,  # current_quest().is_rank: 0 LR, 1 HR, 2 MR. Combat_Main node #0 sends MR to #1, the rest to #2
            # a fight starts in Discover (3: the roar), then Combat_Enter (1), then the Combat_Main loop (0); rage /
            # exhaustion run Rage_Enter (7) / Exhaust_Enter (9) / Exhaust_End (10) once
            "contexts": [0, 1, 3, 7, 9, 10], "entry_nodes": {0: [2]}, "transient": [1, 3, 7, 9, 10], "start": [3, 1],
            # movement actions: MHW moves toward / away from the target until the action's own conditions (params)
            "moves": {"WALK": "walk", "WALK_COMBAT": "walk", "WALK_TIRED": "walk", "FOX_WALK": "walk", "DASH": "run",
                      "DASH_NO_HIT": "run", "DASH_TIRED": "walk", "GLIDE": "run", "GLIDE_COMBAT": "run",
                      "GLIDE_DIRECT_MOVE": "run", "GLIDE_USE_GROUND_NAVIMESH": "run", "GLIDE_COMBAT_NO_USE_FLYWAY": "run"},
            "turns": ["QUICK_TURN", "NORMAL_TURN", "QUICK_TURN_FLY", "NORMAL_TURN_FLY"],
            # dropped by the owner's brief (grabs, mounting, turf wars, ecology, area changes, fleeing) or needing map
            # features Nightreign's arenas lack (wall jumps); searches never run with the hunter in sight
            "skip": r"^(CATCH_|GRAPPLE_|RIDE_|SNIFF|PEEP_|MARKING|PREDATOR_|EAT$|SLEEP$|SUNBATH|DRINK|LIFE_SEARCH|LOST_SEARCH|"
                    r"HALF_LOST_SEARCH|JUMP_|GLIDE_WALL|DOUBLE_FLOOR|GATE_BREAK|DASH_TUNNEL|DYING_|DAMAGE_FLOOR_FALL|REFRESH_FLY)",
            "alias": {"IDLE_TIRED": "IDLE_TIRED_COMBAT"},  # one tired idle clip (the graph has ~110 forced slots)
            # recorded chains the lab could not capture whole (explicit_chains above) -> the MHW action they play
            "explicit": {"TAKE_OFF": 8, "AIR GLIDE_CHARGE": 54, "AIR DOUBLE_KICK_FLY (lands)": 98},
            # engine-side reactions (not in the think tables): recorded motions, loops kept (topple 3:14 -> 3:15 x6 -> 3:16)
            "reactions": {"flinch": "DAMAGE_SMALL", "flinch_air": "DAMAGE_AIR", "topple": "DAMAGE_DOWN",
                          "topple_air": "DAMAGE_DROP_TO_GROUND", "head_break": "PARTS_BREAK_ACTION",
                          "tail_break": "DAMAGE_TAIL_BREAK"},
            "drop_motions": [(3, 38)],  # 0.3 s between the air knock-down's fall 3:23 and its crash 3:25
            "topple_clip": (3, 14),  # Nightreign's poise break plays this (graph damage roles): the topple takes over
            "poise": 100,            # NpcParam superArmorDurability on the native boss scale (nightlord ceiling 160)
            "fly_height_m": 4.0,     # MHW flight altitude (lab: ~4 m), for vertical distance checks
            # MHW part data (poedb.tw, em002): flinch values in MHW damage at base HP 3250, scaled to the Nightreign HP.
            # Breaks: ESTIMATED (the encrypted .dtt_epg holds them): head / wings at 2 flinches, tail sever at 3.
            "hp_base": 3250,
            "parts": [{"name": "head", "flinch": 240, "break": 480, "zone": "front", "reaction": "head_break"},
                      {"name": "wing_l", "flinch": 220, "break": 440, "zone": "left", "thk_part": 2},
                      {"name": "wing_r", "flinch": 220, "break": 440, "zone": "right", "thk_part": 3},
                      {"name": "tail", "flinch": 200, "break": 600, "zone": "back", "reaction": "tail_break"},
                      {"name": "legs", "flinch": 160, "zone": "under"},
                      {"name": "body", "flinch": 300, "zone": "body"}],
            # em002.dtt_agr (LR/HR record; poedb agrees): 650 damage enrages for 100 s; anger build x by HP tenth
            "rage": {"trigger": 650, "duration_s": 100, "hp_mult": [0.5, 0.5, 1, 1, 0.5, 0.5, 0.5, 2, 2, 2]},
            # em002.dtt_sta High Rank record: stamina 750-850 (1 / s in combat), tired 50 s, refilled to 750.
            # exhaust_per_topple: Nightreign has no exhaust damage; a poise break (the heavy hits that build MHW's
            # exhaust / KO) takes this much stamina (owner brief: knock-downs from stun and tiredness).
            "stamina": {"max": [750, 850], "tired_s": 50, "refill": 750, "drain_per_s": 1.0, "exhaust_per_topple": 120},
            # distance-aimed fireball copies, airborne shots only (graph slot budget)
            "aim_bands": ((7.0, 13.0, 20.0), (0.0, 10.0, 16.5, 999.0)),
        },
        # docs/SPAWN_DIFFICULTY.md profile (boss.json spawn_difficulty wins over the central ratings)
        "spawn_difficulty": {
            "rating": 5.5, "role": "boss", "weight": 1, "confidence": "estimated",
            "source_progression": "MHW Low Rank 5-star assignment 'A Fiery Throne Atop the Forest' (Ancient Forest), the last "
                                  "Low Rank tier of the base game; a High Rank and Master Rank staple afterwards",
            "basis": "Progression: end of Low Rank = early-middle of the full MHW + Iceborne route (5.0). Combat pressure +0.5: "
                     "flies often, fireballs from range, poison talons, charge and tail spins. Editorial estimate, not "
                     "measured Nightreign difficulty.",
            "progression_rating": 5.0, "challenge_adjustment": 0.5, "evidence_scope": "individual_or_encounter",
            "research_date": "2026-11-01",
            "source_urls": "https://mhw.poedb.tw/eng/monster/Rathalos" + chr(10) + "https://www.gamerguides.com/monster-hunter-world/walkthrough/bestiary/rathalos",
        },
    },
}


# ------------------------------------------------------------------------------------------- MHW think mode
# Actions that start in flight / that change the flight state (MHW action names, em001 table). Recordings cannot tell
# (the lab forced flying actions from the ground), the names can.
AIR_NAMES = re.compile(r"FLY|GLIDE|LANDING$|^SNAKE_TURN|^DAMAGE_(AIR|MIDDLE_AIR|HIGH_AIR|DROP_TO_GROUND)$|^SUDDEN_DROP$|"
                       r"^BACK_STEP_BREATH_TO_GROUND$")
LANDS = {"LANDING", "DOUBLE_KICK_FLY2", "DAMAGE_DROP_TO_GROUND", "BACK_STEP_BREATH_TO_GROUND", "SUDDEN_DROP",
         "VERTICAL_KICK_FLY", "SHORT_DOWN_STEP_FLY", "GLIDE_WALL_DOWN"}
TAKES_OFF = {"TAKE_OFF", "TAKE_OFF_SWITCH_PATTERN_BY_DIST", "BACK_STEP_BREATH_TO_AIR", "SUDDEN_RISE"}


AIR_ISSUED = set()   # action names MHW's think tables only pick while flying (think_flight_sets), per build
GROUND_ISSUED = set()  # ... only on the ground


def starts_air(name):
    if name in TAKES_OFF and "FROM_FLY" not in name:  # L4_SWITCH_FLY_TAKE_OFF: named *_FLY, but it leaves the ground
        return False
    return name in AIR_ISSUED or (bool(AIR_NAMES.search(name)) and name not in GROUND_ISSUED)


def think_flight_sets(em, think, picks=6000, seed=7):
    """(air-only, ground-only) action names: MHW's think tables run twice against a drifting hunter, once flying and once
    on the ground (conditions 0x70 / 0x13 / 0x10 answer the state; the monster's fixed conditions / states apply). The
    names alone missed most drafted flyers' flight actions (Bazelgeuse BOMB_GLIDE_START / KAMIKAZE_ATTACK_START, Teostra
    RUSH_TO_LANDING ...), so their clips were never lifted to the flight altitude."""
    import random
    import mhw_think
    data = mhw_think.export(em)
    names = {int(k): v for k, v in data["action_names"].items()}
    fixed = {int(k): v for k, v in (think.get("conditions") or {}).items()}
    states = {int(k): v for k, v in (think.get("states") or {}).items()}

    class W:
        def __init__(self, flying, rng):
            self.flying, self.rng, self.dist, self.angle = flying, rng, 10.0, 0.0

        def condition(self, fn, p1, p2):
            if fn in fixed: return fixed[fn]
            if fn in states: return p1 == states[fn]
            d = self.dist * 100
            if fn in (6, 8, 0xA, 0xC): return d <= p1
            if fn in (7, 9, 0xB, 0xD): return d > p1
            if fn == 0xE: return (400 if self.flying else 0) <= p1
            if fn == 0xF: return (400 if self.flying else 0) > p1
            if fn == 0x10: return self.flying if p1 == 0 else False
            if fn == 0x13: return p1 == 0 and self.flying
            if fn in (0x14, 0x16):
                a = (self.angle % 360) if fn == 0x16 else (-self.angle % 360)
                lo, hi = p1 % 360, p2 % 360
                return lo <= a <= hi if lo <= hi else (a >= lo or a <= hi)
            if fn == 0x1C: return True
            if fn == 0x1E: return self.rng.random() < .3
            if fn == 0x70: return self.flying
            if fn == 0xB8: return p1 == think.get("rank", 1)
            if fn in (3, 4, 5): return True
            return False
    seen = {False: set(), True: set()}
    for flying in (False, True):
        rng = random.Random(seed)
        w = W(flying, rng)
        t = mhw_think.Think(data, w, random.Random(seed + 1), transient=tuple(think.get("transient", (1, 3, 7, 9, 10))))
        t.enter(0)
        now = 0.0
        for _ in range(picks):
            r = t.next_action(now)
            now += 2.0
            w.dist = max(1.0, min(40.0, w.dist + rng.uniform(-6, 6)))
            w.angle = (w.angle + rng.uniform(-90, 90)) % 360
            if r is None:
                t.enter(0)
                continue
            seen[flying].add(names.get(r[0], str(r[0])))
    return seen[True] - seen[False], seen[False] - seen[True]


def ends_air(name):
    return name in TAKES_OFF or (starts_air(name) and name not in LANDS and not name.endswith("LANDING"))


def think_reachable(data, think):
    """MHW action ids the think tables can issue from the configured contexts (the rank's entry node for Combat_Main),
    following every branch and call."""
    files = {int(k): v for k, v in data["files"].items()}
    ctx = {int(k): v for k, v in data["contexts"].items()}
    stack = []
    for c in think["contexts"]:
        for n in think.get("entry_nodes", {}).get(c, [0]):
            stack.append((ctx[c], n))
    seen, acts = set(), set()
    while stack:
        f, n = stack.pop()
        if (f, n) in seen or n < 0 or n >= len(files.get(f, [])):
            continue
        seen.add((f, n))
        for seg in files[f][n]["segments"]:
            if seg[8] > 0:
                acts.add(seg[8])
            if seg[6] >= 0:
                stack.append((seg[6], seg[7]))
    return acts


def think_config(em, cfg, actions):
    """The monster's config for think mode: every action MHW's tables can issue becomes a recorded chain (moves, turns
    and dropped behaviour excepted), the damage reactions too; one action set for the ground and flight tables."""
    import mhw_think
    think = cfg["think"]
    names = {int(k): v["name"] for k, v in actions.items() if k.isdigit()}
    data = mhw_think.export(em)
    reach = think_reachable(data, think)
    skip = re.compile(think["skip"])
    by_name = {v: k for k, v in names.items()}
    explicit_ids = set(think.get("explicit", {}).values())
    reactions = {by_name[n] for n in think["reactions"].values() if n in by_name}
    # actions MHW's ENGINE issues (mode entries the tables never call: Jyuratodus's STAND_TO_SWIM) need their chains too
    engine = {by_name[mo["enter"]] for mo in think.get("modes", []) if mo.get("enter") in by_name}
    engine |= {by_name[n] for g in think.get("gates", []) for n in g["actions"].values() if n in by_name}
    classes, chain_ids = {}, []
    for aid in sorted(reach | reactions | engine):
        n = data["action_names"].get(str(aid), names.get(aid, str(aid)))
        if n in think["moves"]:
            classes[aid] = (n, think["moves"][n])
        elif n in think["turns"]:
            classes[aid] = (n, "turn")
        elif n in think.get("waits", ()):  # IDLE / WAIT: stand in the idle for a loop (boss_ai "wait")
            classes[aid] = (n, "wait")
        elif n in think.get("alias", {}):
            classes[aid] = (n, "alias:" + think["alias"][n])
        elif skip.search(n):
            classes[aid] = (n, "skip")
        elif aid in explicit_ids:
            classes[aid] = (n, "chain")
        elif str(aid) in actions:
            classes[aid] = (n, "chain")
            chain_ids.append(aid)
        else:
            classes[aid] = (n, "skip")  # never recorded in the lab: nothing to play
    out = dict(cfg)
    flies = "air" in cfg  # ground-only monsters (Deviljho, Great Jagras ...): one locomotion table, no flight state
    out["attacks"] = {aid: (0, 99, 1) for aid in chain_ids if not (flies and starts_air(names[aid]))}
    if flies:
        out["air"] = {**cfg["air"], "attacks": {aid: (0, 99, 1) for aid in chain_ids if starts_air(names[aid])}, "landing": ()}
    out["explicit_chains"] = [c for c in cfg.get("explicit_chains", []) if c[0] in think.get("explicit", {})]
    out["keep_repeats"] = reactions
    out["drop_motions"] = {tuple(x) for x in think.get("drop_motions", ())}
    out["loco"] = {**cfg["loco"], "hurt": tuple(think["topple_clip"])}  # native poise break plays MHW's topple start
    out["poise"] = think.get("poise", cfg.get("poise"))
    out["_think"] = {"data": data, "classes": classes, "reach": sorted(reach)}
    return out


def mode_block(think, acts):
    """ai.json "mhw.modes": think["modes"] with action NAMES (regex, matched against the action class names) -> ids."""
    def ids(pattern):
        rx = re.compile(rf"^(?:{pattern})(?:\(|$)")
        return [int(a) for a, e in acts.items() if rx.match(e["name"])]
    out = []
    for mo in think.get("modes", []):
        entry = {k: v for k, v in mo.items() if k not in ("on_action", "enter")}
        entry["on_action"] = {str(i): v for pat, v in mo.get("on_action", {}).items() for i in ids(pat)}
        if mo.get("enter"):
            playable = [i for i in ids(mo["enter"]) if acts[str(i)]["kind"] == "chain"]
            if playable:
                entry["enter"] = playable[0]
        out.append(entry)
    return out


def think_reach(hit_report, attack_chains, acts):
    """action id -> reach (m) of a melee chain: the farthest MHW collision volume of its clips (+ radius). Chains with
    a projectile or without MHW collision data get none (the controller's out-of-reach guard skips them)."""
    by_clip = defaultdict(list)
    for h in hit_report or []:
        by_clip[h["clip"]].append(h)
    reach_of = {}
    for n_, (name, seq, *_rest) in enumerate(attack_chains):
        hs = [h for b_, m_, _ in seq for h in by_clip.get(mhw_clips.clip_id(b_, m_), [])]
        if not hs or any(h["kind"] == "fireball" for h in hs):
            continue
        r = [h["reach_m"] for h in hs if h.get("source") == "mhw collision" and h.get("reach_m") and h["damage"] > 0
             and math.isfinite(h["reach_m"])]  # a NaN pose (unweighted bone) wrote null: every MHW monster failed to load
        if r:
            reach_of[900000 + 10 * n_] = round(max(r), 2)
    return {a: reach_of[e["attack"]] for a, e in acts.items() if e["kind"] == "chain" and e.get("attack") in reach_of}


def think_lunges(hit_report):
    """clip id -> [hit time s, root travel to it m, reach m] for clips that travel >= 1.5 m before their first damaging
    window: the DLL scales that travel so the hit lands on the target (MHW's leaps home in; our clips keep the lab's
    travel, recorded with the hunter 12 m to the side: Radobaan's chin slam landed behind the player)."""
    out = {}
    for h in hit_report or []:
        lg = h.get("lunge")
        if h.get("source") == "mhw collision" and lg and h.get("damage", 0) > 0 and lg[1] >= 1.5 and math.isfinite(lg[2]):
            if str(h["clip"]) not in out or lg[0] < out[str(h["clip"])][0]:
                out[str(h["clip"])] = lg
    return out


def state_mesh_events(cfg, attack_chains, loco, meta):
    """{clip: [{start, end, masks}]}: draw-mask events for a run-time state mesh (cfg "state_mesh", mhw_extract
    STATE_MASKS). Clips of chains named by `show` turn the mask on at frame 0, every other attack chain's clips turn it
    off at frame 0, `keep` chains and locomotion / turns (played in both states) leave it as it is; `show_at` /
    `hide_at` {(bank, motion): source frame} switch it mid-clip (the inflate / the deflating air burst). The engine keeps
    a draw mask until the next change, so a clip shared by both states carries no event."""
    sm = cfg.get("state_mesh")
    if not sm:
        return {}
    mask = str(sm["mask"])
    strip = lambda n: n[4:] if n.startswith("AIR ") else n  # noqa: E731
    show, keep = re.compile(sm["show"]), re.compile(sm.get("keep", "(?!)"))
    at = {mhw_clips.clip_id(*k): (f, 1) for k, f in sm.get("show_at", {}).items()}
    at.update({mhw_clips.clip_id(*k): (f, 0) for k, f in sm.get("hide_at", {}).items()})
    shared = set(loco.values())
    on, off = set(), set()
    for name, seq, *_ in attack_chains:
        clips = {mhw_clips.clip_id(b_, m_) for b_, m_, _ in seq}
        if show.search(strip(name)):
            on |= clips
        elif not keep.search(strip(name)):
            off |= clips
    out = {}
    for cid in sorted((on | off | set(at)) - shared):
        if cid not in meta:
            continue
        dur = meta[cid]["duration"]
        if cid in at:
            frame, value = at[cid]
            start = min(dur, frame / mhw_clips.SRC_FPS)
        elif cid in on and cid in off:  # played in both states
            continue
        else:
            start, value = 0.0, 1 if cid in on else 0
        out[str(cid)] = [{"start": round(start, 4), "end": dur, "masks": {mask: value, **{str(i): 1 - value for i in sm.get("inverse", [])}}}]
    return out


# a coat hides at the last release of these scale modes; attack clips that release nothing show it again (the regrowth
# time is in no readable source file: estimate)
COAT = {"em118": {"shake": 10, "press": 10, "fling": 11}}


def coat_events(em, attack_chains, loco, meta, tae_events, hit_report, mines=None):
    """{clip: [{start, end, masks}]} for mhw_extract.COAT_MASKS."""
    if em not in COAT:
        return {}
    judges = {h["judge"]: h["mode"] for h in hit_report if h.get("kind") == "bomb"}
    out = {}
    for cid in sorted(({mhw_clips.clip_id(b_, m_) for _, seq, *_ in attack_chains for b_, m_, _ in seq}
                      | {h["clip"] for h in hit_report if h.get("kind") == "bomb"}) - set(loco.values())):  # + angle variants
        if cid not in meta:
            continue
        drops = [(e["start"], judges[v]) for e in tae_events.get(cid, []) if e["type"] == 2
                 for v in [next((s["i32"] for s in e["set"] if s["offset"] == 8), None)] if v in judges]
        if mines:  # the controller drops them: the clips carry no bullet events
            drops = [(d["t"], d["mode"]) for d in mines["clips"].get(str(cid), {}).get("drops", [])]
        hide = {COAT[em][mode]: t for t, mode in sorted(drops) if mode in COAT[em]}
        if hide:
            out[str(cid)] = [{"start": round(max(hide.values()), 4), "end": meta[cid]["duration"], "masks": {str(m_): 0 for m_ in hide}}]
        elif not drops:
            out[str(cid)] = [{"start": 0.0, "end": meta[cid]["duration"], "masks": {str(m_): 1 for m_ in set(COAT[em].values())}}]
    return out


def think_block(cfg, attack_chains, loco, hit_report=None):
    """ai.json "mhw": the think tables' config for the controller (src/lab/boss_ai.cpp, AiConfig::Mhw)."""
    think, meta = cfg["think"], cfg["_think"]
    root_of, n_ = {}, 0
    for n_, (name, *_rest) in enumerate(attack_chains):
        root_of[name[4:] if name.startswith("AIR ") else name] = 900000 + 10 * n_
    for chain_name, aid in think.get("explicit", {}).items():
        if chain_name in root_of:
            root_of.setdefault(meta["data"]["action_names"].get(str(aid), ""), root_of[chain_name])
        elif chain_name.startswith("AIR ") and chain_name[4:] in root_of:
            root_of.setdefault(meta["data"]["action_names"].get(str(aid), ""), root_of[chain_name[4:]])
    acts = {}
    flies = "air" in cfg
    air_of = (lambda n: ends_air(n)) if flies else (lambda n: False)
    for aid, (name, kind) in sorted(meta["classes"].items()):
        entry = {"name": name, "kind": kind}
        if kind.startswith("alias:"):
            target = kind[6:]
            entry["kind"] = "chain" if target in root_of else "skip"
            if target in root_of:
                entry.update(attack=root_of[target], air=air_of(target))
        elif kind == "chain":
            if name in root_of:
                entry.update(attack=root_of[name], air=air_of(name))
            else:
                entry["kind"] = "skip"  # its clips are missing from the monster's banks (cut chain)
        acts[str(aid)] = entry
    reactions = {k: int(next(a for a, e in acts.items() if e["name"] == v)) for k, v in think["reactions"].items()
                 if any(e["name"] == v and e["kind"] == "chain" for e in acts.values())}
    parts = [{k: v for k, v in p.items() if k != "reaction" or v in reactions} for p in think["parts"]]
    # flight safety: a landing the controller issues itself after max_flight_s in the air (owner 2026-11-08: flyers
    # "never stop" - Fatalis re-picked FLY_ZIGZAG_BREATH every second for minutes; MHW's own engine lands them too)
    land = None
    if flies:
        lands = [(a, e) for a, e in acts.items() if e["kind"] == "chain" and not e.get("air") and
                 (e["name"] in LANDS or e["name"].endswith("LANDING")) and not e["name"].startswith("DAMAGE")]
        land = next((int(a) for a, e in lands if e["name"] == "LANDING"), int(lands[0][0]) if lands else None)
    return {"think": "think.json",
            **({"land_action": land, "max_flight_s": think.get("max_flight_s", 45.0)} if land is not None else {}), "rank": think["rank"], "transient_contexts": think["transient"],
            **({"air_table": "ai_air.json"} if flies else {}),
            "start_context": think.get("start", [3, 1])[0], "then_context": think.get("start", [3, 1])[1], "fly_height_m": think.get("fly_height_m", 0.0), "arena_wall_m": think.get("arena_wall_m", 0.0), "areas": think.get("areas"), "timer": think.get("timer"), "phases": think.get("phases"), "topple_clip": mhw_clips.clip_id(*think["topple_clip"]),
            # MHW quest HP the Nightreign HP is scaled from + the quest's PartHP multiplier (tools/mhw/mhw_hp_scaling.py)
            **dict(zip(("hp_base", "part_hp_mult"), __import__("mhw_hp_scaling").think_hp(cfg["key"]) or (think["hp_base"], 1.0))),
            "parts": __import__("mhw_rates").trip_parts(parts),
            **__import__("mhw_rates").rates_block(cfg["key"]),
            # Leshen: no anger table. Rage is a one-time second phase at 70 % HP with MHW's attack multiplier (owner
            # 2026-11-16; tools/mhw/mhw_rage.py writes the SpEffect rows)
            **({"rage": __import__("mhw_rage").phase_block(think["rage"], cfg["dst"])} if think.get("rage") else {}),
            **({"stamina": think["stamina"]} if think.get("stamina") else {}),  # elder dragons never tire
            **({"conditions": {str(k): v for k, v in think["conditions"].items()}} if think.get("conditions") else {}),
            **({"states": {str(k): v for k, v in think["states"].items()}} if think.get("states") else {}),
            **({"chances": {str(k): v for k, v in think["chances"].items()}} if think.get("chances") else {}),
            **({"modes": mode_block(think, acts)} if think.get("modes") else {}),
            "reach": think_reach(hit_report, attack_chains, acts),
            "lunges": {**think_lunges(hit_report), **cfg.get("lunges_extra", {})},  # extra: TUNE cfg (Radobaan's slam)
            "move_cap_s": think.get("move_cap_s", 15.0), "arrive_m": think.get("arrive_m", [6.0, 10.0]),
            "reactions": reactions, "actions": acts}


def chains(actions, cfg):
    """[(name, [(bank, motion, cancel_s)], min, max, weight)] from the recorded sequences."""
    def seq(aid):
        r = actions.get(str(aid))
        if not r:
            return []
        out = []
        allowed = {aid, *cfg["follow"].get(aid, ())}
        for s in r["sequence"]:
            if s["action"] not in allowed:
                break
            if (s["bank"], s["motion"]) in cfg.get("drop_motions", ()):
                continue  # a short transition left out (graph slots)
            if out and out[-1][:2] == (s["bank"], s["motion"]) and aid not in cfg.get("keep_repeats", ()):
                continue  # looping hold segments (VERTICAL_KICK 2:27) collapse into one clip; a topple keeps its loops
            span = (s["frames"][1] - s["frames"][0]) / 60.0 / max(0.25, s["speed"])
            out.append((s["bank"], s["motion"], round(max(0.2, span), 3)))
        return out
    result = []
    for aid, (lo, hi, w) in cfg["attacks"].items():
        s = seq(aid)
        if s:
            result.append((actions[str(aid)]["name"], s, lo, hi, w))
    for aid, (lo, hi, w) in cfg.get("air", {}).get("attacks", {}).items():  # flight table (names "AIR ...")
        s = seq(aid)
        if s:
            name = actions[str(aid)]["name"]
            result.append((name if name in cfg["air"].get("landing", ()) else "AIR " + name, s, lo, hi, w))
    for name, spec, lo, hi, w in cfg.get("explicit_chains", []):
        result.append((name, [x for el in spec for x in (seq(el) if isinstance(el, int) else [tuple(el)])], lo, hi, w))
    if cfg.get("full_last_segment"):  # recordings cut short: the last motion plays to its end (cancel 0 = none)
        result = [(n, s[:-1] + [(*s[-1][:2], 0.0)], lo, hi, w) if s else (n, s, lo, hi, w) for n, s, lo, hi, w in result]
    return result


def travel_overrides(em, wanted):
    """(bank, motion) -> recorded travel replacing the LMT root travel (mhw_turns.travel_override)."""
    import math
    tracks = mhw_turns.recorded_travel(em)
    out = {}
    for b, m in wanted:
        mot = mhw_clips._lmt(em, "00", b).get(m)
        if mot is None:
            continue
        rt = {t.usage % 3: t for t in mot.tracks if t.bone == -1}

        def lmt_xz(fr, rt=rt, mot=mot):
            if 1 not in rt:
                return 0.0
            p0, p1 = mhw_lmt.sample(rt[1], 0), mhw_lmt.sample(rt[1], min(fr, mot.frames))
            return math.hypot(p1[0] - p0[0], p1[2] - p0[2]) / 100
        o = mhw_turns.travel_override(em, b, m, lmt_xz, tracks)
        if o is not None:
            out[(b, m)] = o
    return out


def chain_reach(em, seq, meta, hit_report, contacts=None):
    """(min, max) target distance (m, centre to centre) at which a chain's melee hits connect: where its hitting parts
    are during their hit windows, in the body's frame (pose relative to the root) plus the root travel the clips apply
    up to that moment (recorded MHW travel where it replaces the LMT). None when the chain has no melee window.
    Calibrated in game 2026-11-02: the BITE strike 2:1 hit only at 4 m; the old hand-made range 4-9 m whiffed."""
    import numpy as np
    import mhw_preview
    by_clip = {h["clip"]: h for h in hit_report if h.get("windows") and h["kind"] not in ("fireball", "roar", "wind")}
    # the chain's main strike: the clip MHW connected with most (lab contacts); the opener must start in its reach
    counted = [(len((contacts or {}).get(mhw_clips.clip_id(b_, m_), [])), mhw_clips.clip_id(b_, m_)) for b_, m_, _ in seq
               if mhw_clips.clip_id(b_, m_) in by_clip]
    if counted and max(counted)[0] > 0:
        main = max(counted)[1]
        by_clip = {main: by_clip[main]}
    reach, t0, base, widest = [], 0.0, np.zeros(2), 0.0
    for bank, motion, cancel in seq:
        cid = mhw_clips.clip_id(bank, motion)
        m = meta.get(cid)
        if m is None:
            break
        h = by_clip.get(cid)
        rx = m.get("root_xz") or [[0.0, 0.0]]
        step = 1.0 / mhw_clips.FPS
        if h:
            banks, (skel, remap) = mhw_hits._load(em, bank)
            mot = banks[motion]
            rt = {t.usage % 3: t for t in mot.tracks if t.bone == -1}
            parts = mhw_hits.SHAPES[h["kind"]][0]
            radius = max(r for _, _, r in parts)
            widest = max(widest, radius)
            nodes = sorted({mhw_hits._node(em, n) for a, b_, _ in parts for n in (a, b_) if n})
            # MHW's recorded contact frames (lab hit pass) where it has them: a whole hit window also covers the
            # wind-up; the windows otherwise
            times = sorted({round(max(0.0, (f + d) / mhw_clips.SRC_FPS), 4) for f in (contacts or {}).get(cid, []) for d in (-2, 0, 2)})
            if not times:
                times = [t for w0, w1 in h["windows"] for t in np.arange(w0, w1 + 1e-6, 1.0 / 30)]
            for t in times:
                if True:
                    f = min(float(mot.frames), t * mhw_clips.SRC_FPS)
                    world = mhw_preview.pose(skel, remap, mot, f)
                    root = np.eye(4)
                    if 0 in rt:
                        root[:3, :3] = mhw_preview.quat_rows(np.array(mhw_lmt.sample(rt[0], f)))
                    if 1 in rt:
                        root[3, :3] = mhw_lmt.sample(rt[1], f)[:3]
                    inv = np.linalg.inv(root)
                    i = min(len(rx) - 1, int(round(t / step)))
                    for n in nodes:
                        p = (world[n - 1] @ inv)[3, :3] * 0.01          # part in the root's frame (m), MHW axes
                        fwd = p[2] - (base[1] + rx[i][1])               # MHW +Z forward; root_xz z = -forward
                        side = p[0] + base[0] + rx[i][0]                 # Nightreign x = MHW x (only Z mirrors)
                        reach.append(float(np.hypot(fwd, side)))        # radial: spins reach all round
        end = cancel if cancel > 0 else m["duration"]
        i = min(len(rx) - 1, int(round(end / step)))
        base = base + np.array(rx[i])
        t0 += end
    if not reach:
        return None
    # centred on the median contact distance: the extremes are stray contacts (a hunter walking into a recovery
    # pose), and the strike connects reliably only around where MHW's own hits happened
    mid = float(np.median(reach))
    return round(max(0.0, mid - 0.8 * widest), 1), round(mid + 0.6 * widest, 1)


def in_air(name, cfg):
    """A chain of the flight table: "AIR ..." or a landing (it starts airborne)."""
    return name.startswith("AIR ") or name in cfg.get("air", {}).get("landing", ())


def flight_altitude(em, cfg, loco_motion, attack_chains):
    """The monster's flight altitude (m) in ANIMATION terms: MHW holds a flying monster this high in the world position
    and plays its flight motions relative to it. The fly idle's own root height when it carries it (Rathalos /
    Bazelgeuse 1:1: 4.0 m); else where its take-offs end and its landings start (Teostra take-off 1:8 ends at 5.2 m,
    landing 1:5 starts at 5.2 m; Nergigante 5.3 / 6.0 m)."""
    def rh(bm):
        try:
            return mhw_clips.root_height(em, *bm)
        except (OSError, KeyError, ValueError):
            return None
    idle = loco_motion.get("air_idle")
    r = rh(tuple(idle)) if idle else None
    if r and min(r) >= 2.0:
        return round(min(r), 2)
    ends = []
    for name, seq, *_ in attack_chains:
        raw = name[4:] if name.startswith("AIR ") else name
        if not seq:
            continue
        if raw in TAKES_OFF:
            r = rh(seq[-1][:2])
            if r and r[-1] >= 2.0:
                ends.append(r[-1])
        if raw in LANDS or raw.endswith("LANDING") or name in cfg.get("air", {}).get("landing", ()):
            r = rh(seq[0][:2])
            if r and r[0] >= 2.0:
                ends.append(r[0])
    return round(statistics.median(ends), 2) if ends else 5.0


def flight_lift(em, cfg, loco_motion, attack_chains, families):
    """(bank, motion) -> (start, end) metres added to the clip's height over its length: the part of MHW's flight
    altitude the animation does not carry. MHW keeps a flying monster at its altitude in the world position, and most
    flight motions keep the root on the ground (Teostra's hover 1:1, Bazelgeuse's glide 1:108, Rathalos's flying breath
    0:61: root 0). The old lift came from the lab's WORLD heights, which are absolute: in quests whose floor is not at 0
    (Teostra -20.7 m, Vaal Hazak -115 m, Great Jagras +44 m) nothing was lifted, so flyers rose with the take-off, then
    snapped to the ground and flew there ("go up for a second then teleport down", owner 2026-11-08).
    Now from the chains themselves: every chain played in flight starts at the altitude, a take-off ends there, a
    landing ends on the ground; the offset between where the animation's root is and where the monster must be is
    spread over the chain (continuous across its clips). Flight locomotion / turns hold the altitude."""
    alt = flight_altitude(em, cfg, loco_motion, attack_chains)
    landing_names = set(cfg.get("air", {}).get("landing", ()))
    cache = {}

    def rh(bm):
        if bm not in cache:
            try:
                cache[bm] = mhw_clips.root_height(em, *bm)
            except (OSError, KeyError, ValueError):
                cache[bm] = None
        return cache[bm]

    def dur(bm):
        try:
            mot = mhw_clips._lmt(em, "00", bm[0]).get(bm[1])
            return max(0.05, float(mot.frames) / mhw_clips.SRC_FPS) if mot else 1.0
        except (OSError, KeyError, ValueError):
            return 1.0
    out, ground = {}, set()
    for k, v in loco_motion.items():
        if not k.startswith("air_") and k != "hurt":
            ground.add(tuple(v))
    planned, fixed = [], {}
    for name, seq, *_ in attack_chains:
        raw = name[4:] if name.startswith("AIR ") else name
        roots = [rh((b_, m_)) for b_, m_, _ in seq]
        if not seq or any(r is None for r in roots):
            continue
        lands = raw in LANDS or raw.endswith("LANDING") or name in landing_names
        s_air = in_air(name, cfg) or lands
        # the animation itself comes down (a dive that ends on the ground) / goes up and stays there
        if s_air and not lands and raw not in TAKES_OFF and max(roots[0]) >= 2.0 and roots[-1][-1] < 0.5:
            lands = True
            LANDS.add(raw)
        if not s_air and raw not in TAKES_OFF and roots[-1][-1] >= 2.0:
            TAKES_OFF.add(raw)
        e_air = raw in TAKES_OFF or (s_air and not lands)
        planned.append((not (s_air and e_air), seq, roots, s_air, e_air))
        fixed[id(seq)] = cfg.get("chain_heights", {}).get(raw, {})
    # chains flown whole first: a clip shared with a take-off / landing / ground chain keeps their (steady) altitude
    for _, seq, roots, s_air, e_air in sorted(planned, key=lambda x: x[0]):
        steady = s_air and e_air
        # height the monster must have at each clip boundary: the state's altitude at the chain's ends; inside, where the
        # animations put it (an 8 m dive pose next to a ground-level glide loop: Bazelgeuse's kamikaze 8:17 -> 8:31),
        # never below the altitude while the chain is flown whole
        # a ground chain whose first clip is posed high launches itself (Bazelgeuse's kamikaze 8:17 at 8.2 m, its fall
        # press 8:182): its own root, not dragged to the ground
        targets = [alt if s_air else (roots[0][0] if max(roots[0]) >= 2.0 else 0.0)]
        for k in range(len(seq) - 1):
            a_, b_ = roots[k], roots[k + 1]
            high = max(a_) >= 2.0 or max(b_) >= 2.0
            nat = max(a_[-1], b_[0]) if high else a_[-1]
            if s_air and not e_air and nat < 0:  # a fall whose motions only pose the body: the engine drops it, evenly
                ground_k = next((i for i in range(k + 1, len(seq)) if roots[i][0] >= -0.5), len(seq) - 1)
                nat = targets[-1] * (1 - 1 / max(1, ground_k - k))
            targets.append(fixed[id(seq)].get(k, max(alt, nat) if steady else nat))
        targets.append(alt if e_air else 0.0)
        for k, ((b_, m_, c_), r) in enumerate(zip(seq, roots)):
            d = dur((b_, m_))
            span = c_ if c_ and c_ > 0 else d
            o_a = targets[k] - r[0]
            # the end target is reached at the cut point; the clip runs on past it
            r_cut = r[min(len(r) - 1, int(round(len(r) * min(1.0, span / d))) - 1)] if len(r) > 1 else r[-1]
            o_cut = targets[k + 1] - r_cut
            early = d > 1.5 * span  # cut long before its end: ramp up to the cut, then hold
            o_e = o_cut if early else o_a + (o_cut - o_a) * d / max(0.05, span)
            if max(abs(o_a), abs(o_e)) >= 0.3:
                out.setdefault((b_, m_), (round(o_a, 2), round(o_e, 2), *([round(span / d, 4)] if early else [])))
            elif not s_air and not e_air and max(targets) < 0.3 and max(max(r_) for r_ in roots) < 2.0:
                ground.add((b_, m_))  # a plain ground chain: its clips stay on the ground
    for k, v in loco_motion.items():  # flight locomotion / turns hold the altitude
        if k.startswith("air_"):
            r = rh(tuple(v))
            if r is not None:  # a loop / turn shared with a take-off chain must not keep that chain's ramp (Bazelgeuse's hover popped 1 m per cycle)
                out.pop(tuple(v), None)
                if abs(alt - r[0]) >= 0.3 or abs(alt - r[-1]) >= 0.3:
                    out[tuple(v)] = (round(alt - r[0], 2), round(alt - r[-1], 2))
    for rec, fam in families.items():  # variant family members share the recorded member's lift
        if rec in out:
            for _, bm in fam:
                out.setdefault(bm, out[rec])
    conflicts = sorted(bm for bm in out if bm in ground)
    for bm in conflicts:  # a motion the ground fight plays too stays on the ground (one clip per motion)
        out.pop(bm)
    return out, alt, conflicts


def flight_lift_recorded(em, wanted, heights, families, air_motions):
    """(bank, motion) -> metres added to the clip's height: the part of MHW's flight altitude the animation does not
    carry. The lab's world height includes the root track (fly idle 1:1: root 4.0 m, recorded 4.0 m; low tail sweeps
    2:181 / 2:182 likewise), but most flying attacks keep the root near the ground and MHW holds them up (flying breath
    0:61: root 0, recorded 4.0; kicks 2:166-2:168: root 2.0, recorded 3.9). Lift = recorded lowest height - the root's
    lowest height, for motions of the air chains (between take-off and landing) MHW only plays airborne; a family member
    the lab never recorded takes its recorded members' height."""
    out = {}
    for bm in wanted:
        if bm not in air_motions:
            continue
        state = mhw_turns.airborne(heights, *bm)
        fam = next((f for f in families.values() if any(m == bm for _, m in f)), [])
        # a family shares one flight state: its lowest recorded height (Rathalos 0:47 was only caught high, at 9.7 m)
        known = [heights[f"{b}:{m}"][1] for _, (b, m) in fam if mhw_turns.airborne(heights, b, m)]
        if state is False or (state is None and not known):
            continue
        low = [0, min(known + ([heights[f"{bm[0]}:{bm[1]}"][1]] if state else [])), 0]
        root = mhw_clips.root_height(em, *bm)
        if root is None:
            continue
        lift = round(low[1] - min(root), 2)
        if lift >= 0.5:
            out[bm] = lift
    return out


def turn_profiles(em, cfg, meta, families):
    """clip id -> animations.json 'turn' (mhw_turns.profile): how the heading follows each clip (boss_ai clip turning).
    Locomotion loops have none (the controller steers walks / runs)."""
    records = mhw_turns.recorded_instances(em)
    air = cfg.get("air", {})
    loco = {mhw_clips.clip_id(*v) for v in [*cfg["loco"].values(), *air.get("loco", {}).values()]}
    turn_clips = {mhw_clips.clip_id(*v) for v in [*cfg["turn"].values(), *air.get("turn", {}).values()]}
    out = {}
    for cid, m in meta.items():
        if cid in loco:
            continue
        p = mhw_turns.profile(em, m["bank"], m["motion"], m["duration"], m.get("yaw_curve", {}).get("rad", []), records,
                              is_turn=cid in turn_clips)
        if p:
            out[cid] = p
    # variant family members the lab never saw turning share the recorded member's aim window
    for rec, fam in families.items():
        src = out.get(mhw_clips.clip_id(*rec))
        if not src or "window" not in src:
            continue
        for _, bm in fam:
            cid = mhw_clips.clip_id(*bm)
            if cid in meta and "window" not in out.get(cid, {}):
                out[cid] = mhw_turns.aim_window(*src["window"], meta[cid]["duration"], f"family of {rec[0]}:{rec[1]}: {src['source']}")
    return out


def blend_events(em, cfg, meta, attack_chains, families):
    """clip id -> TAE blend seconds. MHW blends a motion change over max(the new motion's 'in', the old motion's 'out')
    default interpolation frames (.mbd, 60 fps): a chain's seamless joints are 0 (VERTICAL_KICK 2:26 -> 2:27 -> 2:28:
    out 0 / in 0), most starts 10 frames. Openers follow locomotion / turns (out 10)."""
    frames = mhw_clips.blend_frames(em)

    def io(cid):
        return frames.get(divmod(cid - 10000, 1000), (10, 10))
    air = cfg.get("air", {})
    entry = {mhw_clips.clip_id(*v) for k, v in [*cfg["loco"].items(), *air.get("loco", {}).items()]
             if k in ("idle", "walk", "run", "back")} | \
            {mhw_clips.clip_id(*v) for v in [*cfg["turn"].values(), *air.get("turn", {}).values()]}
    preds = {}
    for _, seq, *_ in attack_chains:
        groups = [[mhw_clips.clip_id(b, m)] + [mhw_clips.clip_id(*bm) for _, bm in families.get((b, m), [])] for b, m, _ in seq]
        for k, group in enumerate(groups):
            for cid in group:
                preds.setdefault(cid, set()).update(groups[k - 1] if k else entry)
    out = {}
    for cid in meta:
        before = preds.get(cid) or entry
        n = max([io(cid)[0]] + [io(p)[1] for p in before if p in meta])
        if n > 0:
            out[cid] = round(n / 60.0, 4)
    return out


def build(em, install=False):
    if em in MONSTERS:
        cfg = MONSTERS[em]
    else:  # roster monster without a hand entry: drafted from its recording (tools/mhw/mhw_autocfg.py)
        import mhw_autocfg
        cfg = mhw_autocfg.draft(em)
        for n in cfg["_notes"]:
            print("draft:", n, flush=True)
    dst, size = cfg["dst"], cfg["size"]
    src = mhw_extract.extract(em, dst)
    actions = json.loads((ROOT / f"extracted/mhw/reflab/{em}_actions.json").read_text())
    import mhw_takes
    import mhw_tree
    cfg = {**cfg, "follow": dict(cfg.get("follow", {})), "turn": dict(cfg["turn"]), "loco": dict(cfg["loco"])}
    if cfg.get("think"):
        cfg["think"] = {**cfg["think"], "alias": dict(cfg["think"].get("alias", {}))}
    if "air" in cfg:
        cfg["air"] = {**cfg["air"], "loco": dict(cfg["air"]["loco"]), "turn": dict(cfg["air"].get("turn", {}))}
    # chains rebuilt from the raw sessions with the animation tree resolved (mhw_takes.py); else the reviewed trees
    tree_names = mhw_takes.apply(em, cfg, actions) or mhw_tree.apply(em, cfg, actions)
    mhw_takes.locomotion(em, cfg)
    import mhw_tune
    mhw_tune.apply(em, cfg)
    air = cfg.get("air", {})
    loco_motion = {**cfg["loco"], **cfg["turn"], **{f"air_{k}": v for k, v in {**air.get("loco", {}), **air.get("turn", {})}.items()}}
    for v_, table_ in (cfg.get("think") or {}).get("stances", {}).get("tables", {}).items():  # Fatalis on two / four legs
        loco_motion.update({f"st{v_}_{k}": bm for k, bm in {**table_["loco"], **table_["turn"]}.items()})
    think = cfg.get("think")
    if think:  # MHW's own think tables choose the actions (mhw_think.py / src/lab/mhw_think.cpp)
        import mhw_dtt
        import mhw_roster
        import mhw_thk
        # one naming for recordings and tables: the Leviathon dump of the monster's MonsterType (the lab's own class
        # name dump spells some differently, JUMP_ATTACK2 vs JUMP_ATTACK_2)
        table_names = mhw_thk.action_names(mhw_roster.action_table(em))
        for k, rec in actions.items():
            if k.isdigit() and int(k) in table_names:
                rec["name"] = table_names[int(k)]
                for seg in rec.get("sequence", []):
                    seg["action_name"] = table_names.get(seg["action"], seg["action_name"])
        # rage / stamina from the monster's own tables (High Rank record) unless the config gives them
        rage, stamina = mhw_dtt.think_data(em)
        think = {**think}
        if "rage" not in think:
            think["rage"] = {k: rage[k] for k in ("trigger", "duration_s", "hp_mult")} if rage["trigger"] > 0 else None
        if think.get("parts") == "poedb":  # community part table (mhw_poedb.py); names estimated from part order
            import mhw_poedb
            hp_base, think["parts"] = mhw_poedb.think_parts(em, "air" in cfg)
            think.setdefault("hp_base", hp_base)
        think["parts"] = [*think["parts"], *think.get("extra_parts", ())]
        if "stamina" not in think:
            think["stamina"] = ({**stamina, "exhaust_per_topple": think.get("exhaust_per_topple", 120)}
                                if stamina["max"][0] > 0 and stamina["tired_s"] > 0 else None)
        TAKES_OFF.update(think.get("takes_off", ()))  # drafted flyers: their own take-off / landing names
        LANDS.update(think.get("lands", ()))
        GROUND_ISSUED.update(think.get("from_ground", ()))
        if "air" in cfg:
            air_only, ground_only = think_flight_sets(em, think)
            # a take-off is picked on the ground even when named *_FLY; a landing in the air
            AIR_ISSUED.update(n for n in air_only if n not in TAKES_OFF and n not in GROUND_ISSUED)
            GROUND_ISSUED.update(n for n in ground_only if n not in LANDS and not n.endswith("LANDING"))
            print(f"{em}: think picks {len(air_only)} actions only in flight, {len(ground_only)} only on the ground")
        cfg = think_config(em, {**cfg, "think": think}, actions)
    attack_chains = chains(actions, cfg)
    heights = mhw_turns.recorded_heights(em)
    # target-angle variant families of every chain motion: (bank, motion) -> [(turn deg, (bank, motion))]
    # A chain's follow-up starts after the opener has aimed: it plays its own triple's 0-degree member (the recorded
    # NORMAL_BREATH shot 0:59 is the -90 one -> 0:58), so only openers carry a family (graph request slots are few).
    zeroed = {}  # (bank, motion) played -> the recorded one (hit data, action name)
    fixed_chains = []
    for name, s, lo, hi, w in attack_chains:
        out = []
        for k, (b, m, c) in enumerate(s):
            fam = mhw_turns.family(em, b, m, heights=heights) if k and name.removeprefix("AIR ") not in tree_names else []
            if fam:
                tri = fam[:3] if any(mm == m for _, mm in fam[:3]) else fam[3:]
                if tri[0][1] != m:
                    zeroed[(b, tri[0][1])] = (b, m)
                    m = tri[0][1]
            out.append((b, m, c))
        fixed_chains.append((name, out, lo, hi, w))
    attack_chains = fixed_chains
    # a recorded motion the monster's own LMT banks lack (shared banks, e.g. 0:88 after the back-step breath) ends its
    # chain, before any clip is made of the motions after it (graph request slots are few)
    def in_banks(b_, m_):
        try:
            return mhw_clips._lmt(em, "00", b_).get(m_) is not None
        except (OSError, KeyError, ValueError):
            return False
    pre = []
    for name, seq, lo, hi, w in attack_chains:
        if think:  # a wind-up from a shared bank (SCRATCH_FLY 0:64, KICK_PROGRESS_FLY_S_RANGE_L 0:80): the attack stays
            while seq and not in_banks(*seq[0][:2]):
                seq = seq[1:]
        n = next((k for k, (bk, mo, _) in enumerate(seq) if not in_banks(bk, mo)), len(seq))
        if n and (n == len(seq) or not name.startswith("AIR ")):  # a cut air chain would leave it hovering
            pre.append((name, seq[:n], lo, hi, w))
    attack_chains = pre
    families = {}
    for chain_name, s, *_ in attack_chains:
        b, m, _ = s[0]
        if chain_name.removeprefix("AIR ") in tree_names:
            families.setdefault((b, m), [])  # tree already resolved, no inferred neighbours
            continue
        if (b, m) not in families:
            fam = [(t, (b, mm)) for t, mm in mhw_turns.family(em, b, m, heights=heights)]
            if think:  # one 0-degree member per family (both triples start with one; graph slots)
                fam = [f for k, f in enumerate(fam) if f[0] != 0 or all(g[0] != 0 for g in fam[:k])]
            families[(b, m)] = fam
    # the opener's angle variants from its animation-tree node, each with the follow-ups of its own side; the most picked
    # actions first, as long as the graph has request slots
    base_ = {m for m in loco_motion.values()} | {(b, m) for _, s, *_ in attack_chains for b, m, _ in s} | {bm for fam in families.values() for _, bm in fam}
    base_ |= {tuple(x) for x in cfg.get("extra_clips", ())}
    side_chain, fan_left = {}, []
    if cfg.get("_fans"):
        weight = mhw_takes.pick_weights(em)
        room = cfg.get("clip_budget", 106) - len(base_)
        order = sorted(attack_chains, key=lambda c: -weight.get(c[0].removeprefix("AIR "), 0))
        for ring in (90, 180):
            for chain_name, s, *_ in order:
                name_, first_ = chain_name.removeprefix("AIR "), tuple(s[0][:2])
                for deg, bm, then in cfg["_fans"].get(name_, []):
                    if abs(deg) != ring and not (ring == 90 and deg == 0) or not in_banks(*bm):
                        continue
                    if bm in side_chain or (deg == 0 and bm != first_):
                        continue
                    then = then[:len(s) - 1]
                    new = {bm, *then} - base_
                    if weight.get(name_, 0) <= 0 and new or len(new) > room:
                        fan_left.append(f"{name_} {deg:+d}")
                        continue
                    base_ |= new
                    room -= len(new)
                    side_chain[bm] = then
                    fam_ = families.setdefault(first_, [])
                    if not any(x == bm for _, x in fam_):
                        fam_.append((float(deg), bm))
        for fam_ in families.values():  # the opener itself answers the angles nobody else does
            if fam_ and all(d for d, _ in fam_):
                fam_.sort(key=lambda f: abs(f[0]))
        print(f"{em}: {len(base_)} motions, {sum(len(f) for f in families.values())} angle variants, {len(fan_left)} left out (slots / never picked)")
    wanted = sorted(base_)
    for old in (src / "clips").glob("*.json") if (src / "clips").exists() else []:
        old.unlink()
    (src / "clips.json").unlink(missing_ok=True)
    # take-off / fly idle / landing carry their own height (lift 0 by the formula)
    air_motions = {(b_, m_) for name, s_, *_ in attack_chains if in_air(name, cfg) for b_, m_, _ in s_}
    air_motions |= {v for k, v in loco_motion.items() if k.startswith("air_")}
    air_motions |= {bm for k_, fam in families.items() if k_ in air_motions for _, bm in fam}
    lift, fly_alt, lift_conflicts = flight_lift(em, cfg, loco_motion, attack_chains, families) if "air" in cfg else ({}, 0.0, [])
    if fly_alt and cfg.get("think") is not None:  # vertical distance checks use the altitude the clips now fly at
        cfg["think"]["fly_height_m"] = fly_alt
    travel = travel_overrides(em, wanted)
    for bm, speed in cfg.get("travel_synth", {}).items():  # m/s straight ahead (x right, z = -forward)
        bm = tuple(bm)
        mot = mhw_clips._lmt(em, "00", bm[0]).get(bm[1])
        if bm in wanted and mot is not None:
            travel[bm] = [[f, 0.0, round(-speed * f / mhw_clips.SRC_FPS, 4)] for f in range(0, int(mot.frames) + 1)]
    meta = mhw_clips.convert(em, wanted, src, in_place=set(cfg["turn"].values()) if cfg.get("turn_in_place", True) else set(),
                             lift=lift, travel=travel, fin_idle=mhw_clips.clip_id(*cfg["loco"]["idle"]) if em == "em100" else None)
    meta = {int(k): v for k, v in meta.items()}
    turns = turn_profiles(em, cfg, meta, families)
    blends = blend_events(em, cfg, meta, attack_chains, families)
    # a recorded motion the monster's own LMT banks lack (shared banks, e.g. 0:88 after the back-step breath) ends its chain
    cut = []
    for name, seq, lo, hi, w in attack_chains:
        n = next((k for k, (bk, mo, _) in enumerate(seq) if mhw_clips.clip_id(bk, mo) not in meta), len(seq))
        if n and (n == len(seq) or not name.startswith("AIR ")):  # a cut air chain would leave it hovering
            cut.append((name, seq[:n], lo, hi, w))
    attack_chains = cut
    manifest = [{"anim_id": cid, "duration": m["duration"], "source_entry": m["name"], "status": "ok"} for cid, m in sorted(meta.items())]
    (src / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}))
    loco = {k: mhw_clips.clip_id(*v) for k, v in loco_motion.items()}
    graph_loco = {k: v for k, v in loco.items() if not k.startswith("air_")}
    graph_loco.update(stun=loco["hurt"], spawn=None)

    work = ROOT / "extracted/mhw/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build(cfg["key"], work)
    report = {"model": em, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        if b.nr("list", rf"^/chr/{dst}\.").stdout.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((src / "model.json").read_text())
        dummy = mhw_hits.add_dummies(em, model)
        # (bank, motion) -> the em001 action that plays it (a recorded segment of that action itself)
        motion_actions = {}
        for own in (True, False):  # segments of the recorded action itself first, then any recording
            for rec_id, rec in actions.items():
                for seg in rec["sequence"]:
                    if own == (seg["action"] == int(rec_id)):
                        motion_actions.setdefault((seg["bank"], seg["motion"]), seg["action_name"])
        hit_alias = {}  # variant member -> the recorded member (its action name and recorded release frames)
        for played, recorded in zeroed.items():
            if recorded in motion_actions:
                motion_actions.setdefault(played, motion_actions[recorded])
            hit_alias[f"{played[0]}:{played[1]}"] = f"{recorded[0]}:{recorded[1]}"
        for rec_motion, fam in families.items():
            for _, member in fam:
                if rec_motion in motion_actions:
                    motion_actions.setdefault(member, motion_actions[rec_motion])
                hit_alias.setdefault(f"{member[0]}:{member[1]}", f"{rec_motion[0]}:{rec_motion[1]}")
        for chain_name, seq, *_ in attack_chains:  # the other side's follow-ups hit as the chain's own ones
            for _, member in families.get(tuple(seq[0][:2]), []):
                for own_, twin_ in zip(seq[1:], side_chain.get(member, [])):
                    motion_actions.setdefault(twin_, motion_actions.get(tuple(own_[:2]), chain_name.removeprefix("AIR ")))
                    if tuple(own_[:2]) != twin_:
                        hit_alias.setdefault(f"{twin_[0]}:{twin_[1]}", f"{own_[0]}:{own_[1]}")
        attack_motions = list(dict.fromkeys([(bk, mo) for _, seq, *_ in attack_chains for bk, mo, _ in seq]
                                            + [bm for fam in families.values() for _, bm in fam]
                                            + [bm for then in side_chain.values() for bm in then]))
        attack_motions = [bm for bm in attack_motions if mhw_clips.clip_id(*bm) in meta]
        aimed, aim_variants = [], {}
        sources, tae_events, hit_report = mhw_hits.plan(em, cfg, attack_motions, motion_actions, dummy, cfg["damage"],
                                                        extra_dummies=aimed, hit_alias=hit_alias, lift=lift,
                                                        aim_variants=aim_variants,
                                                        aim_bands=(think or {}).get("aim_bands"))
        import mhw_mines
        cfg["_mines"] = mhw_mines.block(em, attack_motions, motion_actions, lift, tae_events, hit_report)  # the DLL drops them
        cfg["_mines"] = mhw_mines.attach_bursts(em, attack_motions, motion_actions, lift, tae_events, hit_report, cfg["_mines"])
        # distance-aimed fireball copies: same motion under another id (the clip file name is the id)
        for cid, variants in aim_variants.items():
            for vid, _, _ in variants:
                clip = json.loads((src / "clips" / f"{cid}.json").read_text())
                clip.update(nr_name=f"a000_{vid:06d}", anim_id=vid)  # the clip names itself (nr-anims)
                (src / "clips" / f"{vid}.json").write_text(json.dumps(clip))
                meta[vid] = dict(meta[cid])
                if cid in turns:
                    turns[vid] = turns[cid]
                if cid in blends:
                    blends[vid] = blends[cid]
        manifest = [{"anim_id": cid, "duration": m["duration"], "source_entry": m["name"], "status": "ok"} for cid, m in sorted(meta.items())]
        (src / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}))
        report["aim_variants"] = {str(k): v for k, v in aim_variants.items()}
        model["dummies"] += aimed
        report["aimed_muzzles"] = aimed
        r2.separate_attack_windows(tae_events)
        extra_attacks, break_ids, wall_ids, part_draw = {}, {}, {}, {}
        for bm, then in cfg.get("wall", {}).items():
            wall_ids[tuple(bm)] = []
            for (b_, m_), cut in then:
                aid = 970000 + len(extra_attacks)
                extra_attacks[aid] = (mhw_clips.clip_id(b_, m_), cut)
                wall_ids[tuple(bm)].append(aid)
        base_flinch = next((s for n_, s, *_ in attack_chains if n_ == (think or {}).get("reactions", {}).get("flinch")), None)
        def copy_clip(src_id, cid):
            clip = json.loads((src / "clips" / f"{src_id}.json").read_text())
            clip.update(nr_name=f"a000_{cid:06d}", anim_id=cid)
            (src / "clips" / f"{cid}.json").write_text(json.dumps(clip))
            for table_ in (meta, turns, blends):
                if src_id in table_:
                    table_[cid] = dict(table_[src_id]) if isinstance(table_[src_id], dict) else table_[src_id]
            if cid in blends:
                tae_events.setdefault(cid, []).insert(0, {"type": 16, "start": 0.0, "end": blends[cid]})
        look = mhw_extract.LOOK_EVENTS.get(em, {})
        if look.get("copy"):  # a state change nothing in the tables plays: its own copy of a clip (mode "set_attack")
            src_id = mhw_clips.clip_id(*look["copy"])
            copy_clip(src_id, 690000 + src_id % 10000)
            set_attack = 970000 + len(extra_attacks)
            extra_attacks[set_attack] = (690000 + src_id % 10000, 0.0)
            for mode_ in think["modes"]:
                if mode_["fn"] == look["mode"]:
                    mode_["set_attack"] = set_attack
        for part, by_stance in ((think or {}).get("break_motions") or {}).items():
            on = {str(model["part_masks"][part][0]): 0, str(model["part_masks"][part][1]): 1}
            for stance, bm in by_stance.items():
                if bm is None:  # no motion of its own: a copy of the flinch, so the mesh swap is this part's alone
                    if base_flinch is None:
                        continue
                    src_id = mhw_clips.clip_id(*base_flinch[0][:2])
                    cid = 600000 + 10000 * len(break_ids) + src_id % 10000
                    copy_clip(src_id, cid)
                else:
                    cid = mhw_clips.clip_id(*bm)
                aid = 970000 + len(extra_attacks)
                extra_attacks[aid] = (cid, 0.0)
                break_ids.setdefault(part, {})[str(stance)] = aid
                part_draw[str(cid)] = [{"start": 0.1, "end": meta[cid]["duration"], "masks": on}]
        if "head" in model.get("part_masks", {}) and "head" not in break_ids:  # the head's own knock-down swaps its mesh
            on = {str(model["part_masks"]["head"][0]): 0, str(model["part_masks"]["head"][1]): 1}
            for key in ("head_break", "head_break@1"):
                s = next((s for n_, s, *_ in attack_chains if n_ == think["reactions"].get(key)), None)
                if s:
                    cid = mhw_clips.clip_id(*s[0][:2])
                    part_draw[str(cid)] = [{"start": 0.1, "end": meta[cid]["duration"], "masks": on}]
        manifest = [{"anim_id": cid, "duration": m["duration"], "source_entry": m["name"], "status": "ok"} for cid, m in sorted(meta.items())]
        (src / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}))
        for cid, seconds in blends.items():  # TAE 16 'Blend': MHW's interpolation into the motion (.mbd)
            tae_events.setdefault(cid, []).insert(0, {"type": 16, "start": 0.0, "end": seconds})
        for bm in cfg.get("pass_through", []):  # TAE 0 jump table 50: Disable Character Capsule Collision
            cid = mhw_clips.clip_id(*bm)
            if cid in meta:
                tae_events.setdefault(cid, []).append({"type": 0, "start": 0.0, "end": round(meta[cid]["duration"], 4),
                                                       "set": [{"offset": 0, "i32": 50}]})
        report["blends"] = {str(k): v for k, v in sorted(blends.items())}
        report["turns"] = {str(k): {kk: vv for kk, vv in v.items() if kk != "yaw_curve"} for k, v in sorted(turns.items())}
        report["flight_lift"] = {f"{b}:{m}": v for (b, m), v in sorted(lift.items())}
        report["flight_altitude_m"] = fly_alt
        report["flight_lift_ground_conflicts"] = [f"{b}:{m}" for b, m in lift_conflicts]
        report["families"] = {f"{b}:{m}": [f"{bb}:{mm} ({t:+.0f})" for t, (bb, mm) in fam] for (b, m), fam in families.items() if fam}
        report["hits"] = hit_report
        # melee chains start where their hits connect (computed reach), not at hand-made ranges
        lab_hits = mhw_hits.summarize_hits(em) if (mhw_hits.LAB / em).is_dir() else {}
        contacts = {}
        for key, v in lab_hits.items():
            b_, m_ = (int(x) for x in key.split(":"))
            contacts[mhw_clips.clip_id(b_, m_)] = v["frames"]
        for alias, recorded in hit_alias.items():
            b_, m_ = (int(x) for x in alias.split(":"))
            if recorded in lab_hits:
                contacts.setdefault(mhw_clips.clip_id(b_, m_), lab_hits[recorded]["frames"])
        ranged = []
        for name, seq, lo, hi, w in ([] if think else attack_chains):
            kinds = {h["kind"] for h in hit_report if h["clip"] in {mhw_clips.clip_id(b_, m_) for b_, m_, _ in seq}}
            r = chain_reach(em, seq, meta, hit_report, contacts) if kinds and kinds <= {"bite", "tail", "kick", "limbs", "wing"} else None
            ranged.append((name, seq, *(r or (lo, hi)), w))
            report.setdefault("reach", {})[name] = {"configured": [lo, hi], "computed": r}
        attack_chains = attack_chains if think else ranged
        graph_roles, _ = r2.roles(graph_loco, size, "none")
        if em == "em100":
            import mhw_fins
            mhw_fins.attach(src / "clips", meta, tae_events, turns, loco["idle"])
            manifest = [{"anim_id": cid, "duration": m["duration"], "source_entry": m["name"], "status": "ok"}
                        for cid, m in sorted(meta.items())]
            (src / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}))
        clip_dir = work / "clips"
        shutil.copytree(src / "clips", clip_dir)
        nr_clips = work / "nr_clips"
        b.nr("nr-anims", clip_dir, dst, nr_clips)
        donor = work / "donor"
        for name in (f"{sek.CHR_DONOR}.chrbnd", f"{sek.CHR_DONOR}.anibnd", f"{sek.CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = sek.BEHAVIOR_DONOR[size]
        b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{sek.TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{sek.TEMPLATE_DONOR[size]}.tae"
        dchr = donor / f"{sek.CHR_DONOR}.chrbnd.dcx.unpacked"
        danim = donor / f"{sek.CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", sek.CHR_DONOR, dst, stage)
        b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]
        (work / "model.json").write_text(json.dumps(model))
        b.nr("unity-model", work / "model.json", src / "textures", donor / f"{sek.CHR_DONOR}.chrbnd.dcx", work, dst)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "skeleton.json", dst, work / "skeleton.hkx")
        physics = "fitted-capsules"
        shutil.copy2(src / "skeleton.json", work / "skeleton.json")
        # hurtboxes: leg / foot capsules first (lowest 35 % of the mesh), owner 2026-12-13 "legs need a hitbox" (all 19)
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", work, work / "ragdoll_source.json", "--min-share", "0.003",
                       "--max-bodies", "40", "--low-band", "0.35", "--low-max", "16", allow_fail=True).returncode
        # the monster's own hurt volumes replace the fitted capsules (fid24); the fitted ones stay without them
        import mhw_hurt
        if ok:
            bodies = mhw_hurt.build(em, work, work / "ragdoll_source.json")
            report["hurt_source"] = f"MHW hurt volumes, {bodies} bodies" if bodies else "fitted to the skin"
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{sek.CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx",
                             work / "physics.hkx", allow_fail=True).returncode
        if not ok:
            physics = "native-preview"
            b.nr("nr-physics-preview", dchr / f"{sek.CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["physics"] = physics
        # Soulstruct opens ~/AppData/Roaming/soulstruct/soulstruct.log in write
        # mode even in an offline build. Keep parallel staging logs isolated.
        profile = sek.ENV.get("USERPROFILE")
        try:
            sek.ENV["USERPROFILE"] = str(work)
            b.run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{sek.CHR_DONOR}.hkx")
        finally:
            if profile is None:
                sek.ENV.pop("USERPROFILE", None)
            else:
                sek.ENV["USERPROFILE"] = profile
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        (work / "tae_events.json").write_text(json.dumps({"animations": {str(c["anim_id"]): {"events": tae_events.get(c["anim_id"], [])} for c in manifest}}, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        state_mesh = {**state_mesh_events(cfg, attack_chains, loco, meta),
                      **coat_events(em, attack_chains, loco, meta, tae_events, report["hits"], cfg.get("_mines"))}
        for key_, windows_ in mhw_extract.LOOK_EVENTS.get(em, {}).get("clips", {}).items():
            cid_ = key_ if isinstance(key_, int) else mhw_clips.clip_id(*key_)
            if cid_ not in meta:
                raise ValueError((em, "look clip missing", cid_))
            state_mesh[str(cid_)] = [{"start": round(f_ / mhw_clips.SRC_FPS, 4), "end": min([round(g_ / mhw_clips.SRC_FPS, 4) for g_, _ in windows_ if g_ > f_] + [meta[cid_]["duration"]]), "masks": {str(k): v for k, v in m_.items()}}
                                     for f_, m_ in windows_]
        for cid_, w_ in part_draw.items():
            for mask_, twin_ in mhw_extract.LOOK_EVENTS.get(em, {}).get("twins", {}).items():  # a broken part loses both colours
                if w_[0]["masks"].get(str(mask_)) == 0:
                    w_[0]["masks"][str(twin_)] = 0
            if cid_ in state_mesh:
                w_[0]["masks"].update(state_mesh[cid_][0]["masks"])
            state_mesh[cid_] = w_
        if state_mesh:  # TAE 233 "Change Character Draw Mask" (template: c4350's native event, as DS2's part swaps)
            (work / "draw_masks.json").write_text(json.dumps({"animations": state_mesh}, indent=1))
            b.nr("tae-draw-masks", anibnd, donor / "c4350.anibnd.dcx.unpacked/c4350.tae", work / "draw_masks.json",
                 work / "draw_masks_report.json")
            report["state_mesh"] = {k: [w["start"] for w in v] for k, v in state_mesh.items()}
        # c4602 references a separate type compendium that nr-rig-retarget
        # cannot load. Use the established c4600 fallback without crashing it.
        if bdonor == "c4602" or b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [loco[k] for k in ("idle", "walk", "run", "death")]
        graph = {"comment": "Generated by build_mhw_enemy.py: native roles -> MHW clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 # GoalAction35xx selectors ignore forced requests (the native idle played instead, 2026-11-02 lab)
                 "requestable_ranges": [[3000, 3499], [20000, 29999]], "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")
        cfg_r2 = {**cfg, "kind": "boss", "hp_scale": 1.0, "capsule": {"radius": 2.5, "height": 5.0}}
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": cfg["hp"]}, "projectiles": {}}, sources, 1.0)
        for mask in model.get("state_masks", []):  # state meshes start hidden (shown by their clips' draw-mask events)
            next(r for r in rows if r["param"] == "NpcParam")["set"][f"modelDispMask{mask}"] = 0
        # chr-vs-chr capsule sized to the body (owner 2026-12-14 "i can clip into his body" Dodogama): the fixed 2.5 m circle
        # left the ends of every long body walkable; torso footprint (always-drawn meshes, above the legs) decides it
        import numpy as np
        vis = [np.array(x["positions"]) for x in model["meshes"] if model["materials"][x["material"]]["name"][:4] not in {f"#{k:02d}#" for k in model.get("state_masks", [])}]
        if vis:
            pts = np.concatenate(vis)
            pts = pts[pts[:, 1] > pts[:, 1].min() + 0.15 * (pts[:, 1].max() - pts[:, 1].min())]
            half_w = float(np.percentile(pts[:, 0], 98) - np.percentile(pts[:, 0], 2)) / 2
            length = float(np.percentile(pts[:, 2], 98) - np.percentile(pts[:, 2], 2))
            chr_r = round(min(4.0, max(2.5, min(half_w, 0.3 * length), {"em116": 3.6}.get(em, 0.0))), 2)  # wings / tail must not widen it  # Dodogama: owner-confirmed clip
            next(r for r in rows if r["param"] == "NpcParam")["set"]["chrHitRadius"] = chr_r
            report["chr_hit_radius"] = chr_r
        var = int(dst[1:]) * 10
        report["poison_speffect"] = mhw_hits.poison_rows(rows, sources, lambda j: r2.ATK_BASE + var * 1000 + j)
        mhw_hits.fireball_visuals(rows, sources, lambda j: r2.ATK_BASE + var * 1000 + j)
        fx = mhw_hits.visual_bundle(sources)
        if fx:  # pack the actual element's native effects, rather than fire for every monster
            fx_dir = work / "native_vfx"
            b.nr("extract", fx["source"], fx_dir)
            binder = fx_dir / Path(fx["source"]).name
            (work / "native_vfx.json").write_text(json.dumps({"effects": fx["effects"]}))
            (stage / "sfx").mkdir(parents=True, exist_ok=True)
            b.nr("fx-subset", binder, binder, work / "native_vfx.json", stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx",
                 work / "native_vfx_report.json")
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")
        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing[:10]} ({len(missing)})")

        # boss_ai.cpp schema, one table per state (ground ai.json, flight ai_air.json): numeric attack ids (root base +
        # 10 * chain, follow-ups + k), one combo branch that queues the rest of the recorded chain, distance bands from
        # the chains' ranges. Take-off's last clip switches to the flight table, landing's back (boss_ai styles).
        def table(subset, base, lo_, comment, extra, reposition=None):
            attacks, roots, side_ids = {}, [], 960000
            for n, (name, seq, lo, hi, w) in enumerate(subset):
                ids = [base + 10 * n + k for k in range(len(seq))]
                for k, (bank, motion, cancel) in enumerate(seq):
                    # the recorded member's cut point holds for its whole family (same timing, other root turn)
                    attacks[str(ids[k])] = {"animation": mhw_clips.clip_id(bank, motion), "min": lo if k == 0 else 0,
                                            "max": hi if k == 0 else 99,
                                            "track_until": float(cfg.get("track", {}).get((bank, motion), 0.0)),
                                            "cancel_at": cancel, "close_ok": True, "source": name,
                                            **({"pass_by_m": cfg["pass_by"][(bank, motion)]} if (bank, motion) in cfg.get("pass_by", {}) else {}),
                                            **({"wall_clips": wall_ids[(bank, motion)]} if (bank, motion) in wall_ids else {})}
                    rv = aim_variants.get(mhw_clips.clip_id(bank, motion))
                    if rv:  # the copy aimed at the target's distance (fireballs fly along the muzzle axis)
                        attacks[str(ids[k])]["range_variants"] = [{"animation": v, "min": lo_, "max": hi_} for v, lo_, hi_ in rv]
                    fam = [(t, mhw_clips.clip_id(*bm)) for t, bm in families.get((bank, motion), []) if mhw_clips.clip_id(*bm) in meta]
                    if fam:
                        attacks[str(ids[k])]["variants"] = [{"animation": c, "turn_deg": t} for t, c in fam]
                        for var, (_, bm) in zip(attacks[str(ids[k])]["variants"], [f for f in families[(bank, motion)] if mhw_clips.clip_id(*f[1]) in meta]):
                            then = side_chain.get(bm, [])
                            if k or not then or then == [tuple(x[:2]) for x in seq[1:]]:
                                continue
                            var["clips"] = []  # this side's own follow-ups
                            for own_, twin_ in zip(seq[1:], then):
                                attacks[str(side_ids)] = {"animation": mhw_clips.clip_id(*twin_), "min": 0, "max": 99, "track_until": 0.0,
                                                          "cancel_at": own_[2], "close_ok": True, "source": name}
                                var["clips"].append(side_ids)
                                side_ids += 1
                if len(ids) > 1:
                    attacks[str(ids[0])].update(combo_branches=[{"chance": 100, "clips": ids[1:]}], combo_require_range=False)
                roots.append((ids[0], lo, hi, w))
            for aid, (cid, cut) in extra_attacks.items():  # part breaks, wall crashes: issued by the controller only
                attacks[str(aid)] = {"animation": cid, "min": 0, "max": 99, "track_until": 0.0, "cancel_at": cut, "close_ok": True, "source": "engine"}
            edges = sorted({lo for _, lo, _, _ in roots} | {hi for _, _, hi, _ in roots} | {0})
            bands = []
            for a_, b_ in zip(edges, edges[1:] + [999]):
                # in range: full weight; closer attacks keep a share (the monster walks / runs in, then uses them)
                weights = {str(i): w * 10 if (lo < b_ and hi > a_) else w * 4 for i, lo, hi, w in roots if lo < b_}
                if weights:
                    bands.append({"min_dist": float(a_), "weights": weights})
            back = lo_.get("back", lo_["walk"])
            repo = reposition or {}
            return {"comment": comment, "idle": lo_["idle"], "death": lo_.get("death", loco["death"]), "walk": lo_["walk"], "run": lo_["run"],
                    "turn_speed_deg": cfg["turn_speed_deg"], "turn": lo_["turn"], "attacks": attacks,
                    "turning": "clip", "turn_threshold_deg": cfg.get("turn_threshold_deg", 30.0), "turn_big_deg": 120.0,
                    "bands": bands, "reposition_odds": {str(i): repo["odds"] for i, *_ in roots} if repo else {},
                    "reposition": {"step_back": back, "strafe_left": lo_["walk"], "strafe_right": lo_["walk"],
                                   "leave": repo.get("leave", back), "step_back_weight": repo.get("step_back_weight", 1),
                                   "strafe_weight": 0, "leave_weight": repo.get("leave_weight", 0),
                                   "leave_time": repo.get("leave_time", 2.0)},
                    "track_time": 0.0, "recover_time": [0.1, 0.4], "distance_offset_m": 0.0,
                    "reposition_from_root": True, **extra}
        ground_chains = [c for c in attack_chains if not in_air(c[0], cfg)]
        air_chains = [c for c in attack_chains if in_air(c[0], cfg)]
        ground_loco = {"idle": loco["idle"], "walk": loco["walk"], "run": loco["run"], "turn": {k: loco[k] for k in cfg["turn"]}}
        tables = {}
        if think:
            # One action set, two locomotion tables (ground / flight): MHW's think tables pick every action
            # (ai.json "mhw"), the controller switches tables when an action ends in the other flight state.
            ai = table(attack_chains, 900000, ground_loco,
                       "Generated by build_mhw_enemy.py (think mode): MHW's own think tables (think.json) choose every "
                       "action; attacks are the recorded action chains; ground locomotion" + (
                           ". Flight locomotion: ai_air.json." if air else " (the monster does not fly)."),
                       {"run_distance": 12.0, "reactions": [], "turn_speed_deg": mhw_tune.STEER["ground"][0], "turn_accel_deg": mhw_tune.STEER["ground"][1]})
            if air:
                air_loco = {"idle": loco["air_idle"], "walk": loco["air_walk"], "run": loco["air_run"],
                            "turn": {k: loco[f"air_{k}"] for k in air["turn"]}}
                tables["ai_air.json"] = table(attack_chains, 900000, air_loco,
                                              "Generated by build_mhw_enemy.py (think mode): flight locomotion, same actions.",
                                              {"run_distance": air.get("run_distance", 20.0), "reactions": [], "turn_speed_deg": mhw_tune.STEER["air"][0],
                                               "turn_accel_deg": mhw_tune.STEER["air"][1]})
            ai["mhw"] = think_block(cfg, attack_chains, loco, report.get("hits"))
            if cfg.get("_mines"):
                ai["mhw"]["mines"] = cfg["_mines"]
            by_name = {e["name"]: int(a) for a, e in ai["mhw"]["actions"].items() if e["kind"] == "chain"}
            for part in ai["mhw"]["parts"]:
                if part["name"] in break_ids:
                    part["break_attack"] = break_ids[part["name"]]
                    part.pop("reaction", None)
                if part["name"] in think.get("part_fx", {}):
                    part["break_speffect"] = think["part_fx"][part["name"]]
            if think.get("gates"):
                ai["mhw"]["gates"] = [{"below": g["below"], "actions": {str(v): by_name[n] for v, n in g["actions"].items()}} for g in think["gates"]]
            if think.get("stances"):
                ai["mhw"]["stances"] = {"fn": think["stances"]["fn"], "tables": {}}
                for v, t in think["stances"]["tables"].items():
                    lo_v = {**{k: loco[f"st{v}_{k}"] for k in t["loco"]}, "turn": {k: loco[f"st{v}_{k}"] for k in t["turn"]}}
                    tables[f"ai_st{v}.json"] = table(attack_chains, 900000, lo_v, f"Generated by build_mhw_enemy.py: stance {v} locomotion, same actions.",
                                                     {"run_distance": 12.0, "reactions": [], "turn_speed_deg": mhw_tune.STEER["ground"][0],
                                                      "turn_accel_deg": mhw_tune.STEER["ground"][1]})
                    ai["mhw"]["stances"]["tables"][str(v)] = f"ai_st{v}.json"
            if em == "em100":
                mhw_fins.phase(ai, tables)
            tables["think.json"] = cfg["_think"]["data"]
            report["think"] = {k: v for k, v in ai["mhw"].items() if k != "actions"}
            report["think_actions"] = ai["mhw"]["actions"]
            air_chains = []
        else:
          ai = table(ground_chains, 900000, ground_loco,
                   "Generated by build_mhw_enemy.py v3: recorded action chains (reference lab) in the import-table controller "
                   "with MHW clip-driven turning (animations.json 'turn'); ground table, flight in ai_air.json.",
                   {"run_distance": 12.0, "reactions": [loco["hurt"]]})
        if air_chains and air:
            air_loco = {"idle": loco["air_idle"], "walk": loco["air_walk"], "run": loco["air_run"],
                        "back": loco.get("air_back", loco["air_walk"]), "turn": {k: loco[f"air_{k}"] for k in air["turn"]}}
            tables["ai_air.json"] = table(air_chains, 950000, air_loco,
                                          "Generated by build_mhw_enemy.py v3: flight table (between take-off and landing).",
                                          {"run_distance": air.get("run_distance", 20.0), "reactions": []},
                                          # MHW flies around between air attacks: GLIDE_COMBAT is the flight THK's most
                                          # called action; STEP_BACK_FLY backs off
                                          {"odds": air.get("reposition_odds", 45), "leave": loco["air_run"],
                                           "leave_weight": 70, "step_back_weight": 30,
                                           "leave_time": round(meta[loco["air_run"]]["duration"] - 0.05, 3)})
            takeoff = next(c for c in ground_chains if c[0] == "TAKE_OFF")
            styles = [{"clip": mhw_clips.clip_id(*takeoff[1][-1][:2]), "config": "ai_air.json"}]
            for name in air.get("landing", ()):
                landing = next((c for c in air_chains if c[0] == name), None)
                if landing:
                    styles.append({"clip": mhw_clips.clip_id(*landing[1][-1][:2])})
            ai["styles"] = styles
            # some time on the ground between flights: take-off cools down 25 s after it was used
            ai["source_cooldowns"] = {str(mhw_clips.clip_id(*takeoff[1][0][:2])): air.get("ground_s", 25.0)}
            # MHW lands after a while in the air: the flight table's exit is LANDING after 25-45 s
            land = next((c for c in air_chains if c[0] == "LANDING"), None)
            if land:
                land_id = min(int(k) for k, v in tables["ai_air.json"]["attacks"].items() if v["source"] == "LANDING")
                tables["ai_air.json"]["exit"] = {"attack": land_id, "after_s": list(air.get("flight_s", (25, 45)))}
            report["styles"] = styles
        animations = [{"id": cid, "name": f"MHW {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1),
                       **({"turn": {k: v for k, v in turns[cid].items() if k not in ("source", "window")}} if cid in turns else {})}
                      for cid, m in sorted(meta.items())]
        boss = {"id": f"mhw.{cfg['key']}", "display_name": cfg["name"], "source_game": "Monster Hunter: World", "kind": "boss",
                "origin": "import", "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"], **({"spawn_difficulty": cfg["spawn_difficulty"]} if cfg.get("spawn_difficulty") else {}), "test_arena": {"spawn_distance_m": cfg["spawn_distance_m"]}, "open_arena": True,
                "source": {"em": em, "variant": "00"}, "controller": {"type": "import-table", "config": "ai.json"},
                "pipeline": {"tool": "tools/mhw/build_mhw_enemy.py", "size": size, "physics": report.get("physics"), "critical": "none",
                             "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"], "version": 1},
                "notes": f"MHW {cfg['name']}: original model, textures, motions and sounds (own readers), recorded action "
                         "chains from the reference lab" + ("; MHW's own think tables drive it (think mode, "
                                                            "docs/MHW_MONSTER_AI.md)." if think else ".")
                         + (" Build config DRAFTED from the recording (tools/mhw/mhw_autocfg.py), not hand-tuned yet."
                            if cfg.get("_notes") else "")}
        report.update(status="staged", hp=info["hp"], requestable=len(requests), clips=len(meta), attacks=len(attack_chains))
        if not install:
            registry = work / "bosses/MHW" / cfg["folder"]
            registry.mkdir(parents=True, exist_ok=True)
            for filename, data in {"boss.json": boss, "ai.json": ai, "animations.json": {"animations": animations}, **tables}.items():
                (registry / filename).write_text(json.dumps(data, indent=None if filename == "think.json" else 1) + "\n")
        if cfg.get("sound_set"):  # source sounds from the motion timelines (tools/mhw/mhw_audio.py)
            import mhw_audio
            _, audio_report = mhw_audio.build(em, dst, cfg["sound_set"], {cid: (m["bank"], m["motion"]) for cid, m in meta.items()
                                                                          if em != "em100" or cid != mhw_fins.OPEN},
                                              install=install)
            report["audio"] = audio_report
        if install:
            install_package(cfg, stage, work, boss, ai, animations, tables)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str))
        print(work, report["status"], flush=True)
    return work


def install_package(cfg, stage, work, boss, ai, animations, tables=None):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    dst = cfg["dst"]
    backup = ROOT / "backups/mhw" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    for path in sorted((stage / "sfx").glob(f"sfxbnd_{dst}*")) if (stage / "sfx").exists() else []:
        target = ROOT / "mod/sfx" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/MHW" / cfg["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "ai.json").write_text(json.dumps(ai, indent=1) + "\n")
    for name, extra in (tables or {}).items():  # further controller tables (flight, MHW think tables)
        compact = name == "think.json"  # MHW's own AI data: local only (gitignored), like extracted/
        (folder / name).write_text(json.dumps(extra, indent=None if compact else 1, separators=(",", ":") if compact else None) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "Monster Hunter: World", "model": dst,
              "kind": "boss", "origin": "import", "status": boss["status"], "spawnable": True,
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": f"{boss['source']['em']}_00",
              "identity_review": "reviewed", "evidence": [f"Built by build_mhw_enemy.py ({work.name})"], "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == boss["id"]), None)
    if entry:
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    # A single CLI build reads the same immutable banks for clips, collision,
    # dummies and audio. Share the decoded tracks within that process.
    from functools import lru_cache
    mhw_lmt.read = lru_cache(None)(mhw_lmt.read)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("em", nargs="?", default="em002")
    p.add_argument("--install", action="store_true")
    a = p.parse_args()
    build(a.em, a.install)
