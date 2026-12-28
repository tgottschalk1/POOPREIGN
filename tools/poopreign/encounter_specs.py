"""POOPREIGN encounter specs: a hand-checked structured reading of the owner's design workbook
(docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx). tools/poopreign/build_encounters.py turns these into
the runtime pool file (data/poopreign/pools/encounters.json) and the status report (docs/POOPREIGN_ENCOUNTER_STATUS.md),
checking every actor against the Boss Lab registry.

Reading rules (owner's instructions 2026-10-19):
  - only approved / selected rows; unselected brainstorm ideas and Hollow Knight content are not here;
  - counts exactly as written; an actor the registry does not have is M("name") (-> PENDING_DEPENDENCIES), never
    substituted; a wave whose count the workbook does not give is U("text") (-> PENDING_DESIGN), never invented;
  - "joins midfight" = when the first boss falls to half health (documented interpretation; rows marked `interpreted`).

DSL:
  A(id, n)        an actor of the registry, n of them (all present at once)
  M(name, n)      an actor the design needs that is not imported (n None = count not given)
  U(text)         an enemy wave named without a count / exact composition
  stage(actors, trigger="start" | "previous_cleared" | "health_below", ...)  one step of the encounter
  on_death(parent, children)   each death of `parent` spawns `children` (branching; siblings keep fighting)
"""


def A(id_, n=1):
    return {"id": id_, "count": n}


def M(name, n=None):
    return {"missing": name, "count": n}


def U(text):
    return {"unspecified": text}


def stage(actors, trigger="start", **kw):
    return {"actors": actors, "trigger": trigger, **kw}


def on_death(parent, children):
    return {"parent": parent, "spawn": children}


NIGHT_SHEET = "Night Bosses"
GROUP_SHEET = "Enemy Groups and POI Bosses"


def single(name, reg, diff, pool, sheet=NIGHT_SHEET, **kw):
    return dict(name=name, sheet=sheet, pools=[pool], difficulty=diff, main=[stage([A(reg)])], **kw)


def themed(name, diff, pool, main, pre=None, **kw):
    return dict(name=name, sheet=NIGHT_SHEET, pools=[pool], difficulty=diff, main=main, pre=pre or [], **kw)


# ---------------------------------------------------------------- Night Bosses sheet
NIGHT = [
    single("Ornstein", "ds1.ornstein", 6, "night1"),
    single("Moder", "valheim.moder", 6, "night1"),
    single("Gwyn", "ds1.gwyn", 7, "night1"),
    single("Ender Dragon", "minecraft.ender_dragon", 7, "night1"),
    single("Corrupted Monk", "sekiro.corrupted_monk", 7, "night1"),
    single("Genichiro Ashina", "sekiro.genichiro", 7, "night1"),
    single("Guardian Ape", "sekiro.guardian_ape", 7, "night1"),
    single("Wither", "minecraft.wither", 7, "night1"),
    single("Manus", "ds1.manus", 8, "night1"),
    single("Demon of Hatred", "sekiro.demon_of_hatred", 8, "night1"),
    single("Owl (Father)", "sekiro.owl_father", 8, "night1"),
    single("Mithrix, King of Nothing", "ror2.brother", 10, "night2"),
    single("Voidling", "ror2.voidraidcrab", 10, "night2"),
    single("Isshin, the Sword Saint", "sekiro.isshin_sword_saint", 10, "night2"),
    themed("Beetle Queen + Beetle Swarm", 6, "night1",
           [stage([A("ror2.beetlequeen"), U("Beetles and Beetle Guards (count: 'tune to avoid overload')")])]),
    themed("Imp Overlord + Imp Swarm", 7, "night1", [stage([A("ror2.impboss"), U("Imps supporting the Imp Overlord (count not given)")])]),
    themed("Grandparent + Lemurian Swarm", 7, "night1",
           [stage([A("ror2.grandparent"), U("Lemurians / Elder Lemurians (count not given)")])]),
    themed("The Ape Convention", 10, "night2", [stage([A("sekiro.guardian_ape", 10)], staggered=True)],
           pre=[stage([M("Sekiro monkeys"), U("Chained Ogres (count not given)")])], idea="#1",
           notes="10 Guardian Apes with staggered entrances (entrance spacing not given)."),
    themed("Troll Toll", 7, "night1", [stage([A("valheim.troll_log", 3), A("valheim.troll", 2), A("vanilla.troll", 5), A("sekiro.chained_ogre", 5)])],
           pre=[stage([M("Elden Ring soldiers"), U("Greydwarfs (count not given)"), U("Sekiro soldiers (count not given)")])], idea="#2"),
    themed("Pillager Raid", 7, "night1", [stage([U("Pillager / Ravager waves (counts not given)"), A("minecraft.evoker")])],
           pre=[stage([U("Pillagers, Vindicators, Ravager (counts not given)")])], idea="#3"),
    themed("Black Forest Army", 7, "night1", [stage([A("valheim.elder"), U("Black Forest reinforcements (count not given)")])],
           pre=[stage([U("Greydwarfs, Brutes, Shamans, Skeletons, Trolls (counts not given)")])], idea="#4"),
    themed("Dragon Party", 10, "night2",
           [stage([A("valheim.moder"), A("minecraft.ender_dragon")]),
            stage([M("Bayle"), M("Placidusax")], "previous_cleared"),
            stage([M("Kalameet"), M("Midir")], "previous_cleared")],
           pre=[stage([M("Drakes"), M("Dragon cultists"), M("Flying enemies")])], idea="#5"),
    themed("Ornstein & Smough", 7, "night1", [stage([A("ds1.ornstein"), A("ds1.smough"), M("Super Ornstein / Super Smough (survivor power-up)")])],
           pre=[stage([M("Silver Knights"), U("Sentinels (count not given)")])], idea="#6"),
    themed("Bell Gargoyles", 6, "night1", [stage([A("ds1.bell_gargoyles")])],
           pre=[stage([U("Undead Soldiers (count not given)"), U("Balder Knights (count not given)")])], idea="#7",
           notes="ds1.bell_gargoyles is the DS1 encounter (second gargoyle joins midfight in its own controller)."),
    themed("Headless Ape Duo", 7, "night1", [stage([A("sekiro.headless_ape")])],
           pre=[stage([M("Sekiro monkeys"), A("sekiro.guardian_ape")])], idea="#8",
           notes="sekiro.headless_ape brings sekiro.brown_ape as its registry companion."),
    themed("The Four Kings", 9, "night2", [stage([M("Four Kings", 4)])], pre=[stage([M("Darkwraiths"), M("Ghosts (DS1)")])], idea="#12"),
    themed("The Monkey Business", 8, "night1", [stage([A("sekiro.guardian_ape"), M("Runebear"), A("sekiro.blazing_bull")])],
           pre=[stage([M("Sekiro monkeys"), U("Minecraft Spiders (count not given)"), U("Greydwarfs (count not given)")])], idea="#17"),
    themed("The Undead Union", 7, "night1", [stage([M("Gravelord Nito"), A("valheim.bonemass"), U("undead reinforcements (count not given)")])],
           pre=[stage([U("Minecraft Zombies"), M("DS1 Skeletons"), U("Valheim Draugr"), M("Elden Ring undead")])], idea="#18"),
    themed("Bugged Out", 7, "night1", [stage([A("ror2.beetlequeen"), M("Fallingstar Beast")])],
           pre=[stage([U("Minecraft Spiders"), U("RoR2 Beetles"), M("Kindred of Rot")])], idea="#19"),
    themed("Lightning Round", 8, "night1",
           [stage([A("sekiro.genichiro"), A("valheim.eikthyr")]), stage([M("Placidusax")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([U("Minecraft Skeletons"), M("lightning enemies"), M("Leyndell Knights")])], idea="#20"),
    themed("The Worm Problem", 7, "night1", [stage([A("ror2.magmaworm"), M("Magma Wyrm")])],
           pre=[stage([U("RoR2 Lemurians"), M("miners"), M("fire enemies")])], idea="#22"),
    themed("The Swordmasters", 10, "night2", [stage([A("sekiro.isshin_sword_saint"), M("Malenia")])],
           pre=[stage([M("DS1 Black Knights (only ds1.black_knight_sword is registered)"), U("Sekiro soldiers"), M("Banished Knights")])], idea="#24"),
    themed("The Abyss", 10, "night2", [stage([A("ds1.manus")]), stage([A("ror2.voidraidcrab")], "previous_cleared")],
           pre=[stage([M("Darkwraiths"), M("RoR2 Void enemies (only Void Jailer is registered)"), M("shadows")])], idea="#25"),
    themed("The Worst Zoo", 8, "night1", [stage([A("ds1.sif"), M("Red Wolf")]), stage([A("sekiro.guardian_ape")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([U("Minecraft Spiders"), M("Sekiro monkeys"), M("Valheim Wolves"), M("Elden Ring animals")])], idea="#26"),
    themed("The Fire Department", 8, "night1", [stage([A("sekiro.demon_of_hatred"), A("ror2.grandparent")])],
           pre=[stage([U("Lemurians"), M("Surtlings"), M("fire enemies")])], idea="#27"),
    themed("The Skeleton Olympics", 7, "night1", [stage([M("Gravelord Nito"), M("Bonewheel Skeleton waves")])],
           pre=[stage([M("Bonewheel Skeletons"), U("Minecraft Skeletons"), M("Elden Ring Skeletons")])], idea="#28"),
    themed("The Royal Rumble", 10, "night2", [stage([A("ds1.gwyn"), A("sekiro.owl_father"), M("Godfrey")])],
           pre=[stage([M("Elite knights and champions")])], idea="#29"),
    themed("The Bug Kingdom", 7, "night1", [stage([A("ror2.beetlequeen"), A("ror2.impboss"), U("swarms (counts not given)")])],
           pre=[stage([U("RoR2 Beetles"), U("Minecraft Spiders"), U("Greydwarfs")])], idea="#30"),
    themed("The Clay Army", 7, "night1", [stage([A("ror2.clayboss"), A("ror2.titan"), U("Clay Templars (count not given)")])],
           pre=[stage([U("Clay Templars"), M("Clay Apothecaries"), M("clay enemies")])], idea="#31"),
    themed("Impocalypse", 7, "night1", [stage([A("ror2.impboss"), U("Imp reinforcements (count not given)")])],
           pre=[stage([U("RoR2 Imps"), U("Greater Wisps")])], idea="#32"),
    themed("Solar Catastrophe", 7, "night1", [stage([A("ror2.grandparent"), U("Lemurian waves (counts not given)")])],
           pre=[stage([U("Lemurians"), U("Elder Lemurians"), M("fire enemies")])], idea="#33"),
    themed("The Flying Circus", 8, "night1",
           [stage([A("valheim.moder"), A("ds1.bell_gargoyles")]), stage([M("Sanctuary Guardian")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([M("Valheim Drakes"), M("Minecraft Phantoms"), M("flying Elden Ring enemies")])], idea="#39"),
    themed("The Final Exam", 10, "night2",
           [stage([A("sekiro.genichiro")]), stage([A("ds1.gwyn")], "previous_cleared"), stage([A("sekiro.owl_father")], "previous_cleared"),
            stage([A("sekiro.isshin_sword_saint")], "previous_cleared")],
           pre=[stage([U("Mixed elite waves")])], idea="#40"),
    themed("Ashina Palace Army", 10, "night2",
           [stage([A("sekiro.genichiro"), A("sekiro.isshin_sword_saint")], survivors_join=True)],
           pre=[stage([U("30 Ashina troops (swordsmen + gunners; split not given)"), U("several Chained Ogres")])], idea="#41"),
    themed("Eat My Butthole", 12, "night2",
           [stage([A("ds1.gwyn")]), stage([A("sekiro.isshin_sword_saint")], "previous_cleared"), stage([A("ror2.brother")], "previous_cleared"),
            stage([A("ror2.voidraidcrab")], "previous_cleared"), stage([A("minecraft.ender_dragon")], "previous_cleared"),
            stage([M("Radagon / Elden Beast")], "previous_cleared"), stage([M("Promised Consort Radahn")], "previous_cleared"),
            stage([M("Promised Consort Radahn (second appearance)")], "previous_cleared"),
            stage([M("Valheim final boss (not imported)")], "previous_cleared")],
           pre=[stage([U("A gauntlet of elite enemies from all imported games")])], idea="#42", meta=True,
           notes="Final bosses per imported game as read here: DS1 Gwyn, Sekiro Isshin, RoR2 Mithrix + Voidling, Minecraft Ender Dragon, "
                 "Elden Ring Radagon/Elden Beast, Promised Consort Radahn twice; Valheim's final boss is not imported."),
    themed("Demon Princes", 11, "night2",
           [stage([A("ds1.asylum_demon"), A("ds1.stray_demon"), A("ds1.demon_firesage"), A("ds1.capra_demon"), A("ds1.taurus_demon"),
                   A("sekiro.demon_of_hatred"), U("and other demonic bosses (not listed)")])],
           pre=[stage([M("Demons and fire enemies (DS1 / Sekiro / Elden Ring)")])], idea="#43"),
    themed("The Monkey Industrial Complex", 11, "night2",
           [stage([A("sekiro.guardian_ape", 5), A("sekiro.headless_ape", 3), M("Brown Ape (separate from the Headless Ape's companion)", 2), M("Runebear", 2)])],
           pre=[stage([M("Monkeys"), U("Chained Ogres"), U("Blazing Bulls")])], idea="#45",
           notes="sekiro.headless_ape spawns its own Brown Ape companion: the design's 2 Brown Apes need a check against the 3 companions."),
    themed("Oops! All Malenias", 12, "night2", [stage([M("Malenia (with phase transitions)", 3)])],
           pre=[stage([M("Cleanrot Knights"), M("Haligtree soldiers")])], idea="#46"),
    themed("The Fire Nation Attacks", 10, "night2", [stage([A("sekiro.demon_of_hatred"), A("ror2.grandparent"), M("Bayle"), A("ror2.magmaworm", 2)])],
           pre=[stage([M("Surtlings"), U("Lemurians"), M("Black Flame Monks"), M("fire knights")])], idea="#50"),
    themed("The Skeleton War", 10, "night2", [stage([M("Gravelord Nito"), A("valheim.bonemass"), M("skeleton champions"), U("reinforcements")])],
           pre=[stage([M("Hundreds of skeletons incl. Bonewheel Skeletons")])], idea="#53"),
    themed("The Elden Ring Experience", 11, "night2",
           [stage([M(n)], "start" if i == 0 else "previous_cleared") for i, n in enumerate(
               ("Margit", "Godrick", "Rennala", "Radahn", "Morgott", "Fire Giant", "Maliketh", "Godfrey", "Radagon / Elden Beast"))],
           pre=[stage([M("A gauntlet of iconic Elden Ring enemies")])], idea="#54"),
    themed("The Abyss Watches Back", 11, "night2",
           [stage([A("ds1.manus")]), stage([A("ror2.voidraidcrab")], "health_below", fraction=0.5, interpreted=True),
            stage([M("Four Kings", 4)], "health_below", fraction=0.5, interpreted=True), stage([A("minecraft.wither")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([M("Darkwraiths"), M("Void Reavers"), M("shadow enemies")])], idea="#56", notes="'overlapping stages': each joins at half health of the previous (interpretation)."),
    themed("The Family Reunion", 10, "night2",
           [stage([A("ds1.gwyn")]), stage([M("Knight Artorias (Nightreign's own; not DLL-spawnable)")], "previous_cleared"),
            stage([A("ds1.sif")], "previous_cleared"), stage([A("ds1.ornstein")], "previous_cleared"), stage([A("ds1.smough")], "previous_cleared")],
           pre=[stage([M("Knights and elite humanoid enemies")])], idea="#57"),
    themed("Performance Test", 12, "night2", [stage([{"roster": "every_boss", "batch": 5}])],
           pre=[stage([U("Increasing waves of mixed enemies from every imported game")])], idea="#58", meta=True,
           notes="Required roster = every boss named by the approved design (night + field sheets); groups of five until all are defeated."),
    dict(name="Fat Cuck Nesting Doll", sheet=NIGHT_SHEET, pools=["night2"], difficulty=9,
         main=[stage([A("ds1.asylum_demon")], branches=[on_death("ds1.asylum_demon", [A("ds1.stray_demon", 2)]),
                                                         on_death("ds1.stray_demon", [A("ds1.demon_firesage", 2)])])],
         pre=[stage([M("demonic enemies and hollows (count not given; DS1 hollows are registered, 'demonic enemies' are not)")])],
         notes="1 Asylum Demon -> 2 Stray Demons at once -> each Stray Demon's death -> 2 Demon Firesages; 7 bosses; victory when all died."),
    dict(name="Silly Goblin EXTREME", sheet=NIGHT_SHEET, pools=["night2"], difficulty=12, meta=True,
         main=[stage([A("valheim.fuling", 50)], repeat=10, intermission={"pool": "boss_encounter", "between_waves": True})],
         pre=[stage([U("Fuling raiding party (count not given)")])],
         notes="10 waves x 50 Fulings (all 50 at once), a random eligible boss encounter between waves 1-9 (9 total), no recursion."),
    themed("Messmer's Birthday Party", 11, "night2",
           [stage([M("Messmer the Impaler"), A("sekiro.demon_of_hatred"), A("ror2.magmaworm", 2)]),
            stage([M("Messmer the Impaler (second)")], "health_below", fraction=0.5, of="Messmer the Impaler")],
           pre=[stage([M("Messmer Soldiers"), M("Fire Knights"), M("Black Knights"), M("flame-themed enemies")])], idea="#61"),
    themed("Radahn's Daycare", 12, "night2",
           [stage([M("Promised Consort Radahn"), M("Starscourge Radahn")], branches=[on_death("Starscourge Radahn", [M("Promised Consort Radahn")])])],
           pre=[stage([M("Redmane Soldiers", 30), M("Redmane Knights", 5), M("Lion Guardians", 3)])], idea="#63"),
    themed("The Snake Pit", 11, "night2", [stage([M("Messmer"), M("Rykard"), M("God-Devouring Serpent-style enemies", 2)], staggered=True)],
           pre=[stage([M("Man-Serpents"), M("Messmer Soldiers"), M("snakes")])], idea="#64"),
    themed("The Ultimate Gank Squad", 12, "night2", [stage([M("Malenia"), M("Messmer"), M("Rellana"), M("Promised Consort Radahn")])],
           pre=[stage([M("Cleanrot Knights"), M("Fire Knights"), M("Crucible Knights"), U("elite Ashina soldiers")])], idea="#65"),
    themed("Furnace of Nightmares", 11, "night2",
           [stage([M("Messmer"), M("Fire Giant"), A("sekiro.demon_of_hatred")]), stage([U("Magma Worms joining later (count / timing not given)")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([M("Fire Knights"), M("Surtlings"), U("Lemurians"), M("Messmer Soldiers")])], idea="#70"),
    themed("The Divine Beast Circus", 10, "night2",
           [stage([M("Divine Beast Dancing Lion"), A("sekiro.guardian_ape"), A("ds1.sif")]),
            stage([M("Divine Beast Dancing Lion (second)")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([M("Horned Warriors"), M("Divine Beast Warriors"), M("giant animal enemies")])], idea="#72"),
    themed("The DLC Final Exam", 12, "night2",
           [stage([M(n)], "start" if i == 0 else "previous_cleared") for i, n in enumerate(
               ("Divine Beast Dancing Lion", "Rellana", "Messmer", "Romina", "Midra", "Bayle", "Promised Consort Radahn"))],
           pre=[stage([M("An elite gauntlet of Shadow Realm enemies")])], idea="#77"),
    themed("The Lord of Frenzied Flame", 11, "night2",
           [stage([M("Midra")]), stage([M("Midra (second)")], "previous_cleared"), stage([M("Midra (third, overlapping the second)")], "health_below", fraction=0.5, interpreted=True)],
           pre=[stage([M("Massive waves of Frenzied Flame enemies")])], idea="#78"),
    themed("Tickle My Toes", 12, "night2", [stage([M("Metyr, Mother of Fingers", 5), M("Fire Giant")])],
           pre=[stage([U("Fingercreepers"), M("Finger Ruins enemies"), M("Fire Giant-associated fire enemies")])], idea="#79"),
    themed("Finger Your Butthole", 12, "night2", [stage([M("Metyr, Mother of Fingers", 5), A("sekiro.headless_ape", 5)])],
           pre=[stage([U("Fingercreepers"), M("Sekiro monkeys"), U("Chained Ogres guarding the approach")])], idea="#80",
           notes="5 Headless Ape Duos = sekiro.headless_ape x5 (each brings its Brown Ape companion: 10 apes)."),
]

# ---------------------------------------------------------------- Field Bosses sheet (single bosses, dynamic by rating and loop)
FIELD = [single(n, r, d, "field_boss", sheet="Field Bosses") for n, r, d in (
    ("Asylum Demon", "ds1.asylum_demon", 2), ("Taurus Demon", "ds1.taurus_demon", 2), ("Beetle Queen", "ror2.beetlequeen", 2),
    ("Eikthyr", "valheim.eikthyr", 2), ("Capra Demon", "ds1.capra_demon", 3), ("Clay Dunestrider", "ror2.clayboss", 3),
    ("Stone Titan", "ror2.titan", 3), ("Wandering Vagrant", "ror2.vagrant", 3), ("Demon Firesage", "ds1.demon_firesage", 4),
    ("Iron Golem", "ds1.iron_golem", 4), ("Stray Demon", "ds1.stray_demon", 4), ("Imp Overlord", "ror2.impboss", 4),
    ("Magma Worm", "ror2.magmaworm", 4), ("The Elder", "valheim.elder", 4), ("Bell Gargoyles", "ds1.bell_gargoyles", 5),
    ("Sif", "ds1.sif", 5), ("Smough", "ds1.smough", 5), ("Grandparent", "ror2.grandparent", 5),
    ("Gyoubu Masataka Oniwa", "sekiro.gyoubu", 5), ("Bonemass", "valheim.bonemass", 5))]

# ---------------------------------------------------------------- Regular Enemies sheet (registry minibosses: ordinary enemies)
REGULAR = [dict(name=n, sheet="Regular Enemies", pools=["poi", "roaming"], difficulty=d, main=[stage([A(r)])], category="regular_enemy")
           for n, r, d in (("Clay Templar", "ror2.claybruiser", 5), ("Elder Lemurian", "ror2.lemurianbruiser", 5), ("Void Jailer", "ror2.voidjailer", 6),
                           ("Blazing Bull", "sekiro.blazing_bull", 7), ("Chained Ogre", "sekiro.chained_ogre", 6),
                           ("Long-arm Centipede Giraffe", "sekiro.long_arm_centipede_giraffe", 6), ("Mist Noble", "sekiro.mist_noble", 1),
                           ("Shichimen Warrior", "sekiro.shichimen_warrior", 8))]


def group(name, diff, spawn, miniboss, actors, leader=None, rare=False, **kw):
    pools = (["poi"] if "POI" in spawn else []) + (["roaming"] if "Roaming" in spawn else [])
    return dict(name=name, sheet=GROUP_SHEET, pools=pools, difficulty=diff, main=[stage(actors)],
                category="poi_miniboss" if miniboss else "enemy_group", health_bar=name if miniboss else None, leader=leader,
                weight=10 if rare else 100, **kw)


GROUPS = [
    group("Hollow Patrol", 2, "POI / Roaming", False, [A("ds1.undead_soldier", 4), A("ds1.armored_hollow", 2), A("ds1.balder_knight_sword")]),
    group("Black Knight's Retinue", 6, "POI", False, [A("ds1.black_knight_sword"), A("ds1.balder_knight_sword", 2), A("ds1.undead_soldier", 3)]),
    group("Butcher's Kitchen", 5, "POI", True, [A("ds1.butcher"), A("ds1.engorged_zombie", 3), A("ds1.undead_assassin", 2)], leader="ds1.butcher"),
    group("Crystal Guardians", 5, "POI", False, [A("ds1.crystal_golem", 2), A("ds1.golden_crystal_golem")]),
    group("Undead Ambush", 4, "POI / Roaming", False, [A("ds1.undead_assassin", 3), A("ds1.armored_hollow", 3), A("ds1.infested_barbarian_club")]),
    group("Zombie Horde", 2, "POI / Roaming", False, [A("minecraft.zombie", 10)]),
    group("Skeleton Firing Squad", 4, "POI", False, [A("minecraft.skeleton", 8), A("minecraft.spider", 2)]),
    group("Creeper Infestation", 5, "POI", True, [A("minecraft.creeper", 6), A("minecraft.zombie", 4)], leader="group: clear all Creepers"),
    group("Pillager Patrol", 4, "Roaming", False, [A("minecraft.pillager", 5), A("minecraft.vindicator", 2)]),
    group("Illager Outpost", 7, "POI", True, [A("minecraft.pillager", 5), A("minecraft.vindicator", 2), A("minecraft.evoker"), A("minecraft.ravager")], leader="minecraft.evoker"),
    group("Iron Golem Defense", 6, "POI", True, [A("minecraft.iron_golem", 2), A("minecraft.zombie", 4), A("minecraft.skeleton", 3)], leader="minecraft.iron_golem",
          notes="'conditional faction behavior' of the Iron Golems is not ported (they attack the player like the others)."),
    group("Enderman Gathering", 6, "POI / Roaming", True, [A("minecraft.enderman", 5)], leader="group: defeat all Endermen"),
    group("Beetle Nest", 3, "POI", False, [A("ror2.beetle", 8), A("ror2.beetleguard", 2)]),
    group("Lemurian Hunting Pack", 4, "Roaming", False, [A("ror2.lemurian", 6), A("ror2.lemurianbruiser")]),
    group("Wisp Cloud", 5, "Roaming", True, [A("ror2.wisp", 8), A("ror2.greaterwisp", 2)], leader="ror2.greaterwisp"),
    group("Stone Formation", 5, "POI", False, [A("ror2.golem", 4), A("ror2.jellyfish", 2)]),
    group("Imp Ambush", 5, "POI / Roaming", True, [A("ror2.imp", 8), A("ror2.parent", 2)], leader="ror2.parent"),
    group("Ashina Garrison", 5, "POI", True, [A("sekiro.ashina_sword_soldier", 6), A("sekiro.ashina_gunner", 4), A("sekiro.taro_hammer")], leader="sekiro.taro_hammer"),
    group("Ashina Heavy Patrol", 7, "Roaming", True, [A("sekiro.ashina_sword_soldier", 4), A("sekiro.ashina_gunner", 2), A("sekiro.chained_ogre"), A("sekiro.taro_bell")],
          leader="sekiro.chained_ogre"),
    group("Temple Assassins", 5, "POI", True, [A("sekiro.senpou_rat", 6), A("sekiro.long_arm_centipede_giraffe")], leader="sekiro.long_arm_centipede_giraffe"),
    group("Greydwarf Camp", 3, "POI", False, [A("valheim.greydwarf", 6), A("valheim.greydwarf_brute"), A("valheim.greydwarf_shaman")]),
    group("Troll Escort", 6, "Roaming", True, [A("valheim.troll_log"), A("valheim.troll"), A("valheim.greydwarf", 5)], leader="valheim.troll_log"),
    group("Draugr Graveyard", 5, "POI", True, [A("valheim.draugr", 5), A("valheim.draugr_archer", 3), A("valheim.blob", 2)], leader="valheim.draugr"),
    group("Skeleton Crypt", 5, "POI", True, [A("valheim.skeleton", 6), A("valheim.skeleton_archer", 3), A("valheim.rancid_remains"), A("valheim.ghost")],
          leader="valheim.rancid_remains"),
    group("Silly Goblin Time", 8, "POI", True, [A("valheim.fuling", 50)], leader="group: Fuling Horde (50)", rare=True,
          notes="Rare POI: 50 Fulings at once, shared bar 'Silly Goblin Time'."),
    group("Demon Ruins", 10, "POI", True, [A("ds1.taurus_demon", 50)], leader="group: 50 Taurus Demons", rare=True,
          notes="Rare POI: all 50 Taurus Demons at the POI spawn area at once, shared bar 'DEMON RUINS'."),
]
GROUPS[-1]["health_bar"] = "DEMON RUINS"

ALL = NIGHT + FIELD + REGULAR + GROUPS
