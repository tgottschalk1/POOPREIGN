"""Build (and optionally install) TUNG's Tung Tung Tung Sahur as a native Nightreign character (c6600).

    tools/.venv/Scripts/python.exe tools/tung/build_tung.py [--install] [--extract]

Source: extracted/tung/tung/ (tools/tung/tung_extract.py: BP_TUNG's own mesh, nail bat, textures, the BlendSpace
locomotion at TUNG's two speeds and the player's jumpscare clip). Native side: the verified NrTool steps of the
Valheim / RoR2 imports (donor clone, unity-model FLVER + texbnd, nr-skeleton, fitted ragdoll, nr-anims + pack-anims,
tae-json, nr-rig-retarget, nr-graph-remap, param rows). Tung has no hitbox attack: in TUNG reaching the player runs
the jumpscare, which the DLL controller (type "tung", src/lab/tung_ai.*) plays and resolves.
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
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import ror2_controller  # noqa: E402

SRC = ROOT / "extracted/tung/tung"
CFG = {"key": "tung", "dst": "c6600", "name": "Tung Tung Tung Sahur", "kind": "boss", "size": "human", "folder": "TungTungTungSahur",
       # TUNG has no health for Tung (any hit ends him: the controller swaps in a random boss); enough HP that one
       # Nightreign hit never kills him before the swap
       "hp": pipeline_profile("tung")["hp"], "poise": 999, "spawn_distance_m": 25.0}


def build(install=False, reextract=False):
    if reextract or not (SRC / "model.json").exists():
        subprocess.run([sys.executable, str(ROOT / "tools/tung/tung_extract.py")], check=True)
    dst, size = CFG["dst"], CFG["size"]
    work = ROOT / "extracted/tung/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build("tung", work)
    report = {"model": "tung", "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((SRC / "model.json").read_text())
        meta = {int(k): v for k, v in json.loads((SRC / "clips.json").read_text()).items()}
        game = json.loads((SRC / "gameplay.json").read_text())
        clip = {v["name"]: k for k, v in meta.items()}
        loco = {"idle": clip["Idle"], "walk": clip["Loco Roam"], "run": clip["Loco Chase"], "death": clip["Death"],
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
        (work / "dummy_copies.json").write_text(json.dumps({"copies": {"220": lock}}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
        (work / "tae_events.json").write_text(json.dumps({"animations": {str(c["anim_id"]): {"events": []} for c in manifest}}, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [loco[k] for k in ("idle", "walk", "run", "death")]
        graph = {"comment": "Generated by build_tung.py: native roles -> TUNG clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles, "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        cap = game["capsule"]
        cfg_r2 = {**CFG, "hp_scale": 1.0, "turn_speed_deg": 360.0, "capsule": {"radius": cap["radius"], "height": cap["height"]}}
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": CFG["hp"]}, "projectiles": {}}, [], 1.0)
        for row in rows:
            if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                row["set"].update(isSkipWeakDamageAnim=1)
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")
        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing}")

        head = next(d for d in model["dummies"] if d["name"] == "Head")
        controller = {"comment": "Generated by build_tung.py; BP_TUNG / AIC_TUNG / BT_RandomRoam / BP_Player.jumpscare / WB_DEAD values "
                                 "(TUNG_IMPORT_PROGRESS.md).",
                      "clips": {m["name"]: cid for cid, m in meta.items()}, "durations": {m["name"]: m["duration"] for m in meta.values()},
                      "speeds": game["speeds"], "eye_height": round(head["position"][1], 3),
                      "radius": cap["radius"], "height": cap["height"], **json.loads((ROOT / "tools/tung/tung_rules.json").read_text())}
        animations = [{"id": cid, "name": f"TUNG {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1)} for cid, m in sorted(meta.items())]
        boss = {"id": "tung.tung_tung_tung_sahur", "display_name": CFG["name"], "source_game": "TUNG", "kind": CFG["kind"], "origin": "import",
                "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": "", "test_arena": {"spawn_distance_m": CFG["spawn_distance_m"]},
                "source": {"blueprint": "/Game/SYSTEM/TUNG/BP_TUNG", "version": "TUNG (UE 5.8.3-58210709)"},
                "controller": {"type": "tung", "config": "tung.json"},
                "pipeline": {"tool": "tools/tung/build_tung.py", "size": size, "physics": report.get("physics"), "critical": "none",
                             "hp": info["hp"], "poise": info["poise"], "attacks": []},
                "notes": "TUNG's Tung Tung Tung Sahur: the game's own mesh, nail bat, textures, BlendSpace locomotion and jumpscare clip; "
                         "BP_TUNG perception / BT_RandomRoam / jumpscare / WB_DEAD port (DLL). Gameplay testing by user pending."}
        report.update(status="staged", hp=info["hp"], requestable=len(requests))
        if install:
            import tung_assets
            controller["sounds"] = tung_assets.build_audio()
            controller["death_screen_spec"] = tung_assets.build_death_screen()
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
    backup = ROOT / "backups/tung" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/TUNG" / CFG["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "tung.json").write_text(json.dumps(controller, indent=1) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "TUNG", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": "BP_TUNG",
              "identity_review": "reviewed", "evidence": [f"Built by build_tung.py ({work.name})"], "notes": boss["notes"]}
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
