"""Apply the owner's 2026-11-02 play-test revisions, preserving source archives."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import shutil

import difficulty
import nightlord_designs as nd
import universal_pools as pools

TUNG = "encounter.tung_guest"
HEADLESS = "encounter.headless_sword_ape"
PEST = "vanilla.nightlord.sentient_pest_gnoster"
HEOLSTOR = "vanilla.nightlord.night_aspect_heolstor"
STRAGHESS = "vanilla.nightlord.dreglord_straghess"
BALANCERS = "vanilla.nightlord.balancers_harmonia"


def a(id_, count=1):
    return dict(id=id_, count=count)


def missing(name, count=1, hint=None):
    return dict(missing=name, count=count, **(dict(planned_registry=hint) if hint else {}))


def stage(actors, trigger="start", phase="main", **rules):
    return dict(actors=actors, trigger=trigger, phase=phase, **rules)


def install_aliases():
    """Registry aliases only: reuse installed assets/rows; no lottery votes."""
    catalog_path = nd.ROOT / "data/enemies.json"
    catalog = pools.read(catalog_path)
    defs = pools.definitions()
    ratings = difficulty.read(difficulty.RATINGS)["entries"]
    for id_, base, name, overrides in [
        (TUNG, "tung.tung_tung_tung_sahur", "Tung Tung Tung Sahur", dict(tung_replace_on_hit=False)),
        (HEADLESS, "sekiro.guardian_ape_headless", "Headless Sword Ape", {}),
        ("encounter.brown_ape", "sekiro.brown_ape", "Brown Ape", {}),
        ("encounter.god_devouring_serpent", "er.rykard.serpent", "God-Devouring Serpent", dict(single_source_phase=True)),
    ]:
        original = next(e for e in catalog["entries"] if e["id"] == base)
        profile = deepcopy(defs[base].get("spawn_difficulty") or ratings[base])
        # Explicit owner-selected source phase, without promoting the original
        # helper into the randomizer. Existing source progression is retained.
        profile.pop("integration_hold", None)
        profile.pop("integration_note", None)
        profile.update(role="boss", basis=profile["basis"] + "; owner-authored encounter-only alias; not a randomizer vote")
        record = dict(id=id_, definition=original["definition"], display_name=name,
                      source_game=defs[base]["source_game"], kind="boss", origin=defs[base].get("origin", "imported"),
                      status=defs[base]["status"], spawnable=True, encounter_role="combat", equivalent_to=base,
                      authored_only=True, spawn_difficulty=profile, **overrides)
        previous = next((e for e in catalog["entries"] if e["id"] == id_), None)
        if previous is None:
            catalog["entries"].append(record)
        else:
            previous.update(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf8")


def revise(document):
    doc = deepcopy(document)
    if doc.get("policy", {}).get("owner_playtest_revision") == 1:
        return doc
    defs = pools.definitions()
    entries = doc["entries"]
    by_name = {e["name"]: e for e in entries}
    originals = {e["id"]: deepcopy(e) for e in entries}
    for e in entries:
        e["placement"] = "custom_nightlord"
        e.setdefault("revision_archive", []).append(dict(reason="Owner play-test redesign", prior_stages=deepcopy(e["stages"]), prior_name=e["name"]))
        # At most four approach enemies in total, across every preliminary wave.
        pres = [s for s in e["stages"] if s.get("phase") == "pre_boss"]
        if pres:
            keep = pres[0]
            values = keep["actors"][:4]
            for n, actor in enumerate(values):
                actor["count"] = 4 // len(values) + (n < 4 % len(values))
            keep["actors"] = values
            keep.pop("repeat", None)
            e["stages"] = [keep, *[s for s in e["stages"] if s.get("phase") != "pre_boss"]]
        e["notes"] += "\nOwner play-test revision: approach groups reduced to at most four total. Main-fight exact counts remain explicit."

    def set_main(name, stages):
        e = by_name[name]
        e["stages"] = [*[s for s in e["stages"] if s.get("phase") == "pre_boss"], *stages]

    for name in ("Pillager Raid", "Black Forest Army", "Bell Gargoyles", "Impocalypse", "Bugged Out", "The Worm Problem", "The Swordmasters", "The Abyss"):
        assert name in by_name
    for name in ("Pillager Raid", "Black Forest Army", "Bell Gargoyles", "Impocalypse", "Bugged Out", "The Worm Problem"):
        by_name[name].update(placement="night2", difficulty=8.5)
    # Swordmasters remains a final, as explicitly requested.
    set_main("Pillager Raid", [stage([a("minecraft.evoker"), a("minecraft.pillager", 4), a("minecraft.ravager")]),
                              stage([a("minecraft.pillager", 4), a("minecraft.ravager")], "delay", delay_s=15)])
    set_main("Black Forest Army", [stage([a("valheim.elder"), a("valheim.greydwarf", 2), a("valheim.greydwarf_brute"), a("valheim.greydwarf_shaman")])])
    set_main("Bell Gargoyles", [stage([a("ds1.bell_gargoyles")]), stage([a("ds1.bell_gargoyles")], "health_below", of="ds1.bell_gargoyles", fraction=.5)])
    set_main("Impocalypse", [stage([a("ror2.impboss"), a("ror2.imp", 3)])])
    pest = missing("Complete Sentient Pest / Gnoster fight adapter", hint=PEST)
    for name in ("Bugged Out", "The Bug Kingdom"):
        main = next(s for s in by_name[name]["stages"] if s.get("phase") == "main")
        main["actors"].append(deepcopy(pest))
        for actor in main["actors"]:
            if actor.get("id") in ("ror2.beetle", "ror2.imp"):
                actor["count"] = 2
    by_name["The Bug Kingdom"].update(placement="night1", difficulty=6.5)
    by_name["Solar Catastrophe"].update(placement="night1", difficulty=6.5)
    set_main("Solar Catastrophe", [stage([a("ror2.grandparent"), a("ror2.magmaworm"), a("ror2.lemurian", 2)])])

    set_main("The Swordmasters", [stage([a("sekiro.isshin_sword_saint"), a("sekiro.genichiro")]),
                                 stage([a("er.malenia"), a(HEADLESS)], "previous_cleared"),
                                 stage([a("ds3.soul_of_cinder"), a("ds1.gwyn")], "previous_cleared")])
    set_main("The Abyss", [stage([a("ds1.manus"), a("ror2.voidraidcrab"), a("ds1.artorias"), a("minecraft.wither")])])
    final_ids = ["ds1.gwyn", "ds2.nashandra", "ds2.aldia", "ds3.soul_of_cinder", "ds3.sister_friede", "ds3.slave_knight_gael",
                 "sekiro.isshin_sword_saint", "sekiro.isshin_ashina", "ror2.brother", "ror2.voidraidcrab", "minecraft.ender_dragon",
                 "er.radagon", "er.consort_radahn", "valheim.fader", HEOLSTOR, STRAGHESS]
    finals = [stage([a(i) if i in defs else missing(i, hint=i)], "start" if n == 0 else "previous_cleared") for n,i in enumerate(final_ids)]
    for name in ("The Final Exam", "Eat My Butthole"):
        set_main(name, deepcopy(finals))
        by_name[name]["description"] = "Every base-game / expansion final boss in the imported-game roster, in consecutive complete fights, including Heolstor and Straghess. Missing final-boss imports remain explicit blockers."
    ashina = next(s for s in by_name["Ashina Palace Army"]["stages"] if s.get("phase") == "main")
    ashina["actors"] += [a("sekiro.demon_of_hatred"), a("sekiro.blazing_bull")]
    ashina.update(trigger="delay", delay_s=8, survivors_join=True)

    demon_ids = sorted(i for i,d in defs.items() if d.get("spawnable") and "demon" in d.get("display_name", "").lower()
                       and str(d.get("status", "")).upper() != "DUPLICATE"
                       and not d.get("equivalent_to") and d.get("kind") in ("boss", "miniboss") and i.startswith(("ds1.","ds2.","ds3.","sekiro.")))
    demon_ids += ["native.encounter.8fbe1f3bf37e", "native.encounter.4385150484ed"]
    demon_missing = [missing("DS3 Stray Demon source encounter", hint="ds3.stray_demon"),
                     missing("Demon in Pain + Demon from Below -> Demon Prince complete source encounter", hint="ds3.demon_prince")]
    set_main("Demon Princes", [stage([*[a(i) for i in dict.fromkeys(demon_ids)], *demon_missing])])
    malenia = [stage([a("er.malenia", 3)]), stage([a("er.malenia", 3)], "previous_cleared")]
    set_main("Oops! All Malenias", malenia)
    family = [a("ds1.gwyn"), a("native.encounter.f71ccc1185a5"), a("ds1.sif"), a("ds1.ornstein"), a("ds1.smough")]
    set_main("The Family Reunion", [stage(family)])
    lineage = ["ds1.asylum_demon", "ds1.stray_demon", "ds1.demon_firesage", "ds1.asylum_demon", "ds1.stray_demon", "ds1.demon_firesage", "ds1.asylum_demon", "ds1.demon_firesage"]
    branches = [dict(parent=lineage[n], at_depth=n, spawn=[a(lineage[n+1], 2)]) for n in range(7)]
    set_main("Fat Cuck Nesting Doll", [stage([a(lineage[0])], branches=branches)])
    goblins = by_name["Silly Goblin EXTREME"]
    goblins["name"] = "Silly Goblin Party!"
    goblins["stages"] = [stage([a("valheim.fuling", 50)], repeat=10, intermission=dict(actors=[a(TUNG)], between_waves=True))]
    goblins["description"] = "10 waves of 50 Fulings, with one Tung Tung Tung Sahur between adjacent waves (nine Tungs). No random boss replacement."
    for s in by_name["Radahn's Daycare"]["stages"]:
        if s.get("phase") == "main":
            next(x for x in s["actors"] if x.get("id") == "er.starscourge_radahn")["count"] = 2
    midras = [stage([a("er.midra")]), stage([a("er.midra")], "previous_cleared")]
    midras += [stage([a("er.midra")], "health_below", of="er.midra", fraction=.5) for _ in range(5)]
    set_main("The Lord of Frenzied Flame", midras)
    ruins = by_name["Demon Ruins"]
    ruins.update(placement="poi", difficulty=8, rare_probability=.01)
    furnace = next(s for s in by_name["Furnace of Nightmares"]["stages"] if s.get("phase") == "main")
    furnace["actors"].append(a("native.encounter.4385150484ed", 10))
    circus = by_name["The Divine Beast Circus"]
    circus["name"] = "Silly Circus"
    for s in circus["stages"]:
        if s.get("phase") != "main":
            continue
        s["branches"] = [dict(parent=x["id"], spawn=[a(TUNG)]) for x in s["actors"] if "id" in x and x["id"] != TUNG]
    # Three small stress waves (2/3/4 enemies), then the original batches of five.
    performance = by_name["Performance Test"]
    boss_stage = next(s for s in performance["stages"] if any("roster" in x for x in s["actors"]))
    performance["stages"] = [stage([a("minecraft.zombie", n)], "start" if n==2 else "previous_cleared", "pre_boss") for n in (2,3,4)] + [boss_stage]

    def add(name, slug, stages, pre=None, **fields):
        e = dict(id="custom.nightlord."+slug, name=name, difficulty=10, weight=1, status="APPROVED", placement="custom_nightlord",
                 arena="Shared open final arena", description=name, special_rules="Owner-authored 2026-11-02; complete source encounters; exact requested counts; one shared bar per overlapping round.",
                 notes="Owner delegated preliminary groups: short approach of at most four enemies.", rating_basis="owner_authorized_high_challenge_design",
                 source=dict(owner_request="2026-11-02 play-test redesign", original_row=dict(Encounter=name)),
                 stages=([stage(pre, phase="pre_boss")] if pre else [])+stages, **fields)
        entries.append(e)
        return e
    add("Silly Goblin Time", "silly_goblin_time", [stage([a("valheim.fuling", 50)])])
    entries[-1].update(placement="poi", difficulty=8, rare_probability=.01)
    # Use complete canonical, source-specific DS2 lists, never each phase/helper
    # as another lottery vote. Coverage must include missing imports too.
    add("My Favorite Game", "my_favorite_game", [stage([dict(roster="source_roster", source="ds2", role="enemy", batch=1)]),
                                                stage([dict(roster="source_roster", source="ds2", role="boss", batch=1)], "previous_cleared")])
    granny_stages = [stage([a("granny.granny")], branches=[dict(parent="granny.granny", spawn=[a("er.fire_giant", 10)])])]
    granny_stages += [stage([a("er.fire_giant", 10)], "health_below", of="granny.granny", fraction=round(1-n/10,1)) for n in range(1,10)]
    add("Granny", "granny", granny_stages, pre=[a("valheim.fuling", 2)])
    add("Granny Party", "granny_party", [stage([a("granny.granny", 50), a("valheim.fuling", 100)])])
    vanilla = pools.read(nd.VANILLA_BOSSES)["entries"]
    standard = [e for e in vanilla if e.get("original_menu_row", 999) < 10]
    add("Thanksgiving in Limveld", "thanksgiving_in_limveld", [stage([missing(e["display_name"]+" complete fight adapter", hint=e["id"]) for e in standard])])
    chocolates = [missing("Heolstor complete fight adapter", hint=HEOLSTOR), a("er.metyr"), a("er.fire_giant"), a("er.rykard"),
                  missing("Straghess complete fight adapter", hint=STRAGHESS), a("ds3.midir"), a("minecraft.ender_dragon"), a("valheim.elder"), a("ror2.brother")]
    add("Don't eat too many chocolates!", "don_t_eat_too_many_chocolates", [stage(chocolates)], pre=[a("valheim.fuling", 2)])
    add("Sex Party!", "sex_party", [stage([missing("Complete Balancers fight adapter", hint=BALANCERS), a("er.malenia"), a("ds1.smough")])], pre=[a("native.c3010.enemy", 2)])
    dragons = [a("minecraft.ender_dragon", 2), a("valheim.moder", 2), missing("Kalameet", 2, "ds1.kalameet"), a("er.bayle"),
               a("ds2.guardiandragon"), a("ds3.midir"), a("ds3.oceiros"), a("mhw.rathalos"), a("er.placidusax"), a("er.fortissax"),
               missing("DS2 Ancient Dragon", hint="ds2.ancient_dragon"), missing("DS2 Ancient Wyvern / Dragon Aerie dragon", hint="ds2.dragon_aerie_dragon"),
               missing("DS2 Sinh, the Slumbering Dragon", hint="ds2.sinh"), missing("DS3 Ancient Wyvern", hint="ds3.ancient_wyvern"), missing("DS3 Lothric Wyvern", 1, "ds3.lothric_wyvern")]
    add("The Dragon Breeding Program", "the_dragon_breeding_program", [stage(dragons)], pre=[a("ror2.wisp", 3)])
    doc["policy"].update(owner_playtest_revision=1, comment="Owner-approved encounter designs with explicit placement overrides. Source archives remain historical; final custom pool admits only placement=custom_nightlord.")
    return doc


if __name__ == "__main__":
    before = pools.read(nd.DESIGNS)
    if not before.get("policy", {}).get("owner_playtest_revision"):
        backup = nd.ROOT / "backups/owner_encounter_revisions" / datetime.now().strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True)
        for path in (nd.DESIGNS, nd.WORKBOOK, nd.ROOT/"data/enemies.json"):
            shutil.copy2(path, backup/path.name)
    install_aliases()
    after = revise(before)
    nd.DESIGNS.write_text(json.dumps(after, indent=2)+"\n", encoding="utf8")
    print("Saved", len(after["entries"]), "owner encounter designs; source archives retained.")
