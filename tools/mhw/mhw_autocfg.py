"""Draft a think-mode build config (build_mhw_enemy.MONSTERS entry) for a roster monster from its reference-lab
recording, the way Deviljho's was written by hand (2026-11-05). build_mhw_enemy.build() uses a draft for any roster
monster without a hand-written MONSTERS entry; a hand entry always wins (copy the draft and tune it there).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_autocfg.py em101 [--json]     (print the draft and its notes)

Derived (each choice is listed in the draft's "_notes"):
- locomotion: idle / walk / run = the looping motion of the recorded IDLE / WALK / DASH actions (LMT loop frame >= 0),
  death = DEAD / DIE, hurt = the first flinch; turns = the bank's motions with a root turn of -90 / +90 / -180 / +180
  nearest the recorded turn's motion (MHW keeps them in the order left, right, left 180, right 180), played in place
- engine follow-ups ("follow"): actions that play inside a recorded action's sequence but that the think tables never
  issue themselves (the round bite's second bite)
- think: moves / turns / waits / reactions by MHW's action names, DISCOVER -> the recorded THREAT when DISCOVER itself
  was not recorded, the common skip list, rage / stamina / parts filled in by build() (mhw_dtt, mhw_poedb)
- flight: a monster whose think tables issue flying actions and whose recording has a flying idle gets an "air" table
  (idle / step / glide / back step / turns from the *_FLY actions); otherwise its flying actions are skipped and the
  draft says so (a ground-only first version)
- numbers: HP / damage on the reviewed Rathalos (rating 5.5: 30000 HP, 60 damage) / Deviljho (7.0: 34000, 70) curve
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1].parent
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_clips  # noqa: E402
import mhw_roster  # noqa: E402

MOVE = re.compile(r"^(L[24]_)?(WALK|DASH|RUN|FOX_WALK)(_COMBAT|_TIRED|_NO_HIT|_SHORT|_LONG)?$|^(TIRED|ANGER_SEARCH|COMBAT|ANGER)_(WALK|DASH)$")
FLY_MOVE = re.compile(r"^GLIDE(_COMBAT|_DIRECT_MOVE|_USE_GROUND_NAVIMESH|_COMBAT_NO_USE_FLYWAY)?$|^(WALK|DASH|MOVE)_FLY$")
TURN = re.compile(r"^(QUICK|NORMAL|BACK|SNAKE|SLOW|BIG)_TURN(_FLY|_STEP_FLY|_COMBAT)?$|^(L[24]_)?TURN$")  # Fatalis L2_TURN
WAIT = re.compile(r"^(IDLE|WAIT)(_COMBAT)?$|^IDLE_TIRED(_COMBAT)?$")
FLYING = re.compile(r"FLY")
EXTRA_SKIP = r"|^(HOLD_EM|IN_GROUND|SEARCH$|ANGER_SEARCH$|COMBAT_SEARCH$|.*_SEARCH$|THREAT_FLY|RETURN_FALL_FLOOR|JUMP_ATTACK_WALL)"


def _first(actions, pattern):
    """(action id, record) of the first recorded action whose name matches and that played a motion."""
    rx = re.compile(pattern)
    for k, r in sorted(actions.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 1 << 30):
        if k.isdigit() and rx.search(r["name"]) and r.get("sequence"):
            return int(k), r
    return None, None


def _own(r, aid):
    return [s for s in r["sequence"] if s["action"] == aid] or r["sequence"]


def _loop_motion(em, r, aid):
    """The looping motion of a recorded locomotion action (start / loop / stop: the loop), else its longest one."""
    segs = _own(r, aid)
    loops = [s for s in segs if (m := mhw_clips._lmt(em, "00", s["bank"]).get(s["motion"])) and m.loop_frame >= 0]
    pick = max(loops or segs, key=lambda s: s["duration_s"])
    return pick["bank"], pick["motion"]


def _played(rec):
    """action id -> every recorded segment that action played, across all recordings (a recording also holds its
    lead-in walk / turn and the actions MHW chained after it)."""
    out = {}
    for r in rec.values():
        for s in r.get("sequence") or []:
            out.setdefault(s["action"], []).append(s)
    return out


def _motion_of(em, played, by_name, candidates, want="loop_moving"):
    """(bank, motion) for the first candidate action name that played a suitable motion: loop_moving = a looping motion
    that travels (walk / run), loop_still = a looping motion that stays (idle), first = its first motion (death,
    flinch, topple: the first segment of its most common start). None when no candidate fits."""
    for n in candidates:
        segs = played.get(by_name.get(n, -1), [])
        if not segs:
            continue
        if want == "first":
            starts = {}
            for s in segs:
                starts[(s["bank"], s["motion"])] = starts.get((s["bank"], s["motion"]), 0) + 1
            return max(starts, key=starts.get) if len(starts) > 1 else next(iter(starts))
        score = {}
        moving = {bm for b_ in (0, 1) if (ROOT / f"extracted/mhw/files/em/{em}/00/mot/{em}_{b_:02d}").exists()
                  for _, bm in _moving_loops(em, b_)}
        for s in segs:
            mo = mhw_clips._lmt(em, "00", s["bank"]).get(s["motion"])
            if mo is None or mo.loop_frame < 0:
                continue
            if want == "loop_moving" and s["bank"] in (0, 1) and (s["bank"], s["motion"]) not in moving:
                continue  # an in-place loop (Behemoth's WALK played the idle 0:1 while the lab hunter stood still)
            travel = (s["travel_m"][0] ** 2 + s["travel_m"][1] ** 2) ** 0.5 / max(0.1, s["duration_s"])  # m / s
            if (want == "loop_moving") != (travel > 0.5):
                continue
            score[(s["bank"], s["motion"])] = score.get((s["bank"], s["motion"]), 0) + s["duration_s"]
        if score:
            return max(score, key=score.get)
    return None


def _moving_loops(em, bank=0):
    """[(m / s, (bank, motion))] of the bank's looping motions whose root track travels (walk / run candidates when the
    lab never saw the monster move: Behemoth's WALK / DASH played its idle 0:1 in place)."""
    import mhw_lmt
    out = []
    for m, mo in sorted(mhw_clips._lmt(em, "00", bank).items()):
        rt = {t.usage % 3: t for t in mo.tracks if t.bone == -1}
        if mo.loop_frame < 0 or 1 not in rt or mo.frames < 20:
            continue
        p0, p1 = mhw_lmt.sample(rt[1], 0), mhw_lmt.sample(rt[1], mo.frames)
        speed = ((p1[0] - p0[0]) ** 2 + (p1[2] - p0[2]) ** 2) ** 0.5 / 100 / (mo.frames / 60)
        if speed > 0.8:
            out.append((round(speed, 2), (bank, m)))
    return sorted(out)


def _idle_from_bank(em, used=()):
    """No recorded idle motion (the hook announces none when the monster was already idle): bank 0's first looping
    motion that neither moves nor turns, and that no other action played (Nergigante's walk 0:1 is in place)."""
    lm = mhw_clips._lmt(em, "00", 0)
    for m in sorted(lm):
        mo = lm[m]
        if mo.loop_frame < 0 or mo.frames < 60 or (0, m) in used:
            continue
        rt = {t.usage % 3: t for t in mo.tracks if t.bone == -1}
        yaw = mhw_clips.root_yaw(em, 0, m) or [0]
        import mhw_lmt
        moved, height = 0.0, 0.0
        if 1 in rt:
            p0, p1 = mhw_lmt.sample(rt[1], 0), mhw_lmt.sample(rt[1], mo.frames)
            moved = ((p1[0] - p0[0]) ** 2 + (p1[2] - p0[2]) ** 2) ** 0.5 / 100
            height = abs(p0[1]) / 100
        # grounded only: Tobi-Kadachi's 0:1 / 0:2 hang 3.6 m up (the tree / wall cling idle): as its idle it "teleported
        # into the air and froze" (owner test 2026-11-06)
        if moved < 0.3 and abs(yaw[-1]) < 5 and height < 0.5:
            return 0, m
    return 0, 1


def _turns(em, bank, near):
    """left90 / right90 / left180 / right180: the bank's non-looping motions whose root turns that far, nearest `near`."""
    lm = mhw_clips._lmt(em, "00", bank)
    end = {}
    for m, mo in lm.items():
        if mo.loop_frame >= 0:
            continue
        y = mhw_clips.root_yaw(em, bank, m, step=4)
        if y:
            end[m] = y[-1]
    out = {}
    for key, deg in (("left90", -90), ("right90", 90), ("left180", -180), ("right180", 180)):
        c = [m for m, y in end.items() if abs(y - deg) < 20]
        if c:
            out[key] = (bank, min(c, key=lambda m: (abs(m - near), m)))
    if "left180" not in out and "left90" in out:
        out["left180"] = out["left90"]
    if "right180" not in out and "right90" in out:
        out["right180"] = out["right90"]
    return out


# Hand corrections on top of a draft (read the monster's think dump first), merged into the draft's think block
TUNE = {
    # Rathalos 2026-12-14 owner "looks really dumb when flying around": the flight is MHW's own (altitude 3.9-4.0 m,
    # glide 19.5 m/s, all flight clips recorded) but one bout lasted 46 s of hovering steps; MHW's land after ~20-30 s
    "em002": {"max_flight_s": 25.0},
    # 0x101 p1 = 0 / 1 / 2 at Global #11: the jaw's blast ore level (0 -> G#136 eats ore first). Without a state no branch
    # matched and the tables halted (sim: 557 / 600). 1 = ore loaded: blast attacks, sometimes eats more
    "em116": {"states": {0x101: 1}},
    # Great Jagras 0x101 p1=0 = the swallowed, inflated (FAT_*) state: false = its normal moveset (sim checked)
    # 2026-12-14 owner "his big belly is never coming out": pinned false, the FAT_* kit (all recorded) never ran. A mode
    # now: slim = 1; 45-75 s after it last slimmed down it is fat (0) - MHW: it swallowed prey, which Nightreign lacks
    # (CATCH_EAT_TO_FAT / MEAT_EAT_TO_FAT were never recorded) - until FAT_TO_SLIM or 40 s (controller sim: 3 fat
    # spells in 240 s, FAT_RUSH_ATTACK / FAT_BODY_PRESS / FAT_REVERSE_PETIT, 0 halts).
    "em101": {"modes": [{"fn": 0x101, "initial": 1, "set_every_s": [45.0, 75.0], "set_value": 0, "timeout_s": 40.0,
                         "timeout_value": 1, "on_action": {"FAT_TO_SLIM": 1}}],
              "cfg": {"state_mesh": {"mask": 1, "inverse": [12], "show": r"^FAT_(?!TO_SLIM)", "keep": r"^FAT_TO_SLIM"}}},
    # Tobi-Kadachi: 0x101 = 0 is its GROUND fight (Combat_Main #2: state 0 -> L#13 distance bands, else L#14 the wall
    # tree); "false" sent it to L#14 and the tables halted (sim 2210 / 3000). The 2026-11-06 freeze in game was its idle:
    # the draft picked 0:1, the 3.6 m high tree-cling loop (idle picker now requires a grounded root). Default state 0.
    # Global #136 (state 0) issues JUMP_TO_GROUND (its leap down from a tree). Aliasing it to LONG_GLIDE_ATTACK made the
    # sim halt 2843 / 3000 (the tables then expect the tree state): it stays skipped (776 halts: the DLL idles and retries)

    # 2026-11-20 (tried, reverted): aliasing JUMP_TO_GROUND -> THREAT_SHORT and CLIMB_* -> their ground versions made
    # the sim halt 1343 / 1500 (the tables expect the tree state to change after the jump). Tobi-Kadachi's 0x101 needs
    # the real state model: Combat_Main #2 runs its distance-band fight on 0 while Global #89 / #136 / #163-#166 read 0
    # as "on a tree" - its charge / discharge kit (all recorded) is never reached (sim: DASH 648 / 870).
    # Barioth: wall bounces (TRIANGLE_FLY, TURN_ATTACK_WALL ...) need arena walls Nightreign lacks (sim: 2 / 3 of picks)
    # skipping alone left it thinking in place (in game 2026-11-06: 611 skips in 25 s): the nearest ground / air moves
    # 0x101 p1=0 is Barioth's WALL mode too (Global #106-#112: BREATH_WALL / TURN_ATTACK_WALL / FLYING_TRIANGLE): with
    # the default state 0 it chained TURN_ATTACK_WALL from 18-21 m for minutes (owner test 2026-11-06 "spamming the same
    # move on nothing"): false = never on a wall
    "em042": {"conditions": {0x101: False}, "alias": {"TRIANGLE_FLY": "RUSH_FLY", "TURN_ATTACK_WALL": "JUMP_TURN_ATTACK",
                        "TURN_ATTACK_WALL_TO_FLY": "JUMP_TURN_ATTACK", "TURN_ATTACK_FLY": "JUMP_TURN_ATTACK",
                        "BREATH_WALL": "BREATH_NORMAL"}},
    # Paolumu: its IDLE_FLY recording played no motion of its own (it was on the ground); LANDING starts from the hover
    # 1:1 (as Rathalos's IDLE_WAIT_FLY 1:1)
    # 0x101 p1=1 = inflated (Global #249: r4 >= 4 -> AIR_SUCTION_TRANSITION_FLY, then every BALLOON_* branch). A real
    # mode now (owner 2026-11-06: "important to me that it can blow up into a big fluffy ball"): the inflate actions set
    # it, it deflates after 40 s (MHW: engine timer, estimate)
    # 2026-11-16 (owner: "paulumu doesnt puff up"): the mode worked (BALLOON_* picks in the 11-15 log) but the balloon
    # mesh was never shipped. Now: the balloon group draws with mask 1 (mhw_extract.STATE_MASKS), shown at the inflate
    # (10:63 frame 51: MHW's inflate effect 2077 / sounds 1411-1412; 10:59 frame 56 after the ground transition),
    # shown by every BALLOON_* clip, hidden again by the body press's air burst (10:181 frame 62, effect 2351, after the
    # impact shake at frame 6) and by every other attack. TAKE_DOWN_PRESS_START (MHW: the inflated belly flop) and a
    # topple end the mode.
    "em110": {"fly_idle": (1, 1),
              # 2026-12-14 owner "never turns into a big puffy ball (important)": the tables inflate after the 4th
              # SMALL_AIR_SUCTION (Global #248 r4 >= 4, and #246 counts only after 3 warm-up calls) - 2 in a 90 s fight.
              # [B9] (only #246 / #248) true: every 3rd suction; the engine also inflates it every 35-60 s on the ground.
              "conditions": {0xB9: True},
              "modes": [{"fn": 0x101, "initial": 0, "timeout_s": 40.0, "timeout_value": 0,
                         "enter": "TRANSITION_AND_TAKE_OFF", "enter_every_s": [35.0, 60.0],
                         "on_action": {"AIR_SUCTION_TRANSITION_FLY|MAX_AIR_SUCTION_TRANSITION_FLY|TRANSITION_AND_TAKE_OFF": 1,
                                       "TAKE_DOWN_PRESS_START|DAMAGE_DOWN|DAMAGE_DROP_TO_GROUND": 0}}],
              "cfg": {"state_mesh": {"mask": 1, "show": r"^BALLOON_", "keep": r"^(TAKE_DOWN_PRESS|NEAR_PRESS|MAX_)",
                                     "show_at": {(10, 63): 51, (10, 59): 56}, "hide_at": {(10, 181): 62}}}},
    # Radobaan's roll: MHW curls it up and rolls it at the hunter for seconds (the roll loop 8:64, moved and steered by
    # action code), then ends it (ROLLING_END 8:65 / the stamp 8:32 / the stop 8:84). The lab's summary kept only the end
    # clips (the curl-up frames never fired the animation hook), so the import "doesnt roll around" (owner 2026-11-08).
    # Explicit chains: the loop held 2.2-3.2 s at MHW's ~5.5 m/s (lab: 15 m in 2.7 s), steering at the hunter, through
    # the hunter's capsule (it bowls them over), then the recorded ending.
    # 2026-11-16 (owner: still "doesnt roll around"): MHW chains its rolls - Global #37-#45 issue START_TO_STOP, then
    # RESTART_TO_STOP when [B9] and [102], then RESTART_TO_(STAMP_)END when [102] (roll, stop, re-aim, roll again). 0x102 /
    # 0xB9 are engine checks the world cannot evaluate (both unknown -> false: every roll ended after its first stop), so
    # they are answered at random ("chances"): 65 % a second roll, 50 % of those a third. The rolls are held longer too.
    "em114": {"chances": {0x102: 65, 0xB9: 50},
              "explicit": {"ROLLING_ATTACK": 116, "ROLLING_STAMP_ATTACK": 117, "ROLLING_ATTACK_START_TO_STOP": 119,
                           "ROLLING_ATTACK_RESTART_TO_STOP": 120, "ROLLING_ATTACK_RESTART_TO_END": 121,
                           "ROLLING_ATTACK_RESTART_TO_STAMP_END": 122},
              "cfg": {"explicit_chains": [("ROLLING_ATTACK", [(8, 64, 4.0), (8, 65, 0.0)], 0, 99, 1),
                                          ("ROLLING_STAMP_ATTACK", [(8, 64, 3.4), (8, 32, 0.0)], 0, 99, 1),
                                          ("ROLLING_ATTACK_START_TO_STOP", [(8, 64, 3.6), (8, 84, 0.0)], 0, 99, 1),
                                          ("ROLLING_ATTACK_RESTART_TO_STOP", [(8, 64, 3.0), (8, 84, 0.0)], 0, 99, 1),
                                          ("ROLLING_ATTACK_RESTART_TO_END", [(8, 64, 3.0), (8, 65, 0.0)], 0, 99, 1),
                                          ("ROLLING_ATTACK_RESTART_TO_STAMP_END", [(8, 64, 3.0), (8, 32, 0.0)], 0, 99, 1)],
                      # 2026-12-14 owner "barely moves ... sits on your head": tracking the whole 4 s roll at 110 deg/s
                      # made it circle on the hunter; 1 s of homing, then it rolls on past (MHW). Chin slam AGO_STAMP
                      # (8:129) has no travel before its hit at 0.567 s (reach 6.19 m) -> no lunge: "misses almost
                      # every time"; lunges_extra lets the DLL slide it up to 2.9 m in.
                      "pass_through": [(8, 64)], "travel_synth": {(8, 64): 5.5}, "track": {(8, 64): 1.0},
                      "lunges_extra": {"18129": [0.567, 1.5, 6.19]}}},
    # Rajang 0x101 p1=0 = holding a grabbed hunter (EX_CATCH_*_SUCCESS punches): grabs are out of scope -> false
    "em023": {"conditions": {0x101: False}},
    # 0x101 = mode set by MHW's engine (Global #37: mode != 0 -> BERSERK_START, the charged state). 2026-11-20 (owner:
    # "every move or different state"): the engine's charge is a passive mode now - every 50-80 s it asks for the charge
    # (1: L#37 issues BERSERK_START, the glowing roar), the roar switches to 4 (the charged state: Global AURA_SCRATCH /
    # AURA_TAIL_SLAP / WING_ATTACK / THREAT_SHORT branches), and it burns out after 45 s (MHW: timed, estimate)
    # Read with Combat_Main L#36 / L#37: [102] p1=0 = charged (-> G#81 ENERGY_CHARGE / G#84 / G#85 charged attacks),
    # else L#37 issues BERSERK_START whenever 0x101 != 0 (a pending charge; the first mapping, 0x101 = 4 while charged,
    # made the sim roar 217 / 1159 picks). So: 0x101 = charge requested (every 50-80 s), cleared by the roar; 0x102 =
    # charged (value 0, as the tables test p1=0) for 45 s after the roar.
    # Behemoth: thk55 #59 counts his phase from the area he stands in ([110](105, 8 | 4 | 11,13 | 12,14) = 1 / 2 / 3 / 4); #57 casts
    # MAELSTORM every 45 / 20 / 30 / 30 s of a timer ([108](0, s) passed, [109](s, 0) set). Unanswered he never cast it
    # (free fight: 7 in 7.8 min). Limveld has no areas: one per quarter of his health.
    "em121": {"areas": {"fn": 0x110, "ids": [8, 4, 11, 14]}, "timer": {"test": 0x108, "set": 0x109}},
    # arena_wall_m: the free fight stays within 9-25 m, its straight laser pushes it back 12 m or 2 m with a wall behind it
    "em105": {"states": {0x101: 0}, "arena_wall_m": 25.0,
              "modes": [{"fn": 0x101, "initial": 0, "set_every_s": [50.0, 80.0], "set_value": 1,
                         "on_action": {"BERSERK_START": 0}},
                        {"fn": 0x102, "initial": 1, "timeout_s": 45.0, "timeout_value": 1,
                         "on_action": {"BERSERK_START": 0, "BERSERK_END": 1, "SUPER_LASER": 1}}]},
    # (the charged branch alone issued SUPER_LASER 458 / 1364 picks: the big laser spends the charge)
    # Fatalis 0x101 = stance (mhw_states.py: 0 -> the L2 kit, 1 -> the L4 kit). Pinned at 0 it never stood up: only 25
    # of 119 L2 actions are recorded and the tables looped L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT (owner 2026-11-20: "every
    # move or different state"). Its own switch actions flip it: L2_SWITCH_L4_* -> 1, L4_SWITCH_L2_* -> 0 (recorded:
    # L2_SWITCH_L4_BODY_PRESS / _UNDER_BREATH, L4_SWITCH_L2_SHORT / _RANGE_RESET_DUST_EXPLOSION_START /
    # _ZERO_RANGE_BACK_BREATH_START); the L4 kit's breaths / fire bites become reachable.
    # 2026-12-14 owner "needs a big rework, all it does is spam the big firebreath": 55 of 91 think actions were never
    # recorded (skip), so every L2 node fell through to L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT and the L2 -> L4 stance switch
    # (L2_SWITCH_L4_RUSH_TURN_START) never ran. Aliases to the recorded move of the same stance and kind (sim: 0 halts,
    # stance switches, L4 bites / breaths, flight breaths, tail swing). High-ground / dragonator moves stay skipped.
    # 0x103(n) = phase n: Global #17 breathes over the stage at 77 % (phase 0 -> 1) and 49 % (1 -> 2). Unanswered he fought with the last
    # phase's move lists from the first second.
    "em013": {"phases": {"fn": 0x103, "below": [0.77, 0.49], "early": 0x106}, "arena_wall_m": 30.0,
              # 0x10E(0) = no wide breath now: unanswered he fired it every time he was asked (18 in 9 min, the recorded opening phase has
              # none and plays the yes branch). The 60-90 s are an ESTIMATE.
              "modes": [{"fn": 0x101, "initial": 0, "on_action": {"L2_SWITCH_L4.*": 1, "L4_SWITCH_L2.*": 0}},
                        {"fn": 0x10E, "initial": 0, "set_every_s": [60.0, 90.0], "set_value": 1,
                         "on_action": {"L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT": 0}}],
              "alias": {"L2_BREATH_SINGLE": "L2_LINE_FIRE_SHOOT", "L2_QUICK_BREATH": "L2_LINE_FIRE_SHOOT",
                        "L2_UNDER_BREATH": "L2_LINE_FIRE_SHOOT", "L2_BREATH_MULTI_START_01": "L2_SNAKE_FIRE_SHOOT",
                        "L2_BREATH_MULTI_START_02": "L2_SNAKE_FIRE_SHOOT",
                        "L2_HIGH_POWER_THREE_BREATH_MULTI_START": "L2_SNAKE_FIRE_SHOOT",
                        "L2_RUSH_START": "L2_FAR_SCRATCH", "L2_RUSH_TURN_START": "L2_FAR_SCRATCH",
                        "L2_SWITCH_L4": "L2_SWITCH_L4_BODY_PRESS",
                        "L2_SWITCH_L4_RUSH_START": "L2_SWITCH_L4_BODY_PRESS",
                        "L2_SWITCH_L4_RUSH_TURN_START": "L2_SWITCH_L4_BODY_PRESS",
                        "L2_VERTICAL_ESCAPE_DUST_EXPLOSION_START": "L2_FAR_DUST_EXPLOSION_START",
                        "L2_MULTI_SWING_DUST_EXPLOSION": "L2_FAR_DUST_EXPLOSION_START",
                        "L2_NEAR_SIDE_SCRATCH": "L2_NEAR_SCRATCH", "L2_FAR_SIDE_SCRATCH": "L2_FAR_SCRATCH",
                        "L2_BIND_VOICE": "L2_THREAT", "L2_STAGE_BREATH_START_02": "L2_STAGE_BREATH_START",
                        "L2_FINAL_MODE_STAGE_BREATH_START": "L2_STAGE_BREATH_START",
                        "L4_BREATH_SINGLE": "L4_ALL_ANGLE_BREATH", "L4_QUICK_BREATH": "L4_ALL_ANGLE_BREATH",
                        "L4_QUICK_BREATH_R": "L4_ALL_ANGLE_BREATH_L",
                        "L4_FRONT_SWING_BREATH": "L4_BACK_SWING_BREATH",
                        "L4_BREATH_MULTI_START_01": "L4_ALL_ANGLE_BREATH",
                        "L4_BREATH_MULTI_START_02": "L4_ALL_ANGLE_BREATH_L", "L4_RUSH_START": "L4_FAR_FIRE_BITE",
                        "L4_RUSH_TURN_START": "L4_FAR_FIRE_BITE",
                        "L4_SWITCH_L2_RUSH_TURN_START": "L4_SWITCH_L2_RUSH_START",
                        "L4_ZERO_RANGE_BREATH": "L4_ZERO_RANGE_BACK_BREATH_START",
                        "L4_SWITCH_L2_ZERO_RANGE_BREATH": "L4_SWITCH_L2_ZERO_RANGE_BACK_BREATH_START",
                        "L4_SWITCH_L2_HIGH_POWER_THREE_BREATH_MULTI_START": "L4_SWITCH_L2_SHORT",
                        "L4_STAGE_BREATH_START_02": "L4_STAGE_BREATH_START",
                        "L4_FINAL_MODE_STAGE_BREATH_START": "L4_STAGE_BREATH_START",
                        "FLY_BREATH_SINGLE": "FLY_ZIGZAG_BREATH", "FLY_BREATH_MULTI_START_01": "FLY_ZIGZAG_BREATH",
                        "FLY_BREATH_MULTI_START_02": "FLY_ZIGZAG_BREATH", "FLY_VERTICAL_BREATH": "FLY_UNDER_BREATH",
                        "FLY_SWITCH_L2_ASSAULT_START": "L2_LANDING"}},
    # Teostra 0x102 is a two-parameter query: p1 = what is asked, p2 = its value. p1 = 2: the nova charge stage 0-4
    # (Global #134: at (2,2) a counter fires SUPER_NOVA after 13 thinks; #112 SMALL_NOVA at (0,3) ...). Unknown -> false:
    # the supernova never came (owner 2026-11-20). A pair mode on p1 = 2 (value p1 * 100 + p2): stage 1 30-45 s after
    # the last nova, stage 2 25 s later (MHW: the blue dust builds up in stages, estimate), the supernova resets it.
    # p1 = 0 / 1 (Combat_Main's alternative tables) stay false - unknown meaning.
    "em027": {"modes": [{"fn": 0x102, "pair": True, "initial": 200, "set_every_s": [50.0, 70.0], "set_value": 201,
                         # evening 12-24: the tables ask for it 0-1 times in 10 min (sim), so the controller issues it 8 s into stage 2 (est)
                         "enter": "SUPER_NOVA", "enter_at": 202, "enter_every_s": [8.0, 8.0],
                         "timeout_s": 25.0, "timeout_value": 202, "on_action": {"SUPER_NOVA": 200}}]},
    # Nergigante 0x101 = its spike level (Global #50 / #51: 1 / 2 / 3 -> G#52, FLYING_ATTACK, the dive bomb). Pinned at 0
    # it never dove (owner 2026-11-20: "every move or different state"). MHW: the spikes regrow white and harden black over
    # about a minute, the dive sheds them: the level becomes 2 (black) 40-60 s after the last dive, the dive resets it.
    # The dive branches (Global #50 / #51, the only two uses of 0x2D in its tables) also need [2D] p1=0, an engine check
    # the world cannot answer (unknown -> false): answered true for Nergigante only (sim with the mode alone: no dive).
    "em103": {"conditions": {0x2D: True},
              # level 3: at High Rank ([B8] rank != 3) Global #50 dives only at spike level 3 (2 is the Master Rank path); 3 dives in 9.2 min recorded
              "modes": [{"fn": 0x101, "initial": 0, "set_every_s": [120.0, 180.0], "set_value": 3,
                         "on_action": {"FLYING_ATTACK|TO_FLYING_ATTACK.*": 0}}]},
    # Vaal Hazak 0x101 = 1: its effluvial state (SYOUKI_LASER effluvium beam, FACE_SWING, SCRATCH_BITE, TAIL_TO_SCRATCH,
    # GLIDE_COMBAT branches). Pinned at 0 it never used them. MHW enters it periodically (after inhaling the effluvium):
    # every 45-75 s for 45 s (estimate), a topple ends it.
    "em115": {"modes": [{"fn": 0x101, "initial": 0, "set_every_s": [45.0, 75.0], "set_value": 1, "timeout_s": 45.0,
                         "timeout_value": 0, "on_action": {"DAMAGE_SYOUKI_DOWN": 0}}]},
    # 2026-11-06 owner: "treat any ground like its water ... dive under ... on any ground": the mud is a MODE now. 0x101
    # and 0x104 answer p1 == mode (0 = on land, 1 = swimming in mud); STAND_TO_SWIM (MHW's engine dives it in mud: the
    # tables never call it) is issued by the DLL every 25-45 s on the ground; the tables' own SWIM_TO_STAND /
    # DIVE_TO_STAND_* bring it out. The swim kit (bites, rushes, mud breaths, diving attack) was recorded 2026-11-06.
    # 0x104 p1=0 = "there is mud here", always true (2026-12-24, free fight in the lab): as a copy of the swim mode it sent him out
    # of the mud after every dive (Global #23: not 0x104 -> SWIM_TO_STAND), 10 % of the time attacking; now 90 %, the original's kit.
    "em108": {"states": {0x101: 0, 0x104: 0}, "modes": [{"fn": fn, "initial": 0, "enter": "STAND_TO_SWIM", "enter_every_s": [25.0, 45.0],
                         "on_action": {"STAND_TO_SWIM": 1, "SWIM_TO_STAND|SWIM_TO_STAND_COMBAT|DIVE_TO_STAND.*": 0}}
                        for fn in (0x101,)],
              # the mud coat: on from the start, renewed by every dive into the mud, knocked off by a topple (est)
              "cfg": {"state_mesh": {"mask": 12, "show": r"SWIM|MUD_COVER", "keep": r"^(?!DAMAGE_DOWN$)"}}},
    # Tobi-Kadachi (2026-12-14, owner "has no ai and sits there doing nothing"; log: "think issued nothing playable
    # (thk00#0:0)"). 0x101 = 0 is its TREE state (Combat_Main #2 -> L#13: glide bands 4/40/80/100 m, Global #136
    # JUMP_TO_GROUND); != 0 (L#14) is the ground fight, which branches on 0x107 (fur charge 0 / 1 / 2) and 0x104 - both
    # unanswered (false for every value) -> every node halted (sim 1500 / 1500). Ground state 1, 0x104 = 0, 0x107 a mode:
    # CHARGE_START charges the fur, a discharge or 45 s spends it (sim: 0 halts, DASH / CHARGE_START / LONG_BITE_ATTACK).
    # 2026-12-24 free fight: 0x104 is the ordinary fur charge (62:0, CHARGE_MAX), 0x107 the Master Rank super charge (SUPER_DISCHARGE, never used
    # in the base game). He charged once at 78 s and stayed charged to the end through 12 DISCHARGEs; only a knock-down (or 240 s) ends it.
    "em109": {"states": {0x101: 1, 0x107: 0},
              "modes": [{"fn": 0x104, "initial": 0, "timeout_s": 240.0, "timeout_value": 0,
                         "on_action": {"CHARGE_START|CLIMB_CHARGE_START|CHARGE_MAX": 1, "SUPER_DISCHARGE|DAMAGE_DOWN": 0}}],
              "cfg": {"state_mesh": {"mask": 1, "show": r"^(CLIMB_)?CHARGE_START|^CHARGE_MAX|^SHOCK_|^DISCHARGE$", "keep": r"^(?!(SUPER_DISCHARGE|DAMAGE_DOWN)$)"}}},
}


def hr_entry_nodes(data):
    """Combat_Main's node 0 often dispatches by quest rank (Rathalos: if rank() == 2 -> L#1 (Master Rank) else L#2): the
    High Rank fight never takes the Master Rank branch, so its actions need no clips (graph slots ~110). {0: [nodes]}
    with every other branch's local targets, or {} when node 0 has no rank branch / jumps to other files."""
    f = data["contexts"].get("0")
    if f is None:
        return {}
    segs = data["files"][str(f)][0]["segments"]
    branch, targets = None, {}
    for sg in segs:
        if sg[2] in (2, 4, 8):          # if / elif / else: the branch's condition
            branch = (sg[3], sg[4]) if sg[2] != 8 else ("else",)
        if sg[6] >= 0:
            targets.setdefault(branch, []).append((sg[6], sg[7]))
    if (0xB8, 2) not in targets:
        return {}
    keep = [t for b, ts in targets.items() if b != (0xB8, 2) for t in ts]
    if not keep or any(fi != 0 and fi != f for fi, _ in keep):
        return {}
    return {0: sorted({n for _, n in keep})}


def draft(em):
    e = mhw_roster.entry(em)
    import mhw_think
    import mhw_thk
    names_tbl = mhw_thk.action_names(mhw_roster.action_table(em))
    actions = json.loads((ROOT / f"extracted/mhw/reflab/{em}_actions.json").read_text())
    for k, r in actions.items():  # one naming: the Leviathon table (build() renames the same way)
        if k.isdigit() and int(k) in names_tbl:
            r["name"] = names_tbl[int(k)]
    rec = {int(k): r for k, r in actions.items() if k.isdigit()}
    notes = []
    data = mhw_think.export(em)
    import mhw_prepare
    reach = set(mhw_prepare.reachable(data))
    rname = {a: names_tbl.get(a, str(a)) for a in reach}

    # ---------------------------------------------------------------- locomotion
    played = _played(rec)
    by_name = {}
    for a_, n_ in sorted(names_tbl.items()):
        by_name.setdefault(n_, a_)
    loco = {}
    loco["idle"] = (_motion_of(em, played, by_name, ("IDLE_COMBAT", "IDLE", "WAIT", "IDLE_TIRED"), "loop_still")
                    or _idle_from_bank(em, {(sg["bank"], sg["motion"]) for a_, sgs in played.items()
                                            if names_tbl.get(a_, "") not in ("IDLE", "IDLE_COMBAT", "WAIT") for sg in sgs}))
    loco["walk"] = _motion_of(em, played, by_name, ("WALK_COMBAT", "WALK", "FOX_WALK", "ANGER_SEARCH_WALK", "TIRED_WALK"))
    loco["run"] = _motion_of(em, played, by_name, ("DASH_COMBAT", "DASH", "RUN", "DASH_NO_HIT"))
    bank_loops = _moving_loops(em)
    if loco["walk"] is None:
        loco["walk"] = loco["run"] or (bank_loops[0][1] if bank_loops else loco["idle"])
        notes.append(f"no looping walk recorded: walk = {loco['walk']} (bank loops by speed {bank_loops[:4]})")
    if loco["run"] is None:
        loco["run"] = bank_loops[1][1] if len(bank_loops) > 1 else loco["walk"]  # 2nd slowest: the fastest is a charge
        notes.append(f"no looping run recorded: run = {loco['run']}")
    loco["death"] = _motion_of(em, played, by_name, ("DEAD", "DIE", "DEAD_NORMAL"), "first")
    loco["hurt"] = _motion_of(em, played, by_name, ("DAMAGE_LOW", "DAMAGE_SMALL", "DAMAGE_MIDDLE"), "first") or loco["idle"]
    if loco["death"] is None:
        loco["death"] = _motion_of(em, played, by_name, ("DAMAGE_DOWN",), "first") or loco["hurt"]
        notes.append("no DEAD recording: death plays the topple start")
    notes.append(f"loco {loco}")
    tb, tm = (_motion_of(em, played, by_name, ("QUICK_TURN", "NORMAL_TURN", "BACK_TURN"), "first") or (0, loco["walk"][1]))
    turn = _turns(em, tb, tm)
    if len(turn) < 4:
        turn = {**{k: loco["idle"] for k in ("left90", "right90", "left180", "right180")}, **turn}
        notes.append("turn motions incomplete: missing ones hold the idle (the controller steers the heading)")
    notes.append(f"turns {turn}")

    # ---------------------------------------------------------------- engine follow-ups
    skip_rx = re.compile(mhw_roster.SKIP_COMMON + EXTRA_SKIP)
    follow = {}
    for aid, r in rec.items():
        seq = r.get("sequence") or []
        if aid not in reach or not seq:
            continue
        # the hook can miss the opener's own motion (BREATH_GIMMICK recorded only its BREATH_SHOT): then the record's
        # leading engine follow-ups are the action
        after, started = [], not any(s["action"] == aid for s in seq)
        for s in seq:
            a = s["action"]
            if a == aid:
                started = True
                continue
            if not started:
                continue  # the recorder's lead-in (the walk / turn before the forced action)
            n = names_tbl.get(a, s.get("action_name", ""))
            if (a in reach or MOVE.search(n) or TURN.search(n) or WAIT.search(n) or n.startswith("DAMAGE")
                    or skip_rx.search(n) or n == "JUMP"):  # JUMP: the lab's warp makes some monsters hop after
                break
            if a not in after:
                after.append(a)
        if after:
            follow[aid] = tuple(after)
    if follow:
        notes.append("follow-ups " + ", ".join(f"{rec[a]['name']} -> {[names_tbl.get(x, x) for x in f]}" for a, f in follow.items()))

    # ---------------------------------------------------------------- think classes
    reach_names = set(rname.values())
    recorded = {r["name"] for r in rec.values() if r.get("sequence")}
    flying = sorted(n for n in reach_names if FLYING.search(n) or FLY_MOVE.search(n))
    fly_idle = (_motion_of(em, played, by_name, ("IDLE_WAIT_FLY", "IDLE_FLY", "IDLE_COMBAT_FLY"), "first")
                or (tuple(TUNE[em]["fly_idle"]) if "fly_idle" in TUNE.get(em, {}) else None))
    if fly_idle is None and any("TAKE_OFF" in r["name"] and r.get("sequence") for r in rec.values()):
        # flying wyverns share bank 1's layout: 1:1 = the looping hover (Rathalos IDLE_WAIT_FLY, Paolumu, Bazelgeuse:
        # their IDLE_FLY recordings played nothing of their own from the ground)
        b1 = mhw_clips._lmt(em, "00", 1) if (ROOT / f"extracted/mhw/files/em/{em}/00/mot/{em}_01").exists() else {}
        if 1 in b1 and b1[1].loop_frame >= 0:
            fly_idle = (1, 1)
            notes.append("flying idle 1:1 from bank 1's layout (IDLE_FLY recorded nothing of its own)")
    flies = bool(flying) and fly_idle is not None
    moves = {n: ("run" if re.search(r"DASH|RUN|GLIDE", n) and not n.startswith("TIRED") else "walk")
             for n in reach_names if MOVE.search(n) or (flies and FLY_MOVE.search(n))}
    turns = sorted(n for n in reach_names if TURN.search(n) and (flies or "FLY" not in n))
    waits = sorted(n for n in reach_names if WAIT.search(n))
    skip = mhw_roster.SKIP_COMMON + EXTRA_SKIP
    if flying and not flies:
        # flight locomotion only: attacks recorded whole from the ground (Nergigante's FLYING_ATTACK dive: jump, dive,
        # crash in one recorded sequence) stay
        skip += "|^GLIDE|_FLY$|_FLY_|^FLY_|^TAKE_OFF|^LANDING$"
        notes.append(f"GROUND-ONLY first version: flight locomotion skipped (no flying idle recorded); flying names: "
                     + ", ".join(flying[:12]))
    alias = {}
    threats = sorted(n for n in recorded if n.startswith("THREAT") and "FLY" not in n)
    for n in reach_names:
        if n in recorded or not threats:
            continue
        if n == "DISCOVER" or (n.startswith("THREAT") and "FLY" not in n):
            alias[n] = threats[0]
    if alias:
        notes.append(f"aliases {alias}")

    def first_name(*cands):
        return next((c for c in cands if c in recorded), None)
    reactions = {"flinch": first_name("DAMAGE_LOW", "DAMAGE_SMALL", "DAMAGE_MIDDLE"),
                 "topple": first_name("DAMAGE_DOWN"),
                 "head_break": first_name("DAMAGE_HEAD_BREAK", "PARTS_BREAK_ACTION", "PARTS_BREAK", "DAMAGE_PARTS_BREAK"),
                 "tail_break": first_name("DAMAGE_TAIL_BREAK")}
    if flies:
        reactions.update(flinch_air=first_name("DAMAGE_AIR", "DAMAGE_MIDDLE_AIR"),
                         topple_air=first_name("DAMAGE_DROP_TO_GROUND"))
    reactions = {k: v for k, v in reactions.items() if v}
    aid, r = _first(actions, r"^DAMAGE_DOWN$")
    topple_clip = (_own(r, aid)[0]["bank"], _own(r, aid)[0]["motion"]) if r else loco["hurt"]
    notes.append(f"reactions {reactions}, topple clip {topple_clip}")

    contexts = [c for c in (0, 1, 3, 7, 9, 10) if str(c) in data["contexts"]]
    start = [3, 1] if 3 in contexts else [1, 0]
    entry = hr_entry_nodes(data)
    if entry:
        notes.append(f"High Rank entry nodes {entry} (Master Rank branch of Combat_Main left out)")
    think = {"rank": 1, "contexts": contexts, "entry_nodes": entry, "transient": [c for c in contexts if c != 0], "start": start,
             "moves": moves, "turns": turns, "waits": waits, "skip": skip, "alias": alias, "explicit": {},
             "reactions": reactions, "topple_clip": topple_clip, "poise": 100, "parts": "poedb"}
    # 0x101 (p1 = a state value) is the monster's engine-side state, and 0 its default in every table read so far:
    # Jyuratodus 0 = out of the mud, Dodogama 0 = jaw empty, Xeno'jiiva 0 = not charged, Tobi-Kadachi 0 = the combat
    # tree (else a map branch that only searches). Unset, no branch matches: halts / loops in the sim
    think["states"] = {0x101: 0}
    tune_cfg = {}
    if em in TUNE:
        tune = dict(TUNE[em])
        tune.pop("fly_idle", None)
        tune_cfg = tune.pop("cfg", {})
        think["skip"] += tune.pop("skip_extra", "")
        think["alias"] = {**think["alias"], **tune.pop("alias", {})}
        think.update(tune)
        notes.append(f"hand corrections {TUNE[em]}")

    # ---------------------------------------------------------------- flight table
    cfg_air = None
    if flies:
        def mo(cands, default, want="loop_moving"):
            return _motion_of(em, played, by_name, cands, want) or default
        fidle = mo(("IDLE_WAIT_FLY", "IDLE_FLY", "IDLE_COMBAT_FLY"), None, "loop_still") or fly_idle
        ft = mo(("SNAKE_TURN_STEP_FLY", "QUICK_TURN_FLY", "NORMAL_TURN_FLY", "SNAKE_TURN_FLY"), None, "first")
        fturn = _turns(em, *ft) if ft else (_turns(em, 1, 23) if fidle and fidle[0] == 1 else {})
        fturn = {k: fturn.get(k, fidle) for k in ("left90", "right90", "left180", "right180")}
        # flight state changes by name (the builder's TAKES_OFF / LANDS sets are Rathalos's names)
        think["takes_off"] = sorted(n for n in reach_names | recorded if "TAKE_OFF" in n or n in ("SUDDEN_RISE", "SUDDEN_RISE_MANUAL"))
        think["lands"] = sorted(n for n in reach_names | recorded if "LANDING" in n or n.endswith("_TO_GROUND"))
        notes.append(f"take-off {think['takes_off']}, landing {think['lands']}")
        # flight moves come from the FLIGHT bank: the lab forced GLIDE_COMBAT with the monster on the ground and MHW
        # played its ground run (Bazelgeuse 0:23, Rathalos 0:33) - flying "with its running animation" (owner 2026-11-06)
        fbank = fidle[0] if fidle else 1
        floops = _moving_loops(em, fbank)
        fwalk = mo(("STEP_FRONT_FLY_SHORT", "STEP_FRONT_FLY", "WALK_FLY", "MOVE_FLY"), fidle, "first")
        frun = mo(("GLIDE_COMBAT", "GLIDE"), fidle)
        if frun and frun[0] != fbank:
            frun = floops[len(floops) // 2][1] if floops else fidle
            notes.append(f"flight run from bank {fbank} loops {floops[:4]}: {frun}")
        if fwalk and fwalk[0] != fbank:
            fwalk = floops[0][1] if floops else fidle
        cfg_air = {"loco": {"idle": fidle, "walk": fwalk, "run": frun, "back": mo(("STEP_BACK_FLY",), fidle, "first")},
                   "turn": fturn, "run_distance": 22.0, "attacks": {}, "landing": tuple(think["lands"]) or ("LANDING",)}
        import mhw_turns
        think["fly_height_m"] = round(mhw_turns.flight_altitude(mhw_turns.recorded_heights(em)) or 4.0, 1)
        notes.append(f"flight table {cfg_air['loco']} turns {fturn}, altitude {think['fly_height_m']} m")

    sd = mhw_roster.spawn_difficulty(em) if em in mhw_roster.DIFFICULTY else {"rating": 6.0}  # hand entries: their own
    rating = sd["rating"]
    cfg = {"key": e["key"], "name": e["name"], "dst": e["dst"], "folder": re.sub(r"[^A-Za-z0-9]", "", e["name"]),
           "size": "large", "hp": int(round(30000 * (rating / 5.5) ** 0.5, -3)),
           "poise": 999, "damage": int(round(60 * (rating / 5.5) ** 0.6)),
           "spawn_distance_m": 20.0 if em == "em013" else 15.0, "turn_speed_deg": 110.0,
           "sound_set": em, "loco": loco, "turn": turn, "turn_in_place": True, "full_last_segment": True,
           "attacks": {}, "follow": follow, "explicit_chains": [], "think": think, "spawn_difficulty": sd,
           "_notes": ["DRAFT from tools/mhw/mhw_autocfg.py (recording " + f"{em}_actions.json)"] + notes}
    if cfg_air:
        cfg["air"] = cfg_air
    cfg.update(tune_cfg)
    return cfg


if __name__ == "__main__":
    for em in [a for a in sys.argv[1:] if not a.startswith("--")]:
        c = draft(em)
        if "--json" in sys.argv:
            print(json.dumps(c, indent=1, default=str))
        else:
            print(em, c["name"], c["dst"], "hp", c["hp"], "damage", c["damage"])
            for n in c["_notes"]:
                print("  ", n)
