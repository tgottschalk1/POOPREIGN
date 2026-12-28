"""Small editorial approach-wave proposals for every reviewed Night 1/2 fight."""
from copy import deepcopy

import universal_pools

ROOT = universal_pools.ROOT
OUTPUT = ROOT/"data/poopreign/night_approach_proposals.json"

# These are design affinities, not claims about exact source-map placements.
# Missing MHW small monsters and DS2 retainers are explicitly borrowed below.
SUGGESTIONS = {
    "Boreal Outriders": [("ds3.hollow_slave_axe",2),("ds3.pontiff_knight_sword",1)],
    "Corrupted Monk": [("sekiro.senpou_rat",2),("sekiro.ashina_sword_soldier",1)],
    "Depths of Izalith": [("ds1.undead_assassin",2),("ds1.armored_hollow",1)],
    "Ender Dragon": [("minecraft.enderman",3)],
    "Headless Ape Duo": [("sekiro.ashina_sword_soldier",2),("sekiro.senpou_rat",1)],
    "Irithyll's Rulers": [("ds3.pontiff_knight_sword",1),("ds3.pontiff_knight_scythe",1)],
    "Looking Glass Knight": [("ds1.undead_soldier",2),("ds2.charredloyceknight",1)],
    "Margit, the Fell Omen (vanilla Nightreign)": [("native.c4311.enemy",3)],
    "Moder": [("ds1.crystal_golem",2),("valheim.greydwarf_shaman",1)],
    "Moonlight and Lightning": [("native.c3702.enemy",1),("sekiro.ashina_sword_soldier",2)],
    "Nergigante": [("native.c4070.enemy",3),("native.c4200.enemy",1)],
    "Ornstein and Smough": [("ds1.balder_knight_sword",2),("ds1.armored_hollow",1)],
    "Parish and Abyss": [("ds1.armored_hollow",2),("ds1.balder_knight_sword",1)],
    "Rathalos": [("native.c4070.enemy",2),("native.c4200.enemy",1)],
    "Rellana, Twin Moon Knight": [("native.c4311.enemy",2),("native.c3703.enemy",1)],
    "Ruin Sentinel (Yahim)": [("ds1.undead_soldier",2),("ds2.charredloyceknight",1)],
    "Smelter Demon": [("ds2.charredloyceknight",2)],
    "Sanctuary Guardians": [("ds1.mushroom_child",3)],
    "Witch and Dragon": [("ds1.mushroom_parent",1),("ds1.mushroom_child",2)],
    "The Four Kings": [("ds1.humanityphantom",3)],
    "Archives of Anor Londo": [("ds1.serpentsoldier",2),("ds1.serpentmage",1)],
    "Vaal Hazak": [("valheim.skeleton",2),("valheim.blob",1)],
    "Bayle the Dread": [("native.c3970.enemy",2),("native.c4200.enemy",2)],
    "Beast Clergyman": [("native.c3970.enemy",3)],
    "Darkeater Midir": [("ds3.ringed_knight_sword",1),("ds3.ringed_knight_spear",1),("ds3.hollow_slave_axe",2)],
    "Demon Prince/Demon in Pain/Demon from Below": [("ds3.ghru_spear",2),("ds3.ghru_curved_sword",1),("ds3.ghru_mad_horned",1)],
    "Dragonlord Placidusax": [("native.c3000.enemy",2),("native.c3010.enemy",1)],
    "Fatalis": [("ds1.armored_hollow",3),("ds1.balder_knight_sword",1)],
    "Fathers and Watchers": [("ds3.ghru_spear",2),("sekiro.ashina_sword_soldier",2)],
    "Godfrey, First Elden Lord": [("native.c4313.enemy",3),("native.c4353.enemy",1)],
    "Granny": [("ds3.hollow_slave_axe",3),("ds1.undead_assassin",1)],
    "Isshin, the Sword Saint": [("sekiro.ashina_sword_soldier",2),("sekiro.ashina_gunner",1),("sekiro.senpou_rat",1)],
    "King of the Storm (Nameless King)": [("native.c4200.enemy",2),("ds3.ringed_knight_sword",2)],
    "Lorian, Elder Prince": [("ds3.hollow_slave_axe",2),("ds3.winged_knight_halberd",1)],
    "Malenia, Blade of Miquella": [("valheim.draugr",2),("native.c4315.enemy",2)],
    "Messmer the Impaler": [("native.c4311.enemy",3),("native.c3900.enemy",1)],
    "Midra, Lord of Frenzied Flame": [("ds3.hollow_slave_pick",3),("native.c3900.enemy",1)],
    "Mithrix, King of Nothing": [("ror2.golem",2),("ror2.beetle",2)],
    "Promised Consort Radahn": [("native.c4314.enemy",3),("native.c4354.enemy",1)],
    "Radagon of the Golden Order": [("native.c4313.enemy",3),("native.c4353.enemy",1)],
    "Sir Alonne": [("ds2.charredloyceknight",2),("ds1.balder_knight_sword",2)],
    "Sister Friede": [("ds3.corvian",2),("ds3.corvian_storyteller",1),("ds3.corvian_knight_rapier",1)],
    "Slave Knight Gael": [("ds3.corvian",2),("ds3.corvian_knight_talons",1)],
    "Soul of Cinder": [("ds1.armored_hollow",2),("ds3.ringed_knight_sword",1)],
    "The Last Flame and the Abyss": [("ds1.armored_hollow",2),("ds3.darkwraith",1)],
    "Voidling": [("ror2.voidjailer",2)],
    "Wither": [("minecraft.skeleton",3),("minecraft.zombie",1)],
    "Xeno'jiiva": [("ds1.crystal_golem",2),("ror2.greaterwisp",1)],
}

RATIONALES = {
    "Looking Glass Knight": "Small borrowed knight/garrison retinue. Looking Glass phantoms are shield summons DURING the fight only, never an approach wave.",
    "Ruin Sentinel (Yahim)": "Small armored garrison; borrow available DS1 soldiers rather than invent missing Lost Bastille troops. No Looking Glass phantoms.",
    "Smelter Demon": "Two fire-scarred knights; deliberately fewer bodies before an already demanding boss. No Looking Glass phantoms.",
    "Sanctuary Guardians": "Darkroot / Sanctuary Garden fungus crossover: three small mushrooms before two chimeras.",
    "Witch and Dragon": "Blighttown's swamp creatures and Royal Wood's guardians are not imported; borrowed Darkroot mushrooms, a light vanguard before two fire breathers.",
    "The Four Kings": "Humanity phantoms of the Abyss, the Kings' own domain.",
    "Archives of Anor Londo": "The Duke's Archives' own man-serpent guards.",
    "Sir Alonne": "Available armored retainers are an editorial DS1/DS2 crossover, not unimported Alonne Knights. No Looking Glass phantoms.",
    "Moder": "Frost/crystal guardian crossover. Actual Valheim mountain wolves/drakes are not imported; do not invent them.",
    "Malenia, Blade of Miquella": "Rotten undead and spectral soldiers are an explicit thematic crossover, not a claim that Cleanrot Knights are imported.",
    "Mithrix, King of Nothing": "A compact RoR2 construct/creature vanguard. Lunar Chimeras are not imported; do not invent them.",
    "Voidling": "Two thematic Void Jailers; low body count offsets their pressure. Removing the daytime Void Incursion theme did not remove these source actors from night designs.",
    "Fatalis": "Small cursed-castle garrison crossover; no MHW small-monster imports exist.",
    "Xeno'jiiva": "Crystal/energy crossover, not invented MHW small monsters.",
    "Rathalos": "Three native woodland creatures as explicit borrowed hunt prey; no MHW small-monster roster exists.",
    "Nergigante": "Four native wildlife actors as explicit borrowed hunt prey; no MHW small-monster roster exists.",
    "Vaal Hazak": "Three rotten/swamp undead as an explicit crossover; no invented MHW small monsters.",
    "Granny": "A small haunted-village group of workers and one ambusher, not invented Granny source enemies.",
    "Margit, the Fell Omen (vanilla Nightreign)": "Optional three-soldier proposal for review only. Existing native Margit identity, approach, stats and scripting remain retained.",
}


def build(encounters, definitions):
    if {e["name"] for e in encounters} != set(SUGGESTIONS):
        raise ValueError("Night approach coverage changed; review every added/removed fight")
    banned = universal_pools.read(ROOT/"data/poopreign/enemy_placement_exceptions.json").get("encounter_only", {})
    rows = []
    for encounter in encounters:
        actors, blockers = [], []
        for id_, count in SUGGESTIONS[encounter["name"]]:
            if id_ in banned:
                raise ValueError("Fight-owned summon in an approach: " + id_)
            d = definitions[id_]
            if not d.get("spawnable") or d.get("status") not in {"EXISTING", "PLAYABLE", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"}:
                blockers.append(id_ + ": source actor held")
            actors.append(dict(id=id_, count=count, name=d.get("display_name", id_), required=True))
        total = sum(a["count"] for a in actors)
        if not 1 <= total <= 4:
            raise ValueError("Approach proposals must stay at four actors or fewer")
        rows.append(dict(encounter_id=encounter["id"], encounter=encounter["name"], night=encounter["night"],
                         bosses=deepcopy(encounter["bosses"]), actors=actors, total=total,
                         rationale=RATIONALES.get(encounter["name"], "Compact thematic vanguard; avoid repeated waves, independent bosses and free extra summons."),
                         blockers=blockers, boss_content_holds=deepcopy(encounter["blockers"]),
                         preserve_native=bool(encounter.get("preserve_existing_vanilla_fight")),
                         installed=False, status="PROPOSED_FOR_OWNER_REVIEW"))
    return dict(schema=1, runtime_enabled=False, status="owner_review_not_installed", max_actors=4,
                source="data/poopreign/night_encounters.json", proposals=rows)
