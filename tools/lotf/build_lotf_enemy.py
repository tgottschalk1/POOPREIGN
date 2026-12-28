"""Build one Lords of the Fallen creature (data/lotf_roster.json) as a native Nightreign enemy package. STAGES ONLY: the
package goes to extracted/lotf/build/<dst>-<time>/, nothing installed is touched.

    tools/.venv/Scripts/python.exe tools/lotf/build_lotf_enemy.py bellman

Hits: every DamageWindow of the attack's montage (LotfExport json) becomes a TAE attack window of the same times; its
damage row (DT_*_AttackDamageDefs) x the creature's attack stats is the damage; the weapon's hilt / tip sockets are the
hit capsule, carried by the weapon bone. Area attacks (SAA) are spheres at the source's time and radius.
Body: driven by the DLL controller type "valheim" (chase, range / cooldown choice, turning, stagger) with this game's
values. Combos (follow_ups / combo_at / combo_only) and distance weights are options of that controller."""
import json, math, re, shutil, sys
from datetime import datetime
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
for d in ("tools/ror2", "tools/convert", "tools/lotf"): sys.path.insert(0, str(ROOT / d))
import build_sekiro_enemy as sek
import build_ror2_enemy as r2
import ror2_controller
import lotf_spells
from lotf_extract import OUT, roster, cv, qrot, world
J = OUT / "json"

def props(path, kind=None):
    for e in json.loads(next(J.rglob(path + ".json")).read_text(encoding="utf8")):
        if kind is None or e["Type"] == kind: return e
def windows(montage, table):
    """(start, end, damage row) of the montage's DamageWindows that use this creature's own damage table"""
    d = json.loads(next(J.rglob(montage + ".json")).read_text(encoding="utf8")); by = {e["Name"]: e for e in d}; m = next(e for e in d if e["Type"] == "AnimMontage")["Properties"]
    seg = m["SlotAnimTracks"][0]["AnimTrack"]["AnimSegments"][0]; out = []
    for n in m.get("Notifies", []):
        r = (n.get("NotifyStateClass") or {}).get("ObjectName", "")
        if not r.startswith("DamageWindow'"): continue
        a = by[r.split(":")[-1].strip("'")]["Properties"].get("AttackDamageDefinition") or {}
        if table not in (a.get("DataTable") or {}).get("ObjectName", ""): continue
        t = (n["LinkValue"] - seg["StartPos"]) * seg["AnimPlayRate"] + seg["AnimStartTime"]; out.append((t, t + n["Duration"], a["RowName"]))
    return sorted(set(out))

def aim_shots(key, cfg, model, points, events, reuse):
    """A DLL-driven enemy's bullet leaves along its dummy's forward axis, and a dummy that follows a hand turns with it: every shot / beam gets
    a dummy of its own on the root, standing where the bone is at the release and pointing where the body faces."""
    import lotf_auto
    flying = {judge: k for k, judge in reuse.items() if judge is not None and k[1] in ("shot", "beam")}   # k: saa, kind, bone, offset ...
    if not flying: return
    pose, made, ws = lotf_auto.Pose(key), {}, cfg.get("scale", 1.0); by_id = {str(c["id"]): c for c in cfg["clips"].values()}
    sweeps = {(s["saa"], s["bone"]): s.get("sweep") or 0.0 for a in cfg["attacks"] for s in a.get("spawns", []) if s["kind"] == "beam"}
    for cid, evs in events.items():
        c = by_id[str(cid)]; segs = c.get("segs") or [[0.0, 1.0, 1e9]]; mine = [e for e in evs if e["type"] == 2 and e["set"][1]["i32"] in flying]
        name = next(n for n, x in cfg["clips"].items() if x is c); lo, hi = next((a["range"] for a in cfg["attacks"] if a["clip"] == name), [0, 10]); lo, hi = max(3.0, lo + 1), min(16.0, max(4.0, hi))
        for n, e in enumerate(mine):
            judge = e["set"][1]["i32"]; saa, kind, bone, off = flying[judge][:4]; t, k = e["start"], 0
            while k < len(segs) - 1 and t > segs[k][2]: t -= segs[k][2]; k += 1
            (P0, Q0), (Pt, Qt) = pose.world(c["anim"], segs[0][0]), pose.world(c["anim"], segs[k][0] + t * segs[k][1])
            j = pose.low[bone.lower()]; at = Pt[j] + lotf_auto.rot(Qt[j], off)
            q = lotf_auto.mul(Qt[0], np.asarray(Q0[0]) * [-1, -1, -1, 1]); yaw = 2 * math.atan2(q[2], q[3]); d = at - np.array([Pt[0][0], Pt[0][1], 0.0])   # the clip's root travel and turn are taken out of the pose
            d = np.array([d[0] * math.cos(-yaw) - d[1] * math.sin(-yaw), d[0] * math.sin(-yaw) + d[1] * math.cos(-yaw), d[2]]); pos = cv(d) * ws + [0, c.get("lift", 0.0), 0]
            pos = np.round(pos / 0.2) * 0.2; pos[1] = max(pos[1], 0.4)
            # from 1.4 m up a level shot hits at any distance: a raised hand throws from there. From 4 m and more (on stilts) it passes over, so
            # those shots point down (a tilted dummy does tilt the shot here: Spit hit at the distance it was aimed for, 12-26), each at a few distances
            high = pos[1] >= 4.0 and key != "strider";   # aimed down its shots hit 3 of 25: level from chest height instead, like everybody's
            reach = 10.0; aims = [10.0]
            if high: aims = [3.5, 6.0, 10.0, 15.0] if len(mine) < 3 else [(3.5, 9.0), (5.0, 12.0), (7.0, 15.5)][n % 3]
            else: pos[1] = min(pos[1], 1.4)
            to = np.array([-pos[0] / reach, 0.0, -1.0])
            same = [x["start"] for x in mine if x["set"][1]["i32"] == judge]; sw = sweeps.get((saa, bone), 0.0)   # the Abbess's swept beams missed 6 of 6 with 24 and 60 degrees, straight ahead they hit 4 of 4
            if kind == "beam" and sw and len(same) > 1:
                w = math.radians(round((same.index(e["start"]) / (len(same) - 1) - 0.5) * sw)); to = np.array([to[0] * math.cos(w) - to[2] * math.sin(w), to[1], to[0] * math.sin(w) + to[2] * math.cos(w)])
            def point(to):
                m = (*pos.round(2).tolist(), *np.round(to / np.linalg.norm(to), 3).tolist())
                if m not in made:
                    made[m] = did = 120 + len(points); points[("shot", m)] = did
                    if did > 199: raise RuntimeError("too many hit points")
                    model["dummies"].append({"id": did, "name": f"Attack{did}", "bone": 0, "position": list(m[:3]), "forward": list(m[3:]), "up": [0., 1, 0]}); model["dummy_names"][f"Attack{did}"] = did
                return made[m]
            e["set"][0]["i32"] = point(to)
            if high:
                downward = [point(np.array([-pos[0] / r, (1.0 - pos[1]) / r, -1.0])) for r in aims]; e["set"][0]["i32"] = downward[0]
                evs += [{**e, "start": round(e["start"] + 0.12 * i, 4), "end": round(e["end"] + 0.12 * i, 4), "set": [{"offset": 0, "i32": d_}, dict(e["set"][1])]} for i, d_ in enumerate(downward[1:], 1)]   # at the same instant only the first seems to fly
            if n == 0: print(f"  {name}: {kind} from {pos[1]:.1f} m up, {len(mine)} shots, range {lo:.0f}-{hi:.0f} m{', aimed down' if high else ''}")
    print(f"  {len(made)} aimed launch points")

def build(key):
    cfg = roster()[key]; dst, size = cfg["dst"], cfg["size"]; src = OUT / key; work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"; work.mkdir(parents=True)
    b = sek.Build(key, work); report = {"model": key, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        if b.nr("list", rf"^/chr/{dst}\.").stdout.strip() != "0 file(s)": raise ValueError(f"{dst} collides with a native character")
        model = json.loads((src / "model.json").read_text()); meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}; clip = {v["name"]: k for k, v in meta.items()}
        stats = props("DT_CharacterStats")["Rows"][cfg["stats"]]; dmgdef = props(cfg["damage_table"])["Rows"] if cfg.get("damage_table") else {}; hp = round(stats["Health"] * cfg["hp_scale"])
        loco = {"idle": clip["Idle"], "walk": clip["WalkF"], "run": clip.get("Run", clip["WalkF"]), "death": clip["Death"], "hurt": clip["StaggerF"], "stun": clip["Stunned"], "spawn": None}
        roles, native_states = r2.roles(loco, size, "none")
        clip_dir = work / "clips"; shutil.copytree(src / "clips", clip_dir)
        for cid, m in meta.items():
            if m["travel_mps"] > 0:
                c = json.loads((clip_dir / f"{cid}.json").read_text()); d = m["travel_dir"]; ror2_controller.set_root_motion(c, d[0] * m["travel_mps"], d[1] * m["travel_mps"]); (clip_dir / f"{cid}.json").write_text(json.dumps(c))
        # weapon capsule: hilt and tip in the bind pose, bound to the weapon bone
        bones = json.loads((src / "skeleton.json").read_text())["bones"]; arr = lambda k, n: np.array([x[k][:n] for x in bones], float)
        wt, wq, _ = world([x["parent"] for x in bones], arr("t", 3), arr("r", 4), arr("s", 3)); names = [x["name"] for x in bones]
        def dummy(did, bone, at):
            j = names.index(bone); p = wt[j] + qrot(wq[j], cv(at) * cfg.get("scale", 1.0)); model["dummies"].append({"id": did, "name": f"Attack{did}", "bone": j, "position": [round(float(x), 4) for x in p], "forward": [0., 0, -1], "up": [0., 1, 0]}); model["dummy_names"][f"Attack{did}"] = did
        w = (cfg.get("weapons") or [None])[0]
        if w and "hilt" in w: dummy(110, w["bone"], w["hilt"]); dummy(111, w["bone"], w["tip"])
        model["dummies"].append({"id": 112, "name": "Attack112", "bone": 0, "position": [0., 1., 0.], "forward": [0., 0, -1], "up": [0., 1, 0]}); model["dummy_names"]["Attack112"] = 112; front = {}
        events, sources, attacks, judge, waves, points = {}, [], [], 10, {}, {}
        def damage(row, name=""):
            v = {x["Key"]["TagName"].rsplit(".", 1)[1]: x["Value"] for x in row["DamagePercentageMultiplier"]}; mv = row.get("MotionValue", 1.0)
            # no percentages: the row's motion value scales the physical attack; a zero one (Pieta, set by code there) goes by the row's own name
            if not any(v.get(x) for x in ("Physical", "Holy", "Dark", "Fire")): v["Physical"] = mv or next((y for x, y in (("Light", 1.0), ("Medium", 1.25), ("Heavy", 1.6), ("Knock", 1.4)) if x in name), 1.0)
            elif mv not in (0, 1.0): v = {x: y * mv for x, y in v.items()}
            flat = {x["Key"]["TagName"].rsplit(".", 1)[-1]: x["Value"] for x in row.get("FlatDamage") or []}; v.setdefault("KnockbackAmount", flat.get("KnockbackAmount", 1.0)); ph, ho = v.get("Physical", 0) * stats["AttackPhysical"], v.get("Holy", 0) * stats["AttackHoly"] + v.get("Dark", 0) * stats.get("AttackDark", 0); fi = v.get("Fire", 0) * stats.get("AttackFire", 0)
            return round((ph + ho + fi) * cfg["damage_scale"]), "fire" if fi > ho and fi > 0 else "magic" if ho > ph else "physical", v.get("KnockbackAmount", 1.0), row["PoiseReaction"]["TagName"].endswith(("KnockDown", "Faceplant"))
        reuse = {}
        def place(bone, off):
            k = (bone, tuple(round(x, 1) for x in off))
            if k not in points:
                points[k] = 120 + len(points); dummy(points[k], bone, off)
                if points[k] > 199: raise RuntimeError("too many hit points")
            return points[k]
        place.of = {}
        for a in cfg["attacks"]:
            cid = clip[a["clip"]]; hits = windows(a["montage"], cfg["damage_table"]) if "montage" in a else []
            if "area" in a:
                s = a["area"]; row = next(e for e in json.loads(next(J.rglob(s["saa"] + ".json")).read_text(encoding="utf8")) if "damageDef" in e.get("Properties", {}))["Properties"]
                hits = [(s["time"], s["time"] + max(0.1, row.get("TimeToExpand", 0.1)), None)]; radius = s.get("radius", row.get("MaxRadius", 0) / 100); at = float(s.get("forward", 0))
                if radius <= 0: raise RuntimeError(f"{s['saa']}: no radius")
                if at and at not in front:   # an impact in front of the body
                    front[at] = 113 + len(front); model["dummies"].append({"id": front[at], "name": f"Attack{front[at]}", "bone": 0, "position": [0., 0.5, -at], "forward": [0., 0, -1], "up": [0., 1, 0]}); model["dummy_names"][f"Attack{front[at]}"] = front[at]
            if not hits and "hits" not in a: raise RuntimeError(f"{a['clip']}: no damage window of {cfg['damage_table']} in {a.get('montage')}")
            volumes = {}
            if "hits" in a:   # lotf_auto.py: hit boxes as bone + offset pairs, one dummy per distinct point
                hits = []
                for h in a["hits"]:
                    box = []
                    for b1, o1, b2, o2, rad in h["boxes"]:
                        ids = []
                        for bone, at_ in ((b1, o1), (b2, o2)):
                            k = (bone, tuple(round(x, 1) for x in at_))
                            if k not in points:
                                points[k] = 120 + len(points); dummy(points[k], bone, at_)
                                if points[k] > 199: raise RuntimeError("too many hit points")
                            ids.append(points[k])
                        box.append({"radius": rad, "dummies": ids if ids[0] != ids[1] else [ids[0], -1]})
                    volumes[len(hits)] = box; hits.append((*h["t"], h["row"]))
            for n_hit, (t0, t1, r) in enumerate(hits):
                wave = "area" in a and row.get("TimeToExpand", 0) > 0.3   # an expanding shockwave: a still bullet that grows, one hit per target
                dmg, el, kb, down = damage(row["damageDef"] if r is None else dmgdef[r], r or ""); box = volumes[n_hit] if n_hit in volumes else [{"radius": radius, "dummies": [front.get(at, 112), -1]}] if r is None else [{"radius": w["radius"], "dummies": [110, 111]}]
                sources.append({"judge": judge, "kind": "melee", "state": f"{cfg['name']} {a['clip']}", "damage": dmg, "dummy": box[0]["dummies"][0], "knockback": round(min(4.0, max(0.5, kb)), 2), "radius": box[0]["radius"], "hitbox": box, "element": el, **({"dmg_level": 3} if down else {})})
                sources[-1]["damage"] = dmg = round(dmg * a.get("damage_factor", 1.0))
                if wave: sources[-1].update(kind="projectile", projectile=f"Wave{judge}", speed=1.0, fields={}, sun={"life": round(t1 - t0, 3), "radius": radius, "interval": 60.0}, fx_bullet=622093); waves[judge] = (radius, t1 - t0)
                events.setdefault(cid, []).append({"type": 2, "start": round(t0, 4), "end": round(t0 + 0.05, 4), "set": [{"offset": 0, "i32": 112}, {"offset": 8, "i32": judge}]} if wave else
                    {"type": 1, "start": round(t0, 4), "end": round(t1, 4), "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge}]})
                print(f"  {a['clip']}: {t0:.2f}-{t1:.2f} s, {dmg} {el}, {'radius %.1f m' % radius if r is None else r}"); judge += 1
            if a.get("spawns"): judge = lotf_spells.add(a, cfg, stats, judge, place, sources, events, cid, meta[cid]["duration"], reuse)
            first = min([h[0] for h in hits] + [x["at"] for x in a.get("spawns", [])] or [meta[cid]["duration"] / 2])
            attacks.append({"name": a["clip"], "clip": a["clip"], "kind": "melee", "hit_time": round(first, 4), "stop_time": round(first, 4), "range": a["range"][1], "range_min": a["range"][0], "interval": a["cooldown"], "max_angle": a.get("angle", 60) / 2 if not a.get("behind") else 100,
                            "invert_angle": bool(a.get("behind")), "prioritized_if_angle": bool(a.get("behind")), "speed_factor_rotation": 0.5, "damage": sources[-1].get("damage", 0) if sources else 0, **{k: a[k] for k in ("follow_ups", "combo_at", "combo_only", "weights") if k in a}})
        aim_shots(key, cfg, model, points, events, reuse)
        for cid, m in meta.items(): events.setdefault(cid, []).insert(0, {"type": 16, "start": 0.0, "end": round(min(0.25, m["duration"] * 0.4), 3)})   # native clip blend
        nr_clips, donor, stage = work / "nr_clips", work / "donor", work / "package"; b.nr("nr-anims", clip_dir, dst, nr_clips); D = sek.CHR_DONOR; bd = sek.BEHAVIOR_DONOR[size]; td = sek.TEMPLATE_DONOR[size]
        for n in {f"{D}.chrbnd", f"{D}.anibnd", f"{D}_div00.anibnd", "c4350.anibnd", f"{bd}.anibnd", f"{td}.anibnd"}: b.nr("extract", f"/chr/{n}.dcx", donor)
        bdir = donor / f"{bd}.anibnd.dcx.unpacked"; tae = donor / f"{td}.anibnd.dcx.unpacked/{td}.tae"; dchr = donor / f"{D}.chrbnd.dcx.unpacked"; danim = donor / f"{D}.anibnd.dcx.unpacked"
        b.nr("clone-chr", D, dst, stage); b.nr("clone-beh", bd, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"): p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]
        model["dummy_follow"] = True   # else every hit point stays at its bind pose (12-26: thrusts and held weapons missed)
        (work / "model.json").write_text(json.dumps(model)); b.nr("unity-model", work / "model.json", src / "textures", donor / f"{D}.chrbnd.dcx", work, dst); b.nr("nr-skeleton", danim / "skeleton.hkx", src / "skeleton.json", dst, work / "skeleton.hkx"); shutil.copy2(src / "skeleton.json", work / "skeleton.json")
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", work, work / "ragdoll_source.json", allow_fail=True).returncode and not b.nr("nr-ragdoll", dchr / f"{D}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx", work / "physics.hkx", allow_fail=True).returncode
        if not ok: b.nr("nr-physics-preview", dchr / f"{D}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["physics"] = "fitted-capsules" if ok else "native-preview"
        b.run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{D}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver"); b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists(): b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200); lock = model["dummy_names"]["Chest"]; (work / "dummy_copies.json").write_text(json.dumps({"copies": {"220": lock, **({"230": lock, "242": lock} if size == "large" else {})}})); b.nr("flver-dummies", chrbnd, work / "dummy_copies.json")
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx"); b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{D}_div00.anibnd.dcx", danim / f"{D}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        (work / "tae_events.json").write_text(json.dumps({"animations": {str(c): {"events": events.get(c, [])} for c in sorted(meta)}}, indent=1)); b.nr("tae-json", danim / f"{D}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json", donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        if native_states:
            dt = bdir / f"{bd}.tae"; dt = dt if dt.exists() else tae; lengths = sek.donor_lengths(b.nr("tae-dump", dt, "NR").stdout); native_states = [s for s in native_states if s["native_animation"] in lengths]
            for s in native_states: dl = lengths[s["native_animation"]]; s["time_scale"] = round(min(4.0, max(0.05, meta[s["animation"]]["duration"] / dl)), 4) if dl > 0 else 1.0; s["event_types"] = [0, 67]
            (work / "native_states.json").write_text(json.dumps({"states": native_states}, indent=2))
            if native_states: b.nr("tae-native-states", anibnd, dt, work / "native_states.json", work / "native_states_report.json")
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode: b.nr("nr-rig-retarget", behbnd, tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        (work / "graph_map.json").write_text(json.dumps({"comment": "build_lotf_enemy.py", "event_slot_prefix": "Event2", "roles": roles, "request_priority": list(dict.fromkeys([loco[k] for k in ("idle", "walk", "run", "death", "hurt")] + sorted(meta)))}, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json"); requests = json.loads((work / "anim_requests.json").read_text())
        for lod in "hl": shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")
        cap = cfg["capsule"]; rows, info = r2.param_rows({**cfg, "hp_scale": 1.0, "turn_speed_deg": 240, "poise": 999}, {"stats": {"baseMaxHealth": hp}, "projectiles": {}}, sources, 1.0)
        lotf_spells.finish(rows, sources)
        for j, (radius, seconds) in waves.items():
            hit = [r for r in rows if r["param"] == "Bullet" and r["id"] % 1000 == j]
            if len(hit) != 1: raise RuntimeError(f"shockwave {j}: {len(hit)} bullet rows")
            hit[0]["set"].update(hitRadius=0.5, hitRadiusMax=round(radius, 2), spreadTime=round(seconds, 3), life=round(seconds, 3))
        for r in rows:
            if r["param"] == "NpcParam" and r["id"] == info["npc"]: r["set"].update(isSkipWeakDamageAnim=1)
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1)); b.nr("param-check", work / "spec.json")
        missing = [c for c in meta if str(c) not in requests]
        if missing: raise RuntimeError(f"clips without a request slot: {missing}")
        head = next(d for d in model["dummies"] if d["name"] == "Head")
        def yaw_curve(cid):   # seconds, degrees since the clip began (its root motion)
            r = json.loads((src / "clips" / f"{cid}.json").read_text())["root_motion"]; s = r["samples"]; n = len(s); step = max(1, round(n / max(2, r["duration"] / 0.066)))
            return [[round(i * r["duration"] / (n - 1), 3), round(math.degrees(s[i][3]), 1)] for i in sorted({*range(0, n, step), n - 1})]
        side = {("left" if m["travel_dir"][0] > 0 else "right"): m["name"] for m in meta.values() if m["name"] in ("WalkL", "WalkR")}   # by where the clip goes: two creatures have them named the other way round
        turns = {("left" if m["yaw_deg"] < 0 else "right"): m["name"] for m in meta.values() if m["name"] in ("TurnL", "TurnR") and abs(m["yaw_deg"]) > 30}
        moves = {"turn_left": turns.get("left", ""), "turn_right": turns.get("right", ""), **side, "back": "WalkB" if "WalkB" in clip else "", "close": round(cap["radius"] + 0.6, 2),
                 "staggers": [[m["name"], *([0.0, 1.0] if m["name"] == "StaggerF" else m["travel_dir"])] for m in meta.values() if re.fullmatch("Stagger[FBLR]", m["name"]) and m["duration"] <= 2.4], "light": 0.0 if cfg["kind"] == "boss" else 0.22,   # which way each one throws the body
                 "yaw": {m["name"]: yaw_curve(c) for c, m in meta.items() if abs(m["yaw_deg"]) > 30 and m["name"] not in ("Death",)}}; print("  moves", {k: v if k != "yaw" else sorted(v) for k, v in moves.items()})
        controller = {"comment": "build_lotf_enemy.py", "mob": key, "clips": {m["name"]: c for c, m in meta.items()}, "speeds": {m["name"]: m["travel_mps"] for m in meta.values() if m["travel_mps"]}, "loco": {"idle": "Idle", "walk": "WalkF", "run": "Run" if "Run" in clip else "WalkF"}, "stagger": "Stunned", "moves": moves,
                      "character": {"health": stats["Health"], "speed": meta[clip["WalkF"]]["travel_mps"], "walkSpeed": meta[clip["WalkF"]]["travel_mps"], "runSpeed": meta[loco["run"]]["travel_mps"], "turnSpeed": 160, "runTurnSpeed": 200, "staggerDamageFactor": round(min(0.3 if cfg["kind"] == "boss" else 0.6, stats["StaggerHealth"] / stats["Health"] * cfg.get("stagger_factor", 3.0)), 4)},
                      "ai": {"viewRange": 50, "viewAngle": 120, "hearRange": 9999, "alertRange": 9999, "enableHuntPlayer": 1, "minAttackInterval": cfg["pause"], "moveMinAngle": 100 if turns else 60, "maxChaseDistance": 200, "fleeIfHurtWhenTargetCantBeReached": 0}, "attacks": attacks,
                      "eye_height": round(head["position"][1], 3), "radius": cap["radius"], "height": cap["height"], "corpse_s": 8}
        boss = {"id": f"lotf.{key}", "display_name": cfg["name"], "source_game": "Lords of the Fallen", "kind": cfg["kind"], "origin": "import", "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True, "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"], "test_arena": {"spawn_distance_m": 12.0}, "source": {"mesh": cfg["mesh"], "game": "Lords of the Fallen (2023, Steam)"}, "controller": {"type": "valheim", "config": "valheim.json"},
                "pipeline": {"tool": "tools/lotf/build_lotf_enemy.py", "size": size, "physics": report["physics"], "critical": "none", "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"]}, "notes": "The game's own model, clips, damage windows and stats. Sounds and abilities from the game, drawn with native effects."}
        anims = [{"id": c, "name": f"LotF {m['name']}", "duration": m["duration"], "loop": m["loop"], "request": requests[str(c)]} for c, m in sorted(meta.items())]
        (work / "definition.json").write_text(json.dumps({"boss": boss, "controller": controller, "animations": anims}, indent=1)); report.update(status="staged", hp=info["hp"], attacks=[a["name"] for a in attacks])
    except Exception as e: report.update(status="failed", error=str(e)); raise
    finally: (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str)); print(work, report["status"], report.get("physics"), report.get("hp"), flush=True)
if __name__ == "__main__":
    for k in sys.argv[1:]: build(k)
