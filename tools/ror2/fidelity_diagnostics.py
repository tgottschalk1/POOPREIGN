"""Read-only RoR2 fidelity inventory. Never builds/installs assets or launches games.

Default: inspect installed build receipts, their exact FX jobs, and cached source
animation metadata. --source also reads the owner's current character bundles,
without loading the multi-gigabyte Addressables catalog cache. Reports are local
metadata under extracted/; source game files and the installed mod are read only.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extracted/ror2"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def values(v):
    if not v:
        return [0]
    if "c" in v:
        return [v["c"]]
    if "r" in v:
        return v["r"]
    return [x * v.get("s", 1) for key in v.get("k", v.get("kk", [])) for x in key[1:]] or [0]


def nonzero(v):
    return any(abs(x) > .0001 for x in values(v))


def nodes(node, parent=""):
    if not node.get("active", True):
        return
    path = (parent + "/" if parent else "") + node["name"]
    yield path, node
    for child in node.get("children", []):
        yield from nodes(child, path)


def features(node):
    out = set()
    for kind in ("particles", "mesh", "line", "trail"):
        part = node.get(kind)
        if not part:
            continue
        mat = part.get("material") or {}
        if mat.get("skip"):
            out.add("material_skipped:" + mat["skip"])
            continue
        if mat.get("remap"):
            out.add("cloud_remap_static_bake")
        if mat.get("src_size") and max(mat["src_size"]) > max(mat.get("size", [0])) and not mat.get("mesh_shape"):
            out.add("texture_downscaled")
        if kind == "mesh" or kind == "particles" and part.get("render", {}).get("mode") == "mesh":
            out.add("mesh_flattened_to_sprite")
            if mat.get("mesh_shape") in ("sphere", "chunk"):
                out.add("mesh_" + mat["mesh_shape"] + "_silhouette")
        if kind == "line":
            out.add("line_untextured_straight_quad")
            if len(part.get("points", [])) > 2:
                out.add("line_interior_points_ignored")
    p = node.get("particles")
    if not p or (p.get("material") or {}).get("skip") or p.get("render", {}).get("mode") == "none":
        return sorted(out)
    if p.get("noise") and nonzero(p["noise"]["strength"]):
        out.add("noise_random_turns")
    if p.get("trail"):
        out.add("particle_trail_streak_or_omitted")
    if p.get("prewarm"):
        out.add("prewarm_ignored")
    if abs(p.get("speed_scale", 1) - 1) > .0001:
        out.add("simulation_speed_only_partially_applied")
    if nonzero(p.get("rate_distance")):
        out.add("distance_emission_ignored")
    if p.get("force") and any(nonzero(v) for v in p["force"]["xyz"]):
        out.add("force_over_lifetime_ignored")
    if p.get("velocity"):
        v = p["velocity"]
        if any(nonzero(x) for x in v.get("orbital") or []):
            out.add("orbital_velocity_ignored")
        if nonzero(v.get("radial")):
            out.add("radial_velocity_ignored")
        if v.get("speed_mod") and values(v["speed_mod"]) != [1]:
            out.add("velocity_speed_modifier_ignored")
        if any(nonzero(x) for x in v["xyz"]):
            out.add("velocity_xyz_reduced_to_axis_or_gravity")
    if p.get("limit") and nonzero(p["limit"].get("drag")):
        out.add("drag_ignored")
    sh = p.get("shape", {})
    if sh.get("type") == "mesh":
        out.add("mesh_emitter_becomes_box")
    if sh.get("type") == "hemisphere":
        out.add("hemisphere_emitter_becomes_full_sphere")
    if sh.get("type") == "donut":
        out.add("donut_emitter_becomes_flat_cylinder")
    if abs(sh.get("arc", 360) - 360) > .01:
        out.add("shape_arc_ignored")
    if p.get("sheet"):
        sheet = p["sheet"]
        if nonzero(sheet.get("start")) or sheet.get("random_row") or sheet.get("row"):
            out.add("flipbook_start_or_row_ignored")
    for field in ("rate", "speed", "lifetime", "rotation", "spin"):
        if any(k in p.get(field, {}) for k in ("k", "kk")):
            out.add(field + "_curve_reduced_to_mean")
    if any(b.get("probability", 1) < 1 or b["count"][0] != b["count"][1] for b in p.get("bursts", [])):
        out.add("burst_randomness_becomes_expected_count")
    return sorted(out)


def raw_source(key, cfg, used_nodes):
    import ror2_unity as u
    env = u.load(*cfg["bundles"])
    lookup = defaultdict(list)
    for effect, path, node in used_nodes:
        if node.get("particles"):
            lookup[node["name"]].append((effect, path, node))
    report = dict(bundles=[dict(path=str(p), sha256=digest(p)) for p in u.bundles(*cfg["bundles"])],
                  particle_matches=[], controllers=[], animation_property_bindings=[], matched_source_clip_rates={}, body_materials=[])
    for reader in u.objects(env, "ParticleSystem"):
        t = reader.read_typetree()
        go = reader.read().m_GameObject.read()
        parts, seen, cursor = [], set(), go
        while cursor and cursor.object_reader.path_id not in seen:
            seen.add(cursor.object_reader.path_id)
            parts.append(cursor.m_Name)
            father = u.transform(cursor).m_Father
            cursor = father.read().m_GameObject.read() if father.m_PathID else None
        full = "/".join(reversed(parts))
        matches = [(e, p, n) for e, p, n in lookup.get(go.m_Name, []) if full == p or full.endswith("/" + p)]
        if not matches:
            continue
        im = t["InitialModule"]
        modules = [k for k, v in t.items() if isinstance(v, dict) and v.get("enabled") and k in (
            "InheritVelocityModule", "LifetimeByEmitterSpeedModule", "ExternalForcesModule", "SizeBySpeedModule",
            "RotationBySpeedModule", "ColorBySpeedModule", "CollisionModule", "TriggerModule", "SubModule", "LightsModule", "CustomDataModule")]
        for effect, path, node in matches:
            material = node["particles"].get("material") or {}
            report["particle_matches"].append(dict(effect=effect, node=path,
                asset=str(reader.assets_file.name) + ":" + str(reader.path_id),
                source_simulation_space=t.get("moveWithTransform"),
                converter_queried_field_exists=("simulationSpace" in t or "simulationSpace" in im),
                exported_space=node["particles"]["space"], omitted_enabled_modules=modules,
                renderable_ir=bool(material.get("tex") and not material.get("skip") and node["particles"]["render"]["mode"] != "none"),
                size3D=bool(im.get("size3D")), rotation3D=bool(im.get("rotation3D")),
                scaling_mode=t.get("scalingMode"), play_on_awake=t.get("playOnAwake")))
    for reader in u.objects(env, "AnimatorController"):
        t = reader.read_typetree()
        # Bundles can include related characters; keep the raw controller name so
        # unrelated controller observations cannot be mistaken for this actor.
        c = t["m_Controller"]
        masks, transitions, multi = 0, 0, 0
        for layer in c["m_LayerArray"]:
            layer = layer.get("data", layer)
            mask = layer.get("m_SkeletonMask", {}).get("data", {})
            masks += bool(mask.get("m_Data"))
        for sm in c["m_StateMachineArray"]:
            sm = sm.get("data", sm)
            transitions += len(sm.get("m_AnyStateTransitionConstantArray", []))
            for st in sm["m_StateConstantArray"]:
                st = st.get("data", st)
                transitions += len(st.get("m_TransitionConstantArray", []))
                for tree in st.get("m_BlendTreeConstantArray", []):
                    tree = tree.get("data", tree)
                    multi += len(tree.get("m_NodeArray", [])) > 1
        report["controllers"].append(dict(name=t["m_Name"], layers=len(c["m_LayerArray"]),
            transitions=transitions, skeleton_masks=masks, multi_node_blend_trees=multi))
    cached_names={c["name"] for c in read(EXT / key / "clips.json").values()}
    rates=Counter()
    for reader in u.objects(env, "AnimationClip"):
        t = reader.read_typetree()
        if t["m_Name"] in cached_names:
            rates[t["m_SampleRate"]]+=1
        unknown = Counter(b["typeID"] for b in t["m_ClipBindingConstant"]["genericBindings"] if b["typeID"] not in (4, 95))
        if unknown:
            report["animation_property_bindings"].append(dict(name=t["m_Name"], unhandled_types=dict(unknown)))
    report["matched_source_clip_rates"]=dict(rates)
    exported_materials={m["name"]:m for m in read(EXT / key / "model.json")["materials"]}
    for reader in u.objects(env,"Material"):
        if reader.peek_name() not in exported_materials:
            continue
        t=reader.read_typetree(); props=t["m_SavedProperties"]
        floats=dict(props["m_Floats"])
        report["body_materials"].append(dict(name=t["m_Name"],
            source_features={k:v for k,v in floats.items() if k.startswith(("_Flow","_Fresnel","_FEON","_Rim","_Magma","_Print","_EmPower"))},
            populated_source_textures=[k for k,v in props["m_TexEnvs"] if v["m_Texture"].get("m_PathID")],
            exported=exported_materials[t["m_Name"]]))
    return report


def provenance(output):
    import ror2_unity as u
    files={"steam":u.MANAGED/"RoR2.dll",
           "reflab":Path(os.environ.get("REFLAB_ROOT",r"C:\GameMashups\RoR2RefLab"))/"game/Risk of Rain 2_Data/Managed/RoR2.dll"}
    report={k:dict(path=str(p),exists=p.exists(),sha256=digest(p) if p.exists() else None) for k,p in files.items()}
    catalog=u.AA.parent/"catalog.json"
    stamp=EXT/"catalog_index.stamp"
    report["fx_catalog_stamp_matches_source"]=stamp.exists() and catalog.exists() and stamp.read_text().strip()==f"{catalog.stat().st_size}:{int(catalog.stat().st_mtime)}"
    scanner=ROOT/"tools/ror2/Ror2Scan/bin/out/Ror2Scan.exe"
    cached={t["name"]:t for t in read(EXT/"il_entitystates.json")["types"]}
    scans={}
    for key,p in files.items():
        if not p.exists() or not scanner.exists():
            continue
        target=output.parent/(key+"_entitystates.json")
        target.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run([str(scanner),str(p),str(target)],capture_output=True,text=True,check=True)
        scans[key]={t["name"]:t for t in read(target)["types"]}
        common=cached.keys()&scans[key].keys()
        report[key].update(scan_types=len(scans[key]),cached_common_types=len(common),
            cached_changed_types=sorted(n for n in common if cached[n]!=scans[key][n]),
            new_types=sorted(scans[key].keys()-cached.keys()),missing_types=sorted(cached.keys()-scans[key].keys()))
    return report


def scale_probe():
    import numpy as np
    from ror2_extract import Rig
    from hk_spline_encode import encode_clip
    from hk_spline import decode_clip
    rig = Rig.__new__(Rig)
    rig.bones = ["Master", "Bone"]
    rig.parent_path = {"Bone": ""}
    worlds = [np.eye(4), np.diag([2., .5, 1., 1.])]
    local, _ = rig.nr_locals(worlds)
    frames = [[((0., 0., 0.), (0., 0., 0., 1.), scale)] for scale in [(1., 1., 1.), (2., .5, 1.), (1., 1., 1.)]]
    encoded = encode_clip(frames, 30, 1, "audit")
    decoded = decode_clip(encoded, 1)[0][2]
    return dict(source_scale=[2., .5, 1.], exported_scale=list(local[1][2]),
                encoder_roundtrip_scale=list(decoded), loss_stage="Rig.nr_locals, before Havok encoding")


def audit(with_source, output):
    roster = read(ROOT / "data/ror2_roster.json")["models"]
    report = dict(scope="22 active roster keys; unique effect/node observations from latest installed FX jobs, inactive subtrees excluded",
                  with_current_source_bundles=with_source, scale_probe=scale_probe(), characters={})
    if with_source:
        report["source_provenance"]=provenance(output)
    totals = Counter()
    for key, cfg in roster.items():
        if cfg.get("shelved"):
            continue
        builds = [p for p in sorted((EXT / "build").glob(cfg["dst"] + "-*"))
                  if (p / "build_report.json").exists() and read(p / "build_report.json").get("status") == "installed"]
        if not builds:
            report["characters"][key] = dict(error="No installed build receipt")
            continue
        build = builds[-1]
        folder = ROOT / "bosses/RiskOfRain2" / cfg["folder"]
        jobs = read(build / "fx/jobs.json")["jobs"]
        effects = {j["source"]: j["ir"] for j in jobs if "ir" in j}
        used = [(name, path, node) for name, fx in sorted(effects.items()) for root in fx["nodes"] for path, node in nodes(root)]
        persistent_sources={j["source"] for j in jobs if j.get("persistent")}
        persistent_drops=[]
        for name,path,node in used:
            p=node.get("particles")
            if not p:
                continue
            m=p.get("material") or {}
            if name in persistent_sources and not p.get("loop") and m.get("tex") and not m.get("skip") and p["render"]["mode"]!="none":
                persistent_drops.append(dict(effect=name,node=path))
        findings = [dict(effect=e, node=p, features=f) for e, p, n in used if (f := features(n))]
        counts = Counter(f for row in findings for f in row["features"])
        totals.update(counts)
        clips = read(EXT / key / "clips.json")
        scaled = [dict(clip=int(i), name=c["name"], scale_deviation=c["scale_dev"])
                  for i, c in clips.items() if c.get("scale_dev", 0) > .01]
        controller = read(EXT / key / "controller.json")
        config, vfx = read(folder / "ror2.json"), read(folder / "vfx.json")
        attachments = {e.get("dummy") for skill in config["skills"].values() for s in skill["steps"] for e in s.get("vfx", [])}
        attachments.update(e.get("dummy") for e in vfx.get("persistent", []))
        reoriented = []
        model = read(EXT / key / "model.json")
        for d in model["dummies"]:
            if not 100 <= d["id"] < 300:
                continue
            length = math.sqrt(sum(x * x for x in d["forward"]))
            angle = math.degrees(math.acos(max(-1, min(1, -d["forward"][2] / length)))) if length > 1e-9 else 0
            if angle > 5:
                reoriented.append(dict(id=d["id"], name=d["name"], angle_deg=round(angle, 3),
                    referenced_by_effect=d["id"] in attachments, source_forward=d["forward"]))
        checks = []
        for file in sorted((build / "package/chr").glob(cfg["dst"] + "*")):
            target = ROOT / "mod/chr" / file.name
            checks.append(dict(path=target.relative_to(ROOT).as_posix(), matches=target.exists() and digest(file) == digest(target)))
        file = build / "package/sfx" / ("sfxbnd_" + cfg["dst"] + ".ffxbnd.dcx")
        target = ROOT / "mod/sfx" / file.name
        checks.append(dict(path=target.relative_to(ROOT).as_posix(), matches=file.exists() and target.exists() and digest(file) == digest(target)))
        for name in ("ror2.json", "animations.json", "vfx.json"):
            checks.append(dict(path=(folder / name).relative_to(ROOT).as_posix(),
                               matches=read(build / name) == read(folder / name)))
        row = dict(build=build.relative_to(ROOT).as_posix(), used_effects=len(effects), feature_counts=dict(counts),
                   findings=findings, source_clip_count=len(clips), scale_loss_clips=scaled,
                   source_layers=[dict(name=l["name"], additive=l.get("additive"), states=len(l["states"])) for l in controller["layers"]],
                   reoriented_dummies=reoriented, installed_file_checks=checks,
                   persistent_nonloop_drops=persistent_drops,
                   remaining_overlay_events=sum(not e.get("native", False) for s in config["skills"].values() for st in s["steps"] for e in st.get("vfx", [])),
                   remaining_overlay_residents=sum(not e.get("native", False) for e in vfx.get("persistent", [])),
                   resident_count=read(build / "fx_report.json").get("residents", 0))
        if with_source:
            row["current_source"] = raw_source(key, cfg, used)
            import ror2_states
            gameplay=read(EXT/key/"gameplay.json")
            roots={d["state"] for skill in gameplay["skills"] for d in skill.get("defs",[]) if d.get("state")}
            roots.update(a["state"] for a in cfg.get("extra_attacks",[]) if a.get("state"))
            skill_types=set()
            for state in roots:
                skill_types.update(s["state"] for s in ror2_states.analyze(state,gameplay["configs"],depth=10)["steps"])
            row["current_source"]["changed_skill_chain_state_types"]=sorted(skill_types&set(report["source_provenance"]["steam"].get("cached_changed_types",[])))
        report["characters"][key] = row
        print(f"{key}: {len(effects)} effects, {len(scaled)} scale-loss clips, {len(reoriented)} reoriented dummies, {sum(not c['matches'] for c in checks)} install mismatches", flush=True)
    report["feature_totals"] = dict(totals)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print("Wrote", output, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="store_true", help="also inspect current source character bundles without launching either game")
    parser.add_argument("--out", type=Path, default=EXT / "fidelity_audit_20261104/inventory.json")
    args = parser.parse_args()
    audit(args.source, args.out.resolve())
