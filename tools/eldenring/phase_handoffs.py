"""Install original ER phase hand-offs as Boss Lab successors.

Reads content/eldenring/phase_handoffs.json, proves every rule against the
extracted source EMEVD (evidence strings inside the named event), registers the
additional source phase actors, writes the successor blocks and installs the
private NPC rows / resident effects the source events add. Regulation changes go
through repair_params.main (the combined builder that preserves the native
POOPREIGN package). Never run while Nightreign is open.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re

from install_bosslab import closed
from repair_params import ROOT, OUT, WORK, read, write, digest, tables, main as install_rows

CONFIG = ROOT / "content/eldenring/phase_handoffs.json"
EVENTS = WORK / "source_events"
RECEIPT = OUT / "phase_handoffs.json"


def event_text(key, event):
    """Body of `def Event_<id>` in the extracted source EVS, up to the next event."""
    text = (EVENTS / f"{key}.evs.py").read_text(encoding="utf-8")
    match = re.search(rf"^def Event_{event}\(.*?(?=^@|^def |\Z)", text, re.S | re.M)
    if not match:
        raise ValueError(f"{key}: source event {event} not found")
    return match[0]


def require(key, event, needles):
    body = event_text(key, event)
    flat = " ".join(body.split())  # multi-line calls (Move(\n entity,\n destination=PLAYER, ...)) compare flattened
    for needle in needles:
        if needle not in body and " ".join(needle.split()) not in flat:
            raise ValueError(f"{key} event {event}: source evidence missing: {needle}")


def free_slots(fields, count, reserved=()):
    slots = [f"spEffectID{i}" for i in range(31, -1, -1) if fields[f"spEffectID{i}"] == -1 and f"spEffectID{i}" not in reserved]
    if len(slots) < count:
        raise ValueError("Not enough free resident effect slots")
    return slots[:count]


def plan():
    config = read(CONFIG)
    native = read(OUT / "native_package.json")
    params = read(OUT / "params.json")["encounters"]
    models = read(OUT / "model_map.json")
    installed = tables(ROOT / "mod", ("NpcParam",))["NpcParam"]
    catalog = read(ROOT / "data/enemies.json")
    known = {e["id"]: e for e in catalog["entries"]}
    rows, expected, files, entries = [], [], {}, []
    for actor in config["actors"]:
        source = next(a for a in params[actor["encounter"]]["actors"] if a["entity_id"] == actor["entity_id"])
        if source.get("dummy") or source["think_param"] <= 1:
            raise ValueError("Event dummy is not a combat actor: " + actor["id"])
        npc = native["npc_map"][str(source["npc_param"])]
        fields = installed.schema.decode(installed.rows[npc])
        if "private_npc" in actor:
            private = actor["private_npc"]
            if private["copy_from"] != npc:
                raise ValueError("Private clone must copy the source actor's own row: " + actor["id"])
            if private["id"] in installed.rows:
                current = installed.schema.decode(installed.rows[private["id"]])
            else:
                current = None
            body = event_text(actor["encounter"], private["evidence_event"])
            sets = {}
            for old, new in private.get("replace_effects", {}).items():
                slot = next(k for k, v in fields.items() if k.startswith("spEffectID") and v == int(old))
                if f"RemoveSpecialEffect({actor['entity_id']}, {old})" not in body or f"AddSpecialEffect({actor['entity_id']}, {new})" not in body:
                    raise ValueError(f"{actor['id']}: replacement {old}->{new} not in source event")
                sets[slot] = new
            for slot, effect in zip(free_slots(fields, len(private["add_effects"]), sets), private["add_effects"]):
                if f"AddSpecialEffect({actor['entity_id']}, {effect})" not in body:
                    raise ValueError(f"{actor['id']}: effect {effect} not added by source event")
                if f"RemoveSpecialEffect({actor['entity_id']}, {effect})" in body:
                    raise ValueError(f"{actor['id']}: effect {effect} is removed again; not resident")
                sets[slot] = effect
            if current is None:
                rows.append(dict(param="NpcParam", id=private["id"], copy_from=npc, name=actor["name"], set=sets))
            elif any(current[k] != v for k, v in sets.items()):
                raise ValueError("Private clone exists with different fields: " + actor["id"])
            npc = private["id"]
        if "row_amendment" in actor:
            amendment = actor["row_amendment"]
            body = event_text(actor["encounter"], amendment["evidence_event"])
            sets = {}
            present = [v for k, v in fields.items() if k.startswith("spEffectID")]
            missing = [e for e in amendment.get("add_effects", []) if e not in present]
            for effect in amendment.get("add_effects", []):
                if f"AddSpecialEffect({actor['entity_id']}, {effect})" not in body:
                    raise ValueError(f"{actor['id']}: effect {effect} not added by source event")
            for slot, effect in zip(free_slots(fields, len(missing)), missing):
                sets[slot] = effect
            for bit, value in amendment.get("display_masks", {}).items():
                switch = "On" if value else "Off"
                if f"SetDisplayMask({actor['entity_id']}, bit_index={bit}, switch_type=OnOffChange.{switch})" not in body:
                    raise ValueError(f"{actor['id']}: display mask {bit} {switch} not in source event")
                if fields[f"modelDispMask{bit}"] != value:
                    sets[f"modelDispMask{bit}"] = value
            if sets:
                rows.append(dict(param="NpcParam", id=npc, amend_existing=True, set=sets))
                expected.append(dict(param="NpcParam", id=npc, set={k: fields[k] for k in sets}))
        parent = read(ROOT / "bosses/EldenRing" / actor["encounter"] / "boss.json")
        definition = copy.deepcopy(parent)
        definition.update(id=actor["id"], display_name=actor["name"], health_bar_name=actor["name"],
                          status="IMPORTING", spawnable=True, encounter_role="lab-only", source_chr=source["model"])
        definition["spawn"] = dict(model=models[source["model"]], npc_param=npc,
                                   think_param=native["think_map"][str(source["think_param"])], chara_init_param=-1)
        definition["source_actor"] = {k: source[k] for k in ("entity_id", "model", "npc_param", "think_param")}
        if "private_npc" in actor:
            definition["source_actor"]["post_event"] = actor["private_npc"]["evidence_event"]
        for field in ("controller", "successor", "companions", "intro"):
            definition.pop(field, None)
        folder = actor["id"].split(".", 1)[1].replace(".", "_")
        relative = f"bosses/EldenRing/{folder}/boss.json"
        files[relative] = definition
        entry = dict(id=actor["id"], display_name=actor["name"], source_game=parent["source_game"],
                     model=definition["spawn"]["model"], source_chr=source["model"], kind="boss", origin="import",
                     status="IMPORTING", spawnable=True, encounter_role="lab-only", definition=relative,
                     notes=definition["notes"])
        if actor["id"] in known and known[actor["id"]].get("definition") != relative:
            raise ValueError("Unowned registry identity: " + actor["id"])
        entries.append(entry)
    definitions = {e["id"]: e["definition"] for e in catalog["entries"] if "definition" in e}
    definitions.update({e["id"]: e["definition"] for e in entries})
    for rule in config["handoffs"]:
        require(rule["map"], rule["event"], rule["evidence"])
        for extra in ("shared_pool_evidence", "next_event"):
            if extra in rule:
                require(rule["map"], rule[extra]["event"], [rule[extra]["text"]])
        if rule.get("carry_hp") and "shared_pool_evidence" not in rule:
            raise ValueError("HP carry needs source ReferDamageToEntity evidence: " + rule["from"])
        if ("at_hp_ratio" in rule) == bool(rule.get("on_death")):
            raise ValueError("A hand-off is either an HP-ratio or a death trigger: " + rule["from"])
        relative = definitions[rule["from"]]
        definition = files.get(relative) or read(ROOT / relative)
        if rule["to"] not in definitions:
            raise ValueError("Unknown successor: " + rule["to"])
        successor = dict(id=rule["to"], delay_s=rule.get("delay_s", 0.0), skip_death=rule.get("skip_death", False),
                         source_event=rule["event"])
        if "at_hp_ratio" in rule:
            successor["at_hp_ratio"] = rule["at_hp_ratio"]
        if rule.get("carry_hp"):
            successor["carry_hp"] = True
        if "animation" in rule:
            successor["animation"] = rule["animation"]
        if "downed" in rule:  # critical window before the death hand-off (Scadutree Avatar, owner 2026-12-13)
            if not rule.get("on_death"):
                raise ValueError("A downed critical window needs a death hand-off: " + rule["from"])
            for proof in rule["downed"]["evidence"]:
                require(rule["map"], proof["event"], [proof["text"]])
            successor["downed"] = {k: v for k, v in rule["downed"].items() if k not in ("evidence", "why")}
        definition["successor"] = successor
        files[relative] = definition
    for registry, rules in config.get("source_events", {}).items():
        relative = definitions[registry]
        definition = files.get(relative) or read(ROOT / relative)
        entity = definition["source_actor"]["entity_id"]
        key = definition["source_recipe"].split("#er.")[1]
        written = []
        for rule in rules:
            needles = []
            if "hp_ratio_le" in rule:
                needles.append(f"HealthRatio({entity}) <= {rule['hp_ratio_le']!r}")
            needles += [f"CharacterHasSpecialEffect({entity}, {e})" for e in rule.get("has", []) + rule.get("any", [])]
            needles += [f"CharacterDoesNotHaveSpecialEffect({entity}, {e})" for e in rule.get("lacks", [])]
            for step in rule["steps"]:
                (kind, value), = step.items()
                needles.append({"wait": f"Wait({value!r})", "add": f"AddSpecialEffect({entity}, {value})",
                                "remove": f"RemoveSpecialEffect({entity}, {value})",
                                "animation": f"ForceAnimation({entity}, {value}",
                                "move_to_player": f"Move( {entity}, destination=PLAYER,"}[kind])
            if rule.get("restart"):
                needles.append("return RESTART")
            require(key, rule["event"], needles)
            written.append({k: v for k, v in rule.items() if k != "omitted"})
        definition["source_events"] = written
        files[relative] = definition
    # Registry policy for every ER definition: original engine AI (no DLL controller), hand-off targets are phase
    # actors (dependencies, never independent objectives), source capsules wider than 3 m need open ground.
    policy = config["registry"]
    targets = {rule["to"] for rule in config["handoffs"]}
    catalog_updates = {}
    for registry, relative in sorted(definitions.items()):
        if not registry.startswith("er."):
            continue
        definition = files.get(relative) or read(ROOT / relative)
        if definition.get("origin") == "existing":
            continue  # retired import now spawning a native Nightreign actor (er.morgott, owner 2026-12-13)
        npc = installed.schema.decode(installed.rows[definition["spawn"]["npc_param"]])
        definition.update(native_ai=True, status=policy["status"],
                          encounter_role="phase" if registry in targets else "combat",
                          limitations=policy["limitations"], notes=" ".join(policy["limitations"]))
        if max(npc["chrHitRadius"], npc["hitRadius"]) >= policy["open_arena_radius_m"]:
            definition["open_arena"] = True
        else:
            definition.pop("open_arena", None)
        files[relative] = definition
        catalog_updates[registry] = dict(status=policy["status"], encounter_role=definition["encounter_role"],
                                         notes=definition["notes"])
    return dict(rows=rows, expected=expected, files=files, entries=entries, catalog_updates=catalog_updates,
                input_regulation_sha256=digest(ROOT / "mod/regulation.bin"))


def main(install=False):
    closed()
    report = plan()
    spec = WORK / "phase_handoff_rows.json"
    write(spec, dict(rows=report["rows"], expected=report["expected"],
                     input_regulation_sha256=report["input_regulation_sha256"]))
    print(f"{len(report['files'])} definitions, {len(report['entries'])} new phase actors, {len(report['rows'])} NPC rows")
    for row in report["rows"]:
        print("  ", row["param"], row["id"], "amend" if row.get("amend_existing") else "new", row["set"])
    if not install:
        return
    if report["rows"]:
        install_rows(True, spec)
    closed()
    receipt = read(RECEIPT) if RECEIPT.exists() else dict(files={})
    for relative, definition in report["files"].items():
        target = ROOT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(definition, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        receipt["files"][relative] = hashlib.sha256(target.read_bytes()).hexdigest()
    catalog_path = ROOT / "data/enemies.json"
    catalog = read(catalog_path)
    by_id = {e["id"]: e for e in catalog["entries"]}
    for entry in report["entries"]:
        if entry["id"] in by_id:
            by_id[entry["id"]].update(entry)
        else:
            catalog["entries"].append(entry)
    for registry, fields in report["catalog_updates"].items():
        by_id.get(registry, next(e for e in catalog["entries"] if e["id"] == registry)).update(fields)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    # The installed Boss Lab receipt owns ER definitions; record the new hashes so its guards stay meaningful.
    partial = OUT / "installed_partial.json"
    owned = read(partial)
    for relative in report["files"]:
        owned["files"][relative] = receipt["files"][relative]
    owned.setdefault("entry_ids", [])
    owned["entry_ids"] = sorted(set(owned["entry_ids"]) | {e["id"] for e in report["entries"]})
    write(partial, owned)
    receipt.update(entries=[e["id"] for e in report["entries"]], regulation_sha256=digest(ROOT / "mod/regulation.bin"),
                   runtime_verified=False)
    write(RECEIPT, receipt)
    print("Installed phase hand-offs; runtime verification pending")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
