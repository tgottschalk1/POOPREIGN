"""Controller table (ai.json, the schema src/lab/boss_ai.cpp reads) for a DARK SOULS II character from its own data.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_ai.py c3180 318020

Sources (all the character's own): attack clips = every a65 clip whose TAE hits / shoots (tae_ds3.json from
tools/ds2/ds2_params.py); combos = EnemyComboBehaviorParam of the behaviour id (stage clips a65_GG_1vs0 chained the way
each combo lists its stage rows, one branch per combo); ranges = DS2 AttackRange (stage 1 / action), refined later by
the measured reach (tools/ds3/attack_reach.py through build_ds2_enemy.py); cooldowns = the action reload times;
locomotion / reactions = the character's own clip ids (DS2 naming: 0 / 7001 idle, 30010 / 37001 walk, 40010 / 47001
jog, 6001x / 6701x side walk, 1100xx steps, 16xxxx damage, 161230 stagger, 170010 death); turn speed = EnemyMoveParam.

Not yet from the source: the EzState AI's choice weights / conditions (tools/ds2/ds2_esd.py dumps them; every
eligible attack starts with the same weight) and DS2's engine-driven attack dash (AttackMoveId lunges): listed in
'limitations'.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_attacks  # noqa: E402
from ds2_common import ROOT, SRC, params, read_json, write_json  # noqa: E402


def first(clips, *ids):
    return next((i for i in ids if i in clips), None)


def locomotion(clips, weapon=1):
    """DS2 locomotion of a weapon set: Wep0<n> clips (idle 700n, walk 3700n, jog 4700n, side walk 670n1-4) first."""
    w = weapon
    idle = first(clips, 7000 + w, 7001, 7002, 0)
    walk = first(clips, 37000 + w, 37001, 37002, 30010) or idle
    run = first(clips, 47000 + w, 47001, 47002, 40010) or walk
    side = {d: first(clips, 67000 + (w - 1) * 10 + d + 10, 67000 + d + 10, 60010 + d) for d in (1, 2, 3, 4)}  # forward, back, left, right
    loco = {"idle": idle, "walk": walk, "run": run,
            "turn": {"left90": idle, "right90": idle, "left180": idle, "right180": idle},  # DS2: right turns only -> rotate in place
            "death": first(clips, 170010, 170020, 170000) or idle, "dead": first(clips, 170010, 170020) or idle,
            "posture_break": first(clips, 161230, 161010, 160055) or idle,
            "step_back": first(clips, 110011, 110031) or side[2] or walk,
            "strafe_left": side[3] or walk, "strafe_right": side[4] or walk,
            "leave": first(clips, 110031, 110011) or walk}
    reactions = sorted(c for c in clips if 160000 <= c < 170000 and c not in (loco["posture_break"],))
    return loco, reactions


def attack_clips(tae, weapon=1):
    """{clip: [events]} of the weapon set's a65 clips (a65_GG_WRS0, W = weapon) that hit (type 1) or shoot (type 2)."""
    return {a["id"]: [e for e in a["events"] if e["type"] in (1, 2)] for a in tae
            if a["id"] // 1000000 == 65 and a["id"] % 10000 // 1000 == weapon and any(e["type"] in (1, 2) for e in a["events"])}


def weapon_sets(chr_id, enemy_id):
    """{weapon number: behaviour id} of the enemy's weapon slots that have their own attack clips."""
    e = params("EnemyParam")[enemy_id]
    weapons = params("EnemyEquipWeaponParam")
    tae = read_json(SRC / chr_id / "tae_ds3.json")
    out = {}
    for k in range(6):
        wid = e.get(f"equipWeaponAId0{k}", 0)
        if wid in weapons and attack_clips(tae, k + 1):
            out.setdefault(k + 1, weapons[wid]["behaviorId"])
    return out


# DS2 NON_INTERRUPTIBLE_TYPE (Smithbox DS2S enum; the param field is misleadingly called AttackInvincible)
ARMOR = {1: "super_armor", 2: "hyper_armor", 3: "invincible", 4: "damage_immunity"}


def fit_transitions(ai, chr_id):
    """Reviewed owner-test models: match combo handoffs to the following source pose.

    EnemyComboBehaviorParam gives the stage order, not a time in seconds. The
    exported NSA clips include a complete return-to-idle tail for use when the
    combo ends; waiting through that tail before the next stage snaps back into
    its windup. Fit a shared cut for every outgoing edge (including stages held
    in the controller's queuedCombo_), AFTER all hit/shot windows. This is a
    measured pose fit, not a decoded Morpheme blend/cancel window. Do not apply
    it to unreviewed models or dash clips, whose dash_to owns the handoff.
    """
    if chr_id not in {"c3180", "c6020", "c5030", "c5010"}:
        return
    if chr_id == "c5010":
        # ai501000, machine 2147483642: state 2 dispatches to states 11/13
        # only at >=110 degrees; those reach state 19 -> action 16. The
        # unconditional-table fallback gave this tail sweep a forward weight
        # of 1, although measured reach is 0..0.1 m forward / 0..5.3 m rearward.
        # Dispatch the sweep through its own rear cone, retaining the original heading.
        for key, attack in ai["attacks"].items():
            if attack["animation"] != 65161010:
                continue
            for band in ai["bands"]:
                band["weights"].pop(key, None)
            ai["limitations"] = [n for n in ai["limitations"] if n !=
                                 f"1 attack(s) are not in the source EzState table and were given weight 1: {key}"]
            ai["rear_attacks"] = {"min_angle_deg": 110, "max_dist": 5.0, "chance": 60,
                                  "hold_facing": True, "weights": {key: 1}}
            note = ("65161010: rear-only tail sweep removed from forward bands (ai501000 machine 2147483642 "
                    "states 2/11/13/19); rear cone 110 degrees, 5 m with a 0.3 m margin")
            if note not in ai["limitations"]:
                ai["limitations"].append(note)
    import numpy as np
    sys.path.insert(0, str(ROOT / "tools/ds3"))
    import render_pose

    src = SRC / chr_id
    skeleton = read_json(src / "export/skeleton.json")
    tae = {a["id"]: a for a in read_json(src / "tae.json")}
    clips = {}

    def clip(cid):
        if cid not in clips:
            clips[cid] = read_json(src / f"export/clips/{cid}.json")
        return clips[cid]

    def points(cid, frame):
        return np.array([m[:3, 3] for m in render_pose.pose(skeleton, clip(cid), frame).values()])

    edges = {}
    for key, attack in ai["attacks"].items():
        for branch in attack.get("combo_branches", []):
            chain = [key, *map(str, branch["clips"])]
            for before, after in zip(chain, chain[1:]):
                if ai["attacks"][before]["animation"] % 10 == 1:
                    continue  # BladeDash: stop by distance, not by pose
                edges.setdefault(before, set()).add(after)

    fits = {}
    for key, targets in sorted(edges.items()):
        attack = ai["attacks"][key]
        cid = attack["animation"]
        c = clip(cid)
        hits = [e["end"] for e in tae.get(cid, {}).get("events", [])
                if e["part"] == "pl" and e["type"] in (2200, 2201, 2202, 2300, 2301)]
        if not hits:
            continue
        step = c["spline"]["frameDuration"]
        last = c["spline"]["numFrames"] - 1
        first = math.ceil((max(hits) + 1e-5) / step)
        destinations = [points(ai["attacks"][target]["animation"], 0) for target in sorted(targets)]

        def error(frame):
            p = points(cid, frame)
            # One cancel_at per clip: minimize the worst branch, not just the
            # first one (Pursuer's two different third strikes share stage 2).
            return max(float(np.linalg.norm(p - q, axis=1).mean()) for q in destinations)

        end_error = error(last)
        candidates = [(error(frame), frame) for frame in range(first, last - 1)]
        if not candidates:
            continue
        best_error, frame = min(candidates)
        if best_error >= end_error * .5:
            continue  # no convincing source-pose junction: retain the full clip
        cut = round(frame * step, 6)
        if attack.get("cancel_at", 0) > 0 and abs(attack["cancel_at"] - cut) > 1e-5:
            continue  # preserve an explicitly authored handoff
        attack["cancel_at"] = cut
        fits[key] = {"animation": cid, "next": sorted(map(int, targets)), "last_hit_or_shot": round(max(hits), 6),
                     "cancel_at": cut, "duration": c["duration"], "mean_bone_gap_m": round(best_error, 3),
                     "end_mean_bone_gap_m": round(end_error, 3)}

    # The source side-walk loops close; the old universal 1.2 s timeout cut all
    # four models mid-stride. Keep exactly one complete exported cycle.
    r = ai["reposition"]
    r["strafe_time"] = max(clip(r[k])["duration"] for k in ("strafe_left", "strafe_right"))
    ai["recover_time"] = [0.0, 0.0]  # final stages already include their full authored recovery
    ai["ds2"]["transition_fit"] = {"method": "post-hit source bone-pose fit; Morpheme blend windows not decoded",
                                    "combos": fits}


def source_bands(chr_id, behaviour, attacks, head_keys, limitations):
    """Distance bands and attack weights read from the character's own EzState AI (tools/ds2/ds2_esd_eval.py).

    The battle loop dispatches on target distance and then rolls 1-100 into a slot, branching by roll ranges onto
    action ids; action 50 + k is EnemyComboBehaviorParam combo k, anything below is a motion group directly. The
    width of a roll range is the weight. Where the evaluator cannot resolve a character's table it returns no bands
    and every attack keeps the uniform weight it had before - that case is recorded in `limitations`, never guessed.

    Weights are keyed by motion group; a group with several attack heads (clip variants, and the group's dash
    opener) splits its weight between them."""
    uniform = [{"min_dist": 0.0, "weights": {k: 10 for k in head_keys}}]
    try:
        import ds2_esd_eval
        table = ds2_esd_eval.weights(chr_id, behaviour)
    except Exception as error:  # a script soulstruct cannot load, or no battle loop of this shape
        limitations.append(f"EzState attack weights not read ({type(error).__name__}): every attack is equally likely")
        return uniform
    bands = table.get("bands") or []
    if not bands:
        limitations.append("EzState attack weights not read (no resolvable distance/roll table): "
                           "every attack is equally likely")
        return uniform
    groups = {}
    for k in head_keys:
        groups.setdefault(attacks[k]["animation"] // 10000 % 100, []).append(k)
    out, unmapped = [], set()
    for band in bands:
        weights = {}
        for group, weight in (band.get("weights") or {}).items():
            keys = groups.get(int(group))
            if not keys:
                unmapped.add(int(group))
                continue
            share = max(1, round(weight / len(keys)))
            for k in keys:
                weights[k] = weights.get(k, 0) + share
        if weights:
            out.append({"min_dist": round(float(band["min_dist"]), 2), "weights": weights})
    if not out:
        limitations.append("EzState attack weights resolved no attack this character owns: equal weights kept")
        return uniform
    out.sort(key=lambda b: b["min_dist"])
    out[0]["min_dist"] = 0.0  # the controller requires a band at 0
    missing = [k for k in head_keys if not any(k in b["weights"] for b in out)]
    if missing:  # an attack the source table never selects would otherwise never be picked at all
        for k in missing:
            out[0]["weights"].setdefault(k, 1)
        limitations.append(f"{len(missing)} attack(s) are not in the source EzState table and were given weight 1: "
                           f"{', '.join(sorted(missing))}")
    if unmapped:
        limitations.append(f"EzState motion group(s) with no converted attack head: {sorted(unmapped)}")
    for note in table.get("notes") or []:
        limitations.append(f"EzState: {note}")
    return out


def build(chr_id, enemy_id, size="large", weapon=1):
    src = SRC / chr_id
    grabs_path = ROOT / "data/ds2_grabs.json"
    # data/ds2_grabs.json records each converted grab by its success ('owner') clip, which in every reviewed DS2
    # model is the catch clip + 10 (65131010 -> 65131020, 65141010 -> 65141020, 65051010 -> 65051020). Without this
    # four models carried a "grab not converted" limitation for a grab that is wired.
    wired_grabs = {g["owner"] for g in (read_json(grabs_path)["models"].get(chr_id, []) if grabs_path.exists() else [])}
    tae = read_json(src / "tae_ds3.json")
    rows = [c for c in read_json(src / "export/clips/manifest.json")["clips"] if c["status"] == "ok"]
    clips = {c["anim_id"] for c in rows}
    durations = {c["anim_id"]: c["duration"] for c in rows}
    e = params("EnemyParam")[enemy_id]
    weapons = params("EnemyEquipWeaponParam")
    slot = e.get(f"equipWeaponAId0{weapon - 1}", 0)
    behaviour = weapons[slot]["behaviorId"] if slot in weapons else next(
        (weapons[e[f"equipWeaponAId0{k}"]]["behaviorId"] for k in range(6) if e.get(f"equipWeaponAId0{k}", 0) in weapons), int(chr_id[1:]) * 100)
    move = params("EnemyMoveParam").get(e["moveId"], {})
    common = params("EnemyCommonParam").get(e["commonId"], {})
    combos = params("EnemyComboBehaviorParam").get(behaviour, {})
    loco, reactions = locomotion(clips, weapon)
    hitting = attack_clips(tae, weapon)
    by_id = {a["id"]: a for a in tae}

    def gg(c):
        return c // 10000 % 100

    def stage(c):
        return c % 100 // 10

    def variant(c):
        return c % 10000 // 100 % 10

    attacks, heads, limitations = {}, [], []
    # combo chains per motion group (one branch per combo row using it)
    combo_groups = {}
    for k in range(16):
        motion = combos.get(f"combo{k}AttackMotionId", 0)
        ids = [combos.get(f"combo{k}AttackId0{s}", 0) for s in range(1, 5)]
        if motion and ids[0] and ids[0] > 0:
            combo_groups.setdefault(motion, []).append((k, [i for i in ids if i and i > 0]))
    followers = set()
    key_of = {}

    def key(c, prefix):
        if c not in key_of:
            key_of[c] = f"{prefix}{len(key_of):04d}"
        return key_of[c]

    for motion, rows in combo_groups.items():
        stage_variants = {}
        for _, ids in rows:
            for s, did in enumerate(ids, start=1):
                stage_variants[s] = list(dict.fromkeys([*stage_variants.get(s, []), did]))
        def clip_for(s, did):
            v = stage_variants[s].index(did)
            c = 65000000 + motion * 10000 + weapon * 1000 + v * 100 + s * 10
            return c if c in hitting else None
        branches = []
        head = None
        for _, ids in rows:
            path = [clip_for(s, did) for s, did in enumerate(ids, start=1)]
            if not path or path[0] is None:
                continue
            head = head or path[0]
            rest = [c for c in path[1:] if c is not None]
            followers.update(rest)
            if rest:
                branches.append(rest)
        if head:
            heads.append((head, branches))
    for c in sorted(hitting):
        if c in followers or any(c == h for h, _ in heads):
            continue
        if stage(c) > 1 and (c - (stage(c) - 1) * 10) in hitting:
            followers.add(c)  # an action's later stage (grab success / follow-through) plays only from its first stage
            continue
        heads.append((c, []))
    cooldowns = {}
    for c, branches in heads:
        shots = [ev for ev in hitting[c] if ev["type"] == 2 and max(
            params("EnemyBulletParam").get(ev.get("ds2", {}).get("bullet", -1), {}).get("initialVelocity", 0),
            params("EnemyBulletParam").get(ev.get("ds2", {}).get("bullet", -1), {}).get("maxSpeed", 0)) > .5]
        ev = shots[0] if shots else hitting[c][0]
        r = ds2_attacks.resolve(behaviour, c, {"type": 2200 if ev["type"] == 1 else 2300, "params": {"ID": "0", "f0": "0"}})
        # ds2_params already resolved this event's own slot and stored its AttackRange; re-resolving with a hardcoded
        # slot 0 picks the wrong combo stage / damage slot. 2.0 is DS2's untouched default, not a real range: record
        # it as a limitation rather than shipping it as if it were measured.
        rng = ev.get("ds2", {}).get("range") or r.get("range") or 0
        if not rng:
            rng = 2.0
            limitations.append(f"{c}: no AttackRange in the source action (DS2 default 2 m used)")
        first_hit = min(x["start"] for x in hitting[c])
        a = {"animation": c, "min": 0.0, "max": round(float(rng), 2), "track_until": round(first_hit * 0.8, 3)}
        if shots:
            a["ranged"] = True  # boss_ai: a shot in reach does not shut out approaching for a melee attack (DS2 has no weights)
        if shots and rng <= 2.0:
            # DS2 leaves a shot's AttackRange at the 2 m default (its EzState AI picks shots by distance): use the
            # bullet's own flight distance (max speed x life), 4 m minimum so it is not fired point blank
            b = params("EnemyBulletParam").get(ev.get("ds2", {}).get("bullet", r.get("bullet", -1)), {})
            flight = max(b.get("maxSpeed", 0), b.get("initialVelocity", 0)) * b.get("bulletLife", 0)
            a.update(min=4.0, max=round(min(30.0, max(8.0, 0.6 * flight)), 1))
        if branches:
            share = round(100 / len(branches))
            a["combo_branches"] = [{"chance": share, "clips": [int(key(x, "8")) for x in br]} for br in branches]
            a["combo_require_range"] = True
        reload = r.get("reload", (0, 0))
        if reload and max(reload) > 0:
            cooldowns[str(c)] = float(max(reload))
        # data/ds2_grabs.json keys the wired grabs by their EnemyDamageParam row (source_row), which is the head of
        # the chain resolve() returns; four models were carrying a "not converted" limitation for a grab that is.
        if r.get("grab") and r["grab"][0][0] not in wired_grabs:
            limitations.append(f"{c}: DS2 grab (paired clip not converted): plays as a plain attack")
        # DS2 NON_INTERRUPTIBLE_TYPE of the action (the Smithbox field is named AttackInvincible, but its enum is
        # 1 Super Armor / 2 Hyper Armor / 3 Invincible / 4 Damage Immunity). Carried so the source behaviour is not
        # lost; the controller has no armour concept yet, so it does nothing until boss_ai learns to read it.
        armor = r.get("invincible", 0)
        if armor:
            a["ds2_armor"] = ARMOR.get(armor, str(armor))
        attacks[key(c, "9")] = a
    # DS2 attack dash: the motion group's BladeDash clip (a65_GG_1011, forward root motion baked from the attack move's
    # dash speed by ds2_extract) lunges from the stage-1 AttackRange and chains into the group's combo; build_ds2_enemy
    # sets its dash_to to the opener's fitted reach (the dash stops there and the swing starts in reach)
    for c, branches in list(heads):
        dash_clip = c + 1
        if c % 1000 != 10 or c % 10000 // 100 % 10 or dash_clip not in clips:
            continue
        opener = attacks[key(c, "9")]
        chains = [[int(key(c, "9")), *[int(key(x, "8")) for x in br]] for br in branches] or [[int(key(c, "9"))]]
        attacks[key(dash_clip, "9")] = {"animation": dash_clip, "min": 0.0, "max": opener["max"],
                                         "track_until": round(durations.get(dash_clip, 1.5), 3), "dash_for": key(c, "9"),
                                         "combo_branches": [{"chance": round(100 / len(chains)), "clips": ch} for ch in chains],
                                         "combo_require_range": True}
    for c in followers:
        ev = hitting.get(c)
        first_hit = min(x["start"] for x in ev) if ev else 0.5
        attacks[key(c, "8")] = {"animation": c, "min": 0.0, "max": 99.0, "track_until": round(first_hit * 0.8, 3)}
    head_keys = [k for k in attacks if k.startswith("9")]
    # The controller uses one rate for walking-while-facing AND for turning on the spot, because ds2_ai aliases every
    # DS2 turn clip to idle (locomotion() below) and BossController::Face rotates the body instead. DS2 splits those:
    # fWalkRotationSpeedOnHighSpeed while moving, quickTurnRotateSpeed for a turn in place. The larger of the two is
    # the faithful cover for both - Lud and Zallen walk-rotate at 40 deg/s but quick-turn at 135, and at 40 they could
    # never clear the controller's 30 deg facing gate against a player strafing at 3 m (~80-95 deg/s of bearing).
    walk_turn = math.degrees(move.get("fWalkRotationSpeedOnHighSpeed", math.pi))
    quick_turn = math.degrees(move.get("quickTurnRotateSpeed", 0) or 0)
    turn = round(max(walk_turn, quick_turn), 1)
    ai = {"comment": "Generated by tools/ds2/ds2_ai.py from the DARK SOULS II character's own data (EnemyParam "
                     f"{enemy_id}, behaviour {behaviour}): attack clips from TAE hits / shots, combos from "
                     "EnemyComboBehaviorParam, ranges from AttackRange, cooldowns from reload times.",
          "source_goal": f"DS2 behaviour {behaviour} (weapon {weapon})", "source_goal_name": f"ai{enemy_id // 10 * 10:06d}.esd",
          "idle": loco["idle"], "death": loco["death"], "walk": loco["walk"], "run": loco["run"],
          "run_distance": 7.0, "turn_speed_deg": turn, "turn": loco["turn"], "attacks": attacks,
          "bands": source_bands(chr_id, behaviour, attacks, head_keys, limitations),
          # odds are keyed by the attack head; after a combo the controller's current attack is the last follower
          # (8xxxx), so without this every DS2 boss with combos never stepped back or strafed after a string
          "reposition_odds": {k: 20 for k in head_keys}, "reposition_from_root": True,
          # DS2 only (boss_ai.AiConfig::trackOutsideTurnWindows, default off): a DS2 attack's TAE 224 windows cover
          # only part of the clip, and track_until is set here deliberately - for the attack dash it is the whole
          # lunge. Without this the windows silence track_until entirely. Inside a window the source rate still
          # rules and a rate-0 window is still a commitment; this only fills the gaps. DS3 tables do not set it.
          "track_outside_turn_windows": True,
          "reposition": {"step_back": loco["step_back"], "step_back_weight": 10, "strafe_left": loco["strafe_left"],
                         "strafe_right": loco["strafe_right"], "strafe_weight": 20, "strafe_time": 1.2, "leave": loco["leave"],
                         "leave_weight": 0, "leave_time": 1.0},
          "track_time": 0.5, "recover_time": [0.0, 0.15], "reactions": reactions,
          "distance_offset_m": round(common.get("fHitRadius", 0.5), 2), "source_cooldowns": cooldowns,
          "ds2": {"behaviour": behaviour, "walk_speed": move.get("fWalkSpeedMax"), "dash_speed": move.get("fDashSpeedMax"),
                  "walk_turn_deg": round(walk_turn, 1), "quick_turn_deg": round(quick_turn, 1),
                  "combo_motions": sorted(combo_groups)},
          "limitations": limitations}
    fit_transitions(ai, chr_id)
    return ai, loco


if __name__ == "__main__":
    ai, loco = build(sys.argv[1], int(sys.argv[2]))
    write_json(SRC / sys.argv[1] / f"ai_{sys.argv[2]}.json", ai)
    print({k: (v if not isinstance(v, (dict, list)) else len(v)) for k, v in ai.items()})
    for k, a in ai["attacks"].items():
        print(k, a)
