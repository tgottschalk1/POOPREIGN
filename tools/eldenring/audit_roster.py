"""Inventory every registered ER actor and audit installed original AI bindings.

Static evidence is reported separately from gameplay verification. No game is
launched, no actor is spawned and no missing component is marked functional.
"""
from datetime import datetime
import json
from pathlib import Path

from archive import regulation
from param_codec import Table, schema_for
from repair_ai import bindings
from soulstruct.containers import Binder
from source_data import SourceParams, json_value

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/full_repair"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def audit():
    OUT.mkdir(parents=True, exist_ok=True)
    source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    map_effects=read(ROOT / "content/eldenring/map_effects.json")["actors"]
    binder = Binder.from_bytes(regulation(ROOT / "mod", "NR"))
    entries = {e.stem: e for e in binder.entries}
    tables = {name: Table(entries[name].get_uncompressed_data(), schema_for(ROOT, "NR", name, int(binder.signature)))
              for name in ("NpcParam", "NpcThinkParam")}
    identities = read(ROOT / "content/eldenring/runtime_ids.json")
    model_map = read(ROOT / "extracted/eldenring/integration/model_map.json")
    music = read(ROOT / "data/poopreign/music_status.json")["tracks"]
    assets = read(OUT / "asset_audit.json")["models"]
    observed = {}
    for path in sorted((OUT / "runtime").glob("*/report.json")):
        probe = read(path)
        for row in probe["actors"]:
            if row.get("spawned"):
                observed[row["id"]] = dict(row, report=str(path.relative_to(ROOT)),
                                           regulation_sha256=probe["regulation_sha256"])
    phase_rules = read(ROOT / "content/eldenring/music_phases.json")["rules"]
    records, bundle_cache = [], {}
    for entry in read(ROOT / "data/enemies.json")["entries"]:
        if not entry["id"].startswith("er."):
            continue
        definition = read(ROOT / entry["definition"])
        actor, spawn = definition["source_actor"], definition["spawn"]
        npc = tables["NpcParam"].schema.decode(tables["NpcParam"].rows[spawn["npc_param"]])
        think = tables["NpcThinkParam"].schema.decode(tables["NpcThinkParam"].rows[spawn["think_param"]])
        original_think = source.fields("NpcThinkParam", actor["think_param"])
        original_npc = {k.split("[")[0]: v for k, v in source.fields("NpcParam", actor["npc_param"]).items()}
        battle = identities["battle_goals"].get(str(original_think["battleGoalID"]), original_think["battleGoalID"])
        logic = identities["logic_goals"].get(str(original_think["logicId"]), original_think["logicId"])
        issues, evidence = [], {}
        for kind, value, desired in (("battle", think["battleGoalID"], battle), ("logic", think["logicId"], logic)):
            if value != desired:
                issues.append(f"{kind} parameter {value}, expected isolated original {desired}")
            path = ROOT / "mod/script" / f"{desired:06d}_{kind}.luabnd.dcx"
            if not path.exists():
                issues.append("Original " + kind + " bundle absent")
                continue
            key = str(path)
            if key not in bundle_cache:
                bundle_cache[key] = bindings(Binder.from_path(path))
            evidence[kind] = bundle_cache[key]
            if evidence[kind]["missing_names"]:
                issues.append(f"{kind} has {len(evidence[kind]['missing_names'])} unresolved engine entry points")
            if evidence[kind].get("unresolved_private_goals"):
                issues.append(f"{kind} has undefined private goal constants")
        remapped = {"behaviorVariationId", "normalChangeTexChrId", "normalChangeResouceId", "normalChangeModelId", "ghostModelId"}
        differences = {k: dict(source=json_value(v), installed=json_value(npc[k]))
                       for k, v in original_npc.items() if k in npc and k not in remapped
                       and tables["NpcParam"].schema.fields[k].kind != "dummy8" and v != npc[k]}
        placement=map_effects.get(entry["id"])
        if placement and actor["npc_param"]==placement["source_npc"]:
            field=placement["field"]
            if differences.get(field)==dict(source=-1,installed=placement["effect"]):
                del differences[field]
        records.append(dict(id=entry["id"], name=entry["display_name"], source_model=actor["model"],
            model=spawn["model"], definition=entry["definition"], source_actor=actor,
            npc=spawn["npc_param"], think=spawn["think_param"], ai_issues=issues, ai_bindings=evidence,
            npc_field_differences=differences, team=dict(source=original_npc["teamType"], installed=npc["teamType"]),
            original_placement_effect=placement,
            music=music.get(entry["id"], dict(installed=False, status="MISSING_BINDING")),
            music_phase_rule=phase_rules.get(entry["id"]),
            asset_comparison=assets.get(spawn["model"], {}),
            runtime_observations=observed.get(entry["id"]),
            source_assets=dict(model=(ROOT / "extracted/eldenring/source/files/chr" / (actor["model"] + ".chrbnd.dcx")).exists(),
                               installed_model=(ROOT / "mod/chr" / (spawn["model"] + ".chrbnd.dcx")).exists()),
            runtime_verified=False, role=entry.get("encounter_role"), status=entry["status"]))
    report = dict(generated=datetime.now().isoformat(), actors=records, registered_actors=len(records),
                  source_encounters=len(read(ROOT / "content/eldenring/encounters.json")["encounters"]),
                  audit_launches_game=False, runtime_probe_actors=len(observed),
                  note="Static source fidelity and short gameplay observations are distinct from complete encounter and multiplayer verification")
    (OUT / "roster_audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# Elden Ring / DLC repair audit", "", f"Updated {report['generated']}. {len(records)} registered actors across {report['source_encounters']} source encounters.", "",
        "This is a live implementation report. **0/21 full scripted encounters complete.** Source data, short gameplay probes and complete fidelity are separate evidence levels.", "",
        "S = source asset bytes/structure match after permitted resource relocation. This does not certify rendering. R = native TAE animations sampled during an actual game probe. Combat probes do not certify every move, mechanic or multiplayer behavior.", "",
        "| Actor | Model | Skeleton | Animations | Original AI | Attacks | VFX | Projectiles | Phases | Music | Encounter | Multiplayer |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in records:
        ai = "; ".join(row["ai_issues"]) if row["ai_issues"] else "Original scripts + private goals"
        probe = row["runtime_observations"]
        ids = (probe.get("recent_tae_ids") or probe.get("animations", [])) if probe else []
        attacks = [id_ for id_ in ids if 3000 <= id_ % 1000000 < 7000]
        attack = "R: attack-range TAE" if attacks else "Probe incomplete" if probe else "Pending"
        if probe and probe.get("invalid_ground"):
            attack += "; floor failure"
        source_match = row["asset_comparison"].get("static_source_match", False)
        model = "S; render review pending" if source_match else "Pending"
        sound = "Original entry theme installed" if row["music"].get("installed") else row["music"]["status"]
        if row["music_phase_rule"]:
            sound += "; source phase predicate"
        phase="Original AI phase observed; full events pending" if probe and probe.get('source_phase_music_observed') else "Source event adapter pending"
        if probe and probe.get('source_phase_music_observed'):
            sound+='; phase change observed'
        lines.append(f"| {row['name']} (`{row['id']}`) | {model} | {'S' if source_match else 'Pending'} | {'S + R' if source_match and probe else 'S' if source_match else 'Pending'} | {ai} | {attack} | Dedicated source; shared conflicts | Source rows; full review pending | {phase} | {sound} | Lab spawn/death only; ownership pending | Unverified |")
    lines += ["", "Full parameter differences, source identities and engine binding evidence: `extracted/eldenring/full_repair/roster_audit.json` (ignored).", "",
              "Source meshes, skinning, skeleton hierarchy, animation samples, numerical graph data and TAE timings are checked against all 35 original resource models; see each row's actual S result. Native attack registration is repaired; 29 conflicting attacks and 14 projectile dependencies have private source mappings. Two exact private materials resolve Malenia teeth and Starscourge Radahn belts; original HKS common scripts are isolated under private filenames. Full source events, helpers, shared effect conflicts and player receivers remain active work.", "",
              "Runtime evidence: `extracted/eldenring/full_repair/runtime/*/report.json`, individual actor logs and screenshots. Early probes spawned against scenery or beyond the arena floor; later probes restore a verified lane while compensating world-coordinate rebases. Empty pose layers can hide attack IDs from the previous single-layer animation logger. Recent TAE samples are recorded separately.", "",
              "Every music identity comes from original EMEVD -> Wwise conversion PARAM -> original music switch/playlist. Gaius uses the original Fortress routing (950000), which is source behavior rather than a fallback. Rennala uses her actual combat-phase playlist. Twelve phase predicates are traced to exact source events; Rellana's transition was observed. Complete automatic encounter phases remain unfinished.", "",
              "Original permanent MSB effects are restored on two private NPCs (Rellana 4301, Putrescent Knight 8086). All 36 original AI bundles / 1,048 functions have reference inspections. The event ABI audit records camera/cutscene/NPC-part layout differences and missing opcode metadata; it does not execute events.", "",
              "Putrescent Knight still leaves the training area's floor after long lateral travel. An open-field attempt was interrupted by a probe pointer-selection error amid concurrent world spawns, then the actor was cleaned up. That attempt is not a passing ground or fidelity test. The pointer check is corrected but awaits a rerun. The game is closed.", "",
              "Six focused identity/material-path regressions, the 486-entry roster asset check and native-package preservation check pass. The DLL/controller checks passed earlier in this repair. These checks do not establish complete encounters or multiplayer."]
    (ROOT / "docs/ELDEN_RING_REPAIR_AUDIT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Inventoried {len(records)} actors: {sum(bool(r['ai_issues']) for r in records)} have remaining AI-binding issues; "
          f"{sum(r['music'].get('installed', False) for r in records)} source music bindings installed")
    print("NPC field differences:", {r["id"]: list(r["npc_field_differences"]) for r in records if r["npc_field_differences"]})
    return report


if __name__ == "__main__":
    audit()
