"""Per-monster fight settings on top of the drafted config, all from MHW's own motions (called by build_mhw_enemy.build after
mhw_takes): Fatalis's two stances / stage-breath HP gates / reactions, Radobaan's roll, steering rates, part-break clips."""
import mhw_extract
import mhw_rage

L2, L4 = 0, 1
HEAD_BREAK_FX = 99990790  # Fatalis: head broken = fire attacks weakened (row in mhw_rage.rows)
# Steering while walking / gliding (deg/s, deg/s^2). Recorded: glides 14-47 deg/s (Teostra 1:10 p90 26, Rathalos 1:11 42),
# runs 40-47; the import turned them at a flat 110 deg/s from the first frame.
STEER = {"ground": (70.0, 160.0), "air": (45.0, 60.0)}


def fatalis(cfg):
    think, alias = cfg["think"], cfg["think"].setdefault("alias", {})
    l2 = {"loco": {"idle": (0, 0), "walk": (0, 23), "run": (0, 23)},
          "turn": {"left90": (0, 32), "right90": (0, 42), "left180": (0, 33), "right180": (0, 43)}}
    l4 = {"loco": {"idle": (0, 2), "walk": (0, 157), "run": (0, 157), "death": (3, 44)},
          "turn": {"left90": (0, 52), "right90": (0, 67), "left180": (0, 53), "right180": (0, 68)}}
    cfg["loco"].update(l2["loco"], death=(3, 41), hurt=(3, 31))
    cfg["turn"].update(l2["turn"])
    cfg["turn_in_place"] = True
    think["stances"] = {"fn": 0x101, "tables": {L2: l2, L4: l4}}
    cfg["air"]["loco"].update(idle=(1, 1), walk=(1, 37), run=(1, 37), back=(1, 1))
    cfg["air"]["turn"].update(left90=(1, 31), right90=(1, 33), left180=(1, 31), right180=(1, 33))
    think["topple_clip"] = (3, 31)
    think["reactions"] = {"flinch": "L2_DAMAGE_LOW", "flinch@1": "L4_DAMAGE_LOW", "flinch_air": "FLY_DAMAGE_LOW",
                          "topple": "L2_DAMAGE_DOWN", "topple@1": "L4_DAMAGE_DOWN", "topple_air": "FLY_SWITCH_L4_DAMAGE_DOWN",
                          "head_break": "L2_HEAD_BREAK_DAMAGE_DOWN", "head_break@1": "L4_HEAD_BREAK_DAMAGE_DOWN"}
    think["lands"] = [*think.get("lands", []), "FLY_SWITCH_L2_ASSAULT_START", "FLY_SWITCH_L4_DAMAGE_DOWN"]
    modes = think["modes"][0]["on_action"]
    modes.update({"FLY_SWITCH_L4.*": L4, "L2_LANDING": L2, "FLY_SWITCH_L2.*": L2, "L2_STAGE_BREATH_START": L2})
    # MHW: the stage breath at HP steps, from whichever stance he is in (never picked by the think tables themselves)
    think["gates"] = [{"below": b, "actions": {L2: "L2_STAGE_BREATH_START", L4: "L2_STAGE_BREATH_START"}} for b in (.78, .5, .22)]
    think["skip"] += "|^L4_STAGE_BREATH_START|^L[24]_(FINAL_MODE_)?STAGE_BREATH_START_02|^L[24]_FINAL_MODE"
    # 24 m up for the whole flame: the hold / close motions carry no height of their own
    heights = {2: 24.0, 3: 24.0, 4: 24.0}
    cfg["chain_heights"] = {"L2_STAGE_BREATH_START": heights}
    cfg["travel_synth"] = {**cfg.get("travel_synth", {}), (8, 240): 0.0}  # its 72 m fly-out to the arena's end stays on the spot
    # graph request slots (~107): by the think tables' own pick counts (1500 simulated picks), twins and never-picked actions
    # play the nearest picked action of the same stance and kind
    alias.update({"L2_BREATH_MULTI_START_01": "L2_BREATH_MULTI_START_02", "L2_HIGH_POWER_THREE_BREATH_MULTI_START": "L2_BREATH_MULTI_START_02",
                  "L4_BREATH_MULTI_START_01": "L4_BREATH_SINGLE", "L4_BREATH_MULTI_START_02": "L4_BREATH_SINGLE",
                  "FLY_BREATH_MULTI_START_01": "FLY_BREATH_SINGLE", "FLY_BREATH_MULTI_START_02": "FLY_BREATH_SINGLE", "FLY_VERTICAL_BREATH": "FLY_UNDER_BREATH",
                  "L4_SWITCH_L2_HIGH_POWER_THREE_BREATH_MULTI_START": "L4_SWITCH_L2_SHORT",
                  "L2_FAR_SCRATCH": "L2_NEAR_SCRATCH", "L2_FAR_SIDE_SCRATCH": "L2_NEAR_SCRATCH", "L2_NEAR_SIDE_SCRATCH": "L2_NEAR_SCRATCH",
                  "L4_QUICK_BREATH_R": "L4_QUICK_BREATH", "L4_ZERO_RANGE_BREATH": "L4_QUICK_BREATH", "L4_ALL_ANGLE_BREATH_L": "L4_ALL_ANGLE_BREATH",
                  "L4_FRONT_SWING_BREATH": "L4_ALL_ANGLE_BREATH", "L4_BACK_SWING_BREATH": "L4_ALL_ANGLE_BREATH", "L4_ZERO_RANGE_BACK_BREATH_START": "L4_ALL_ANGLE_BREATH",
                  "L4_NEAR_FIRE_BITE": "L4_SHORT_BITE", "L4_FAR_FIRE_BITE": "L4_SHORT_BITE",
                  "L2_RUSH_START": "L2_FAR_DUST_EXPLOSION_START", "L2_RUSH_TURN_START": "L2_FAR_DUST_EXPLOSION_START",
                  "L4_RUSH_START": "L4_FAR_DUST_EXPLOSION_START", "L4_RUSH_TURN_START": "L4_FAR_DUST_EXPLOSION_START",
                  "L4_RANGE_RESET_DUST_EXPLOSION_START": "L4_FAR_DUST_EXPLOSION_START",
                  "L4_SWITCH_L2_RUSH_START": "L4_SWITCH_L2_RUSH_TURN_START", "L2_SWITCH_L4_RUSH_START": "L2_SWITCH_L4_RUSH_TURN_START",
                  "L4_SWITCH_L2_ZERO_RANGE_BREATH": "L4_SWITCH_L2_RANGE_RESET_DUST_EXPLOSION_START",
                  "L4_SWITCH_L2_ZERO_RANGE_BACK_BREATH_START": "L4_SWITCH_L2_RANGE_RESET_DUST_EXPLOSION_START",
                  "L2_BACK_JUMP_BREATH_START": "L2_QUICK_BREATH", "L2_UNDER_BREATH": "L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT",
                  "L2_THREAT": "L2_BIND_VOICE", "L4_THREAT": "L4_BIND_VOICE"})
    think["skip"] += "|^L[24]_NEW_CATCH"
    think["part_fx"] = {"head": HEAD_BREAK_FX}
    # the upright side flinches 3:2 / 3:3 carry the wing breaks (a break on four legs waits), the knock-down opener the head's
    think["break_motions"] = {"wing_l": {L2: (3, 2)}, "wing_r": {L2: (3, 3)}}


def radobaan(cfg):
    think = cfg["think"]
    cfg["explicit_chains"], think["explicit"] = [], {}  # mhw_takes.FINISH holds the recorded roll chains
    cfg.pop("travel_synth", None)
    cfg["track"] = {(10, 54): 2.4}                # aims while curling up, then rolls straight (recorded: 0 deg/s)
    cfg["pass_by"] = {(8, 64): 9.0}
    cfg["pass_through"] = [(8, 64)]
    cfg["wall"] = {(8, 64): [((10, 85), 1.35), ((8, 66), 0.0)]}  # GURAGURA (wobble) -> FAILED (falls over)
    legs = next((p for p in think["parts"] if p["name"] == "legs"), None) if isinstance(think.get("parts"), list) else None
    arm = {"flinch": (legs or {}).get("flinch", 300), "break": 2 * (legs or {}).get("flinch", 300)}
    think["extra_parts"] = [{"name": "arm_l", "zone": "left", **arm}, {"name": "arm_r", "zone": "right", **arm}]


def apply(em, cfg):
    if em == "em013":
        fatalis(cfg)
    if em == "em114":
        radobaan(cfg)
    if em == "em118":  # the version against another monster shares the impact clip of the one against hunters
        cfg["think"]["skip"] = (cfg["think"].get("skip") or "^$") + "|^KAMIKAZE_ATTACK_TO_EM_START"
    if em == "em103":  # Nergigante's dive jumps from the ground, falls and ends standing; its name alone made it a flight move
        cfg["think"]["from_ground"] = ["FLYING_ATTACK"]
    if em == "em042":  # Barioth's roar 4:46 stands on the ground
        cfg["think"]["from_ground"] = ["INTIMIDATION"]
        cfg["think"]["skip"] = (cfg["think"].get("skip") or "^$") + "|^TRIANGLE_FLY|^TURN_ATTACK_WALL"  # off a wall, never picked
    if em == "em110":  # nest / wall / lost-target moves: nothing of the sort in Nightreign, never picked (graph slots)
        cfg["think"]["skip"] = (cfg["think"].get("skip") or "^$") + "|NEST|^BALLOON_WALL_PRESS|HALF_LOST_SEARCH"
    # graph slots: Anjanath's open-fin phase copies every clip (two slots a motion); part breaks copy a few. Never-picked moves go first
    if em == "em100":
        cfg["think"]["skip"] = (cfg["think"].get("skip") or "^$") + "|^JUMP_ATTACK_HIGH|^CORNER_BITE|^BREATH_SHOOT_IN_G$|^DISCOVER$|^BITE_3REN$|^BITE_2REN_COMBO$"
        cfg["clip_budget"] = 54
    if em == "em023":  # results of grabs on another monster / a wall
        cfg["think"]["skip"] = (cfg["think"].get("skip") or "^$") + "|^GRAB_WALL|^EX_.*CATCH.*SUCCESS|^EX_N_CATCH_FINISH"
        cfg["clip_budget"] = 98
    if em == "em110":
        cfg["clip_budget"] = 99
    masks = mhw_extract.part_masks(em)[1]
    if masks and cfg.get("think"):
        own = cfg["think"].get("break_motions", {})
        cfg["think"]["break_motions"] = {p: own.get(p, {-1: None}) for p in masks if p != "head" or em != "em013"}
        cfg["extra_clips"] = [*cfg.get("extra_clips", []), *(bm for v in cfg["think"]["break_motions"].values() for bm in v.values() if bm),
                              *(bm for v in cfg.get("wall", {}).values() for bm, _ in v)]


def speffect_rows():
    return [{"param": "SpEffectParam", "id": HEAD_BREAK_FX, "copy_from": 5255, "name": "[MHW] Fatalis head broken (fire x0.6)",
             "set": {"effectEndurance": -1.0, "effectTargetSelf": 1, "effectTargetAI": 1, "effectTargetLive": 1, "effectTargetGhost": 1,
                     **{k: (0.6 if k == "fireAttackPowerRate" else 1.0) for k in mhw_rage.ATTACK_FIELDS}}}]
