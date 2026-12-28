"""Controller tables (ai.json) from DARK SOULS III battle goals, with the Sekiro deriver (tools/convert/sekiro_ai.py).

    tools/.venv/Scripts/python.exe tools/ds3/ds3_ai.py <chr> <goal> [--group 0] [--goal-name GOAL_X_Battle]

DS3 differences handled here:
  - A numbered goal (511000_battle.lua in a map AI binder) is often only a switch: it picks a named goal by think id or
    SpEffect (GOAL_Gunda_511000_Battle / GOAL_Gunda_511000_HU_Battle). The named goals live in aicommon
    (Gunda_battle.lua, registered with RegisterTableGoal); resolve() follows the switch and lists every branch.
  - Acts are registered as globals ('GundaBattle_Act01', tools/bloodborne/bb_ai.functions normalises them).
  - Clip roles follow DS3's ids, which are read from the character's own clips (never invented):
    idle 20 (else 0), walk 2000 (F) / 2001 (B) / 2002 (L) / 2003 (R), run 2100, turns 5000 / 5001 (90 L/R) and
    5002 / 5003 (180), death = the clip with TAE jump table 12 'Death State' (10000), stagger 8700 / 8500 / 8000.
    A phase on another animation group (DS3 HKS adds 1000000 * group under a SpEffect) uses that group's clips.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
import bb_ai  # noqa: E402
import ds3_goal_eval as goal_eval  # noqa: E402
import sekiro_ai  # noqa: E402
from ds3_common import MIRROR, OUT, PY, ROOT, SRC, read_json  # noqa: E402

COMMON = OUT / "ai_common"
_scripts = None


def scripts():
    """{registered goal name: script path} for every battle script in aicommon and the map AI binders."""
    global _scripts
    if _scripts is not None:
        return _scripts
    from soulstruct.containers import Binder
    COMMON.mkdir(parents=True, exist_ok=True)
    found = {}
    maps = sorted((MIRROR / "script").glob("m*.luabnd.dcx"), key=lambda p: (p.name.startswith("m20_"), p.name))
    for path in [MIRROR / "script/aicommon.luabnd.dcx", *maps]:
        folder = COMMON if path.name.startswith("aicommon") else OUT / "ai_maps" / path.name.split(".")[0]
        folder.mkdir(parents=True, exist_ok=True)
        for e in Binder.from_path(path).entries:
            name = re.split(r"[\\/]", e.name)[-1]
            if not name.endswith(".lua"):
                continue
            target = folder / name
            if not target.exists():
                target.write_bytes(e.data)
            for goal in re.findall(rb"(GOAL_\w+?_Battle)\0", e.data):
                # The registering script names the goal right after RegisterTableGoal (first constants).
                head = e.data[:e.data.find(goal) + 1]
                if b"RegisterTableGoal" in head or b"RegisterTableGoal" in e.data[:200 + len(head)]:
                    found.setdefault(goal.decode(), target)
    _scripts = found
    return found


def disassemble(path):
    out = Path(str(path)[:-4] + "_dis.txt")
    if not out.exists():
        subprocess.run([PY, ROOT / "tools/convert/lua50_dis.py", path, out], check=True, capture_output=True)
    return out.read_text(encoding="utf-8")


def registered(listing):
    m = re.search(r"GETGLOBAL r\d+ 'RegisterTableGoal'\s*\n\s*\d+ \[\?\] GETGLOBAL r\d+ '(GOAL_\w+)'", listing)
    return m[1] if m else None


def numbered_path(goal, prefer_map=None):
    """The numbered goal script: aicommon, then the boss's own placement map, then other maps; DS3's unused m20_* test
    maps last (they carry old prototypes, e.g. a 6 KB Vordt goal 224000 next to the shipped 25 KB one in m30_00)."""
    scripts()
    maps = sorted((OUT / "ai_maps").glob(f"*/{goal:06d}_battle.lua"), key=lambda p: (p.parent.name != prefer_map, p.parent.name.startswith("m20_"), p.parent.name))
    return next((p for p in [COMMON / f"{goal:06d}_battle.lua", *maps] if p.exists()), None)


def resolve(goal, prefer_map=None):
    """[(goal name, script path, condition text)] the numbered goal runs; a non-switch goal resolves to itself."""
    numbered = numbered_path(goal, prefer_map)
    if numbered is None:
        raise FileNotFoundError(f"battle goal {goal} not found in DS3 AI binders")
    listing = disassemble(numbered)
    funcs = bb_ai.functions(listing)
    own = registered(listing)
    # one file registering several goals whose first one only dispatches (Massive Giant Slave 302100: Default /
    # Cathedral by SpEffect 5406): the dispatched goals of the same file are the branches
    local = re.findall(r"GETGLOBAL r\d+ 'RegisterTableGoal'\s*\n\s*\d+ \[\?\] GETGLOBAL r\d+ '(GOAL_\w+)'", listing)
    dispatch = re.findall(r"GETGLOBAL r\d+ '(GOAL_\w+_Battle)'", funcs.get(f"{own}:Activate", ""))
    same_file = [t for t in dict.fromkeys(dispatch) if t in local and t != own]
    if same_file:
        return [(t, numbered, "switch branch (same file)") for t in same_file]
    if any(re.fullmatch(r"Act\d+", k) for k in funcs):
        return [(own or f"goal {goal}", numbered, "the numbered goal itself")]
    targets = re.findall(r"GETGLOBAL r\d+ '(GOAL_\w+_Battle)'\s*\n(?:.*\n){0,2}?.*CALL", funcs.get("Activate", ""))
    targets = list(dict.fromkeys(targets))
    out = []
    for t in targets:
        path = scripts().get(t)
        if path is None:
            raise FileNotFoundError(f"{goal}: switch target {t} is registered by no DS3 script")
        out.append((t, path, "switch branch"))
    if not out:
        raise ValueError(f"{goal}: neither acts nor switch targets in {numbered.name}")
    return out


def select_branch(goal, ctx, prefer_map=None):
    """The named goal a numbered switch goal runs for this context (its Activate evaluated with ds3_goal_eval)."""
    funcs = bb_ai.functions(disassemble(numbered_path(goal, prefer_map)))
    paths, _ = goal_eval.run(funcs["Activate"], ctx)
    goals = {e["goal"] for p in paths for e in p.events if e["call"] == "AddSubGoal"}
    if len(goals) != 1:
        raise ValueError(f"{goal}: switch selects {sorted(goals)} for think {ctx.think} effects {sorted(ctx.effects)}: name the branch")
    return goals.pop()


def locomotion(clips, group, tae, overrides=None):
    f = lambda *ids: sekiro_ai.first(clips, group, ids)
    deaths = sorted(a["id"] for a in tae if a["id"] in clips and a["id"] // 1000000 in (group, 0) and any(
        e["type"] == 0 and str(e["params"].get("Jump Table ID", "")).split("(")[0].strip() == "12" for e in a["events"]))
    own = [d for d in deaths if d // 1000000 == group]
    loco = {"idle": f(20, 0, 1), "walk": f(2000, 2010), "back": f(2001), "left": f(2002), "right": f(2003),
            "run": f(2100, 2110), "turn": {"left90": f(5000, 5010), "right90": f(5001, 5011),
                                           "left180": f(5002, 5012, 5000), "right180": f(5003, 5013, 5001)},
            "death": (own or deaths or [None])[0], "posture_break": f(8700, 8500, 8000, 8010)}
    loco["dead"] = f(loco["death"] % 1000000 + 1) if loco["death"] else None
    for k, v in (overrides or {}).items():
        if k == "turn":
            loco["turn"].update(v)
        else:
            loco[k] = v
    for role, fallback in (("run", "walk"), ("back", "walk"), ("left", "walk"), ("right", "walk"), ("dead", "death"),
                           ("posture_break", "idle")):
        if loco.get(role) is None:
            loco[role] = loco.get(fallback)
    missing = [k for k in ("idle", "walk", "death") if loco.get(k) is None] + [k for k, v in loco["turn"].items() if v is None]
    if missing:
        raise ValueError(f"group {group}: no DS3 clip for {missing}: add reviewed roster 'loco' values")
    return loco


# AddSubGoal goals that move without an animation argument (they make an act a repositioning act).
MOVES = {"GOAL_COMMON_SidewayMove", "GOAL_COMMON_LeaveTarget", "GOAL_COMMON_ApproachTarget", "GOAL_COMMON_Wait",
         "GOAL_COMMON_Turn", "GOAL_COMMON_StepSafety", "GOAL_COMMON_BackToHome", "GOAL_COMMON_ApproachStep",
         "GOAL_COMMON_Guard", "GOAL_COMMON_MoveToSomewhere", "GOAL_COMMON_KeepDist"}


def chain_of(path, clips, group, aliases):
    """[(clip id, success distance, goal)] played by one act path (aliases resolved; unconverted ids reported)."""
    out, missing, moves = [], [], []
    for e in path.events:
        if e["call"] != "AddSubGoal":
            continue
        args = e["args"]
        anim = args[1] if len(args) > 1 and isinstance(args[1], float) and args[1] >= 100 else None
        if anim is None or e["goal"] in MOVES:
            moves.append(e["goal"])
            continue
        logical = int(anim)
        # DS3 HKS adds 1000000 * group under a phase SpEffect only where that clip exists: else the base clip plays
        clip = sekiro_ai.clip(clips, group, logical, fallback=True)
        if clip is None:
            alias = aliases.get(str(group * 1000000 + logical)) or aliases.get(str(logical))
            clip = alias if alias in clips else None
        if clip is None:
            missing.append(logical)
            continue
        dist = next((x for x in args[3:4] if isinstance(x, float)), None)
        out.append((clip, dist, e["goal"].replace("GOAL_COMMON_", "")))
    return out, missing, moves


def activate_bands(funcs, ctx):
    """Distance segments -> {act: share} for targets in front, plus rear weights and the rear distance limit."""
    paths, dropped = goal_eval.run(funcs["Activate"], ctx)
    rows = []
    for p in paths:
        w = {int(k): v for k, v in (p.weights or {}).items() if isinstance(v, float) and v > 0 and isinstance(k, float)}
        tot = sum(w.values())
        if tot <= 0:
            continue
        rear = any(side == "rear" and value for side, value, _ in p.dirs)
        rows.append((p.dist, rear, p.prob, {k: v / tot for k, v in w.items()}))
    cuts = sorted({round(c, 2) for c in (0.0, *(d[0] for d, *_ in rows), *(d[1] for d, *_ in rows if d[1] < 999))})
    bands, rear_weights, rear_max = [], {}, 0.0
    for lo, hi in zip(cuts, cuts[1:] + [999.0]):
        mid = (lo + hi) / 2 if hi < 999 else lo + 1
        front = {}
        for (dlo, dhi), rear, prob, w in rows:
            if dlo <= mid <= dhi:
                target = rear_weights if rear else front
                for k, v in w.items():
                    target[k] = target.get(k, 0.0) + prob * v
                if rear:
                    rear_max = max(rear_max, min(dhi, 8.0))
        total = sum(front.values())
        if total > 0:
            bands.append({"min_dist": round(lo, 2), "acts": {k: v / total for k, v in front.items()}})
    rt = sum(rear_weights.values())
    return bands, ({k: v / rt for k, v in rear_weights.items()} if rt else {}), rear_max, dropped, len(paths)


def build(chr_id, goal, group=0, goal_name=None, size="human", overrides=None, ctx=None, prefer_map=None, activate_weights=None):
    """(ai, loco) for one goal branch; goal_name picks a switch branch (default: the first one); ctx: the variant /
    phase state (think id, own SpEffects, HP range, hit radius) the source conditions are evaluated against."""
    src = SRC / chr_id
    manifest = src / "export/clips/manifest.json"
    tae = read_json(src / "tae.json")
    tae_by_id = {a["id"]: a for a in tae}
    clips = {c["anim_id"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
    aliases = read_json(src / "export/aliases.json") if (src / "export/aliases.json").exists() else {}
    branches = resolve(goal, prefer_map)
    ctx = ctx or goal_eval.Context()
    if goal_name is None and len(branches) > 1:
        goal_name = select_branch(goal, ctx, prefer_map)
    picked = next(((n, p) for n, p, _ in branches if n == goal_name), None) if goal_name else branches[0][:2]
    if picked is None:
        raise ValueError(f"{goal}: no branch {goal_name} (have {[b[0] for b in branches]})")
    name, path = picked
    funcs = bb_ai.functions(disassemble(path))
    if f"{name}:Activate" in funcs:  # a goal sharing its file with others: its own methods and the acts it registers
        funcs = {**funcs, **{k.split(":", 1)[1]: v for k, v in funcs.items() if k.startswith(f"{name}:")}}
        for raw in re.findall(r"'(\w+)_(Act\d+)'", funcs["Activate"]):
            key = f"{raw[0]}:Act{int(raw[1][3:]):02d}"
            if key in funcs:
                funcs[f"Act{int(raw[1][3:]):02d}"] = funcs[key]
    loco = locomotion(clips, group, tae, overrides)
    ctx.numbers = {**goal_eval.steady_numbers(funcs), **ctx.numbers}
    bands, rear, rear_max, dropped, npaths = activate_bands(funcs, ctx)
    activate_source = "Activate"
    if activate_weights:  # event-driven goals (Lothric: his Activate weights are all 0, map events pick his spells)
        total = sum(activate_weights.values())
        bands = [{"min_dist": 0.0, "acts": {int(k): v / total for k, v in activate_weights.items()}}]
        rear, rear_max, dropped, npaths, activate_source = {}, 0.0, {}, 0, "roster activate_weights"
    if not bands:  # region dispatchers (Sulyvahn's Beast on the Irithyll bridge): the helper that hands the weights over
        for fname, body in funcs.items():
            if fname != "Activate" and "Common_Battle_Activate" in body:
                found = activate_bands({**funcs, "Activate": body}, ctx)
                if found[0]:
                    bands, rear, rear_max, dropped, npaths = found
                    activate_source = fname
                    funcs = {**funcs, "Activate": body}
                    break
    # Distance window in which Activate selects each act (lower band edge .. next band's edge): acts without an Approach
    # call (Aldrich's arrows, spells) fire from wherever they are chosen, so this window is their range.
    edges = sorted({b["min_dist"] for b in bands})
    window = {}
    for b in bands:
        upper = next((e for e in edges if e > b["min_dist"]), 40.0)
        for act, share in b["acts"].items():
            if share > 0:
                lo, hi = window.get(act, (b["min_dist"], upper))
                window[act] = (min(lo, b["min_dist"]), max(hi, upper))
    if not bands:
        raise ValueError(f"{name}: Activate selects no act for this context")
    attacks, act_heads, evidence, move_acts, cooldowns = {}, {}, {}, {}, {}
    for fname, body in sorted(funcs.items()):
        m = re.fullmatch(r"Act(\d+)", fname)
        if not m:
            continue
        act = int(m[1])
        paths, _ = goal_eval.run(body, ctx)
        chains, approach, missing, moves = {}, [], set(), set()
        for p in paths:
            chain, miss, mv = chain_of(p, clips, group, aliases)
            missing |= set(miss)
            moves |= set(mv)
            approach += [e["stop"] for e in p.events if e["call"].startswith("Approach") and e.get("stop") is not None]
            key = tuple(chain)
            chains[key] = chains.get(key, 0.0) + p.prob
        total = sum(chains.values()) or 1.0
        evidence[fname] = {"chains": [{"p": round(v / total, 3), "clips": [c[0] for c in k], "goals": [c[2] for c in k]}
                                      for k, v in sorted(chains.items(), key=lambda kv: -kv[1])],
                           "approach": sorted(set(round(a, 2) for a in approach)), "unconverted": sorted(missing),
                           "moves": sorted(moves)}
        attack_chains = {k: v for k, v in chains.items() if k}
        if not attack_chains:
            if moves:
                move_acts[act] = sorted(moves)
            continue
        stop = min(approach) if approach else None
        heads = {}
        for k, v in attack_chains.items():
            heads.setdefault(k[0][0], {})
            heads[k[0][0]][k[1:]] = heads[k[0][0]].get(k[1:], 0.0) + v
        act_heads[act] = {}
        for i, (head, follows) in enumerate(sorted(heads.items(), key=lambda kv: -sum(kv[1].values()))[:10]):
            head_total = sum(follows.values())
            rm_reach, first_hit, cancel = sekiro_ai.clip_timing(manifest.parent, tae_by_id, head, size)
            reach = stop if stop is not None else max(rm_reach, window.get(act, (0, 1.0))[1])
            reach = max(1.0, min(reach, 30.0))
            key = str(900000 + act * 10 + i)
            attack = {"animation": head, "min": round(reach * 0.35, 2) if rm_reach >= 6 and reach >= 6 else 0, "max": round(reach, 2)}
            if first_hit is not None:
                attack["track_until"] = round(min(first_hit, 1.5), 3)
            if cancel is not None:
                attack["cancel_at"] = round(cancel, 3)
            branches_out = []
            for follow, v in sorted(follows.items(), key=lambda kv: -kv[1]):
                if not follow:
                    continue
                keys = []
                for clip, dist, _goal in follow:
                    fkey = str(800000 + (clip % 1000000) + (clip // 1000000) * 10000)
                    if fkey not in attacks:
                        _, fh, fc = sekiro_ai.clip_timing(manifest.parent, tae_by_id, clip, size)
                        fa = {"animation": clip, "min": 0, "max": round(min(max(dist, 1.0), 99), 2) if dist and dist > 0 else 99}
                        if fh is not None:
                            fa["track_until"] = round(min(fh, 1.0), 3)
                        if fc is not None:
                            fa["cancel_at"] = round(fc, 3)
                        attacks[fkey] = fa
                    keys.append(int(fkey))
                branches_out.append({"chance": max(1, round(100 * v / head_total)), "clips": keys})
            while sum(b["chance"] for b in branches_out) > 100:
                max(branches_out, key=lambda b: b["chance"])["chance"] -= 1
            if branches_out:
                attack["combo_branches"] = branches_out
                attack["combo_require_range"] = True
            attacks[key] = attack
            act_heads[act][key] = head_total / sum(attack_chains.values())

    def weights(acts):
        out = {}
        for act, share in acts.items():
            for key, head_share in act_heads.get(act, {}).items():
                out[key] = out.get(key, 0) + share * head_share
        return {k: max(1, round(v * 1000)) for k, v in out.items() if v * 1000 >= 0.5}
    out_bands = [{"min_dist": b["min_dist"], "weights": weights(b["acts"])} for b in bands]
    out_bands = [b for b in out_bands if b["weights"]]
    if not out_bands:
        raise ValueError(f"{name}: no act with converted attack clips for this context")
    move_share = max((sum(v for k, v in b["acts"].items() if k in move_acts) for b in bands), default=0.0)
    heads_all = [k for k in attacks if k.startswith("9")]
    cooldown_weights = {}
    for p in goal_eval.run(funcs["Activate"], ctx)[0]:
        for e in p.events:
            if e["call"] == "SetCoolTime":
                cooldowns[e["anim"]] = e["seconds"]
                if e.get("weight", 0) > 0:
                    ratio = e.get("cooled_weight", 0) / e["weight"]
                    cooldown_weights[e["anim"]] = min(cooldown_weights.get(e["anim"], ratio), ratio)
    # SetCoolTime names the base clip (3004); the engine applies it to the variant group's clip (2003004), but the
    # controller matches the exact clip it plays: give every variant attack clip its base clip's cooldown
    # (tools/ds3/fix_variant_cooldowns.py did the same to the installed tables, 2026-12-13).
    for att in attacks.values():
        clip = att.get("animation", 0)
        if clip >= 1000000 and clip % 1000000 in cooldowns and clip not in cooldowns:
            cooldowns[clip] = cooldowns[clip % 1000000]
            if clip % 1000000 in cooldown_weights:
                cooldown_weights[clip] = cooldown_weights[clip % 1000000]
    ai = {
        "comment": f"Generated by tools/ds3/ds3_ai.py from DARK SOULS III goal {name} ({path.name}): every Activate / "
                   "act path evaluated (tools/ds3/ds3_goal_eval.py) for this variant / phase: distance bands, rear "
                   "attacks, combo branches with their source probabilities, approach distances.",
        "source_goal": goal, "source_goal_name": name, "source_script": path.name, "source_group": group,
        **({"source_activate": activate_source} if activate_source != "Activate" else {}),
        "switch_branches": [b[0] for b in branches],
        "idle": loco["idle"], "death": loco["death"], "walk": loco["walk"], "run": loco["run"],
        "run_distance": 9.0, "turn_speed_deg": 120.0, "turn": loco["turn"],
        "attacks": attacks, "bands": sorted(out_bands, key=lambda b: -b["min_dist"]),
        "reposition_odds": {k: max(8, min(40, round(100 * move_share))) for k in heads_all},
        "reposition": {"step_back": loco["back"], "step_back_weight": 10, "strafe_left": loco["left"], "strafe_right": loco["right"],
                       "strafe_weight": 20, "strafe_time": 1.2, "leave": loco["back"], "leave_weight": 0, "leave_time": 1.0},
        "track_time": 0.5, "recover_time": [0.0, 0.25],
        "reactions": sorted(c for c in clips if c // 1000000 in (group, 0) and 7000 <= c % 1000000 < 9000),
        # DS3 GetDist is surface to surface (measured: Vordt, r 2.0, starts 3008 at GetDist 4.7 and its hitboxes connect at
        # centre 7.4-9.8 m = 4.7 + 2.0 + 0.4): the controller subtracts own + player radius so every source distance
        # (bands, approach / success ranges) keeps DS3's meaning. Without it big bosses attacked a body width too close.
        "distance_offset_m": round(ctx.radius + 0.4, 2),
        "source_acts": evidence, "source_move_acts": {str(k): v for k, v in move_acts.items()},
        "source_cooldowns": {str(k): v for k, v in sorted(cooldowns.items())},
        "source_cooldown_weights": {str(k): round(v, 6) for k, v in sorted(cooldown_weights.items())},
        "evaluation": {"activate_paths": npaths, "dropped": dropped, "context": {
            "think": ctx.think, "effects": sorted(ctx.effects), "hp": list(ctx.hp), "radius": ctx.radius,
            "numbers": {str(k): v for k, v in ctx.numbers.items()}}},
    }
    rear_w = weights(rear)
    if rear_w and rear_max > 0:
        ai["rear_attacks"] = {"weights": rear_w, "max_dist": round(rear_max, 2), "chance": 80}
    return ai, loco


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("chr")
    p.add_argument("goal", type=int)
    p.add_argument("--group", type=int, default=0)
    p.add_argument("--goal-name")
    p.add_argument("--size", default="human")
    p.add_argument("--think", type=int, default=0)
    p.add_argument("--effects", default="")
    p.add_argument("--hp", default="0,1")
    p.add_argument("--radius", type=float, default=0.5)
    a = p.parse_args()
    ctx = goal_eval.Context(think=a.think or a.goal, effects={int(x) for x in a.effects.split(",") if x},
                            radius=a.radius, hp=tuple(float(x) for x in a.hp.split(",")))
    print([b[:2] for b in resolve(a.goal)])
    ai, loco = build(a.chr, a.goal, a.group, a.goal_name, a.size, ctx=ctx)
    print(json.dumps({k: ai[k] for k in ("source_goal_name", "bands", "rear_attacks", "source_move_acts", "source_cooldowns") if k in ai}, indent=1))
    for k, v in sorted(ai["attacks"].items()):
        print(k, v)


if __name__ == "__main__":
    main()
