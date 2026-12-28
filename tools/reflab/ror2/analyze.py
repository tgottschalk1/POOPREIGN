"""Summarise RoR2 reference-lab recordings into per-character reference data.

    python tools/reflab/ror2/analyze.py beetle golem wisp worm mithrix [--recordings <dir>]

Writes data/reference/ror2/<key>.json (machine-readable, consumed by the comparison tool and the import pipeline) and
prints a readable summary. Every number comes from the recordings (see RefLab Recorder.cs for the field meanings).
"""
import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEFAULT_RECORDINGS = Path(r"C:\GameMashups\RoR2RefLab\recordings")
OUT = REPO / "data" / "reference" / "ror2"
SCENARIOS = ("approach", "orbit", "kite")


def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def hdist(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


def hlen(v):
    return math.hypot(v[0], v[2])


def yaw_of(v):
    return math.degrees(math.atan2(v[0], v[2]))


def angle_diff(a, b):
    return (a - b + 180.0) % 360.0 - 180.0


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 3)


def short(state):
    return state.split(".")[-1] if state else state


def analyse(rows):
    body = next(r for r in rows if r["k"] == "body")
    bid = body["id"]
    samples = [r for r in rows if r["k"] == "s" and r["id"] == bid]
    player = {r["f"]: r for r in rows if r["k"] == "p"}
    out = {"body": body["name"], "master": body.get("master")}

    # --- movement -------------------------------------------------------------------------------------------
    speeds, model_off, model_v, lock_off, root_motion, turn_rates, moving_clips = [], [], [], [], [], [], Counter()
    walk_params, layer_speed = [], []
    prev = None
    # Travel speed from positions (0.1 s window): CharacterMotor.velocity excludes root motion (Beetle, Golem).
    for i, s in enumerate(samples):
        j = i - 6
        while j >= 0 and samples[i]["t"] - samples[j]["t"] < 0.1:
            j -= 1
        s["_speed"] = hdist(s["pos"], samples[j]["pos"]) / (s["t"] - samples[j]["t"]) if j >= 0 and s["t"] > samples[j]["t"] else 0.0
        if "dirFwd" not in s or hlen(s["dirFwd"]) < 1e-3:
            q = s.get("rot") or s.get("modelRot")
            if q:
                x, y, z, w = q
                s["dirFwd"] = [2 * (x * z + w * y), 0, 1 - 2 * (x * x + y * y)]
    for s in samples:
        vel = s.get("vel")
        if True:
            sp = s["_speed"]
            if sp > 0.3:
                speeds.append(sp)
                for layer in s.get("anim", {}).get("layers", []):
                    for c in layer.get("clips", []):
                        if c["w"] > 0.3 and layer["w"] > 0.5:
                            moving_clips[c["c"]] += 1
                params = s.get("anim", {}).get("params", {})
                if "walkSpeed" in params:
                    walk_params.append(params["walkSpeed"])
                if s.get("anim", {}).get("layers"):
                    layer_speed.append(s["anim"]["layers"][0].get("speed") or 0)
        if "modelPos" in s:
            model_off.append(hdist(s["modelPos"], s["pos"]))
            model_v.append(s["modelPos"][1] - s["foot"][1])
        if "lockPos" in s:
            lock_off.append(hdist(s["lockPos"], s["pos"]))
        rm = s.get("rootMotion")
        if rm and hlen(rm) > 1e-4:
            root_motion.append(hlen(rm))
        if prev is not None and s["t"] > prev["t"] and hlen(s["dirFwd"]) > 1e-3 and hlen(prev["dirFwd"]) > 1e-3:
            turn_rates.append(abs(angle_diff(yaw_of(s["dirFwd"]), yaw_of(prev["dirFwd"]))) / (s["t"] - prev["t"]))
        prev = s
    # base-layer clip while standing in the main state (the character's real idle, e.g. Mithrix's RunForwardReady)
    idle = Counter()
    for s in samples:
        states_ = s.get("es", {}).values()
        if s["_speed"] < 0.2 and all(x.endswith(("GenericCharacterMain", "Idle", "FlyState")) for x in states_):
            layers = s.get("anim", {}).get("layers", [])
            if layers:
                for c in layers[0].get("clips", []):
                    if c["w"] > 0.5:
                        idle[c["c"]] += 1
    # mean travel speed while moving: distance / time over frames above 0.3 m/s (a stride has fast and slow phases)
    run_d = run_t = loco_d = loco_t = 0.0
    for a, b in zip(samples, samples[1:]):
        if b["_speed"] > 0.3 and b["t"] > a["t"]:
            run_d += hdist(a["pos"], b["pos"])
            run_t += b["t"] - a["t"]
            # plain locomotion: every state machine in its main / idle state (no dash, lunge or attack motion)
            if all(x.endswith(("GenericCharacterMain", "Idle", "FlyState")) for x in b.get("es", {}).values()):
                loco_d += hdist(a["pos"], b["pos"])
                loco_t += b["t"] - a["t"]
    duration = samples[-1]["t"] - samples[0]["t"] if samples else 0
    out["movement"] = {
        "base_move_speed": body["baseMoveSpeed"], "base_acceleration": body["baseAcceleration"],
        "moving_fraction": round(len(speeds) / max(1, len(samples)), 3),
        "speed_median": pct(speeds, 0.5), "speed_p90": pct(speeds, 0.9), "speed_max": pct(speeds, 1.0),
        "speed_mean_moving": round(run_d / run_t, 3) if run_t > 0 else None,
        "locomotion_speed_mean": round(loco_d / loco_t, 3) if loco_t > 0.5 else None, "locomotion_seconds": round(loco_t, 2),
        "root_motion_frames": len(root_motion), "root_motion_step_median": pct(root_motion, 0.5),
        "turn_rate_p90_deg_s": pct(turn_rates, 0.9), "turn_rate_max_deg_s": pct(turn_rates, 1.0),
        "model_vs_body_horizontal_max": pct(model_off, 1.0), "model_above_foot_median": pct(model_v, 0.5),
        "lockon_vs_body_horizontal_median": pct(lock_off, 0.5),
        "locomotion_clips": [c for c, _ in moving_clips.most_common(6)],
        "walkSpeed_param_median": pct(walk_params, 0.5), "base_layer_speed_median": pct(layer_speed, 0.5),
        "is_flying": body.get("isFlying"), "motor": body.get("motor", {}).get("type"),
        "idle_clips": [c for c, _ in idle.most_common(3)],
        "recorded_seconds": round(duration, 2),
    }
    if body.get("motor", {}).get("type") == "CharacterMotor":
        out["movement"]["capsule"] = {k: body["motor"].get(k) for k in ("capsuleRadius", "capsuleHeight", "capsuleCenter")}
    elif body.get("motor"):
        out["movement"]["collider"] = {k: v for k, v in body["motor"].items() if k.startswith(("sphere", "capsule"))}
        out["movement"]["rigidbody"] = {k: body["motor"].get(k) for k in ("mass", "drag", "useGravity")}

    # distance kept to the target and height relative to it (flyers)
    dists, heights = [], []
    for s in samples:
        p = player.get(s["f"])
        if p:
            dists.append(hdist(s["pos"], p["pos"]))
            heights.append(s["pos"][1] - p["pos"][1])
    settle = dists[len(dists) // 3:] if dists else []
    out["spacing"] = {"distance_median_after_approach": pct(settle, 0.5), "distance_min": pct(dists, 0.0),
                      "height_above_target_median": pct(heights, 0.5)}

    # --- states / attacks -----------------------------------------------------------------------------------
    events = [r for r in rows if r["k"] in ("state", "state_exit")]
    attacks = defaultdict(list)
    opened = {}
    owned = []
    for r in rows:
        k = r["k"]
        if k == "state" and r.get("id") == bid and not r.get("onMaster"):
            opened[r["machine"]] = {"state": r["state"], "t0": r["t"], "f0": r["f"], "fields": r.get("fields", {}), "events": []}
        elif k == "state_fields" and r.get("id") == bid and r["machine"] in opened and opened[r["machine"]]["state"] == r["state"]:
            opened[r["machine"]]["fields"] = r.get("fields", {})
        elif k == "state_exit" and r.get("id") == bid and r["machine"] in opened and opened[r["machine"]]["state"] == r["state"]:
            st = opened.pop(r["machine"])
            st["duration"] = round(r["t"] - st["t0"], 3)
            attacks[(r["machine"], st["state"])].append(st)
        elif k in ("fx", "proj", "proj_start", "bullet", "blast", "overlap", "dmg", "snd", "anim", "attach", "summon"):
            owner = r.get("owner", r.get("id", r.get("attacker")))
            if k == "dmg":
                owner = r.get("attacker")
            if owner == bid:
                owned.append(r)
    # events belong to a state by time window from its entry frame (recordings made before the plugin logged states
    # ahead of OnEnter have same-frame events listed before the state)
    for runs in attacks.values():
        for x in runs:
            x["events"] = [e for e in owned if (e["f"] >= x["f0"]) and e["t"] <= x["t0"] + x["duration"] + 1e-3]
    skip = {"EntityStates.GenericCharacterMain", "EntityStates.Idle", "EntityStates.FlyState", "EntityStates.Uninitialized"}
    states = {}
    for (machine, state), runs in attacks.items():
        if state in skip:
            continue
        durations = [x["duration"] for x in runs]
        timeline = defaultdict(list)
        for x in runs:
            for e in x["events"]:
                rel = round(e["t"] - x["t0"], 3)
                if e["k"] == "fx":
                    timeline["fx:" + str(e.get("name"))].append(rel)
                elif e["k"] == "proj":
                    timeline["projectile:" + str(e.get("name"))].append(rel)
                elif e["k"] == "bullet":
                    timeline["bullet:" + str(e.get("tracer"))].append(rel)
                elif e["k"] == "blast":
                    timeline[f"blast:r{e.get('radius')}"].append(rel)
                elif e["k"] == "overlap" and e.get("hit"):
                    timeline["overlap_hit:" + str(e.get("group"))].append(rel)
                elif e["k"] == "overlap":
                    timeline["overlap_active:" + str(e.get("group"))].append(rel)
                elif e["k"] == "dmg" and e.get("victim") == -1:
                    timeline["damage_to_player"].append(rel)
                elif e["k"] == "snd":
                    timeline["sound:" + e["sound"]].append(rel)
                elif e["k"] == "anim":
                    timeline["anim:" + ",".join(str(a) for a in e.get("args", [])[:3])].append(rel)
                elif e["k"] == "attach":
                    timeline["attach:" + e["path"].split("/")[-2] if "/" in e["path"] else e["path"]].append(rel)
        summary = {}
        for key, times in timeline.items():
            per_run = len(times) / len(runs)
            if key.startswith("overlap_active"):
                summary[key] = {"first": pct(times, 0.0), "last": pct(times, 1.0), "per_run": round(per_run, 2)}
            else:
                summary[key] = {"t_median": pct(times, 0.5), "per_run": round(per_run, 2)}
        # facing relative to the target at entry and during the state (body forward vs direction to target)
        facing_entry, facing_during, aim_err = [], [], []
        for x in runs:
            for s in samples:
                if s["t"] < x["t0"] or s["t"] > x["t0"] + x["duration"]:
                    continue
                p = player.get(s["f"])
                if not p or "dirFwd" not in s or hlen(s["dirFwd"]) < 1e-3:
                    continue
                to = [p["pos"][0] - s["pos"][0], 0, p["pos"][2] - s["pos"][2]]
                err = abs(angle_diff(yaw_of(s["dirFwd"]), yaw_of(to)))
                facing_during.append(err)
                if s["t"] - x["t0"] < 0.05:
                    facing_entry.append(err)
                if "aim" in s and hlen(s["aim"]) > 1e-3:
                    aim_err.append(abs(angle_diff(yaw_of(s["aim"]), yaw_of(to))))
        # displacement of the body during the state (dashes, lunges, slides) and its direction relative to the facing
        disps, rel_dirs, turns = [], [], []
        for x in runs:
            seg = [s for s in samples if x["t0"] <= s["t"] <= x["t0"] + x["duration"] + 0.02]
            if len(seg) < 2:
                continue
            dx, dz = seg[-1]["pos"][0] - seg[0]["pos"][0], seg[-1]["pos"][2] - seg[0]["pos"][2]
            disps.append(math.hypot(dx, dz))
            if math.hypot(dx, dz) > 0.3 and hlen(seg[0]["dirFwd"]) > 1e-3:
                rel_dirs.append(angle_diff(yaw_of([dx, 0, dz]), yaw_of(seg[0]["dirFwd"])))
            if hlen(seg[0]["dirFwd"]) > 1e-3 and hlen(seg[-1]["dirFwd"]) > 1e-3:
                turns.append(abs(angle_diff(yaw_of(seg[-1]["dirFwd"]), yaw_of(seg[0]["dirFwd"]))))
        static_fields = {k: v for k, v in runs[0]["fields"].items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)}
        summons, best = defaultdict(list), defaultdict(list)
        for x in runs:
            run_times = defaultdict(list)
            seen_ = set()
            for e in x["events"]:
                if e["k"] == "summon" and (e.get("master"), e["f"]) not in seen_:  # director + MasterSummon hooks
                    seen_.add((e.get("master"), e["f"]))
                    summons[e.get("master")].append(e["t"] - x["t0"])
                    run_times[e.get("master")].append(round(e["t"] - x["t0"], 3))
            for m, ts in run_times.items():
                if len(ts) > len(best[m]):
                    best[m] = ts
        summon_info = {m: {"per_run": round(len(ts) / len(runs), 2), "t_first": pct(ts, 0.0), "times": best[m]}
                       for m, ts in summons.items()} or None
        # clip timeline on the layer the state plays into (its first string PlayAnimation / PlayCrossfade call):
        # RoR2's animator chains on by its own transitions (enter -> loop -> swing); the import must play the chain
        layer_names = body.get("animator", {}).get("layers") or []
        timeline = None
        for x in runs:
            calls = [e for e in x["events"] if e["k"] == "anim" and e.get("args") and isinstance(e["args"][0], str)]
            if not calls or calls[0]["args"][0] not in layer_names:
                continue
            li = layer_names.index(calls[0]["args"][0])
            seq = []
            for sm in samples:
                if sm["t"] < x["t0"] or sm["t"] > x["t0"] + x["duration"]:
                    continue
                layers_ = sm.get("anim", {}).get("layers", [])
                if li >= len(layers_):
                    break
                top = max(layers_[li].get("clips", []), key=lambda c: c["w"], default=None)
                if top and top["w"] > 0.5 and (not seq or seq[-1][1] != top["c"]):
                    seq.append([round(sm["t"] - x["t0"], 3), top["c"]])
            if seq and (timeline is None or len(seq) > len(timeline["clips"])):
                timeline = {"layer": calls[0]["args"][0], "clips": seq}
        hit_times = sorted(e["t"] - x["t0"] for x in runs[:1] for e in x["events"]
                           if e["k"] in ("blast", "proj", "bullet") or (e["k"] == "overlap" and e.get("hit")))
        bullets = [(e["t"] - x["t0"], e) for x in runs for e in x["events"] if e["k"] == "bullet"]
        bullet_info = None
        if bullets:
            b0 = bullets[0][1]
            bullet_info = {"per_run": round(len(bullets) / len(runs), 2), "t_median": pct([t for t, _ in bullets], 0.5),
                           "count": b0.get("count"), "min_spread": b0.get("minSpread"), "max_spread": b0.get("maxSpread"),
                           "radius": b0.get("radius"), "max_distance": b0.get("maxDistance"), "tracer": b0.get("tracer")}
        states[f"{machine}/{short(state)}"] = {
            "state": state, "count": len(runs), "duration_median": pct(durations, 0.5), "events": summary,
            "facing_error_entry_median_deg": pct(facing_entry, 0.5), "facing_error_during_p90_deg": pct(facing_during, 0.9),
            "aim_error_during_median_deg": pct(aim_err, 0.5), "fields": static_fields,
            "displacement_median": pct(disps, 0.5), "displacement_dir_vs_facing_median_deg": pct(rel_dirs, 0.5),
            "turn_during_median_deg": pct(turns, 0.5), "bullets": bullet_info, "summons": summon_info,
            "clip_timeline": timeline, "first_hit": round(hit_times[0], 3) if hit_times else None,
        }
    out["states"] = states

    # --- AI driver timeline ---------------------------------------------------------------------------------
    drivers, last = [], None
    for s in samples:
        d = s.get("ai", {}).get("driver")
        if d != last:
            drivers.append({"t": round(s["t"] - samples[0]["t"], 2), "driver": d, "dist": round(s.get("ai", {}).get("dist", -1), 2)})
            last = d
    out["ai_timeline"] = drivers[:80]
    out["ai_drivers"] = [{"name": d["name"], **{k: d["fields"].get(k) for k in (
        "skillSlot", "minDistance", "maxDistance", "movementType", "aimType", "moveTargetType", "moveInputScale",
        "requireSkillReady", "selectionRequiresTargetLoS", "activationRequiresAimConfirmation", "shouldSprint",
        "driverUpdateTimerOverride", "noRepeat", "ignoreNodeGraph", "aimVectorMaxSpeedOverride")}} for d in body.get("drivers", [])]
    out["ai"] = {k: body.get("ai", {}).get(k) for k in ("aimVectorDampTime", "aimVectorMaxSpeed", "fullVision", "enemyAttentionDuration")}
    out["skills"] = [{k: s.get(k) for k in ("slot", "skill", "state", "machine", "recharge", "maxStock")} for s in body.get("skills", [])]
    out["direction"] = {k: body.get("direction", {}).get(k) for k in ("turnSpeed", "driveFromRootRotation", "modelAnimator")}
    out["hit_boxes"] = body.get("hitBoxGroups")
    out["hurt_boxes"] = body.get("hurtBoxes")
    out["main_hurt_box"] = body.get("mainHurtBox")

    # --- line renderers (beams / aiming lasers) ------------------------------------------------------------------
    lines = defaultdict(list)
    for s in samples:
        for ln in s.get("lines", []):
            pts = ln["pts"]
            length = math.dist(pts[0], pts[-1]) if len(pts) > 1 else 0
            lines[ln["path"].split("/")[-1]].append((s["t"], length, ln["w0"], ln["w1"], ln.get("c0"), ln.get("mat")))
    out["lines"] = {name: {"samples": len(v), "length_median": pct([x[1] for x in v], 0.5),
                           "width_min": pct([x[2] for x in v], 0.0), "width_max": pct([x[2] for x in v], 1.0),
                           "color": v[len(v) // 2][4], "material": v[0][5]} for name, v in lines.items()}

    # --- projectiles ------------------------------------------------------------------------------------------
    starts = {r["pid"]: r for r in rows if r["k"] == "proj_start" and r.get("owner") == bid}
    tracks = defaultdict(list)
    for r in rows:
        if r["k"] == "pj" and r["pid"] in starts:
            tracks[r["pid"]].append(r)
    proj = defaultdict(lambda: {"count": 0, "speeds": [], "lifetimes": [], "ghost": None, "components": None})
    for pid, st in starts.items():
        p = proj[st["name"]]
        p["count"] += 1
        p["ghost"] = st.get("ghost")
        p["components"] = st.get("components")
        tr = tracks.get(pid, [])
        if len(tr) > 2:
            d = math.dist(tr[0]["pos"], tr[-1]["pos"])
            dt = tr[-1]["t"] - tr[0]["t"]
            if dt > 0:
                p["speeds"].append(d / dt)
            p["lifetimes"].append(dt)
    out["projectiles"] = {n: {"count": p["count"], "speed_median": pct(p["speeds"], 0.5), "lifetime_median": pct(p["lifetimes"], 0.5),
                              "ghost": p["ghost"], "components": p["components"]} for n, p in proj.items()}

    # --- effects / attachments ------------------------------------------------------------------------------------
    fx = Counter(r["name"] for r in rows if r["k"] == "fx" and r.get("owner") == bid)
    attach = Counter(r["path"].split("/")[-2] if "/" in r["path"] else r["path"] for r in rows if r["k"] == "attach" and r.get("id") == bid)
    out["effects"] = dict(fx)
    out["attached_effects"] = dict(attach)
    dmg = [r for r in rows if r["k"] == "dmg" and r.get("attacker") == bid and r.get("victim") == -1]
    out["damage_events_to_player"] = len(dmg)
    if body.get("worm") is not None:
        heads = [s["bones"][0] for s in samples if s.get("bones")]
        out["worm"] = {
            "bones": len(samples[0].get("bones", [])) if samples else 0,
            "head_height_above_ground_min": pct([h[1] - samples[0]["foot"][1] for h in heads], 0.0),
            "head_height_above_ground_max": pct([h[1] - samples[0]["foot"][1] for h in heads], 1.0),
            "head_speed_median": pct([math.dist(heads[i][0:3], heads[i - 1][0:3]) / max(1e-4, samples[i]["t"] - samples[i - 1]["t"])
                                      for i in range(1, len(heads))], 0.5),
            "fields": {k: v for k, v in body["worm"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
        }
    return out


def merge(results):
    """Combine the scenarios; per-scenario movement and spacing are kept, states are merged."""
    merged = {"scenarios": {}}
    for name, r in results.items():
        merged["scenarios"][name] = {"movement": r["movement"], "spacing": r["spacing"], "ai_timeline": r["ai_timeline"],
                                     "damage_events_to_player": r["damage_events_to_player"]}
    first = next(iter(results.values()))
    for key in ("body", "master", "ai_drivers", "ai", "skills", "direction", "hit_boxes", "hurt_boxes", "main_hurt_box", "worm"):
        if key in first:
            merged[key] = first[key]
    states, lines, projectiles, effects, attached = {}, {}, {}, Counter(), Counter()
    for r in results.values():
        for k, v in r["states"].items():
            if k not in states or v["count"] > states[k]["count"]:
                states[k] = v
        lines.update(r["lines"])
        projectiles.update(r["projectiles"])
        effects.update(r["effects"])
        attached.update(r["attached_effects"])
    merged.update(states=states, lines=lines, projectiles=projectiles, effects=dict(effects), attached_effects=dict(attached))
    return merged


def report(key, m):
    print(f"\n=== {key}: {m['body']} ({m['master']})")
    for name, sc in m["scenarios"].items():
        mv, sp = sc["movement"], sc["spacing"]
        print(f"  [{name}] speed median {mv['speed_median']} p90 {mv['speed_p90']} (base {mv['base_move_speed']}), moving {mv['moving_fraction']:.0%}, "
              f"turn p90 {mv['turn_rate_p90_deg_s']} deg/s, model-body max {mv['model_vs_body_horizontal_max']} m, "
              f"rootmotion frames {mv['root_motion_frames']}, kept dist {sp['distance_median_after_approach']} m, "
              f"height {sp['height_above_target_median']} m, hits on player {sc['damage_events_to_player']}")
        print(f"           clips {mv['locomotion_clips'][:3]} walkSpeed {mv['walkSpeed_param_median']} layer0 speed {mv['base_layer_speed_median']}")
    for k, s in sorted(m["states"].items(), key=lambda kv: -kv[1]["count"]):
        ev = ", ".join(f"{e}@{v.get('t_median', v.get('first'))}x{v['per_run']}" for e, v in list(s["events"].items())[:8])
        print(f"  {k}: n={s['count']} dur {s['duration_median']} face(entry {s['facing_error_entry_median_deg']}, during p90 {s['facing_error_during_p90_deg']}) | {ev}")
    if m["lines"]:
        print(f"  lines: {m['lines']}")
    if m["projectiles"]:
        print(f"  projectiles: { {k: (v['count'], v['speed_median']) for k, v in m['projectiles'].items()} }")
    print(f"  effects: {m['effects']}")
    print(f"  attached: {m['attached_effects']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--recordings", default=str(DEFAULT_RECORDINGS))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for key in args.keys:
        results = {}
        for scenario in SCENARIOS:
            path = Path(args.recordings) / f"{key}_{scenario}.jsonl"
            if path.exists():
                results[scenario] = analyse(load(path))
        if not results:
            print(f"{key}: no recordings")
            continue
        merged = merge(results)
        (OUT / f"{key}.json").write_text(json.dumps(merged, indent=1), encoding="utf-8")
        report(key, merged)


if __name__ == "__main__":
    main()
