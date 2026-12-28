"""Build (and optionally install) Granny (DVloper's Granny) as a native Nightreign boss (c6610).

    tools/.venv/Scripts/python.exe tools/granny/build_granny.py [--install] [--extract]

Source: extracted/granny/granny/ (tools/granny/gr_extract.py: GrannyTest6's own rig, mesh, bat, textures and legacy
clips at Granny's Normal speeds). Native side: the verified NrTool steps of the Valheim / TUNG imports. Her swing:
Granny catches the player within attackDistance (3.5 units = 2.57 m here) when the "Hit" clip strikes; a TAE attack
window at the bat's fastest frame with an AtkParam sphere covering that reach in front of her. The owner's rules:
46,134 HP (one Consort Radahn phase), a heavy but not instantly lethal hit; the DLL controller (type "granny",
src/lab/granny_ai.*) runs her EnemyAIGranny port and plays her jumpscare when the hit kills.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from scaling.profile import pipeline_profile
sys.path.insert(0, str(ROOT / "tools/ror2"))
sys.path.insert(0, str(ROOT / "tools/convert"))
sys.path.insert(0, str(ROOT / "tools/granny"))
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import ror2_controller  # noqa: E402

SRC = ROOT / "extracted/granny/granny"
RULES = json.loads((ROOT / "tools/granny/granny_rules.json").read_text())
CFG = {"key": "granny", "dst": "c6610", "name": "Granny", "kind": "boss", "size": "large", "folder": "Granny",
       "hp": pipeline_profile("granny")["hp"], "poise": 999, "spawn_distance_m": 20.0,
       # owner: "a LOT of damage but not an instant kill" - most of a mid-level Nightreign player's health
       "damage": pipeline_profile("granny")["attack"]}


def build(install=False, reextract=False):
    if reextract or not (SRC / "model.json").exists():
        subprocess.run([sys.executable, str(ROOT / "tools/granny/gr_extract.py")], check=True)
    dst, size = CFG["dst"], CFG["size"]
    work = ROOT / "extracted/granny/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build("granny", work)
    report = {"model": "granny", "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((SRC / "model.json").read_text())
        meta = {int(k): v for k, v in json.loads((SRC / "clips.json").read_text()).items()}
        game = json.loads((SRC / "gameplay.json").read_text())
        clip = {v["name"]: k for k, v in meta.items()}
        loco = {"idle": clip["Idle"], "walk": clip["Loco Patrol"], "run": clip["Loco Chase"], "death": clip["Death"],
                "hurt": clip["Idle"], "stun": clip["Idle"], "spawn": None}
        graph_roles, _ = r2.roles(loco, size, "none")

        clip_dir = work / "clips"
        shutil.copytree(SRC / "clips", clip_dir)
        for cid, m in meta.items():
            if m.get("travel_mps", 0) > 0:
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                d = m.get("travel_dir", [0.0, -1.0])
                ror2_controller.set_root_motion(c, d[0] * float(m["travel_mps"]), d[1] * float(m["travel_mps"]))
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))

        # her catch: a sphere covering attackDistance in front of her chest at the strike (Master-bound dummy)
        reach = float(RULES["attack_distance_m"])
        radius = round(reach / 2 + .3, 3)
        model["dummies"].append({"id": 110, "name": "Attack110", "bone": 0, "position": [0.0, 1.6, -reach / 2],
                                 "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        model["dummy_names"]["Attack110"] = 110
        t_hit = float(game["hit_time"])
        events = {clip["Hit"]: [{"type": 1, "start": round(t_hit, 4), "end": round(t_hit + .1, 4),
                                 "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": 10}]}]}
        sources = [{"judge": 10, "kind": "melee", "state": "Granny Hit", "damage": CFG["damage"], "dummy": 110, "knockback": 1.5,
                    "radius": radius, "hitbox": [{"radius": radius, "dummies": [110, 110]}], "element": "physical"}]

        nr_clips = work / "nr_clips"
        b.nr("nr-anims", clip_dir, dst, nr_clips)
        donor = work / "donor"
        for name in (f"{sek.CHR_DONOR}.chrbnd", f"{sek.CHR_DONOR}.anibnd", f"{sek.CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = sek.BEHAVIOR_DONOR[size]
        b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{sek.TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{sek.TEMPLATE_DONOR[size]}.tae"
        dchr = donor / f"{sek.CHR_DONOR}.chrbnd.dcx.unpacked"
        danim = donor / f"{sek.CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", sek.CHR_DONOR, dst, stage)
        b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]
        (work / "model.json").write_text(json.dumps(model))
        b.nr("unity-model", work / "model.json", SRC / "textures", donor / f"{sek.CHR_DONOR}.chrbnd.dcx", work, dst)
        b.nr("nr-skeleton", danim / "skeleton.hkx", SRC / "skeleton.json", dst, work / "skeleton.hkx")
        physics = "fitted-capsules"
        shutil.copy2(SRC / "skeleton.json", work / "skeleton.json")
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", work, work / "ragdoll_source.json", allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{sek.CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx",
                             work / "physics.hkx", allow_fail=True).returncode
        if not ok:
            physics = "native-preview"
            b.nr("nr-physics-preview", dchr / f"{sek.CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["physics"] = physics
        b.run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{sek.CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        lock = model["dummy_names"].get("Chest") or 100
        (work / "dummy_copies.json").write_text(json.dumps({"copies": {"220": lock, "230": lock, "242": lock}}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
        (work / "tae_events.json").write_text(json.dumps({"animations": {str(c["anim_id"]): {"events": events.get(c["anim_id"], [])}
                                                                         for c in manifest}}, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [loco[k] for k in ("idle", "walk", "run", "death")]
        graph = {"comment": "Generated by build_granny.py: native roles -> Granny clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles, "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # NavMeshAgent radius / height in Granny units x the world scale
        k = float(RULES["world_scale"])
        cap = game["capsule"]
        cfg_r2 = {**CFG, "hp_scale": 1.0, "turn_speed_deg": float(game["agent"].get("m_AngularSpeed") or 300),
                  "capsule": {"radius": round(cap["radius"] * k, 3), "height": round(cap["height"] * k, 3)}}
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": CFG["hp"]}, "projectiles": {}}, sources, 1.0)
        for row in rows:
            if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                row["set"].update(isSkipWeakDamageAnim=1)
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")
        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing}")

        eye = next((d for d in model["dummies"] if d["name"] == "Eye"), None) or next(d for d in model["dummies"] if d["name"] == "Head")
        controller = {"comment": "Generated by build_granny.py; EnemyAIGranny / GrannySounds / FadeHuntMusic / playerCaught values "
                                 "(GRANNY_IMPORT_PROGRESS.md).",
                      "clips": {m["name"]: cid for cid, m in meta.items()}, "durations": {m["name"]: m["duration"] for m in meta.values()},
                      "eye": eye["position"], "hit_time": t_hit, "radius": cfg_r2["capsule"]["radius"], "height": cfg_r2["capsule"]["height"],
                      **RULES}
        animations = [{"id": cid, "name": f"Granny {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1)} for cid, m in sorted(meta.items())]
        boss = {"id": "granny.granny", "display_name": CFG["name"], "source_game": "Granny", "kind": CFG["kind"], "origin": "import",
                "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": CFG["name"], "test_arena": {"spawn_distance_m": CFG["spawn_distance_m"]},
                "source": {"prefab": "GrannyParent (level3)", "version": "Granny (Unity 6000.0.58f2, IL2CPP)"},
                "controller": {"type": "granny", "config": "granny.json"},
                "pipeline": {"tool": "tools/granny/build_granny.py", "size": size, "physics": report.get("physics"), "critical": "none",
                             "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"]},
                "notes": "Granny: the game's own mesh, bat, textures and legacy clips; EnemyAIGranny port (patrol / sight / chase / swing), "
                         "her voice lines, hunt and background music, her jumpscare on a killing hit (DLL). Gameplay testing by user pending."}
        report.update(status="staged", hp=info["hp"], requestable=len(requests))
        if install:
            import gr_audio
            controller["sounds"] = gr_audio.build()
            install_package(stage, work, boss, controller, animations)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str))
        print(work, report["status"], flush=True)
    return work


def install_package(stage, work, boss, controller, animations):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    dst = CFG["dst"]
    backup = ROOT / "backups/granny" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/Granny" / CFG["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "granny.json").write_text(json.dumps(controller, indent=1) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "Granny", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": "GrannyParent",
              "identity_review": "reviewed", "evidence": [f"Built by build_granny.py ({work.name})"], "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == boss["id"]), None)
    if entry:
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", action="store_true")
    p.add_argument("--extract", action="store_true")
    a = p.parse_args()
    build(a.install, a.extract)
