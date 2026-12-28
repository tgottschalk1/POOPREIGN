"""Offline reach audit for BossController tables; never installs or launches a game.

  tools/.venv/Scripts/python.exe tools/lab/stationary_miss_audit.py
  tools/.venv/Scripts/python.exe tools/lab/stationary_miss_audit.py --apply

DS2/DS3 cache paths are recorded as comparison evidence; all four rosters use
attack_reach.py's posed dummy/capsule method with source TAE and root motion.
Fresh measurements use the installed converted model and collision rows.
Evidence, original tables, and machine-readable results stay in extracted/.
Ranges use max(0, centre_distance - distance_offset_m), as LoadAi/Tick do.
Measured reach is an offline geometric approximation, not a combat guarantee.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/stationary_miss_audit"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
GAMES = ("DarkSouls1", "DarkSouls2", "DarkSouls3", "Sekiro", "MHW")


def read(path):
    return json.loads(re.sub(r"^\s*//.*$", "", Path(path).read_text(encoding="utf-8-sig"), flags=re.M))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def nr(*args, cwd=ROOT):
    p = subprocess.run([str(TOOL), *map(str, args)], cwd=cwd, capture_output=True,
                       encoding="utf-8", errors="replace")
    if p.returncode:
        raise RuntimeError((p.stdout + p.stderr)[-1500:])


@lru_cache(None)
def roster(game):
    return {v["folder"]: (m, v) for m in read(ROOT / f"data/{game}_roster.json")["models"] for v in m["variants"]}


@lru_cache(None)
def staged_model(game, dst):
    parent = ROOT / ("extracted/build" if game == "DarkSouls1" else "extracted/sekiro/build")
    builds = [p for p in sorted(parent.glob(dst + "-*")) if (p / f"{dst}.flver").exists()]
    # Sif was relocated c5210 -> c9521; source exported clips retain c5210's build directory.
    if not builds and game == "DarkSouls1" and dst == "c9521":
        builds = [p for p in sorted(parent.glob("c5210-*")) if (p / "skeleton_ds1.json").exists()]
    if not builds:
        raise FileNotFoundError(f"no exported build for {game}/{dst}")
    return builds[-1]


@lru_cache(None)
def source_data(game, folder):
    boss = read(ROOT / "bosses" / game / folder / "boss.json")
    source, dst = boss.get("source", {}), boss["spawn"]["model"]
    if game in ("DarkSouls2", "DarkSouls3"):
        short = "ds2" if game == "DarkSouls2" else "ds3"
        m, v = roster(short)[folder]
        src = ROOT / f"extracted/{short}/src" / m["chr"]
        tae = src / ("tae_ds3.json" if short == "ds2" else "tae.json")
        skeleton, clips = src / "export/skeleton.json", src / "export/clips"
        work = src
        original_reach_path = src / f"reach_{v['npc']}.json"
    else:
        work = staged_model(game, dst)
        original_reach_path = None
    if game == "Sekiro":
        src = ROOT / "extracted/sekiro" / source["chr"]
        tae, skeleton, clips = src / "tae.json", src / "export/skeleton.json", src / "export/clips"
    elif game == "DarkSouls1":
        tae = OUT / "source_tae" / f"{source['chr']}.json"
        if not tae.exists():
            tae.parent.mkdir(parents=True, exist_ok=True)
            dsr = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
            nr("tae-dump", dsr / "chr" / f"{source['chr']}.anibnd.dcx", "DS1", "--json", tae,
               cwd=ROOT / "tools/smithbox")
        skeleton, clips = work / "skeleton_ds1.json", work / "anims"
    # Use actual converted collision rows and actual installed model, read-only.
    # Early DS1 builds predate per-model roster specs: their source combat export
    # has the same source dummy ids/radii used by ds1_params_spec.
    spec = ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json"
    if game == "Sekiro" and dst == "c5020":
        spec = OUT / "ogre_combined_spec.json"
        rows = [r for name in ("ordinary_spec", "remaining_spec", "grab_spec")
                for r in read(ROOT / "extracted/sekiro/c5020/combat" / f"{name}.json")["rows"]]
        combined = dict(rows=rows)
        if not spec.exists() or read(spec) != combined:
            write(spec, combined)
    if spec.exists():
        rows = read(spec)["rows"]
        npcs = [r for r in rows if r["param"] == "NpcParam"]
        npc = next((r["set"] for r in npcs if r["id"] == boss["spawn"]["npc_param"]), None)
        if npc is None and folder == "PinwheelClone":
            npc = next(r["set"] for r in npcs if r["id"] == 95240000)
        if npc is None:
            raise ValueError(f"NpcParam {boss['spawn']['npc_param']} absent from {spec}")
        var = npc["behaviorVariationId"]
        behaviors = {r["set"].get("behaviorJudgeId", r["id"] - 200000000 - var * 1000): r["set"]
                     for r in rows if r["param"] == "BehaviorParam" and
                     200000000 + var * 1000 <= r["id"] < 200000000 + (var + 1) * 1000}
        attacks = {r["id"]: r["set"] for r in rows if r["param"] == "AtkParam_Npc"}
        combat = spec
    else:
        combat = work / f"{dst}_combat.json"
        if not combat.exists():
            combat = work / "c5210_combat.json"
        c = read(combat)
        npc = c["npc"]
        behaviors = {b["behaviorJudgeId"]: b for b in c["behaviors"].values()}
        attacks = {int(k): a for k, a in c["attacks"].items()}
    installed = ROOT / "mod/chr" / f"{dst}.chrbnd.dcx"
    model = installed if installed.exists() else work / f"{dst}.flver"
    cache_path = OUT / "reach" / game / f"{dst}_{npc['behaviorVariationId']}.json"
    return dict(boss=boss, tae={a["id"]: a for a in read(tae)}, clips=clips, skeleton=skeleton,
                model=model, combat=combat, npc=npc, behaviors=behaviors, attacks=attacks,
                reach_path=str(cache_path), reach=read(cache_path) if cache_path.exists() else {},
                original_reach_path=str(original_reach_path) if original_reach_path else None,
                key=hashlib.sha256("".join(digest(p) for p in (model, combat, tae, skeleton)).encode()).hexdigest())


def intervals(hits):
    groups = []
    for h in sorted(hits):
        d = round(h / 10, 1)
        if groups and h == round(groups[-1][1] * 10) + 1:
            groups[-1][1] = d
        else:
            groups.append([d, d])
    return groups


@lru_cache(12)
def geometry(model, skeleton, key):
    import numpy as np
    path = OUT / "meshes" / (Path(model).stem + ".json")
    signature = path.with_suffix(".sha256")
    if not path.exists() or not signature.exists() or signature.read_text() != digest(model):
        path.parent.mkdir(parents=True, exist_ok=True)
        nr("flver-mesh-dump", model, path)
        signature.write_text(digest(model))
    m = read(path)
    binds = [np.array(v, dtype=float).reshape(4, 4).T for v in m["bind"]]
    inverse = [np.linalg.inv(v) for v in binds]
    dummies = {}
    for d in m["dummies"]:
        p = np.append(d["position"], 1.)
        world = binds[d["parent"]] @ p if d["parent"] >= 0 else p
        node = d["attach"] if d["attach"] >= 0 else d["parent"]
        dummies.setdefault(d["id"], (m["nodes"][node] if node >= 0 else None,
                                          inverse[node] @ world if node >= 0 else world, world))
    return dummies, read(skeleton)


def measure(data, cid, cutoff=None):
    import numpy as np
    import attack_reach as ar
    import render_pose
    path = data["clips"] / f"{cid}.json"
    if not path.exists() or cid not in data["tae"]:
        return None
    clip = read(path)
    clip_key = data["key"] + digest(path) + digest(ar.__file__) + ":stationary-v2"
    cache_id = str(cid) if cutoff is None else f"{cid}@{cutoff:g}"
    cache = data["reach"]
    if cache.get(cache_id, {}).get("key") == clip_key:
        return cache[cache_id]
    dummies, skeleton = geometry(str(data["model"]), str(data["skeleton"]), data["key"])
    events = [e for e in data["tae"][cid]["events"] if e["type"] == 1]
    behind = bool(events) and bool(abs(ar.root_motion(clip, min(e["start"] for e in events))[3]) > 2)
    hits, still, missing = set(), set(), set()
    shapes, active = 0, 0
    for e in events:
        behavior = data["behaviors"].get(ar._judge(e), {})
        if behavior.get("refType") != 0:
            continue
        a = data["attacks"].get(behavior["refId"], {})
        spheres = [(a.get(f"hit{i}_DmyPoly1", -1), a.get(f"hit{i}_DmyPoly2", -1), a.get(f"hit{i}_Radius", 0))
                   for i in range(16) if a.get(f"hit{i}_Radius", 0) > 0]
        if spheres:
            active += 1
        # TAE ends are exclusive. Sampling the last valid frame avoids crediting
        # a hitbox to the frame on which it has already closed.
        for t in np.arange(e["start"], min(e["end"], clip["duration"], cutoff if cutoff is not None else clip["duration"]) - 1e-6, 1 / 30):
            posed = render_pose.pose(skeleton, clip, min(t / clip["spline"]["frameDuration"], clip["spline"]["numFrames"] - 1))
            rm = ar.root_motion(clip, t)
            c, s = np.cos(rm[3]), np.sin(rm[3])
            points, static = [], []
            for d1, d2, radius in spheres:
                ends = []
                for dmy in (d1, d2):
                    if dmy < 0:
                        continue
                    if dmy not in dummies:
                        missing.add(dmy)
                        continue
                    name, local, world = dummies[dmy]
                    p = posed[name] @ local if name in posed else world
                    x, y, z = p[:3]
                    v = np.array([c * x + s * z + rm[0], y + rm[1], -s * x + c * z + rm[2]])
                    ends.append(v * [-1., 1., -1.] if behind else v)
                if len(ends) == 2:
                    ends = [ends[0] + (ends[1] - ends[0]) * k / 8 for k in range(9)]
                points += [(*v, radius) for v in ends]
                travel = rm[:3] * ([-1., 1., -1.] if behind else [1., 1., 1.])
                static += [(*(v - travel), radius) for v in ends]
                shapes += len(ends)
            hits |= ar.connects(points)
            still |= ar.connects(static)
    contact = data["npc"].get("hitRadius", .5) + ar.TARGET_R
    result = dict(key=clip_key, min=min(hits) / 10 if hits else None, max=max(hits) / 10 if hits else None,
                  bands=intervals(hits), static=[min(still) / 10, max(still) / 10] if still else None,
                  close=bool(still) and min(still) / 10 <= contact + .3 and max(still) / 10 >= contact,
                  windows=len(events), active_windows=active, spheres=shapes, missing_dummies=sorted(missing),
                  target_behind=behind)
    cache[cache_id] = result
    write(data["reach_path"], cache)
    return result


def root_at(data, cid, when=None):
    import attack_reach as ar
    p = data["clips"] / f"{cid}.json"
    if not p.exists():
        return None
    c = read(p)
    t = min(c["duration"], when) if when else c["duration"]
    return list(map(float, ar.root_motion(c, max(0., t))))


def band_for(r, offset, old):
    if not r or r.get("max") is None or r["max"] <= offset + .05:
        return None
    bands = [[max(0., lo - offset), hi - offset] for lo, hi in r.get("bands", [[r["min"], r["max"]]]) if hi > offset + .05]
    # Preserve authored restrictions by choosing the measured connected interval
    # with greatest overlap; otherwise use the nearest interval. Never bridge holes.
    return max(bands, key=lambda b: (max(0., min(b[1], old[1]) - max(b[0], old[0])),
                                   -max(0., b[0] - old[1], old[0] - b[1])))


def fitted(old, band, margin):
    lo, hi = band
    hi = round(hi - min(margin, (hi - lo) / 4), 3)
    if hi <= lo:
        return None
    maximum = min(old[1], hi)
    width = max(.1, old[1] - old[0])
    if maximum <= lo:
        maximum = min(hi, lo + width)
    minimum = max(old[0], lo)
    if minimum >= maximum:
        minimum = max(lo, maximum - width)
    return [round(minimum, 3), round(maximum, 3)]


@lru_cache(None)
def bullet_audit(folder):
    # Reuse the existing DS3 chain walker, including its targeted-spawn and
    # timed-child handling. Do not call fit(), which would rewrite owner tables.
    import bullet_chain_audit
    return bullet_chain_audit.audit_boss(ROOT / "bosses/DarkSouls3" / folder)


def self_test():
    import attack_reach as ar
    assert not ar.connects([(0.8, 2.6, -3., .6)])  # separate gaps fit, diagonal does not
    assert 30 in ar.connects([(0., 1., -3., .1)])
    assert not ar.connects([(0., 4., -3., .1)])
    assert intervals({1, 2, 3, 8, 9}) == [[.1, .3], [.8, .9]]
    assert band_for(dict(min=4., max=7.), 2., [0., 99.]) == [2., 5.]
    assert band_for(dict(min=0., max=1.), 2., [0., 99.]) is None
    assert fitted([0., 99.], [2., 5.], .3) == [2., 4.7]
    assert fitted([2., 4.7], [2., 5.], .3) == [2., 4.7]
    assert fitted([0., 99.], [2., 2.1], .3) == [2., 2.075]
    assert fitted([3.5, 3.8], [3.8, 7.6], .3) == [3.8, 4.1]
    assert band_for(dict(min=1., max=9., bands=[[1., 2.], [8., 9.]]), 0., [7., 99.]) == [8., 9.]


def audit_table(path, apply, margin):
    import attack_reach as ar
    original = path.read_bytes()
    table = read(path)
    game, folder = path.parent.parent.name, path.parent.name
    result = dict(path=path.relative_to(ROOT).as_posix(), game=game, actions=[], combos=[], changes=[])
    if game == "MHW" and ("mhw" in table or "mhw" in read(path.parent / "ai.json")):
        result["excluded"] = "MHW think runtime: THK action dispatch bypasses table min/max; MhwDecide uses mhw.reach"
        result["excluded_attacks"] = len(table.get("attacks", {}))
        return result
    if path.name == "ai_prototype.json":
        boss = read(path.parent / "boss.json")
        if path.name not in json.dumps(boss):
            result["excluded"] = "unreferenced prototype table (active Ogre table is ai_grab_test.json)"
            result["excluded_attacks"] = len(table.get("attacks", {}))
            return result
    data = source_data(game, folder)
    result["measurement"] = dict(cache=data["reach_path"], comparison_cache=data.get("original_reach_path"),
                                  model=str(data["model"]), combat=str(data["combat"]))
    if game == "DarkSouls3":
        result["bullet_chain_audit"] = bullet_audit(folder)
    offset = float(table.get("distance_offset_m", 0))
    actions = table.get("attacks", {})
    reaches = {}
    for key, a in actions.items():
        cid = int(a.get("animation", key))
        events = data["tae"].get(cid, {}).get("events", [])
        cutoff = a.get("cancel_at", 0)
        truncated = cutoff > 0 and any(e["type"] == 1 and e["end"] > cutoff + 1 / 30 for e in events)
        r = measure(data, cid, cutoff if truncated else None)
        reaches[key] = r
        hits = [e for e in events if e["type"] in (1, 2, 304)]
        shots = [e for e in events if e["type"] == 2]
        old = [a["min"], a["max"]]
        row = dict(key=key, clip=cid, before=old[:], after=old[:], offset=offset, reach=r, issues=[])
        if truncated:
            row["issues"].append("hit_windows_truncated_by_cancel")
        if a.get("dash_to", 0):
            row["issues"].append("range_dependent_dash_handoff")
        bullet_behavior = any(data["behaviors"].get(ar._judge(e), {}).get("refType") == 1 for e in hits)
        if shots or a.get("ranged") or bullet_behavior:
            row["kind"] = "projectile_or_mixed"
        elif not hits:
            row["kind"] = "utility_no_hit_windows" if cid in data["tae"] else "missing_tae"
        elif not r or r.get("max") is None:
            row["kind"] = "no_measured_forward_hit"
        else:
            row["kind"] = "melee"
        if row["kind"] == "projectile_or_mixed" and game == "DarkSouls3":
            chain = next((c for c in (result["bullet_chain_audit"] or {}).get("clips", []) if c["clip"] == cid), None)
            if chain:
                row["bullet_chain_issues"] = chain["issues"]
                # Shared helper output uses unadjusted AI max. Record the same
                # estimate in centre-distance units, without rerunning its walk.
                if chain["bullets"] and chain["reach"] >= 1 and not chain["targeted"]:
                    estimate = chain["reach"] + (0 if chain["moving"] else 3.)
                    row["bullet_centre_reach_estimate"] = estimate
                    if old[1] + offset > estimate + .5:
                        row["issues"].append("bullet_max_beyond_shared_estimate")
            else:
                row["issues"].append("projectile_not_covered_by_shared_chain_audit")
        band = band_for(r, offset, old)
        contact = max(0., data["npc"].get("hitRadius", .5) + .4 - offset)
        if r and r.get("target_behind"):
            row["issues"].append("measured_for_target_behind")
        if row["kind"] == "melee":
            if not band:
                row["issues"].append("reach_inside_body_offset")
            elif band[1] < contact:
                row["issues"].append("reach_inside_collision_capsule")
            else:
                if old[1] > band[1] + .001:
                    row["issues"].append("max_beyond_reach")
                if old[0] < band[0] - .001:
                    row["issues"].append("min_below_reach")
                new = fitted(old, band, margin)
                if new and new != old:
                    row["after"] = new
                    if apply:
                        a["min"], a["max"] = new
                    result["changes"].append(dict(key=key, clip=cid, field="range", before=old, after=new))
                if a.get("close_ok") and band[0] > .3:
                    row["issues"].append("close_ok_runtime_bypasses_min")
        # The DLL already reads this gate. Ordinary melee defaulted to 180
        # degrees (the generic turn gate permits 30); a stationary target can
        # therefore be missed even at a correctly measured distance. Preserve
        # explicit authored tolerances and rear attacks, add a narrow default.
        if row["kind"] in ("melee", "projectile_or_mixed") and not (r or {}).get("target_behind") and "aim_tolerance_deg" not in a:
            result["changes"].append(dict(key=key, clip=cid, field="aim_tolerance_deg", before=None, after=5))
            if apply:
                a["aim_tolerance_deg"] = 5
        active = []
        for e in hits:
            b = data["behaviors"].get(ar._judge(e), {})
            shape = data["attacks"].get(b.get("refId"), {})
            if cutoff > 0 and e["start"] >= cutoff:
                continue
            if e["type"] in (2, 304) or b.get("refType") == 1 or any(shape.get(f"hit{i}_Radius", 0) > 0 for i in range(16)):
                active.append(e)
        first = min((e["start"] for e in active), default=None)
        tracking = max(float(table.get("track_time", 0)), float(a.get("track_until", 0)))
        if first is not None and tracking + .15 < first:
            row["first_hit"] = first
            row["issues"].append("track_until_before_first_hit")
            # Only extend tracking on source-positive turn windows. Explicit
            # source commits (rate zero / disable-turning flags) remain intact.
            schedules = a.get("turn_schedule", [])
            source_turn = []
            for e in events:
                if e["type"] == 224:
                    try:
                        rate = float(str(next(iter(e["params"].values()))).split("(")[0])
                    except (ValueError, StopIteration):
                        continue
                    source_turn.append([e["start"], e["end"], rate])
            supported = any(s <= max(0., first - 1 / 30) < end and rate > 0 for s, end, rate in source_turn)
            blocked = any(s <= max(0., first - 1 / 30) < end and rate == 0 for s, end, rate in schedules)
            blocked = blocked or any(e["type"] == 0 and str(e.get("params", {}).get("Jump Table ID", "")).split("(")[0] == "7"
                                     and e["start"] <= max(0., first - 1 / 30) < e["end"] for e in events)
            if supported and not blocked and (not schedules or table.get("track_outside_turn_windows", False)):
                new_track = round(first, 3)
                result["changes"].append(dict(key=key, clip=cid, field="track_until", before=a.get("track_until", 0), after=new_track))
                if apply:
                    a["track_until"] = new_track
            row["source_turn_at_hit"] = supported
            row["effective_schedule_at_hit"] = any(s <= max(0., first - 1 / 30) < end and rate > 0 for s, end, rate in schedules)
            row["source_commit_at_hit"] = blocked
            row["root_at_first_hit"] = root_at(data, cid, first)
        result["actions"].append(row)
    # Every queue edge is examined, including intermediate and terminal stages.
    # Predicted distance is at predecessor cancel_at (or clip end), not its
    # starting distance. Capsule blocking, steering and pushes are unresolved.
    for key, a in actions.items():
        branches = [b["clips"] for b in a.get("combo_branches", [])]
        if a.get("combo", -1) >= 0:
            branches.append([a["combo"]])
        for chain in branches:
            previous = key
            initial = [a["min"] + offset, a["max"] + offset]
            # Carry the full predecessor translation/yaw through the whole
            # branch. Replacing it with radial distance after each link loses
            # lateral travel and gets three-stage combos wrong.
            world_x, world_z, world_yaw = 0., 0., 0.
            for next_id in chain:
                next_key = str(next_id)
                if next_key not in actions:
                    result["combos"].append(dict(previous=previous, next=next_key, issue="missing_followup"))
                    break
                prev, following = actions[previous], actions[next_key]
                rm = root_at(data, int(prev.get("animation", previous)), prev.get("cancel_at"))
                if rm is None:
                    result["combos"].append(dict(previous=previous, next=next_key, issue="missing_root_motion"))
                    break
                c, s = math.cos(world_yaw), math.sin(world_yaw)
                world_x += c * rm[0] + s * rm[2]
                world_z += -s * rm[0] + c * rm[2]
                world_yaw += rm[3]
                ds = [math.hypot(world_x, d + world_z) for d in initial]
                low = abs(world_x) if initial[0] <= -world_z <= initial[1] else min(ds)
                predicted = [max(0., low - offset), max(0., max(ds) - offset)]
                angles = [abs(math.degrees(math.remainder(math.atan2(world_x, d + world_z) - world_yaw, math.tau))) for d in initial]
                r = reaches[next_key]
                band = band_for(r, offset, [following["min"], following["max"]])
                issue = "unmeasured_or_projectile_followup"
                if band:
                    issue = "outside_followup_reach" if predicted[0] < band[0] - .1 or predicted[1] > band[1] + .1 else "within_followup_reach"
                result["combos"].append(dict(previous=previous, next=next_key, root=rm,
                                              predicted_start=predicted, measured_band=band, issue=issue,
                                              cumulative_root=[world_x, world_z, world_yaw],
                                              predicted_facing_error_deg=angles,
                                              range_gate=prev.get("combo_require_range", True)))
                previous = next_key
    if result["changes"] and apply:
        backup = OUT / "before" / path.relative_to(ROOT)
        if not backup.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(original)
        notes = table.setdefault("owner_fixes", [])
        note = ("2026-12-13 stationary audit: clamp measured melee/follow-up ranges inside connected hit bands "
                f"(up to {margin:g} m outer margin), preserve close_ok and source turn commits; "
                "extend tracking only with positive source turn evidence, add a 5-degree start gate where no aim tolerance was authored. "
                "See docs/OWNER_NOTES_DS_STATUS.md#stationary-miss-audit.")
        if note not in notes:
            notes.append(note)
        # Do not overwrite an edit made by another worker during measurement.
        if path.read_bytes() != original:
            raise RuntimeError(f"concurrent edit detected: {path}")
        write(path, table)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--games", nargs="+", choices=GAMES, default=list(GAMES))
    parser.add_argument("--folders", nargs="+")
    parser.add_argument("--margin", type=float, default=.3)
    parser.add_argument("--report-name", default=None, help="basename for evidence JSON in extracted/stationary_miss_audit")
    parser.add_argument("--self-test", action="store_true", help="check geometry/offset/hole/margin regressions without reading assets")
    args = parser.parse_args()
    if not 0 <= args.margin <= 1:
        parser.error("margin must be in [0, 1]")
    if args.report_name and Path(args.report_name).name != args.report_name:
        parser.error("report-name must be a basename")
    OUT.mkdir(parents=True, exist_ok=True)
    profile = OUT / "reader_profile"
    (profile / "AppData/Roaming/soulstruct").mkdir(parents=True, exist_ok=True)
    os.environ["USERPROFILE"] = str(profile)
    sys.path.insert(0, str(ROOT / "tools/ds3"))
    self_test()
    if args.self_test:
        print("stationary audit: geometry, offsets, connected intervals, margins and idempotence passed")
        return
    totals, results = defaultdict(Counter), []
    for game in args.games:
        for path in sorted((ROOT / "bosses" / game).glob("*/ai*.json")):
            if args.folders and path.parent.name not in args.folders:
                continue
            try:
                result = audit_table(path, args.apply, args.margin)
            except Exception as exc:
                result = dict(path=path.relative_to(ROOT).as_posix(), game=game, error=f"{type(exc).__name__}: {exc}")
                print(result["path"], result["error"], flush=True)
                totals[game]["errors"] += 1
            else:
                c = totals[game]
                c["tables"] += 1
                c["attacks_checked"] += len(result["actions"])
                c["attacks_changed"] += len({v["key"] for v in result["changes"]})
                c["tables_changed"] += bool(result["changes"])
                c["excluded_attacks"] += result.get("excluded_attacks", 0)
                c.update(row["kind"] for row in result["actions"])
                c["combo_edges"] += len(result["combos"])
                c["combo_outside"] += sum(r["issue"] == "outside_followup_reach" for r in result["combos"])
                print(result["path"], len(result["actions"]), "checked,", len(result["changes"]), "changes", flush=True)
            results.append(result)
            write(OUT / (args.report_name or ("applied.json" if args.apply else "audit.json")), dict(totals=totals, tables=results))
    report_path = OUT / (args.report_name or ("applied.json" if args.apply else "audit.json"))
    write_readable(report_path.with_suffix(".md"), dict(totals=totals, tables=results))
    print(json.dumps(totals, indent=2), flush=True)
    if any(v["errors"] for v in totals.values()):
        raise SystemExit(1)


def write_readable(path, report):
    """Complete utility/no-reach inventory and advisory handoffs for review."""
    lines = ["# Stationary miss audit evidence", "", "All distances below are controller distances unless labelled centre. No gameplay was run.", "",
             "| Game | Attacks checked | Changed | Melee | Projectile/mixed | Utility | No forward hit | Combo edges outside band |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for game, counts in report["totals"].items():
        lines.append(f"| {game} | " + " | ".join(str(counts.get(k, 0)) for k in
                     ("attacks_checked", "attacks_changed", "melee", "projectile_or_mixed", "utility_no_hit_windows", "no_measured_forward_hit", "combo_outside")) + " |")
    changes = [(t, c) for t in report["tables"] for c in t.get("changes", []) if c["field"] == "range"]
    changes.sort(key=lambda pair: max(abs(pair[1]["before"][i] - pair[1]["after"][i]) for i in (0, 1)), reverse=True)
    lines += ["", "## Twenty largest range corrections", "", "| Table | Key / clip | Before | After |", "|---|---|---|---|"]
    for t, c in changes[:20]:
        lines.append(f"| {t['path']} | {c['key']} / {c['clip']} | {c['before']} | {c['after']} |")
    lines += ["", "## Every utility, missing source clip, and unmeasured hit", "",
              "Utility means no TAE 1/2/304 window; it does not assert that the action is intended. Check source notes before removing any.", ""]
    for t in report["tables"]:
        if t.get("error") or t.get("excluded"):
            lines.append(f"- `{t['path']}`: {t.get('error', t.get('excluded'))}")
        rows = [a for a in t.get("actions", []) if a["kind"] in ("utility_no_hit_windows", "no_measured_forward_hit", "missing_tae")
                or any("inside_" in i for i in a["issues"])]
        if rows:
            lines.append(f"- `{t['path']}`: " + "; ".join(f"{a['key']} (clip {a['clip']}, {a['kind']}, {', '.join(a['issues'])})" for a in rows))
    lines += ["", "## Every combo handoff outside its follow-up band", "",
              "Source root translation/yaw is accumulated through each branch at cancel_at or clip end. These are advisory predictions: steering, capsule blocking, pushes and dash_to can change the actual handoff.", ""]
    for t in report["tables"]:
        rows = [c for c in t.get("combos", []) if c["issue"] == "outside_followup_reach"]
        if rows:
            lines.append(f"- `{t['path']}`: " + "; ".join(f"{c['previous']} -> {c['next']}: {[round(d, 2) for d in c['predicted_start']]} vs {c['measured_band']}" for c in rows))
    lines += ["", "## DS3 shared bullet-chain audit", "",
              "Uses tools/ds3/bullet_chain_audit.py directly. Target-position spawns are exempt from ballistic travel limits. Radius-only/zero-damage spells may be status, buff or summon helpers. First-table-only coverage and the helper's approximate reach are explicit limits.", ""]
    for t in report["tables"]:
        rows = [a for a in t.get("actions", []) if a.get("bullet_chain_issues") or any("bullet" in i or "projectile_not" in i for i in a["issues"])]
        if rows:
            lines.append(f"- `{t['path']}`: " + "; ".join(f"{a['key']} (clip {a['clip']}): {a.get('bullet_chain_issues', [])} {a['issues']}" for a in rows))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
