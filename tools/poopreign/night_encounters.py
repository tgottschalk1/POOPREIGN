"""Health-led Night 1/2 encounter authoring; never installs or starts a game."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re

import boss_review
import universal_pools as pools
import night_approaches

ROOT = pools.ROOT

# Reviewed composition choices, not a random roll. Existing duos/trios and
# summoners keep their complete contracts rather than receiving a third boss.
PAIRS = [
    (1, "Parish and Abyss", "ds1.bell_gargoyles", "review.native.fa8ddb21bb5a9f81",
     "Light gargoyle encounter with the native Artorias; retain the requested native version."),
    (1, "Depths of Izalith", "review.native.bcb453b4d676b4fc", "review.native.7ff0376bf0dcc61a",
     "Two lower-rated native DS1 monsters; slow body pressure and a mobile melee threat."),
    (1, "Ornstein and Smough", "ds1.ornstein", "ds1.smough",
     "Owner's requested Night 1 duo, not two separate encounters. Survivor power-up still needs its complete adapter."),
    (1, "Irithyll's Rulers", "ds3.aldrich", "ds3.pontiff_sulyvahn",
     "Two lower-rated DS3 bosses: melee pressure plus ranged area denial. Preserve Pontiff's own phantom rules."),
    (1, "Boreal Outriders", "ds3.vordt", "review.native.33055adbace0cb18",
     "Vordt has very little health; pair him with native Dancer instead of inflating his solo health."),
    (1, "Moonlight and Lightning", "er.rennala", "sekiro.genichiro",
     "Two lower-rated Night 1 picks; caster plus swordsman. Intentional crossover with fixed, source-separated approach groups."),
    (2, "The Last Flame and the Abyss", "ds1.gwyn", "ds1.manus",
     "Owner's latest easy-Gwyn example: a simultaneous Gwyn/Manus duo in Night 2. Manus moves from its earlier Night 1 note for this pairing."),
    (2, "Fathers and Watchers", "ds3.abyss_watchers", "sekiro.owl_father",
     "Two lighter Night 2 fights, retaining Watchers' full fire phase and Owl's own mechanics. No extra HP inflation."),
    # 2026-11-16 DS1 roster import: owner delegated the night designs ("come up with your own nightbosses"); the
    # Sanctuary Guardian duo is the owner's suggestion. Same-key pairs spawn two copies of one boss.
    (1, "Sanctuary Guardians", "ds1.sanctuary_guardian", "ds1.sanctuary_guardian",
     "Owner's suggestion: the Sanctuary Guardian with a copy of itself. Two chimera bodies, lightning and poison breath from two angles."),
    (1, "Witch and Dragon", "ds1.quelaag", "ds1.kalameet",
     "Two fire breathers too light to carry a night alone (Quelaag 2,214 HP, Kalameet 3,704 HP): lava spit / spray from the witch, breath and fire lines from the dragon."),
    (2, "The Four Kings", "ds1.four_kings", "ds1.four_kings",
     "Two Kings at once as the stand-in for the source's stacking Kings (a new King every 40 s with a shared pool is not implemented)."),
    (2, "Archives of Anor Londo", "ds1.seath", "ds1.gwyndolin",
     "Seath's crystal body pressure with Gwyndolin's ranged moonlight magic; both served Gwyn and are too light to carry a Night 2 alone."),
]

UNSPECIFIED_NIGHTS = {
    "review.native.7ff0376bf0dcc61a": 1, "review.native.bcb453b4d676b4fc": 1,
    "review.native.fa8ddb21bb5a9f81": 1, "review.native.95d3dfe325a9510c": 1,
    "review.native.33055adbace0cb18": 1, "review.native.3d2ddec9516edf3a": 2,
    "review.native.633f3e125d35fea2": 2, "granny.granny": 2,
}

# Editorial pressure references from the project's documented mechanics. These
# are deliberately separate from source progression and are not measured scores.
PRESSURE = {
    "ds1.gwyn": 3, "ds1.bell_gargoyles": 5, "ds1.manus": 6,
    "ds3.vordt": 4, "ds3.pontiff_sulyvahn": 8, "ds3.aldrich": 7,
    "ds3.midir": 8, "ds3.sister_friede": 9, "ds3.slave_knight_gael": 8,
    "ds2.ruinsentinels": 7, "ds2.lookingglassknight": 7,
    "er.malenia": 9, "er.maliketh": 8, "er.bayle": 9,
    "er.messmer": 9, "er.consort_radahn": 9, "er.rellana": 8,
    "granny.granny": 8, "minecraft.ender_dragon": 7, "minecraft.wither": 7,
    "mhw.fatalis": 9, "mhw.rathalos": 7, "mhw.nergigante": 8,
    "mhw.vaal_hazak": 8, "mhw.xeno_jiiva": 8,
    "ror2.brother": 9, "ror2.voidraidcrab": 9,
    "sekiro.corrupted_monk": 7, "sekiro.genichiro": 7, "sekiro.headless_ape": 7,
    "sekiro.isshin_sword_saint": 9, "sekiro.owl_father": 8, "valheim.moder": 7,
    "review.native.fa8ddb21bb5a9f81": 7, "review.native.33055adbace0cb18": 7,
    "ds1.sanctuary_guardian": 6, "ds1.quelaag": 6, "ds1.kalameet": 8, "ds1.four_kings": 7,
    "ds1.seath": 7, "ds1.gwyndolin": 6,
    "review.native.633f3e125d35fea2": 8,
}


class HealthAudit:
    def __init__(self, build):
        self.defs = pools.definitions()
        self.rows = {(r["param"], r["id"]): r for r in pools.read(build / "spec.json")["rows"]}
        self.base = {"NpcParam": {r["id"]: r["fields"] for r in pools.read(
            ROOT / "extracted/nightreign/params/NpcParam.json")["rows"]},
            "SpEffectParam": {r["id"]: r["fields"] for r in pools.read(
                ROOT / "extracted/nightreign/params/SpEffectParam.json")["rows"]}}
        self.base["NpcParam"].update({r["id"]: r["fields"] for r in pools.read(
            ROOT / "extracted/scaling/frozen_base_npcs.json")["rows"]})
        self.cache = {}

    def fields(self, param, id_, path=()):
        key = (param, id_)
        if key in self.cache:
            return self.cache[key]
        if key in path:
            raise ValueError("Cyclic param templates")
        row = self.rows.get(key)
        base = self.base[param].get(id_, {})
        if row:
            parent = row.get("copy_from", id_)
            if parent != id_:
                base = self.fields(param, parent, (*path, key))
            base = {**base, **row.get("set", {})}
        self.cache[key] = base
        return base

    def actor_hp(self, id_):
        d = self.defs[id_]
        npc = d.get("spawn", {}).get("npc_param")
        f = self.fields("NpcParam", npc)
        if not f.get("hp"):
            raise ValueError("Missing measured NPC health: " + id_)
        rate, applied = 1.0, []
        for effect in sorted({f.get(f"spEffectID{i}", -1) for i in range(32)}):
            if effect <= 0:
                continue
            e = self.fields("SpEffectParam", effect)
            # Day/depth/party effects require runtime context, not an assumed
            # product of every conditional rate declared in the NPC template.
            if e.get("bGameClearBonus", 0):
                continue
            factor = e.get("maxHpRate", 1)
            if factor != 1:
                if factor <= 0:
                    raise ValueError("Invalid permanent HP effect: " + str(effect))
                rate *= factor
                applied.append(dict(effect=effect, max_hp_rate=factor))
        return dict(registry=id_, npc=npc, base_hp=f["hp"], permanent_hp_rate=rate,
                    effective_hp=round(f["hp"] * rate, 2), hp_effects=applied)

    def fight_hp(self, roots, required_phases=()):
        actors = []

        def visit(id_, fraction=1.0, path=()):
            if id_ in path:
                raise ValueError("Cyclic encounter: " + id_)
            d = self.defs[id_]
            a = self.actor_hp(id_)
            successor = d.get("successor", {})
            threshold = float(successor.get("at_hp_ratio", 0)) if successor.get("id") else 0.0
            # Shared/carry-HP phase hand-offs spend only their portion of one
            # health pool; fresh phase bars add a new pool. Never sum full bars
            # for both sides of a shared-HP switch (Gael, Maliketh, etc.).
            spent = max(0.0, fraction - threshold)
            a["damage_budget_hp"] = round(a["effective_hp"] * spent, 2)
            a["entry_fraction"], a["exit_fraction"] = fraction, threshold
            actors.append(a)
            for c in d.get("companions", []):
                visit(c["id"], path=(*path, id_))
            if successor.get("id"):
                visit(successor["id"], max(.01, threshold) if successor.get("carry_hp") else 1.0,
                      (*path, id_))

        for root in roots:
            visit(root)
        for id_ in required_phases:
            if id_ not in {a["registry"] for a in actors}:
                visit(id_)
        return round(sum(a["damage_budget_hp"] for a in actors), 2), actors


def rating(hp, progression, pressure=5.0, adjustment=0.0):
    hp_score = min(10.0, max(1.0, 1 + 2.2 * math.log2(1 + hp / 1200)))
    value = min(10.0, max(1.0, .70 * hp_score + .20 * progression + .10 * pressure + adjustment))
    return round(value, 2), round(hp_score, 2)


def boss_ratings(audit):
    review = pools.read(boss_review.POLICY)["review"]["resolved_choices"]
    old = pools.read(ROOT / "data/poopreign/difficulty_ratings.json")["entries"]
    records = {}
    for key, r in review.items():
        if not set(r["roles"]) & {"night1", "night2", "nightboss"} or r.get("selection_alias_of"):
            continue
        # A review row may list several stat variants of the same native fight.
        # Use the same first contract as the design; they are alternatives.
        hp, actors = audit.fight_hp(r["source_registry_ids"][:1], r.get("required_phase_registry_ids", []))
        root = audit.defs[r["source_registry_ids"][0]]
        profile = root.get("spawn_difficulty", old.get(root["id"], {}))
        progression = profile.get("rating")
        if not isinstance(progression, (float, int)):
            raise ValueError("Missing source-progression reference: " + key)
        pressure = float(PRESSURE.get(key, 6))
        adjustment = -1.0 if key == "ds1.gwyn" else 0.0
        score, hp_score = rating(hp, progression, pressure, adjustment)
        blockers = []
        for a in actors:
            d = audit.defs[a["registry"]]
            if d.get("status") not in boss_review.AVAILABLE:
                blockers.append(a["registry"] + ": " + d.get("status", "UNKNOWN"))
        if r.get("phase_integration_status"):
            blockers.append("Native Nameless King complete phase hand-off requires verification")
        if root.get("spawn", {}).get("model") == "c7930":
            blockers.append("Complete Demon Prince phase/encounter contract remains unverified; do not substitute just the first demons")
        records[key] = dict(review_id=key, name=r["name"], game=r["game"], owner_roles=r["roles"],
            preserve_existing_vanilla_fight=bool(r.get("preserve_existing_placement") and r.get("provenance") == "vanilla_nightreign"),
            registry_roots=r["source_registry_ids"], source_progression_rating=progression,
            chosen_registry_root=r["source_registry_ids"][0],
            source_progression=profile.get("source_progression", ""),
            neutral_fight_hp=hp, health_rating=hp_score, revised_rating=score,
            mechanics_reference=pressure, owner_adjustment=adjustment,
            mechanics_basis="Editorial reference from documented project mechanics/phase contracts and owner feedback; independently editable, not a reused progression score or a measured challenge value.",
            health_coverage="known_registered_bodies_only" if blockers else "registered_full_fight_contract",
            rating_confidence="static_health_estimate_not_a_gameplay_measurement",
            basis="70% corrected full-fight HP, 20% previous source-progression reference, 10% mechanics reference. Gwyn -1: owner's easy-boss feedback. Source conversion and permanent HP effects included; shared HP counted once.",
            actors=actors, blockers=sorted(set(blockers)), notes=r["notes"])
    return records


def make_encounters(records, audit):
    used, encounters = set(), []

    def append(night, name, keys, rationale):
        if any(k in used for k in keys):
            raise ValueError("A selected boss was added to two encounter votes")
        used.update(keys)
        bosses = [records[k] for k in keys]
        keep_native = len(bosses) == 1 and bosses[0].get("preserve_existing_vanilla_fight", False)
        hp = sum(b["neutral_fight_hp"] for b in bosses)
        cap = 10000 if night == 1 else 18000
        hp_multiplier = 1.0 if keep_native else min(1., cap / hp)
        groups = sorted({b["game"] for b in bosses})
        blockers = [x for b in bosses for x in b["blockers"]]
        wave = [dict(id=k,count=n,required=True) for k,n in night_approaches.SUGGESTIONS[name]]
        if keep_native:
            wave = []  # Existing vanilla scripting owns its approach and boss.
        for a in wave:
            d = audit.defs[a["id"]]
            if d.get("status") not in boss_review.AVAILABLE or not d.get("spawnable"):
                blockers.append("Approach actor unavailable: " + a["id"])
        if name == "Ornstein and Smough":
            blockers.append("Ornstein/Smough survivor power-up and shared source encounter are incomplete")
        score, _ = rating(hp * hp_multiplier, max(b["source_progression_rating"] for b in bosses),
                          max(b["mechanics_reference"] for b in bosses))
        if len(keys) > 1:
            score = min(10., round(score + .5, 2))
        # Native stat variants of one composition are alternatives, not actors
        # to spawn together. Their first stable contract supplies the whole fight.
        actors = [dict(id=b["registry_roots"][0], count=1, required=True,
                       offset=[0 if len(bosses) == 1 else -6 if i == 0 else 6, 0])
                  for i, b in enumerate(bosses)]
        notes = [rationale]
        if keep_native:
            notes = ["Retain the existing vanilla Night fight identity, approach, health, HUD and scripting. This row records that encounter; do not create another imported copy or lottery vote."]
        if any(g in groups for g in ("Monster Hunter: World", "Granny")):
            notes.append("Source game has no suitable ordinary imported wave actors: the listed native wildlife/horror approach is an explicit crossover, not invented MHW/Granny content.")
        if name == "Looking Glass Knight":
            notes.append("Keep the existing shield-ritual phantom summons. This is already a boss-and-adds encounter, so no extra primary boss is added.")
        if name in ("Headless Ape Duo", "Ruin Sentinel (Yahim)"):
            notes.append("Existing companion contract already supplies the requested duo/trio; do not add another primary boss.")
        if hp_multiplier < 1:
            notes.append("HP cap applies only to this night encounter, across all phases/companions; field and POI variants keep separate tuning. Attack receives no extra night-encounter buff.")
        encounters.append(dict(
            id=f"curated.night{night}." + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"),
            name=name, night=night, review_ids=keys, bosses=[b["name"] for b in bosses],
            difficulty=score, neutral_source_fight_hp=round(hp),
            planned_neutral_fight_hp=round(hp * hp_multiplier),
            encounter_hp_multiplier=round(hp_multiplier, 6), hp_cap=None if keep_native else cap,
            primary_boss_count=len(keys), simultaneous=len(keys) > 1,
            preserve_existing_vanilla_fight=keep_native,
            health_bar=(dict(mode="preserve_native") if keep_native else
                        dict(mode="shared_per_round", show_future=False, suppress_individual=True)),
            stages=[dict(phase="approach", trigger="start", actors=wave),
                    dict(phase="boss", trigger="previous_cleared", actors=actors)],
            preserve_source_successors_and_companions=True, encounter_attack_multiplier=1.0,
            blockers=sorted(set(blockers)), ready_for_compilation=not blockers,
            runtime_enabled=False, notes=" ".join(notes)))

    for night, name, a, b, rationale in PAIRS:
        append(night, name, [a, b], rationale)
    for key, r in records.items():
        if key in used:
            continue
        night = 1 if "night1" in r["owner_roles"] else 2 if "night2" in r["owner_roles"] else UNSPECIFIED_NIGHTS[key]
        rationale = ("Plan the complete source fight as a solo encounter once its source/phase hold is cleared; incomplete body HP is not its final rating."
                     if r["blockers"] else "Complete solo fight: adequate health/mechanics for this tier; preserve its own phases and helpers.")
        append(night, r["name"], [key], rationale)
    if used != set(records):
        raise ValueError("Night roster coverage mismatch")
    return sorted(encounters, key=lambda e: (e["night"], e["name"].casefold()))


def export_workbook(encounters, records):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, headers, rows):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in rows:
            ws.append(row)
        ws.freeze_panes = "C2"
        ws.sheet_view.showGridLines = False
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="243B53")
            cell.font = Font(color="FFFFFF", bold=True)
        for column in ws.columns:
            header = column[0].value
            width = 80 if header in ("Notes", "Blockers", "Method", "Your encounter notes") else 55 if header in ("Encounter", "Boss", "Bosses", "Enemy wave") else 22
            ws.column_dimensions[column[0].column_letter].width = width
        for cells in ws.iter_rows(min_row=2):
            for cell in cells:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        table = Table(displayName=name.replace(" ", "") + "Table", ref=ws.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(table)

    for night in (1, 2):
        sheet(f"Night {night}", ["Encounter", "Bosses", "Source HP", "Planned HP", "HP multiplier", "Rating",
                                "Enemy wave", "State", "Notes", "Blockers", "Encounter ID", "Your encounter notes"],
              [[e["name"], " + ".join(e["bosses"]), e["neutral_source_fight_hp"], e["planned_neutral_fight_hp"],
                e["encounter_hp_multiplier"], e["difficulty"],
                "Existing vanilla approach" if e.get("preserve_existing_vanilla_fight") else "; ".join(f"{a['count']} x {a['id']}" for a in e["stages"][0]["actors"]),
                "Retain existing vanilla Night 1" if e.get("preserve_existing_vanilla_fight") else "Content held" if e["blockers"] else "Design complete; not installed", e["notes"],
                "; ".join(e["blockers"]), e["id"], ""] for e in encounters if e["night"] == night])
    sheet("Boss ratings", ["Boss", "Game", "Known fight HP", "Health rating", "Old progression rating", "Revised rating",
                           "Owner adjustment", "Notes", "Blockers"],
          [[r["name"], r["game"], round(r["neutral_fight_hp"]), r["health_rating"], r["source_progression_rating"],
            r["revised_rating"], r["owner_adjustment"], r["notes"], "; ".join(r["blockers"])]
           for r in sorted(records.values(), key=lambda r: (r["game"], r["name"]))])
    sheet("Method", ["Topic", "Method"], [
        ["Scope", "All selected Night 1/2 candidates are covered once. Selected Nightlords remain separate. HD2 excluded. Explicit owner role corrections are recorded in the selection workbook; other choices and notes are preserved. Margit retains its existing vanilla fight."],
        ["Difficulty", "70% corrected full-fight HP, 20% existing progression reference, 10% mechanics reference. Progression/mechanics remain editorial estimates, not measured challenge. Gwyn -1 follows owner feedback."],
        ["Health", "NPC HP with permanent source HP effects; exclude conditional day/depth/party effects. Count only the spent portion of shared-health phases and each fresh bar once. Dynamic healing/summons can add pressure beyond this static estimate."],
        ["Pairs", "Low reference cutoff: about 6.8 for Night 1 and 7.2 for Night 2. Pair compatible lighter bosses; existing duos/trios and shield-summon encounters retain their contracts. Native Artorias is a slightly stronger partner for the very light Gargoyles."],
        ["Night caps", "Proposed solo neutral health caps: 10,000 Night 1; 18,000 Night 2. These only reduce inflated encounters, never inflate a low-HP pair. Scale the entire encounter consistently across phases; field/POI tuning remains separate. Caps are design values, not yet installed."],
        ["Duo pressure", "Encounter rating includes a provisional +0.5 for overlapping primary bosses. Mechanics, healing, range, arena size and approach groups still need gameplay calibration."],
        ["Waves", "Fixed enemy groups clear before bosses arrive. Source-separated groups for crossovers. MHW and Granny lack suitable ordinary imported wave actors; their listed native approaches are intentional crossovers."],
        ["Installed correction", "Generic template x1.58 HP/x1.5 attack removed for affected imports. Genuine ER source scaling preserved. TUNG 1 base HP; HD2 unchanged. Existing encounter selections preserved. No game launched."],
        ["Source holds", "PARTIAL imports, survivor transformations, Nameless King and Demon Prince phase contracts remain held. Their HP covers known registered bodies only; incomplete totals do not establish the full fight's challenge. A design or rating never enables missing content."],
    ])
    output = ROOT / "docs/Nightreign_Night_Encounters.xlsx"
    if output.exists():
        raise FileExistsError("Preserve owner edits; choose a new workbook output before regenerating")
    wb.save(output)


def write_report(encounters):
    lines = ["# Curated Night 1 and Night 2 encounters", "",
             "Every selected ordinary night boss is used once. Eight explicit duo designs include the owner's Ornstein/Smough pair. Nightlord selections remain separate.",
             "Explicit owner role corrections are recorded in the review workbook; other choices and notes are preserved. Margit records its existing vanilla Night 1 encounter, without a new imported fight, approach or scaling change. These designs and encounter HP caps are not installed; the general stat correction and one-HP TUNG are installed.", "",
             "Health is corrected NPC HP plus permanent effects, with shared phase HP counted once. Ratings use 70% health, 20% progression reference and 10% mechanics reference. They are static estimates, not playtest results.",
             "Night 1 has a proposed 10,000 neutral-HP cap and Night 2 an 18,000 cap. Caps only reduce health; low-HP pairs are not inflated. Day/party scaling is separate.", ""]
    for night in (1, 2):
        group = [e for e in encounters if e["night"] == night]
        lines += [f"## Night {night} — {len(group)} encounters", "",
                  "| Encounter | Source HP | Planned HP | Rating | State |", "| --- | ---: | ---: | ---: | --- |"]
        for e in group:
            state = "Retain existing vanilla fight" if e.get("preserve_existing_vanilla_fight") else "HELD: source content/phase contract" if e['blockers'] else "Design complete"
            lines.append(f"| {e['name']} | {e['neutral_source_fight_hp']:,} | {e['planned_neutral_fight_hp']:,} | {e['difficulty']:.2f} | {state} |")
        lines.append("")
    lines += ["## Pairing choices and source holds", ""]
    for e in encounters:
        if e["primary_boss_count"] > 1 or e["blockers"]:
            lines += [f"- **{e['name']}**: {e['notes']}"]
            if e["blockers"]:
                lines += ["  Hold: " + "; ".join(e["blockers"])]
    lines += ["", "Full waves, per-encounter HP multipliers, source successors/companions, exact source IDs and notes are in `data/poopreign/night_encounters.json` and `docs/Nightreign_Night_Encounters.xlsx`.",
              "Permanent effect IDs, NPC IDs, phase fractions, HP evidence and previous progression references are recorded per actor in `data/poopreign/night_boss_ratings.json`.", ""]
    (ROOT / "docs/NIGHT_ENCOUNTER_DESIGNS.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scaling-build", type=Path, required=True)
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--keep-workbook", action="store_true",
                        help="Regenerate the design JSON / report but leave the owner's night workbook (and its notes) untouched")
    args = parser.parse_args()
    if not args.audit_only and not args.keep_workbook and (ROOT / "docs/Nightreign_Night_Encounters.xlsx").exists():
        raise FileExistsError("Preserve the existing night workbook and its owner notes before generating another")
    audit = HealthAudit(args.scaling_build)
    records = boss_ratings(audit)
    output = ROOT / "data/poopreign/night_boss_ratings.json"
    output.write_text(json.dumps(dict(schema=1, method="corrected_neutral_full_fight_health_v1",
        scaling_build=str(args.scaling_build), entries=records), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not args.audit_only:
        encounters = make_encounters(records, audit)
        plan = dict(schema=1, status="designed_not_installed", runtime_enabled=False,
                    health_caps={"night1": 10000, "night2": 18000},
                    selected_boss_count=len(records), encounters=encounters)
        (ROOT / "data/poopreign/night_encounters.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if not args.keep_workbook:
            export_workbook(encounters, records)
        write_report(encounters)
        print("Encounters:", dict(Counter(e["night"] for e in encounters)),
              "Held:", sum(bool(e["blockers"]) for e in encounters))
    for key, r in records.items():
        print(f"{key}: {r['neutral_fight_hp']:,.0f} HP; {r['revised_rating']:.2f}; {r['owner_roles']}")
    print(f"{len(records)} unique selected night bosses rated; no runtime pool or installation changes.")


if __name__ == "__main__":
    main()
