"""Generic MHW weapon moveset compiler (docs/MHW_WEAPONS.md): MHW's own action graph -> data/weapons/mhw_<key>.json
"graph" that the DLL's graph runner plays (src/lab/mhw_weapon.cpp, GraphTick). The Great Sword keeps its hand-tuned
compiler (tools/weapons/mhw_gs_moveset.py) and runner.

Sources (all from the owner's MHW):
  * hm/wp/wpNN/wpNN_action.fsm (tools/mhw/mhw_fsm.py): nodes = an action (action number < 1000 = the hunter's logged
    action id, class names from the lab's hunterdump) or a LINK motion; links gated by inputs / state flags;
  * reference lab (tools/mhw/reflab/weapon_explore.py -> extracted/mhw/hunter/wpNN_explore.json): the motion each
    action plays (and the frame it enters at) and the earliest time each link fired (MHW's combo point);
  * the motion timelines: hit windows (0x38FF82EA) with MHW's own motion values (wpNN.col ATK,
    tools/mhw/mhw_hunter_col.py) and the free-to-move frame (0x6FCCD10E);
  * links not seen in the lab get a combo point estimated from the timeline: 13 frames after the source's last hit
    window (the Great Sword's lab-measured combo points sit 9-17 frames after it), else 60 % of the clip.
State-gated links (gauges, modes) are kept with their flags; the runner treats unknown flags as satisfied.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_moveset.py <key|all>
"""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
sys.path.insert(0, str(ROOT / "tools/mhw/reflab"))
from mhw_melee_hits import hits, timelines  # noqa: E402
import mhw_melee_routes as routes  # noqa: E402
import mhw_timl_events  # noqa: E402

HUNTER = ROOT / "extracted/mhw/hunter"
FILES = ROOT / "extracted/mhw/files/hm/wp"
SRC_FPS = 60.0
COMBO_AFTER_HIT = 13  # frames after the last hit window (GS lab: 9-17)

# key, wp, Nightreign class name (weapon_params), model id, item id, icon atlas cell (row, col) of cmn_item00_ID.tex
# template: the Nightreign weapon row cloned (menu class, carry position); icon: column of MHW's weapon-class row 15 in
# ui/common/tex/cmn_item00_ID.tex (0 SnS, 1 GS, 2 LS, 3 DB, 4 Lance, 5 GL, 6 Hammer, 7 HH, 8 SA, 9 CB, 10 IG, 11 LBG,
# 12 HBG, 13 Bow); hit radius from the size of MHW's weapon collision capsules (cm -> m, rounded)
WEAPONS = {
    "sns": dict(wp=1, cls="Sword and Shield", model=9101, template=2000000, icon=0, hit=0.35, left=True),
    "db": dict(wp=2, cls="Dual Blades", model=9102, template=1000000, icon=3, hit=0.35, left=True),
    "ls": dict(wp=3, cls="Long Sword", model=9103, template=9000000, icon=2, hit=0.4),
    "hammer": dict(wp=4, cls="Hammer", model=9104, template=12000000, icon=6, hit=0.55),
    "hh": dict(wp=5, cls="Hunting Horn", model=9105, template=12000000, icon=7, hit=0.55),
    "lance": dict(wp=6, cls="Lance", model=9106, template=17010000, icon=4, hit=0.35, left=True),
    "gl": dict(wp=7, cls="Gunlance", model=9107, template=17010000, icon=5, hit=0.4, left=True),
    "sa": dict(wp=8, cls="Switch Axe", model=9108, template=14000000, icon=8, hit=0.5),
    "cb": dict(wp=9, cls="Charge Blade", model=9109, template=2000000, icon=9, hit=0.45, left=True),
    "ig": dict(wp=10, cls="Insect Glaive", model=9110, template=16000000, icon=10, hit=0.4),
}


def weapon_block(key, stats):
    """the Nightreign weapon row of a generic MHW weapon (tools/weapons/weapon_mhw.py params / icons / text)"""
    s, wp = WEAPONS[key], WEAPONS[key]["wp"]
    return {
        "id": 92000000 + wp * 10000, "name": stats["name"], "class": s["cls"], "model": s["model"], "template": s["template"],
        "caption": f"A {s['cls'].lower()} from MONSTER HUNTER: WORLD ({stats['name']}, attack {stats['attack']}).\n"
                   "Plays with MHW's own moveset, motion values and controls.",
        "icon": {"id": 29100 + wp, "source": "ui/common/tex/cmn_item00_ID.tex", "cell": [15, s["icon"]], "cell_size": 64,
                 "fill": 0.9, "tint": [255, 255, 255]},
        "absorp": {"id": 9100 + wp, "copy_from": "template"},
        "variation": 9200 + wp, "atk_base": (9200 + wp) * 1000, "donor_behavior": 100300000, "donor_atk": 300000,
        "hit_radius": s["hit"], "native_correction": 10,
        "trigger": 66990580 + wp, "award_event": 9990580 + wp,
        # a left-hand piece (shield / second blade, the item's _l model): paired item, Nightreign's paired arm style
        **({"paired_style": 3} if s.get("left") else {}),
    }
BASIC = {"idle_drawn": 1, "draw": 2, "sheathe": 3, "walk_drawn": 4}   # the same numbers in every weapon bank
TOKEN = re.compile(r"(?:HIT|RT(?:\+(?:YB?|B))?|YB?|B|A)(?:@[FBLRS])?[~^]?")


def pad_token(props):
    """FSM condition props -> input token for the runner ("Y", "B", "YB", "A", "X", "RT", "RT+Y", ... with "@F/@B/@L/@R/@S"
    stick, "~" held, "^" released) + list of state flags, or (None, flags) when the link is not an input."""
    import weapon_explore as wx
    st = wx.pad_of(props)
    flags = [p for p in props if wx.pad_of([p]) is None and not wx.SKIP.search(p)]
    if st is None:
        return None, flags
    b = []
    if st["rt"]:
        b.append("RT")
    if st["lt"]:
        b.append("LT")
    face = "".join(c for c, bit in (("Y", 0x8000), ("B", 0x2000), ("A", 0x1000), ("X", 0x4000)) if st["b"] & bit)
    if st["b"] & 0x0200:
        b.append("RB")
    if face:
        b.append(face)
    tok = "+".join(b)
    if st["lx"] or st["ly"]:
        tok += "@" + ("F" if st["ly"] > 0 else "B" if st["ly"] < 0 else "L" if st["lx"] < 0 else "R")
        if any("レバー" in p and not any(d in p for d in "↑↓←→前後左右") for p in props):
            tok = tok[:-1] + "S"   # any direction
    if st["hold"]:
        tok += "~"
    if st["release"]:
        tok = (tok + "^") if tok else "^"
    return tok, flags


IDLES = (1, 5, 6, 7)  # drawn idle and the walk starts / ends


def lab_entries(ex, links):
    """{link motion: (motion it hands over to, entry frame)}: MHW's link motions run into their target part-way."""
    motions, out = set(links.values()), {}
    for t in ex.get("tests", {}).values():
        for a, b in zip(t["seq"], t["seq"][1:]):
            if a[1] == b[1] and a[2][1] in motions and a[2][1] != b[2][1]:
                out.setdefault(a[2][1], (b[2][1], round(b[3])))
    return out


def gate_of(key, flags):
    """The conditions the runner can judge (routes.GATES), or None when the link has another real condition."""
    known = routes.GATES.get(key, ())
    gate = [f for f in flags if any(f.startswith(k) for k in known)]
    rest = [f for f in flags if f not in gate and f not in routes.NO_CONDITION]
    return None if rest else tuple(sorted(gate))


def timeline_free(data, mot):
    ev = mhw_timl_events.events(data, mot)
    ends = [f for f, _, _ in ev.get(0x6FCCD10E, {}).get("fired", []) if f > 0]
    return max(ends) if ends else None


def compile_weapon(key):
    spec = WEAPONS[key]
    wp = f"wp{spec['wp']:02d}"
    fsm = json.loads((HUNTER / f"{wp}_fsm.json").read_text(encoding="utf-8"))
    ex_path = HUNTER / f"{wp}_explore.json"
    ex = json.loads(ex_path.read_text()) if ex_path.exists() else {"actions": {}, "edges": {}}
    names = json.loads((HUNTER / f"{wp}_action_names.json").read_text()) if (HUNTER / f"{wp}_action_names.json").exists() else {}
    data, motions = timelines(wp)
    nodes = {n["id"]: n for n in fsm["nodes"]}
    learned = {int(k): v for k, v in ex.get("fsm_action_ids", {}).items()}

    def logged(n):
        action = next((p["action"] for p in n["procs"] if p["kind"] == "action"), None)
        return learned.get(action, action if action is not None and action < 1000 else None)

    out_motions, attacks, mvs, graph = {}, {}, {}, {}
    anim_base = 700000 + spec["wp"] * 10000
    trim_n = 0

    def role_for(m, start):
        nonlocal trim_n
        role = f"m{m}" if not start else f"m{m}_f{start}"
        if role in out_motions:
            return role
        if m not in motions or motions[m] is None:
            return None
        mo = motions[m]
        rec = {"bank": wp, "motion": m, "frames": mo.frames - start}
        if start:
            trim_n += 1
            rec.update({"from": start, "id": anim_base + 2000 + trim_n})
        windows = hits(wp, m)
        if mo.loop_frame >= 0 and not start and not windows:  # a looping attack is played again, so it can hit again
            rec["loop"] = True
        wins = [[max(0.0, h["start"] - start), h["end"] - start] for h in windows if h["end"] - start > 0]
        if wins:
            attacks[role] = wins
            mvs[role] = [h["mv"] for h in windows if h["end"] - start > 0]
        free = timeline_free(data, mo)
        if free:
            last = max((b for _, b in wins), default=0)
            rec["free_s"] = round(max(free - start, last) / SRC_FPS, 3)
        if wins:
            rec["groups"] = [h["groups"] for h in windows if h["end"] > start]
        out_motions[role] = rec
        return role

    for r, m in BASIC.items():
        out_motions[r] = {"bank": wp, "motion": m, "frames": motions[m].frames, **({"loop": True} if motions[m].loop_frame >= 0 else {})}
    dm = 11
    out_motions["dodge"] = {"bank": wp, "motion": dm, "frames": motions[dm].frames, "loop": False}

    def combo_at(src_role):
        rec = out_motions[src_role]
        if rec.get("loop") or rec["motion"] == 5 or rec["motion"] in routes.HELD.get(key, ()):  # a held stance (charge, guard) can be left at once
            return 0.05
        wins = attacks.get(src_role)
        if wins:
            # short clips: still before the runner blends out of them
            return round(min(max(b for _, b in wins) + COMBO_AFTER_HIT, rec["frames"] - 9) / SRC_FPS, 3)
        return round(rec["frames"] * 0.6 / SRC_FPS, 3)

    start = fsm["initial"]
    entry = routes.ENTRIES.get(key, {})
    selected = {**routes.ATTACK[key], **routes.UTILITY.get(key, {})}
    links = {i: p["motion"] for i, n in nodes.items() for p in n["procs"] if p["kind"] == "link"}
    seen = lab_entries(ex, links)
    entry = {**entry, **{i: seen[m][1] for i, m in links.items() if m in seen}}
    override = routes.INPUT.get(key, {})
    # Resolve LINK chains only if they lead to a reviewed action.
    targets = {}
    for i in links:
        dest = [l["to"] for l in nodes[i]["links"] if l["to"] in selected]
        if len(dest) == 1:
            targets[i] = dest[0]

    def visit(nid, offset=0):
        label = f"n{nid}" + (f"_f{offset}" if offset else "")
        if label in graph:
            return label
        n = nodes[nid]
        aid = logged(n)
        if nid == start:
            role = "idle_drawn"
        else:
            motion = links[nid] if nid in links else selected[nid]
            role = role_for(motion, offset)
            # a late entry may skip the hit: the link motion before it struck (hammer 112 -> 103 from frame 74)
            if not role or (nid not in links and not offset and (nid in routes.ATTACK[key]) != (role in attacks)):
                raise ValueError(f"{key} {label}: check motion {motion} and collision windows")
        node = graph[label] = {"role": role, "name": n["name"], "mhw": names.get(str(aid), ""), "edges": []}
        if aid is not None:
            node["action"] = aid
        if nid in routes.GUARD.get(key, ()):
            node["guard"] = True
        if nid in targets:
            node["auto"] = visit(targets[nid], entry.get(nid, 0))
            if role in attacks:
                node["attack"] = True
            return label
        if nid != start:
            node["auto"] = f"n{start}"  # clip end, including finishers
            if nid in routes.AUTO.get(key, {}):
                node["auto"] = visit(routes.AUTO[key][nid])
        if role in attacks:
            node["attack"] = True
        if nid in routes.CHAIN.get(key, {}):
            # One action, two clips (HH Flourish: action 69; hammer Power Charge).
            # Carry buffered follow-ups through the first into the second.
            second = routes.CHAIN[key][nid]
            follow = {**node, "role": role_for(*(second if isinstance(second, tuple) else (second, 0))), "edges": []}
            if follow["role"] in attacks:
                follow["attack"] = True
            node["auto"] = label + "_second"
            graph[node["auto"]] = follow
            node, role = follow, follow["role"]
        candidates = {}
        extra = [{"to": to[0], "at": to[1], "cond": {}, "token": t, "flags": list(to[2:])} if isinstance(to, tuple) else {"to": to, "cond": {}, "token": t}
                 for t, to in routes.EXTRA.get(key, {}).get(nid, {}).items()]
        for l in n["links"] + extra:
            to = l["to"]
            dest = routes.BYPASS.get(key, {}).get(to, to)
            if dest not in selected and dest not in targets:
                continue
            cond = l["cond"] or {}
            props = cond.get("props", [])
            # OP17 is OR (LS Thrust after Fade Slash accepts either Y or B).
            for group in ([[p] for p in props] if cond.get("op") == 17 else [props]):
                tok, flags = pad_token(group)
                flags = flags + l.get("flags", [])
                tok = l["token"] if "token" in l else override.get((nid, to), tok)
                if key == "hh":
                    tok = routes.horn_token(group) or tok
                for side, suffix in (("レバー左半分", "@L"), ("レバー右半分", "@R")):
                    if side in flags and tok and "@" not in tok:
                        tok += suffix
                if not tok or not TOKEN.fullmatch(tok):
                    continue
                lab = ex["edges"].get(f"{nid}->{to}") or ex.get("fuzz_edges", {}).get(f"{nid}->{to}")
                # not the link: the move ended in idle, or it was replaced before it began
                if lab and nid != start and (lab["motion"][1] in IDLES or lab["at"] < .15):
                    lab = None
                if lab and lab["at"] > out_motions[role]["frames"] / SRC_FPS - .14:
                    lab = None  # full-clip timing cannot fire after a trimmed entry's blend-out
                at = l["at"] if l.get("at") else lab["at"] if lab else (0.05 if nid == start else combo_at(role))
                e = {"in": tok, "at": at, "to": dest, "lab" if lab or l.get("at") else "estimated": True}
                if flags:
                    e["flags"] = flags
                # MHW takes the first link whose conditions hold: links the runner can judge are all kept, in MHW's
                # order. Of those it cannot judge only one per token may stay, the one with the fewest conditions.
                gate = gate_of(key, flags)
                if gate:
                    candidates.setdefault((tok, gate), e)
                elif (tok, ()) not in candidates or len(flags) < len(candidates[tok, ()].get("flags", [])):
                    candidates[tok, ()] = e
        for e in sorted(candidates.values(), key=lambda e: gate_of(key, e.get("flags", [])) in (None, ())):
            e["to"] = visit(e["to"])
            node["edges"].append(e)
        return label

    visit(start)
    missing = set(selected) - {int(n[1:].split("_")[0]) for n in graph}
    if missing:
        raise ValueError(f"{key} unreachable actions: {sorted(missing)}")
    return wp, out_motions, attacks, mvs, graph, f"n{start}", anim_base


def build_doc(key):
    wp, motions, attacks, mvs, graph, start, anim_base = compile_weapon(key)
    path = ROOT / f"data/weapons/mhw_{key}.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    gs = json.loads((ROOT / "data/weapons/mhw_greatsword.json").read_text(encoding="utf-8"))
    stats = json.loads((ROOT / "data/weapons/mhw_weapon_stats.json").read_text(encoding="utf-8"))["weapons"][WEAPONS[key]["cls"]]
    doc = {
        "comment": f"MHW {WEAPONS[key]['cls']} in Nightreign (docs/MHW_WEAPONS.md), compiled by tools/weapons/mhw_weapon_moveset.py "
                   f"from MHW's {wp}_action.fsm + reference-lab exploration + motion timelines. Runner: DLL GraphTick.",
        "runner": "graph", "wp": int(wp[2:]),
        "anim_base": anim_base, "bank_offset": {wp: 1000},
        "motions": motions, "attacks": attacks,
        "graph": {"start": start, "nodes": graph},
        "blend_s": old.get("blend_s", gs["blend_s"]),
        "hold_pad_s": old.get("hold_pad_s", {"comment": "none yet"}),
        "hide_windows": old.get("hide_windows", gs["hide_windows"]),
        "native_inputs": old.get("native_inputs", gs["native_inputs"]),
        "switch_away": gs["switch_away"],
        "weapon": {**weapon_block(key, stats), **{k: v for k, v in old.get("weapon", {}).items() if k == "comment"},
                   "motion_values": mvs},
    }
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    edges = sum(len(n["edges"]) for n in graph.values())
    lab = sum(1 for n in graph.values() for e in n["edges"] if e.get("lab"))
    print(f"{key}: {len(motions)} motions, {len(attacks)} attack roles, {len(graph)} nodes, {edges} edges ({lab} lab-timed) -> {path.name}")


def main():
    keys = list(routes.ATTACK) if sys.argv[1] == "all" else sys.argv[1:]
    for k in keys:
        build_doc(k)


if __name__ == "__main__":
    main()
