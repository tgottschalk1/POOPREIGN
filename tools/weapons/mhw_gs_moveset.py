"""MONSTER HUNTER: WORLD Great Sword moveset, 1:1 (owner 2026-11-29: "I need it to be 1 to 1 with mhw").

Sources, all from the owner's MHW:
  * MHW's own action graph hm/wp/wp00/wp00_action.fsm (decoded with tools/mhw/mhw_xfs.py -> extracted/mhw/hunter/
    wp00_action.json / wp00_fsm_dump.txt): which input leads from which action to which, and the LINK motions MHW plays
    between them (e.g. Rising Slash -B-> link 121 -> Wide Slash entered at its frame 44);
  * the reference lab with a virtual Xbox pad (tools/mhw/reflab/gs_pad_tests*.py, MhwRefLab "padfile" + per-frame
    "hframe" log, extracted/mhw/hunter/lab_gs_session_20261129.jsonl / gs_lab_seq*_20261129.txt): the motion every action
    really plays, the frame each link enters its target at, and the earliest time each follow-up starts (inputs were
    spammed from the start of the source action, so the logged start = MHW's combo point);
  * each motion's timeline (w00_00.lmt TIML): hit windows (type 0x38FF82EA) and the frame the hunter is free to move
    again (type 0x6FCCD10E), read here.
Charge-hold motions are MHW's animation-tree blends (wp00_tree.at node 0x1000 + n = 3 motions, neutral / left / right):
the neutral child is used (the one continuing the entry link's last pose: 144, 145, 245; overcharge 280, 283, 286).

Writes data/weapons/mhw_greatsword.json "motions", "attacks", "moves" (the DLL's graph) and motion values; keeps the
rest of the file.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_gs_moveset.py
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_lmt  # noqa: E402
import mhw_timl_events  # noqa: E402

DATA = ROOT / "data/weapons/mhw_greatsword.json"
LMT = ROOT / "extracted/mhw/files/hm/wp/wp00/mot/w00_00/w00_00.lmt"
SRC_FPS = 60.0
TRIM_BASE = 702000  # anim ids of motions entered part-way (702000 + n)

# role: (motion, start frame, loop override)
MOTIONS = {
    "idle_drawn": (1, 0, None), "walk_start": (14, 0, None), "walk_drawn": (4, 0, None), "walk_end": (15, 0, None),
    "turn_left_90": (16, 0, None), "turn_right_90": (18, 0, None), "turn_left_180": (17, 0, None), "turn_right_180": (19, 0, None),
    "draw": (2, 0, None), "sheathe": (3, 0, None), "dodge": (11, 0, None),
    "guard_start": (5, 0, None), "guard": (6, 0, True), "guard_end": (7, 0, None), "kick": (111, 0, None),
    "link_kick_tackle": (149, 0, None),
    "idle_to_charge": (124, 0, None), "charge_entry": (125, 0, None), "charge": (144, 0, None), "overcharge": (280, 0, None),
    "vslash_tap": (128, 11, None), "vslash_lv0": (128, 0, None), "vslash_lv1": (152, 0, None), "vslash_lv2": (153, 0, None),
    "vslash_lv3": (154, 0, None),
    "side_blow": (132, 0, None), "side_blow_from_jw": (132, 34, None),
    "link_side_charge": (101, 0, None), "link_vs_wide": (117, 0, None), "link_vs_rising": (116, 0, None),
    "link_vs_strong": (250, 0, None), "link_wide_charge": (118, 0, None), "link_wide_rising": (119, 0, None),
    "link_rising_charge": (120, 0, None), "link_rising_wide": (121, 0, None),
    "wide_slash": (106, 0, None), "wide_from_vs": (106, 26, None), "wide_from_rising": (106, 44, None),
    "rising_slash": (107, 0, None), "rising_from_vs": (107, 64, None),
    "tackle": (147, 0, None), "tackle_from_wide": (147, 5, None), "tackle_from_roll": (147, 10, None),
    "tackle_from_kick": (147, 16, None),
    "jumping_wide": (148, 0, None), "link_jw_side": (110, 0, None),
    "link_strong_charge": (251, 0, None), "strong_charge": (145, 0, None), "strong_overcharge": (283, 0, None),
    "strong_vslash_lv1": (155, 0, None), "strong_vslash_lv2": (156, 0, None), "strong_vslash_lv3": (157, 0, None),
    "side_blow2": (269, 0, None), "link_side2_charge": (254, 0, None),
    "strong_wide_lv1": (158, 0, None), "strong_wide_lv2": (159, 0, None), "strong_wide_lv3": (160, 0, None),
    "link_strongwide_charge": (241, 0, None), "link_strongwide_wide2": (142, 0, None),
    "wide2": (270, 0, None), "wide2_from_sw": (270, 30, None), "wide2_from_rising2": (270, 44, None),
    "link_wide2_charge": (253, 0, None), "rising2": (271, 0, None), "rising2_from_vs": (271, 64, None),
    "link_rising2_charge": (252, 0, None), "link_vs_tcs": (260, 0, None),
    "link_tcs_charge": (261, 0, None), "tcs_charge": (245, 0, None), "tcs_overcharge": (286, 0, None),
    "tcs_lv1": (146, 0, None), "tcs_lv2": (189, 0, None), "tcs_lv3": (190, 0, None),
}

# MHW motion values (community MV tables, fextralife / kiranico): x weapon mv_scale in the build
MV = {"vslash_tap": 48, "vslash_lv0": 48, "vslash_lv1": 65, "vslash_lv2": 77, "vslash_lv3": 110,
      "strong_vslash_lv1": 70, "strong_vslash_lv2": 85, "strong_vslash_lv3": 115,
      "wide_slash": 26, "wide_from_vs": 26, "wide_from_rising": 26, "wide2": 26, "wide2_from_sw": 26, "wide2_from_rising2": 26,
      "rising_slash": 18, "rising_from_vs": 18, "rising2": 18, "rising2_from_vs": 18,
      "side_blow": 18, "side_blow_from_jw": 18, "side_blow2": 18, "jumping_wide": 36,
      "strong_wide_lv1": 69, "strong_wide_lv2": 69, "strong_wide_lv3": 69,
      "tackle": 18, "tackle_from_wide": 18, "tackle_from_roll": 18, "tackle_from_kick": 18, "kick": 2,
      # True Charged Slash: two hit windows, the first swing (34) then the charged finisher
      "tcs_lv1": [34, 85], "tcs_lv2": [34, 110], "tcs_lv3": [34, 135]}

# The graph. Times are seconds from the start of the node's own clip (the lab's earliest start of each follow-up).
# Inputs: Y / B / YB / A press (buffered while the node plays), YS = Y with the stick held (MHW's "triangle + lever"),
# RT hold. "to" names a node; nodes default to their role. Charges: level 0 Charged / 1 Strong / 2 True.
def att(y=None, b=None, yb=None, a=None, ys=None):
    return {k: v for k, v in {"Y": y, "B": b, "YB": yb, "A": a, "YS": ys}.items() if v is not None}


MOVES = {
    # charged slashes: Y Side Blow, B link 117 -> Wide Slash, Y+B link 116 -> Rising Slash, Y + stick link 250 -> Strong
    "vslash": {"edges": att(y=(0.934, "side_blow"), b=(0.833, "link_vs_wide"), yb=(0.900, "link_vs_rising"), a=0.917,
                            ys=(0.934, "link_vs_strong")), "guide": "vslash"},
    "vslash_tap": {"edges": att(y=(0.633, "side_blow"), b=(0.633, "link_vs_wide"), yb=(0.633, "link_vs_rising"), a=0.633,
                                ys=(0.633, "link_vs_strong")), "guide": "vslash"},
    "side_blow": {"edges": att(y=(1.0, "link_side_charge"), b=(1.0, "wide_slash"), yb=(0.95, "rising_slash"), a=1.0), "guide": "side_blow"},
    "wide_slash": {"edges": att(y=(1.318, "link_wide_charge"), b=(1.517, "tackle_from_wide"), yb=(1.318, "link_wide_rising"), a=1.318),
                   "guide": "wide_slash", "tackle_level": 1},
    "rising_slash": {"edges": att(y=(2.034, "link_rising_charge"), b=(2.034, "link_rising_wide"), a=2.0), "guide": "rising_slash"},
    "tackle": {"edges": att(y=(0.717, "link_strong_charge"), b=(0.684, "jumping_wide"), a=0.717), "guide": "tackle"},
    "tackle2": {"edges": att(y=(0.717, "link_tcs_charge"), b=(0.717, "jumping_wide"), a=0.717), "guide": "tackle2"},
    "jumping_wide": {"edges": att(y=(2.184, "link_jw_side"), a=2.184), "guide": "jumping_wide"},
    "strong_vslash": {"edges": att(y=(1.133, "side_blow2"), b=(1.084, "strong_wide"), yb=(1.1, "link_vs_rising2"), a=1.1,
                                   ys=(1.133, "link_vs_tcs")), "guide": "strong_vslash"},
    "side_blow2": {"edges": att(y=(0.95, "link_side2_charge"), b=(0.95, "wide2"), yb=(0.95, "rising2"), a=0.95), "guide": "side_blow2"},
    "strong_wide": {"edges": att(y=(1.85, "link_strongwide_charge"), b=(2.517, "link_strongwide_wide2"), a=1.85), "guide": "strong_wide"},
    "wide2": {"edges": att(y=(1.318, "link_wide2_charge"), b=(1.517, "tackle2_from_wide"), yb=(1.318, "link_wide2_rising"), a=1.318),
              "guide": "wide_slash2"},
    "rising2": {"edges": att(y=(2.034, "link_rising2_charge"), b=(2.034, "link_rising2_wide"), a=2.0), "guide": "rising_slash2"},
    "tcs": {"edges": att(a=1.4), "guide": "tcs"},
    "kick": {"edges": att(y=(0.467, "link_kick_tackle")), "guide": None},
}
# trimmed entries keep their move's graph with the times moved by the skipped frames
VARIANT = {"vslash_lv0": ("vslash", 0), "vslash_lv1": ("vslash", 0), "vslash_lv2": ("vslash", 0), "vslash_lv3": ("vslash", 0),
           "vslash_tap": ("vslash_tap", 0), "side_blow": ("side_blow", 0), "side_blow_from_jw": ("side_blow", 34),
           "wide_slash": ("wide_slash", 0), "wide_from_vs": ("wide_slash", 26), "wide_from_rising": ("wide_slash", 44),
           "rising_slash": ("rising_slash", 0), "rising_from_vs": ("rising_slash", 64),
           "tackle": ("tackle", 0), "tackle_from_wide": ("tackle", 5), "tackle_from_roll": ("tackle", 10), "tackle_from_kick": ("tackle", 16),
           "jumping_wide": ("jumping_wide", 0), "strong_vslash_lv1": ("strong_vslash", 0), "strong_vslash_lv2": ("strong_vslash", 0),
           "strong_vslash_lv3": ("strong_vslash", 0), "side_blow2": ("side_blow2", 0),
           "strong_wide_lv1": ("strong_wide", 0), "strong_wide_lv2": ("strong_wide", 0), "strong_wide_lv3": ("strong_wide", 0),
           "wide2": ("wide2", 0), "wide2_from_sw": ("wide2", 30), "wide2_from_rising2": ("wide2", 44),
           "rising2": ("rising2", 0), "rising2_from_vs": ("rising2", 64),
           "tcs_lv1": ("tcs", 0), "tcs_lv2": ("tcs", 0), "tcs_lv3": ("tcs", 0), "kick": ("kick", 0)}
# links: role -> what follows at its end (a node, or "charge:<level>" = a charge hold of that stage)
LINKS = {"link_side_charge": "charge:0", "link_vs_wide": "wide_from_vs", "link_vs_rising": "rising_from_vs",
         "link_vs_strong": "charge:1", "link_wide_charge": "charge:0", "link_wide_rising": "rising_slash",
         "link_rising_charge": "charge:0", "link_rising_wide": "wide_from_rising", "link_jw_side": "side_blow_from_jw",
         "link_strong_charge": "charge:1", "link_side2_charge": "charge:1", "link_strongwide_charge": "charge:1",
         "link_strongwide_wide2": "wide2_from_sw", "link_wide2_charge": "charge:1", "link_rising2_charge": "charge:1",
         "link_vs_tcs": "charge:2", "link_tcs_charge": "charge:2", "link_kick_tackle": "tackle_from_kick",
         "charge_entry": "charge:0"}
# nodes that only exist as graph names (a role plus a different follow-up graph)
ALIAS = {"link_vs_rising2": ("link_vs_rising", "rising2_from_vs"), "link_wide2_rising": ("link_wide_rising", "rising2"),
         "link_rising2_wide": ("link_rising_wide", "wide2_from_rising2"), "tackle2_from_wide": ("tackle_from_wide", None),
         "strong_wide": ("strong_wide_lv2", None)}
# hit windows of motions whose collision id is switched by a curve (the trigger track only marks the end frame):
# end frames from the timeline (tackle 30, kick 19, True Charged Slash 43 / 113), starts from wp00_attacks.txt (TCS)
# and the motion's swing (tackle shoulder from frame 18, kick from 12)
HIT_ENDS = {147: [[18, 30]], 111: [[12, 19]], 146: [[37, 43], [101, 113]], 189: [[37, 43], [101, 113]],
            190: [[37, 43], [101, 113]]}
CHARGE = {"levels_s": [0.55, 1.6, 2.35], "overcharge_s": 2.035, "auto_release_s": 3.0, "auto_release_level": 2,
          "hold": ["charge", "strong_charge", "tcs_charge"], "over": ["overcharge", "strong_overcharge", "tcs_overcharge"],
          "release": [["vslash_lv0", "vslash_lv1", "vslash_lv2", "vslash_lv3"],
                      ["strong_vslash_lv1", "strong_vslash_lv1", "strong_vslash_lv2", "strong_vslash_lv3"],
                      ["tcs_lv1", "tcs_lv1", "tcs_lv2", "tcs_lv3"]],
          "tackle": ["tackle", "tackle2", "tackle2"], "tackle_level": [1, 2, 2],
          "guide": ["charge", "charge_strong", "charge_true"],
          "comment": "levels from the start of the wind-up / entry link (lab: released before 0.65 s = Overhead Slash 128 "
                     "entered at frame 11; 0.7-1.6 Lv1; 1.7-2.4 Lv2; 2.5+ Lv3; the Lv3 pose (tree 1:3) at 2.035; held "
                     "on, MHW releases at 3.0 s as Lv2 - the same for the Strong and True charges). B during a hold "
                     "(MHW needs a few frames of it) = Tackle into the next stage."}
NEUTRAL = {"windup": "idle_to_charge", "windup_hold_s": 0.534, "windup_tap_s": 0.768, "tap": "vslash_tap",
           "entry": "charge_entry", "wide": "wide_slash", "rising": "rising_slash", "dodge": "dodge",
           "dodge_y_early": [0.62, 0.633, "tackle_from_roll"], "dodge_late_s": 0.884, "dodge_b_early": [0.62, 0.633, "wide_slash"],
           "dodge_again_s": 1.1, "guard": ["guard_start", "guard", "guard_end"], "kick": "kick", "kick_from_s": 0.3,
           "walk": ["walk_start", "walk_drawn", "walk_end"]}


def timeline(motions, data, m, start):
    """(hit windows [[a, b]] in 60 fps frames from the clip start, free-to-move frame or None)"""
    ev = mhw_timl_events.events(data, motions[m])
    wins, cur = [], None
    for frame, slot, value in sorted(ev.get(0x38FF82EA, {}).get("fired", []), key=lambda x: x[0]):
        if slot is not None and cur is None:
            cur = frame
        elif slot is None and cur is not None:
            wins.append([cur - start, frame - start])
            cur = None
    wins = [w for w in wins if w[1] > 0]
    ends = [f for f, _, _ in ev.get(0x6FCCD10E, {}).get("fired", []) if f > 0]
    free = (max(ends) - start) if ends else None
    return [[max(0.0, a), b] for a, b in wins], free


def main():
    cfg = json.loads(DATA.read_text(encoding="utf-8"))
    data = LMT.read_bytes()
    motions = mhw_lmt.read(LMT)[1]
    out_motions, attacks, ids = {}, {"comment": "hit windows in MHW frames (60 fps) from the clip start, from each motion's own timeline (type 0x38FF82EA)"}, {}
    trim_n = 0
    for role, (m, start, loop) in MOTIONS.items():
        spec = {"bank": "wp00", "motion": m}
        if start:
            trim_n += 1
            spec["from"] = start
            spec["id"] = TRIM_BASE + trim_n
        if loop is not None:
            spec["loop"] = loop
        out_motions[role] = spec
        wins, free = timeline(motions, data, m, start)
        if not wins and m in HIT_ENDS:  # windows whose start is set by a curve track: MHW's end frame, start below
            wins = [[max(0.0, a - start), b - start] for a, b in HIT_ENDS[m] if b - start > 0]
        if role in MV and wins:
            attacks[role] = wins
        spec["frames"] = motions[m].frames - start
        if free:
            # the True Charged Slash fires its free flag (frame 70) between its two hits (2nd: 101-113): a stick-cancel
            # there cut the big slash off (owner 2026-11-30 "only the wind up then back to idle"). Never before the
            # last hit window has closed.
            last = max((b for _, b in wins), default=0)
            spec["free_s"] = round(max(free, last) / SRC_FPS, 3)
    graph = {}
    for role, (move, shift) in VARIANT.items():
        g = MOVES[move]
        node = {"role": role, "guide": g.get("guide"), "edges": {}}
        for key, val in g["edges"].items():
            if isinstance(val, tuple):
                node["edges"][key] = {"at": round(max(0.05, val[0] - shift / SRC_FPS), 3), "to": val[1]}
            else:
                node["edges"][key] = {"at": round(max(0.05, val - shift / SRC_FPS), 3), "to": "dodge"}
        graph[role] = node
    for role, nxt in LINKS.items():
        graph[role] = {"role": role, "next": nxt, "guide": None, "edges": {}}
    for name, (role, nxt) in ALIAS.items():
        base = dict(graph.get(role, {"role": role, "edges": {}}))
        base = json.loads(json.dumps(base))
        base["role"] = role
        if nxt:
            base["next"] = nxt
        graph[name] = base
    # Tackle Lv2 (out of a Strong charge / Wide Slash II) leads to the True charge
    graph["tackle2_from_wide"]["edges"]["Y"]["to"] = "link_tcs_charge"
    graph["tackle2"] = json.loads(json.dumps(graph["tackle"]))
    graph["tackle2"]["edges"]["Y"]["to"] = "link_tcs_charge"
    graph["tackle2"]["guide"] = "tackle2"
    graph["tackle2_from_wide"]["guide"] = "tackle2"
    for k in ("strong_wide_lv1", "strong_wide_lv3"):
        graph[k] = json.loads(json.dumps(graph["strong_wide_lv2"])) | {"role": k}
    unknown = sorted({e["to"] for n in graph.values() for e in n["edges"].values()} - set(graph) - {"dodge"})
    if unknown:
        raise SystemExit(f"graph targets without nodes: {unknown}")
    cfg["motions"] = out_motions
    cfg["attacks"] = attacks
    cfg["moves"] = {"comment": __doc__.split("\n\n")[0], "graph": graph, "links": LINKS, "charge": CHARGE, "neutral": NEUTRAL,
                    "evidence": "extracted/mhw/hunter/gs_lab_seq*_20261129.txt, wp00_fsm_dump.txt"}
    # MHW's own motion values (hm/wp/wp00/collision/wp00.col ATK block, tools/mhw/mhw_hunter_col.py) per hit window;
    # the community table MV above stays only where the data has no group for a window (owner 2026-11-30: damage as
    # in MHW). True Charged Slash: its groups are switched by a curve, so first hit / finisher by level from the col.
    import mhw_hunter_col
    col = mhw_hunter_col.read("wp00")
    tcs = {"tcs_lv1": [17, 20], "tcs_lv2": [18, 21], "tcs_lv3": [19, 22]}
    mvs = {}
    for role, wins in attacks.items():
        if role == "comment":
            continue
        if role in tcs:
            mvs[role] = [col["mv"][i] for i in tcs[role]]
            continue
        spec = out_motions[role]
        data_w = mhw_hunter_col.attacks("wp00", spec["motion"])
        start = spec.get("from", 0)
        found = []
        for a, b in wins:
            hit = next((w["mv"] for w in data_w if abs((w["start"] - start) - a) < 2 or (w["start"] - start <= a < w["end"] - start)), None)
            found.append(hit)
        fallback = MV.get(role)
        fallback = fallback if isinstance(fallback, list) else [fallback] * len(wins)
        mvs[role] = [f if f is not None else fb for f, fb in zip(found, fallback)]
    cfg["weapon"]["motion_values"] = {k: (v if len(v) > 1 else v[0]) for k, v in mvs.items() if None not in v}
    DATA.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(out_motions)} motions ({trim_n} entered part-way), {len(attacks) - 1} attack roles, {len(graph)} graph nodes")


if __name__ == "__main__":
    main()
