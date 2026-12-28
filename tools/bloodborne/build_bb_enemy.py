"""Build (and optionally install) one Bloodborne roster boss from the owner's dump: the Sekiro importer's pipeline
(tools/convert/build_sekiro_enemy.py) with the Bloodborne source steps.

    tools/.venv/Scripts/python.exe tools/bloodborne/build_bb_enemy.py <key> [--install] [--skip-tool-build]
                                   [--game-dir DIR] [--roster FILE]

Prerequisites: bb_identify.py (placement -> NpcParam -> battle goal) and bb_extract.py for the key.
Pipeline (fresh workspace extracted/bloodborne/build/<dst>-<time>/; fixture runs under extracted/bloodborne/fixture/):
  bb-model           original FLVER / PS4 textures deswizzled / MTD defaults -> native model (ModelRig bone order)
  nr-skeleton        original hk2014 skeleton -> native hkaSkeleton
  physics            native capsule preview (Bloodborne hk2014 ragdolls have no reader yet: reported)
  nr-anims           every original clip (lossless spline payload) -> Havok 2018; pack-anims into the anibnd
  nr-tae             original events through tools/bloodborne/tae_event_map_bb_nr.json (reviewed types only)
  bb_ai              controller table from the original battle goal; MoveParam locomotion
  nr-graph-remap     native graph roles -> original locomotion / reaction clips; attack clips in forced slots
  bb_params          param rows (Bloodborne namespace); bb_audio: original FMOD cues -> mod/audio/<dst>
Install (never for a fixture, never while Nightreign runs): mod/chr/<dst>*, mod/audio/<dst>, bosses/Bloodborne/<Folder>,
data/enemies.json, extracted/sekiro/roster_specs/<dst>.json; then rebuild the regulation with
tools/convert/build_sekiro_regulation.py --install.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import bb_ai  # noqa: E402
import bb_audio  # noqa: E402
import bb_params  # noqa: E402
import build_sekiro_enemy as sekiro  # noqa: E402
from bb_common import OUT, PY, ROOT, TOOL, game_running, is_fixture, locate, model, read_json, roster, write_json  # noqa: E402

CHR_DONOR = sekiro.CHR_DONOR
BEHAVIOR_DONOR, TEMPLATE_DONOR = sekiro.BEHAVIOR_DONOR, sekiro.TEMPLATE_DONOR
EVENT_MAP = ROOT / "tools/bloodborne/tae_event_map_bb_nr.json"


def folder_name(name):
    return re.sub(r"[^A-Za-z0-9]", "", name.split(",")[0].split(" of the ")[0].title())


def build(key, install=False, skip_tool_build=False, game_dir=None, roster_path=None):
    title, data = locate(game_dir)
    fixture = is_fixture(title)
    if install and fixture:
        raise ValueError("a fixture (DARK SOULS III data) is never installed")
    m = model(key, roster_path)
    r = roster(roster_path)
    chr_id, dst, size = m["source"]["chr"], m["dst"], m["size"]
    lo, hi = r["dst_block"]
    if not lo <= int(dst[1:]) <= hi:
        raise ValueError(f"{dst} is outside the reserved Bloodborne block c{lo}-c{hi}")
    base = OUT / ("fixture" if fixture else "")
    src = base / "src" / chr_id
    identity = read_json(base / "identity.json")["models"].get(m["key"], {})
    if identity.get("status") not in ("CONFIRMED",) and not m.get("identity_reviewed"):
        raise ValueError(f"{key}: identity {identity.get('status', 'NOT_RUN')} (run bb_identify.py; review UNCONFIRMED_NAME)")
    if not (src / "extract_report.json").exists():
        raise FileNotFoundError(f"{key}: run bb_extract.py first")
    work = base / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sekiro.Build(chr_id, work)
    report = {"key": key, "source": chr_id, "dst": dst, "size": size, "fixture": fixture, "status": "building",
              "identity": identity.get("evidence"), "steps": b.steps, "limitations": []}
    try:
        if not skip_tool_build:
            b.run("dotnet", "build", ROOT / "tools/NrTool/NrTool.csproj", "-c", "Release", "-o", TOOL.parent, "--no-restore")
        if b.nr("list", rf"^/chr/{dst}\.").stdout.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        manifest = src / "export/clips/manifest.json"
        clips = {c["anim_id"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        tae = read_json(src / "tae.json")

        # Controller table from the original goal (fails with the roles to review when locomotion lacks evidence).
        ai, loco = bb_ai.build(key, roster_path, fixture)
        graph_roles, states = sekiro.roles(clips, 0, size, loco)

        # Donor assets (the same reviewed native donors as the Sekiro roster).
        donor = work / "donor"
        for name in (f"{CHR_DONOR}.chrbnd", f"{CHR_DONOR}.anibnd", f"{CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = BEHAVIOR_DONOR[size]
        if bdonor not in (CHR_DONOR, "c4350"):
            b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{TEMPLATE_DONOR[size]}.tae"
        dchr, danim = donor / f"{CHR_DONOR}.chrbnd.dcx.unpacked", donor / f"{CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", CHR_DONOR, dst, stage)
        if bdonor != CHR_DONOR:
            b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]

        # Model, skeleton, physics.
        files = src / "files"
        textures = ";".join(str(p) for p in (files / f"{chr_id}.chrbnd.dcx", files / f"{chr_id}_2.tpf.dcx") if p.exists())
        for other in m.get("texture_sources", []):  # reviewed shared texture owners (another character's textures)
            for p in (data / f"chr/{other}_2.tpf.dcx", data / f"chr/{other}.chrbnd.dcx"):
                if p.exists():
                    textures += f";{p}"
        common = data / "parts/common_body.tpf.dcx"
        if common.exists():
            textures += f";{common}"
        mtd = data / "mtd/allmaterialbnd.mtdbnd.dcx"
        b.nr("bb-model", files / f"{chr_id}.chrbnd.dcx", textures, mtd if mtd.exists() else "-", donor / f"{CHR_DONOR}.chrbnd.dcx",
             work, dst, src / "export/skeleton.json")
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "export/skeleton.json", dst, work / "skeleton.hkx")
        b.nr("nr-physics-preview", dchr / f"{CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["limitations"].append("physics: native capsule preview (Bloodborne hk2014 ragdoll / cloth not converted yet)")
        b.run(PY, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        b.nr("binder-remove", chrbnd, 700, 1200)
        if size == "large":
            (work / "dummy_copies.json").write_text(json.dumps({"copies": {"230": 220, "242": 220}}))
            b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True)

        # Animations and events.
        native_clips = work / "nr_animations"
        b.nr("nr-anims", src / "export/clips", dst, native_clips)
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{CHR_DONOR}_div00.anibnd.dcx", danim / f"{CHR_DONOR}_div00.blf", anibnd, native_clips, dst, stage / "chr")
        event_map = read_json(EVENT_MAP if m.get("tae_template", "BB") == "BB" else base / f"tae_event_map_{m['tae_template'].lower()}_nr.json")
        mask_template = str(donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        for t in ("233", "711", "713"):
            if "to" in event_map["events"].get(t, {}):
                event_map["events"][t]["native_template"] = mask_template
        write_json(work / "eventmap.json", event_map)
        b.nr("nr-tae", files / f"{chr_id}.anibnd.dcx", danim / f"{CHR_DONOR}.tae", work / "eventmap.json", dst, anibnd, work / "tae_report.json")
        report["tae"] = read_json(work / "tae_report.json")

        # Native critical / reaction protocols on the original receiver clips (as for Sekiro).
        donor_tae = bdir / f"{bdonor}.tae" if (bdir / f"{bdonor}.tae").exists() else template_tae
        lengths = sekiro.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
        durations = {c["anim_id"]: c["duration"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        for s in states:
            donor_len = lengths.get(s["native_animation"], 0)
            s["time_scale"] = round(min(4.0, max(0.05, durations[s["animation"]] / donor_len)), 4) if donor_len > 0 else 1.0
            s["event_types"] = [0, 67]
        states = [s for s in states if s["native_animation"] in lengths]
        if states:
            write_json(work / "native_states.json", {"states": states})
            b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")

        # Graph: native roles + forced request slots for every controller clip.
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [ai["idle"], ai["death"], ai["walk"], ai["run"], *ai["turn"].values(),
                     *(ai["reposition"][k] for k in ("step_back", "strafe_left", "strafe_right"))]
        weight = {k: max(band["weights"].get(k, 0) for band in ai["bands"]) for k in ai["attacks"]}
        ranked = sorted({a["animation"] for a in ai["attacks"].values()}, key=lambda c: -max(
            [weight.get(k, 0) for k, a in ai["attacks"].items() if a["animation"] == c] or [0]))
        write_json(work / "graph_map.json", {"comment": "Generated by tools/bloodborne/build_bb_enemy.py", "event_slot_prefix": "Event2",
                                             "roles": graph_roles,
                                             "request_priority": list(dict.fromkeys(essential + ranked + ai["reactions"]))})
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", native_clips, work / "graph_report.json")
        requests = read_json(work / "anim_requests.json")
        requestable = {int(k) for k in requests}
        dropped = sorted(k for k, a in ai["attacks"].items() if a["animation"] not in requestable)
        for k in dropped:
            ai["attacks"].pop(k)
        for band in ai["bands"]:
            band["weights"] = {k: w for k, w in band["weights"].items() if k in ai["attacks"]}
        ai["reposition_odds"] = {k: o for k, o in ai["reposition_odds"].items() if k in ai["attacks"]}
        ai["dropped_unrequestable"] = dropped
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # Params (fixture: DARK SOULS III schema, not Bloodborne's: skipped and reported).
        spec, info = [], {}
        variant = {"npc": identity["npc_param"], "kind": m["kind"], "size": size, "index": 0, "name": m["name"],
                   "hit_effects": m.get("hit_effects", [])}
        if fixture:
            report["limitations"].append("params: fixture params use the DARK SOULS III schema; Bloodborne rows are built from the real dump only")
            hp = None
        else:
            params_dir = OUT / "params"
            if not (params_dir / "NpcParam.json").exists():
                bb_params.export(params_dir, game_dir)
            used = {a["animation"] for a in ai["attacks"].values()}
            spec, info = bb_params.variant_rows(params_dir, variant, dst, tae, used)
            receivers = {"backstab": 12000, "riposte": 12100}
            spec.extend(sekiro.sekiro_params.receiver_rows(dst, size, receivers, backstab=False))
            write_json(work / "spec.json", {"rows": spec})
            b.nr("param-check", work / "spec.json")
            hp = info["hp"]
            npc_rows = {row["id"]: row["fields"] for row in read_json(params_dir / "NpcParam.json")["rows"]}
            ai["turn_speed_deg"] = max(90.0, float(npc_rows[identity["npc_param"]].get("turnVellocity", ai["turn_speed_deg"])))
        # Original sounds.
        try:
            report["audio"] = {k: v for k, v in bb_audio.build(key, stage / "audio", roster_path, fixture).items() if k != "clips"}
        except FileNotFoundError as ex:
            report["audio"] = {"status": "missing", "error": str(ex)}
        report["limitations"].append("effects: Bloodborne effect files are not converted (no native FXR translation yet); "
                                     "projectiles use native stand-in visuals")

        # Definitions (written into bosses/ only on install).
        durations_all = {c["anim_id"]: (c["duration"], c["source_entry"]) for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        animations = [{"id": i, "name": f"original Bloodborne {durations_all[i][1][:-4]}", "duration": durations_all[i][0],
                       "loop": i in (loco["idle"], loco["walk"], loco["run"]), "request": requests.get(str(i), -1)}
                      for i in sorted(durations_all)]
        boss = {"id": m["id"], "display_name": m["name"], "source_game": "Bloodborne", "kind": m["kind"], "origin": "import",
                "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": True,
                "spawn": {"model": dst, "npc_param": info.get("npc", -1), "think_param": info.get("npc", -1), "chara_init_param": -1},
                "health_bar_name": m["name"], "test_arena": {"spawn_distance_m": 8 if size == "large" else 5},
                "source": {"chr": chr_id, "npc_param": identity["npc_param"], "think_param": identity["think_param"],
                           "battle_goal": identity["battle_goal"], "map": identity.get("map")},
                "controller": {"type": "import-table", "config": "ai.json"},
                "pipeline": {"tool": "tools/bloodborne/build_bb_enemy.py", "size": size, "hp": hp,
                             "bloodborne": info.get("bloodborne"), "limitations": report["limitations"]},
                "notes": f"Original model / textures / skeleton / {len(durations_all)} clips; AI from source goal "
                         f"{identity['battle_goal']}. Gameplay testing by user pending."}
        definitions = work / "definitions"
        write_json(definitions / "boss.json", boss)
        write_json(definitions / "ai.json", ai)
        write_json(definitions / "animations.json", {"animations": animations})
        report.update(status="staged", clips=len(durations_all), requestable=len(requestable), attacks=len(ai["attacks"]),
                      dropped_unrequestable=dropped, rows=len(spec))
        if install:
            install_package(m, dst, stage, work, boss, report)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error)[-2000:])
        raise
    finally:
        write_json(work / "build_report.json", report)
        print(work, report["status"], flush=True)
    return work


def install_package(m, dst, stage, work, boss, report):
    if game_running():
        raise RuntimeError("Close Nightreign before installing assets")
    backup = ROOT / "backups/bloodborne" / work.name
    def put(path, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.name)
        shutil.copy2(path, target)
        if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
            raise RuntimeError(f"install hash mismatch {target}")
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        put(path, ROOT / "mod/chr" / path.name)
    for path in sorted((stage / "audio").glob("*")):
        put(path, ROOT / "mod/audio" / dst / path.name)
    put(work / "spec.json", ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json")
    folder = ROOT / "bosses/Bloodborne" / folder_name(m["name"])
    for name in ("boss.json", "ai.json", "animations.json"):
        put(work / "definitions" / name, folder / name)
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": m["id"], "display_name": m["name"], "source_game": "Bloodborne", "model": dst, "kind": m["kind"],
              "origin": "import", "status": boss["status"], "spawnable": True,
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": m["source"]["chr"],
              "identity_review": "bb_identify", "evidence": [f"Built by tools/bloodborne/build_bb_enemy.py ({work.name})"],
              "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == m["id"]), None)
    if entry:
        entry.clear()
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
    report["backup"] = str(backup) if backup.exists() else None
    report["next"] = "tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install (game closed)"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--skip-tool-build", action="store_true")
    p.add_argument("--game-dir")
    p.add_argument("--roster")
    a = p.parse_args()
    build(a.key, a.install, a.skip_tool_build, a.game_dir, a.roster)


if __name__ == "__main__":
    main()
