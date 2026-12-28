"""Universal encounter pools: canonicalize fights before spawn difficulty is applied.

Native candidates come from actual hostile MSB placements and installed think/NPC
rows, never from a discovered model name alone. Compiler applies difficulty.py to
these canonical entries; this module's weight-1 placeholders are not final ratings.
Generated metadata contains no assets.
"""
from collections import Counter, defaultdict
import base64
import hashlib
import json
import math
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NATIVE_ROSTER = ROOT / "data/poopreign/native_roster.json"


def read(path):
    source = Path(path).read_text(encoding="utf-8-sig")
    # Match the runtime registry's comment support without stripping // inside strings.
    source = re.sub(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/',
                    lambda m: m.group(1) or "", source)
    return json.loads(source)


def definitions(root=ROOT):
    result = {}
    for entry in read(root / "data/enemies.json")["entries"]:
        definition = entry.get("definition")
        d = read(root / definition) if definition else {}
        d.update(entry)
        if d.get("single_source_phase"):
            d.pop("successor",None)
        d["folder"] = (root / definition).parent if definition else root
        result[d["id"]] = d
    # Keep compatibility with installations whose catalog predates an import.
    for path in sorted(root.glob("bosses/*/*/boss.json")):
        try:
            d = read(path)
        except json.JSONDecodeError:
            continue
        existing = result.get(d["id"], {})
        d.update({k: v for k, v in existing.items() if k != "folder"})
        d["folder"] = path.parent
        result[d["id"]] = d
    native = root / "data/poopreign/native_roster.json"
    if native.exists():
        for d in read(native)["entries"]:
            if d["id"] in result:
                raise ValueError("Native registry collision: " + d["id"])
            result[d["id"]] = {**d, "folder": native.parent, "registry_file": native}
    return result


def native_override_owners(defs, root=ROOT):
    """Imports occupying native slots replace the native binder through me3."""
    owners = {}
    for id_, definition in defs.items():
        model = definition.get("spawn", {}).get("model")
        if (not definition.get("native_assets") and model
                and (root / "mod/chr" / (model + ".chrbnd.dcx")).exists()):
            owners.setdefault(model, []).append(id_)
    return owners


def native_role(model, npc, boss_ids=(), boss_models=()):
    """Use native combat correction tiers, not just incomplete English row labels.

    7700-7739 are ordinary enemy tiers; 7740-7769 are elite/boss tiers.
    Major-boss models stay boss-only even if a staged variant has a lower tier.
    Other/neutral corrections cannot establish a regular combat candidate.
    """
    correction = npc.get("spEffectID3", 0)
    if model in boss_models or 7500 <= int(model[1:]) <= 7999 or 7740 <= correction <= 7769:
        return "boss"
    if npc.get("id") in boss_ids:
        return "boss"
    return "enemy" if 7700 <= correction <= 7739 else "support"


def generate_native_roster(root=ROOT):
    from placement_roles import hostile_placement
    installed = read(root / "data/poopreign/installed_rows.json")
    npc_ids, think_ids = set(installed["npc"]), set(installed["think"])
    npcs = {r["id"]: r["fields"] for r in read(root / "extracted/nightreign/params/NpcParam.json")["rows"]}
    thinks = {r["id"]:r["fields"] for r in read(root/"extracted/nightreign/installed_params/NpcThinkParam.json")["rows"]}
    def combat_think(p):
        t=thinks.get(p["NpcThinkParamId"],{})
        return t.get("battleGoalID",0)>0 and t.get("battleGoalID")!=11000 and t.get("logicId",0)>0
    roles = read(root / "data/poopreign/npc_roles.json")
    boss_ids = {int(n) for role in ("field_boss", "night_boss", "nightlord") for n in roles.get(role, {})}
    names = {e["model"]: e["display_name"] for e in read(root / "data/enemies.json")["entries"]
             if e.get("model") and e.get("origin") != "import"}
    candidates = defaultdict(Counter)
    examples = {}
    sources = []
    riding_choices = set()
    for path in sorted((root / "extracted/nightreign/native_encounters/inventory").glob("*.msb.json")):
        data = read(path)
        event_path = path.with_name(path.name.replace(".msb.json", ".emevd.json"))
        sources.append((path,data,read(event_path) if event_path.exists() else {}))
    # Major bosses may have weaker raid/staged rows as well as their fight row.
    boss_models = {p["ModelName"] for _,data,_ in sources for p in data["Enemies"]
                   if hostile_placement(p,npcs) and 7750 <= npcs[p["NpcParamId"]].get("spEffectID3",0) <= 7769}
    for path,data,_ in sources:
        riding = json.dumps({k:v for k,v in data.get("Events",{}).items() if "Riding" in k})
        for p in data["Enemies"]:
            npc, think = p["NpcParamId"], p["NpcThinkParamId"]
            if '"'+p["Name"]+'"' in riding:
                riding_choices.add((p["ModelName"],npc,think,p.get("CharaInitParamId",-1)))
            if not hostile_placement(p, npcs) or npc not in npc_ids or think not in think_ids or think <= 1 or not combat_think(p):
                continue
            # Native Nightlord/crossover phase and raid variants must never be
            # classified as ordinary camp enemies just because a row is unnamed.
            role = native_role(p["ModelName"], {**npcs[npc], "id":npc}, boss_ids, boss_models)
            key = (p["ModelName"], role)
            choice = (npc, think, p.get("CharaInitParamId", -1))
            candidates[key][choice] += 1
            examples.setdefault((key, choice), f"{path.name.split('.')[0]}/{p['Name']}")
    entries = []
    for (model, kind), choices in sorted(candidates.items()):
        choice = min(choices, key=lambda x: (-choices[x], x))
        npc, think, chara = choice
        name = names.get(model, model)
        # Multiple HP/area/party variants of one native model do not multiply its pool weight.
        id_ = f"native.{model}.{kind}"
        entries.append(dict(id=id_, display_name=name, source_game="Nightreign", kind=kind,
            origin="existing", status="IMPLEMENTED_PENDING_USER_TEST", spawnable=True,
            native_ai=True, native_assets=True, health_bar_name=name if kind == "boss" else "",
            spawn=dict(model=model, npc_param=npc, think_param=think, chara_init_param=chara),
            evidence=[examples[((model, kind), choice)]],
            notes="Native NPC/AI from an actual hostile placement. Randomized encounter gameplay verification pending."))
        if npcs[npc].get("hitRadius", 0) > 2.5 or npcs[npc].get("hitHeight", 0) > 8:
            entries[-1]["open_arena"] = True
        if kind == "boss":
            # A model/AI row alone cannot stand in for a duo, mounted boss or
            # multi-body Nightlord. Only complete source contracts enter pools.
            entries[-1]["universal_exclude_reason"] = "native actor requires a complete source boss encounter contract"
            entries[-1]["encounter_role"] = "support"
        elif kind == "support":
            entries[-1]["universal_exclude_reason"] = "native actor has no ordinary-enemy combat correction contract"
            entries[-1]["encounter_role"] = "support"
        if (model,npc,think,chara) in riding_choices:
            entries[-1]["universal_exclude_reason"] = "native rider/mount requires its source riding relationship"
    groups = {}
    excluded_contracts = []
    nightlords = {int(n) for n in roles.get("nightlord", {})}
    for path,data,script in sources:
        constructor = next((e for e in script.get("Events",[]) if e["ID"] == 0),{})
        calls = []
        for instruction in constructor.get("Instructions",[]):
            if instruction["Bank"] == 2000 and instruction["ID"] in (0,6):
                raw = base64.b64decode(instruction["ArgData"])
                if len(raw) >= 12 and len(raw)%4 == 0:
                    words=struct.unpack("<"+"I"*(len(raw)//4),raw)
                    calls.append((words[1],words[2:]))
        contract_ids = {a[3] for fn,a in calls if fn == 90015002 and len(a)>=9}
        if any(fn == 90055000 for fn,a in calls):
            contract_ids |= {a[0] for fn,a in calls if fn == 90065900 and a}
        # DLC Nightlord arenas (The Forsaken Hollows, dlc01) start their fight through their own common events:
        # 90075801 <boss group> = Balancers / Harmonia (m16_00), 90075751 <boss entity> = Straghess (m16_10 / m16_11).
        contract_ids |= {a[0] for fn,a in calls if fn in (90075801, 90075751) and a and a[0]}
        riding = json.dumps({k:v for k,v in data.get("Events",{}).items() if "Riding" in k})
        for group in sorted(contract_ids):
            raw_parts=[p for p in data["Enemies"] if group in {p["EntityData"]["EntityID"],*p["EntityData"]["EntityGroupIDs"]}]
            parts=[p for p in raw_parts if hostile_placement(p,npcs) and p["NpcParamId"] in npc_ids
                   and p["NpcThinkParamId"] in think_ids and p["NpcThinkParamId"]>1 and combat_think(p)]
            if not parts:
                continue
            reason=""
            # Vanilla Nightlord arena groups (owner 2026-11-06): exported as portable Nightlord encounters for the
            # custom designs - every body of the arena's boss group, native AI, open arena; the arena's own scripting
            # (terrain, fog walls) is not carried, attacks simply happen in the open. docs/NIGHTLORD_ADAPTERS_PLAN.md
            nightlord_group=any(p["NpcParamId"] in nightlords or 7500<=int(p["ModelName"][1:])<=7699 or p["ModelName"] in ("c4900","c4901") for p in parts)
            if nightlord_group and (len(parts)>24 or len({p["EntityData"]["Variation"] for p in parts})>1):
                reason="native Nightlord group mixes variants or exceeds actor budget"
            elif nightlord_group:
                pass
            elif any('"'+p["Name"]+'"' in riding for p in parts):
                reason="native riding relationship requires a dedicated encounter adapter"
            elif any(p["ModelName"] in ("c0100","c1000") and npcs.get(p["NpcParamId"],{}).get("hp",0)>1 for p in raw_parts):
                reason="native shared-health/helper contract requires a dedicated encounter adapter"
            elif len(parts)>24 or len({p["EntityData"]["Variation"] for p in parts})>1:
                reason="native encounter mixes variants or exceeds actor budget"
            anchor=min(parts,key=lambda p:(p["EntityData"]["EntityID"],p["Name"]))
            if not nightlord_group and any(abs(p["Position"]["Y"]-anchor["Position"]["Y"])>6 or
                   math.hypot(p["Position"]["X"]-anchor["Position"]["X"],p["Position"]["Z"]-anchor["Position"]["Z"])>60 for p in parts):
                reason="source actors staged in separate spaces; phase adapter unavailable"
            if reason:
                excluded_contracts.append(dict(slot=path.name.split('.')[0]+"/"+str(group),reason=reason))
                continue
            ordered=[anchor,*sorted((p for p in parts if p is not anchor),key=lambda p:(p["ModelName"],p["NpcParamId"],p["Name"]))]
            signature=tuple(sorted((p["ModelName"],p["NpcThinkParamId"],p.get("CharaInitParamId",-1),
                                    npcs[p["NpcParamId"]].get("behaviorVariationId",0)) for p in ordered))
            groups.setdefault(signature,(path,group,ordered,nightlord_group))
    for signature,(path,group,parts,nightlord_group) in sorted(groups.items()):
        key=("native.nightlord." if nightlord_group else "native.encounter.")+hashlib.sha256(repr(signature).encode()).hexdigest()[:12]
        members=[]
        anchor=parts[0]["Position"]
        for index,p in enumerate(parts):
            id_=key if index==0 else key+f".member{index}"
            name=names.get(p["ModelName"],p["ModelName"])
            members.append(dict(id=id_,display_name=name,source_game="Nightreign",kind="boss",origin="existing",
                status="IMPLEMENTED_PENDING_USER_TEST",spawnable=True,native_ai=True,native_assets=True,
                health_bar_name=name,encounter_role="combat" if index==0 else "support",
                spawn=dict(model=p["ModelName"],npc_param=p["NpcParamId"],think_param=p["NpcThinkParamId"],
                           chara_init_param=p.get("CharaInitParamId",-1)),
                evidence=[path.name.split('.')[0]+"/"+str(group)],notes="Complete native source boss-group composition; gameplay verification pending."))
        main=members[0]
        counts=Counter(m["display_name"] for m in members)
        main["display_name"]=main["health_bar_name"]=" + ".join(name+(f" x{count}" if count>1 else "") for name,count in sorted(counts.items()))
        if len(members)>1:
            main["companions"]=[dict(id=member["id"],offset_m=[p["Position"]["X"]-anchor["X"],p["Position"]["Z"]-anchor["Z"]])
                                for member,p in zip(members[1:],parts[1:])]
        if nightlord_group:
            main["open_arena"]=True
            main["nightlord_encounter"]=True
            main["universal_exclude_reason"]="vanilla Nightlord encounter: custom designs only (no random placement)"
            for m in members[1:]:  # far-apart arena staging (Gladius's heads, Gnoster's pair): keep them within 12 m
                pass
            for c in main.get("companions",[]):
                d=math.hypot(*c["offset_m"])
                if d>12:
                    c["offset_m"]=[c["offset_m"][0]*12/d,c["offset_m"][1]*12/d]
        if len(members)>4 or any(math.hypot(p["Position"]["X"]-anchor["X"],p["Position"]["Z"]-anchor["Z"])>10 or
                                 npcs[p["NpcParamId"]].get("hitRadius",0)>2.5 or npcs[p["NpcParamId"]].get("hitHeight",0)>8 for p in parts):
            main["open_arena"]=True
        entries.extend(members)
    target = root / "data/poopreign/native_roster.json"
    target.write_text(json.dumps(dict(schema=1, entries=entries, excluded_contracts=excluded_contracts,
                    major_boss_models=sorted(boss_models)), indent=2) + "\n", encoding="utf8")
    return entries


def build_pools(defs, controllers):
    """Keep fights intact; independently classified ordinary species may also spawn alone."""
    incoming = defaultdict(set)
    later_phase = defaultdict(set)
    for id_, d in defs.items():
        children = [d.get("successor", {}).get("id"), *[c["id"] for c in d.get("companions", [])]]
        for child in children:
            if child:
                incoming[child].add(id_)
        if d.get("successor", {}).get("id"):
            later_phase[d["successor"]["id"]].add(id_)
    accepted, excluded = [], []
    scope_path = ROOT/"data/poopreign/enemy_placement_exceptions.json"
    scope = read(scope_path) if scope_path.exists() else {}
    encounter_only = scope.get("encounter_only", {})
    pre_night = scope.get("pre_night_reserves", {})
    signatures = set()
    for id_, d in sorted(defs.items()):
        c = controllers.get(id_, {})
        why = ""
        if id_ in encounter_only:
            why = encounter_only[id_]["reason"]
        elif id_ in pre_night:
            why = "Reserved for authored pre-boss approaches: " + pre_night[id_]["reason"]
        elif id_.startswith("hd2."):
            why = "Automaton invasion-only roster; requires an authored invasion"
        elif d.get("universal_exclude_reason"):
            why = d["universal_exclude_reason"]
        elif str(d.get("status", "")).upper() not in {"PLAYABLE","EXISTING","IMPLEMENTED_PENDING_USER_TEST","COMPLETE"}:
            why = "registry status is not available for combat"
        elif not d.get("spawnable") or not c.get("controller_loaded"):
            why = "not spawnable with a loaded combat controller"
        elif not c.get("independent_combat") or d.get("encounter_role", "combat") != "combat":
            why = "support/summon dependency"
        elif d.get("equivalent_to"):
            why = "alias of " + d["equivalent_to"]
        elif later_phase[id_]:
            # Only a fight's first phase is a lottery entry; its successors spawn
            # when it dies. A later phase never stands alone, even when its first
            # phase is unavailable (that whole fight is then simply absent).
            why = "later phase of " + ", ".join(sorted(later_phase[id_]))
        elif d.get("kind") != "enemy" and any(defs.get(parent, {}).get("spawnable") and controllers.get(parent, {}).get("controller_loaded")
                 for parent in incoming[id_]):
            why = "member/phase of " + ", ".join(sorted(incoming[id_]))
        elif d.get("kind") not in ("boss", "miniboss", "enemy"):
            why = "no independently classified combat role"
        if why:
            excluded.append(dict(registry=id_, reason=why))
            continue
        members, stack = set(), set()
        def visit(member):
            if member in stack:
                raise ValueError("cyclic phase/companion graph: " + member)
            if member in members:
                return
            if member not in defs or not controllers.get(member, {}).get("controller_loaded"):
                raise ValueError("unavailable phase/companion: " + member)
            stack.add(member)
            child_def = defs[member]
            successor = child_def.get("successor", {}).get("id")
            if successor:
                visit(successor)
            for child in child_def.get("companions", []):
                visit(child["id"])
            stack.remove(member)
            members.add(member)
        try:
            visit(id_)
        except ValueError as error:
            excluded.append(dict(registry=id_, reason=str(error)))
            continue
        # Explicit aliases may be absent; identical spawn compositions still get only one vote.
        boss = any(defs[m].get("kind") in ("boss", "miniboss") for m in members)
        signature = ("boss" if boss else "enemy", tuple(sorted((defs[m].get("spawn", {}).get("model"),
                                  defs[m].get("spawn", {}).get("npc_param"),
                                  defs[m].get("spawn", {}).get("think_param")) for m in members)))
        if signature in signatures:
            excluded.append(dict(registry=id_, reason="duplicate spawn composition"))
            continue
        signatures.add(signature)
        bar = d.get("health_bar_name", d.get("display_name", id_)) if boss else ""
        pools = ["boss", "field_boss", "poi"] if boss else ["enemy", "poi", "roaming"]
        if bar:
            pools += ["night1", "night2"]
        accepted.append(dict(id="universal." + id_, name=d.get("display_name", id_),
            difficulty=1.0, rating_basis="universal: no workbook difficulty weighting", weight=1,
            enabled=True, status="IMPLEMENTED", pools=pools, health_bar=bar,
            canonical_registry=id_, members=sorted(members),
            spawn=dict(stages=[dict(phase="main", trigger="start", actors=[dict(id=id_, count=1, required=True)])])))
    return accepted, excluded


def custom_night_bosses(config, workbook_entries):
    """Owner-designed Night bosses from the workbook's "Night Bosses" sheet.

    Off until config.json universal.custom_night_bosses is enabled AND an entry is
    allowed by id in `include` ("*" = every implemented row). Each allowed design is
    one more vote (weight 1) in its Night 1/2 pool only; it never fills field/POI
    boss slots. Returns (entries, skipped) so the package report names every row.
    """
    from nightlord_designs import legacy_transfers
    transfers = legacy_transfers()
    cfg = config.get("universal", {}).get("custom_night_bosses", {})
    if not cfg.get("enabled"):
        return [], []
    include = set(cfg.get("include", []))
    accepted, skipped = [], []
    for e in workbook_entries:
        if e["id"] in transfers or e.get("migrated_to"):
            skipped.append(dict(encounter=e["id"], reason="reserved for custom final Nightlord design " + str(transfers.get(e["id"], e.get("migrated_to")))))
            continue
        if e.get("category") != "night" or not e["id"].startswith("night."):
            continue
        if "*" not in include and e["id"] not in include:
            continue
        nights = [p for p in e.get("pools", []) if p in ("night1", "night2")]
        if not nights:
            skipped.append(dict(encounter=e["id"], reason="workbook row names no Night 1/2 pool"))
            continue
        accepted.append({**e, "id": "custom." + e["id"], "workbook_id": e["id"], "weight": 1,
                         "rating_basis": "workbook custom Night boss (universal weight 1)",
                         "pools": ["boss", *nights], "night_only": True,
                         "health_bar": e.get("health_bar") or e["name"]})
    missing = sorted(include - {"*"} - {e["id"] for e in workbook_entries})
    skipped += [dict(encounter=id_, reason="moved to custom final Nightlord design " + transfers[id_] if id_ in transfers else "not in data/poopreign/pools/encounters.json (rebuild it from the workbook)")
                for id_ in missing]
    return accepted, skipped


if __name__ == "__main__":
    entries = generate_native_roster()
    print(f"Generated {len(entries)} native registry entries from actual hostile placements")
