"""Build (and optionally install) one Minecraft mob from data/minecraft_roster.json as a native Nightreign enemy.

    tools/.venv/Scripts/python.exe tools/minecraft/build_minecraft_enemy.py <key> [--install] [--extract]

Source: extracted/minecraft/<key>/ (tools/minecraft/mc_extract.py: the game's own model, texture and setupAnim
clips). Native side: the same verified NrTool steps as the RoR2 imports (tools/ror2/build_ror2_enemy.py: donor
clone, unity-model FLVER + texbnd, nr-skeleton, fitted ragdoll capsules, nr-anims + pack-anims, tae-json attack
windows, nr-rig-retarget, nr-graph-remap, param rows). The DLL drives the body with a port of the mob's Minecraft
goals (controller type "minecraft", src/lab/mc_ai.*), configured by bosses/Minecraft/<Folder>/minecraft.json.

Scale (reviewed 2026-10-17, MINECRAFT_IMPORT_PROGRESS.md): 1 block = 1 m (Minecraft and Nightreign players are both
1.8 m), HP x25 (an iron sword kills a zombie in 4 hits, as a Nightreign player's ~150 per hit does with 500 HP),
damage x50 (zombie 3 on Normal -> 150 = 15 % of a 1000 HP player, as 3 of 20 in Minecraft).
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import build_sekiro_enemy as sek  # noqa: E402
import build_ror2_enemy as r2  # noqa: E402
import ror2_controller  # noqa: E402
import mc_audio  # noqa: E402
from mc_env import OUT, ROOT  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaling.profile import pipeline_profile
HP_SCALE = pipeline_profile("minecraft")["hp"]
DAMAGE_SCALE = pipeline_profile("minecraft")["attack"]
TICK = 20.0


def roster():
    return json.loads((ROOT / "data/minecraft_roster.json").read_text())["mobs"]


def mob_data(cfg):
    """Gameplay numbers per mob (Minecraft 26.3 entity attributes and goal constants; measured values from the
    reference lab replace the provisional ones as they are captured)."""
    return cfg["gameplay"]


def build(key, install=False, reextract=False):
    cfg = roster()[key]
    dst, size = cfg["dst"], cfg["size"]
    src = OUT / key
    if reextract or not (src / "model.json").exists():
        subprocess.run([sys.executable, str(ROOT / "tools/minecraft/mc_extract.py"), key], check=True)
    work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build(key, work)
    report = {"model": key, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((src / "model.json").read_text())
        meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}
        game = mob_data(cfg)
        clip = {v["name"]: k for k, v in meta.items()}
        names = {"idle": "Idle", "walk": "Walk", "death": "Death", "hurt": "Hurt", **cfg.get("loco", {})}  # flyers name their own
        run = clip.get(names.get("run", "")) or clip.get("Chase") or clip.get("ChaseAim") or clip[names["walk"]]
        loco = {"idle": clip[names["idle"]], "walk": clip[names["walk"]], "run": run, "death": clip[names["death"]],
                "hurt": clip[names["hurt"]], "stun": clip[names["hurt"]], "spawn": None}
        graph_roles, native_states = r2.roles(loco, size, "none")

        # clips: root motion on the travelling cycles (forward -Z at the measured / provisional Minecraft speed)
        clip_dir = work / "clips"
        shutil.copytree(src / "clips", clip_dir)
        for cid, m in meta.items():
            if m.get("travel_mps", 0) > 0:
                c = json.loads((clip_dir / f"{cid}.json").read_text())
                d = m.get("travel_dir", [0.0, -1.0])  # model space: forward -Z, left +X
                ror2_controller.set_root_motion(c, d[0] * float(m["travel_mps"]), d[1] * float(m["travel_mps"]))
                (clip_dir / f"{cid}.json").write_text(json.dumps(c))

        # Attacks (roster "attacks"): a TAE attack window on each listed clip, an AtkParam sphere at a dummy
        # `forward` metres in front of the chest. Melee: Minecraft hurts the target on the tick the swing starts
        # (MeleeAttackGoal: swing + doHurtTarget). Blast: one distance tier of an explosion (the controller picks the
        # tier from the target's distance at detonation, Minecraft damage falls off with distance). Impact: a
        # projectile the DLL flies (lab::mc_fx); the impact host (roster "impact", mc_impact_host.py) delivers its hit.
        # Native bullets are not used: a DLL-driven NPC's bullet leaves along a launch direction the controller
        # cannot steer and never takes a homing target (2026-10-18, MINECRAFT_IMPORT_PROGRESS.md).
        events, sources = {}, []
        chest = next(d for d in model["dummies"] if d["name"] == "Chest")
        next_dummy = 110
        for atk in cfg.get("attacks", []):
            if atk.get("kind") == "impact":
                continue
            forward = float(atk.get("forward", 0.0))
            dummy = chest["id"]
            if forward:
                dummy = next_dummy
                next_dummy += 1
                model["dummies"].append({"id": dummy, "name": f"Attack{dummy}", "bone": chest["bone"],
                                         "position": [chest["position"][0], chest["position"][1], round(chest["position"][2] - forward, 4)],
                                         "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
                model["dummy_names"][f"Attack{dummy}"] = dummy
            for name in atk["clips"]:
                events.setdefault(clip[name], []).append({"type": 1, "start": atk.get("start", 0.0), "end": atk.get("end", 0.1),
                                                          "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": atk["judge"]}]})
            sources.append({"judge": atk["judge"], "kind": atk.get("kind", "melee"), "state": f"Minecraft {cfg['name']} {atk['name']}",
                            "damage": round(atk["damage_nr"]) if "damage_nr" in atk else round(atk["damage"] * DAMAGE_SCALE), "dummy": dummy,
                            "knockback": atk.get("knockback", 0.8),
                            "radius": atk.get("radius", 0.5), "hitbox": [{"radius": atk.get("radius", 0.5), "dummies": [dummy, -1]}],
                            "element": atk.get("element", "physical"),  # damage_nr / element: Valheim strikes on the shared host
                            **({"dmg_level": atk["dmg_level"]} if "dmg_level" in atk else {})})  # RoR2 strikes keep their AtkParam level

        nr_clips = work / "nr_clips"
        b.nr("nr-anims", clip_dir, dst, nr_clips)
        donor = work / "donor"
        for name in (f"{sek.CHR_DONOR}.chrbnd", f"{sek.CHR_DONOR}.anibnd", f"{sek.CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = sek.BEHAVIOR_DONOR[size]
        if bdonor not in (sek.CHR_DONOR, "c4350"):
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
        b.nr("unity-model", work / "model.json", src / "textures", donor / f"{sek.CHR_DONOR}.chrbnd.dcx", work, dst)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "skeleton.json", dst, work / "skeleton.hkx")
        physics = "fitted-capsules"
        shutil.copy2(src / "skeleton.json", work / "skeleton.json")
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", work, work / "ragdoll_source.json", allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{sek.CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx", work / "physics.hkx", allow_fail=True).returncode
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
        copies = {"220": lock, **({"230": lock, "242": lock} if size == "large" else {})}
        (work / "dummy_copies.json").write_text(json.dumps({"copies": copies}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
        tae_events = {"animations": {str(c["anim_id"]): {"events": events.get(c["anim_id"], [])} for c in manifest}}
        (work / "tae_events.json").write_text(json.dumps(tae_events, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        if native_states:
            donor_tae = bdir / f"{bdonor}.tae"
            if not donor_tae.exists():
                donor_tae = template_tae
            lengths = sek.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
            for s in native_states:
                dl = lengths.get(s["native_animation"], 0)
                s["time_scale"] = round(min(4.0, max(0.05, meta[s["animation"]]["duration"] / dl)), 4) if dl > 0 else 1.0
                s["event_types"] = [0, 67]
            native_states = [s for s in native_states if s["native_animation"] in lengths]
            (work / "native_states.json").write_text(json.dumps({"states": native_states}, indent=2))
            if native_states:
                b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [v for v in (loco["idle"], loco["walk"], loco["run"], loco["death"], loco["hurt"]) if v is not None]
        graph = {"comment": "Generated by build_minecraft_enemy.py: native roles -> Minecraft clips; controller clips in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 "request_priority": list(dict.fromkeys(essential + sorted(meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        cfg_r2 = {**cfg, "hp_scale": 1.0, "turn_speed_deg": game.get("turn_deg_s", 360),
                  "capsule": {"radius": game.get("capsule_width", game["width"]) / 2, "height": game.get("capsule_height", game["height"])}}
        hp = round(game["health"] * HP_SCALE)
        rows, info = r2.param_rows(cfg_r2, {"stats": {"baseMaxHealth": hp}, "projectiles": {}}, sources, 1.0)
        if game.get("chr_hit_width"):  # owner 2026-12-13: the player clips into big mobs a little (chr-vs-chr capsule only)
            for row in rows:
                if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                    row["set"]["chrHitRadius"] = round(game["chr_hit_width"] / 2, 3)
        if cfg.get("host"):  # the impact host: never collides, never hit, never locked on (as the HK projectile hosts)
            for row in rows:
                if row["param"] == "NpcParam" and row["id"] == info["npc"]:
                    row["set"].update(hp=999999, isNoDamageMotion=1, chrHitRadius=0.001, chrHitHeight=0.001, hitRadius=0.001,
                                      hitHeight=0.001, lockDist=0, weight=0, turnVellocity=0, **{f"lockGazePoint{i}": -1 for i in range(8)})
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")

        missing = [cid for cid in meta if str(cid) not in requests]
        if missing:
            raise RuntimeError(f"clips without a graph request slot: {missing}")
        controller = {"comment": "Generated by build_minecraft_enemy.py; Minecraft 26.3 goal constants (data/minecraft_roster.json).",
                      "mob": key, "clips": {m["name"]: cid for cid, m in meta.items()},
                      "speeds": {m["name"]: m["travel_mps"] for cid, m in meta.items() if m.get("travel_mps")},
                      **{k: v for k, v in game.items()}}
        if cfg.get("summons"):  # registry mobs the controller asks the lab to spawn (Evoker -> vexes)
            controller["summons"] = cfg["summons"]
        host = roster()["impact"]
        for atk in cfg.get("attacks", []):  # projectile -> the impact host's strike clip (its request id is in the host's animations.json)
            if atk.get("kind") == "impact":
                strike = next(a for a in host["attacks"] if a["name"] == atk["impact"])  # keyed by the projectile's impact type
                controller.setdefault("impacts", {})[atk["impact"]] = strike["clips"][0]
                if atk.get("homing_deg_s"):  # the flight turns toward the player's body until homing_stop_m away
                    controller.setdefault("projectile_homing", {})[atk["impact"]] = [atk["homing_deg_s"], atk.get("homing_stop_m", 0.8)]
        animations = [{"id": cid, "name": f"Minecraft {m['name']}", "duration": m["duration"], "loop": m["loop"],
                       "request": requests.get(str(cid), -1)} for cid, m in sorted(meta.items())]
        boss = {"id": f"minecraft.{key}", "display_name": cfg["name"], "source_game": "Minecraft", "kind": cfg["kind"], "origin": "import",
                "status": "HELPER" if cfg.get("host") else "IMPLEMENTED_PENDING_USER_TEST", "spawnable": not cfg.get("host"),
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"] if cfg.get("health_bar", True) else "", "test_arena": {"spawn_distance_m": cfg.get("spawn_distance_m", 8.0)},
                "source": {"entity": cfg["entity"], "layer": cfg["layer"], "version": "Minecraft Java 26.3"},
                "controller": {"type": "minecraft", "config": "minecraft.json"},
                "pipeline": {"tool": "tools/minecraft/build_minecraft_enemy.py", "size": size, "physics": report.get("physics"),
                             "critical": "none", "hp": info["hp"], "poise": info["poise"], "attacks": info["attacks"]},
                "notes": f"Minecraft {cfg['name']}: the game's own model, texture and setupAnim clips ({len(meta)}), Minecraft goal AI "
                         f"port (DLL). Gameplay testing by user pending."}
        report.update(status="staged", hp=info["hp"], requestable=len(requests))
        if install:
            controller["sounds"] = mc_audio.build(cfg, meta, controller["clips"]) if cfg.get("sounds") else {}
            install_package(key, cfg, stage, work, boss, controller, animations)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str))
        print(work, report["status"], flush=True)
    return work


def install_package(key, cfg, stage, work, boss, controller, animations):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    dst = cfg["dst"]
    backup = ROOT / "backups/minecraft_roster" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/Minecraft" / cfg["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    (folder / "minecraft.json").write_text(json.dumps(controller, indent=1) + "\n")
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "Minecraft", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["entity"],
              "identity_review": "reviewed", "evidence": [f"Built by build_minecraft_enemy.py ({work.name})"], "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == boss["id"]), None)
    if entry:
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--extract", action="store_true")
    a = p.parse_args()
    build(a.key, a.install, a.extract)
