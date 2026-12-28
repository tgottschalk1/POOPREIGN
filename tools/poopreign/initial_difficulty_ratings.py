"""One-time 2026-11-01 design estimates, not measured combat balance.

Used only by difficulty_workbook.py seed-existing. Never overwrites reviewed data.
New imports must receive an explicit source progression profile, not these defaults.
"""
import re

# (rating, source progression). Source order is deliberately separate from role:
# an early boss can rate lower than a late ordinary enemy.
BY_ID = {}


def group(prefix, rating, progression, ids):
    for id_ in ids.split():
        BY_ID[prefix + "." + id_] = (rating, progression)


group("ds1", 1, "Undead Asylum / beginning", "asylum_demon armored_hollow undead_soldier")
group("ds1", 2.5, "Undead Burg / early route", "taurus_demon black_knight_sword")
group("ds1", 3, "Undead Parish / first bell", "bell_gargoyles balder_knight_sword")
group("ds1", 3.5, "Lower Burg / Depths", "capra_demon undead_assassin butcher engorged_zombie")
group("ds1", 4, "Darkroot / optional early-mid route", "sif crystal_golem golden_crystal_golem")
group("ds1", 4.5, "Blighttown / second bell", "infested_barbarian_club")
group("ds1", 5.5, "Sen's Fortress / Anor Londo approach", "iron_golem sentinel stray_demon")
group("ds1", 6.5, "Anor Londo / Lordvessel milestone", "ornstein smough")
group("ds1", 8, "Demon Ruins / post-Lordvessel", "demon_firesage")
group("ds1", 9, "Late DLC / Royal Wood", "artorias")
group("ds1", 10, "Final boss / DLC finale", "gwyn manus")

group("sekiro", 1.5, "Ashina Outskirts / opening", "ashina_gunner ashina_sword_soldier")
group("sekiro", 2.5, "Ashina Outskirts / early miniboss", "chained_ogre")
group("sekiro", 3, "Ashina Castle approach / first main boss", "gyoubu blazing_bull")
group("sekiro", 4, "Senpou / early-mid branching routes", "senpou_rat taro_bell taro_hammer")
group("sekiro", 5, "Ashina Castle / Genichiro milestone", "genichiro way_of_tomoe")
group("sekiro", 5.5, "Midgame branching routes", "long_arm_centipede_giraffe shichimen_warrior mist_noble")
group("sekiro", 6.5, "Sunken Valley / Guardian Ape milestone", "guardian_ape guardian_ape_headless headless_ape brown_ape")
group("sekiro", 8, "Fountainhead Palace / late-game gate", "corrupted_monk corrupted_monk_phase2")
group("sekiro", 9.5, "Late optional memory / final invasion", "owl_father demon_of_hatred")
group("sekiro", 10, "Final boss", "isshin_sword_saint isshin_phase2 isshin_phase3")

group("minecraft", 1, "Common Overworld night spawns", "zombie spider")
group("minecraft", 1.5, "Common Overworld night spawns; ranged/explosive", "skeleton creeper")
group("minecraft", 2.5, "Less common Overworld / patrol encounter", "enderman pillager")
group("minecraft", 3.5, "Village guardian or uncommon mansion/raid enemy", "iron_golem vindicator")
group("minecraft", 4.5, "Rare mansion / later raid waves", "evoker vex")
group("minecraft", 5, "Rare late raid-wave mount", "ravager")
group("minecraft", 9, "Player-summoned boss requiring Nether fortress resources", "wither")
group("minecraft", 9.5, "End dimension / main progression finale", "ender_dragon")
group("minecraft", 1, "Support dependency; not an independent lottery entry", "end_crystal impact")

group("valheim", 1.5, "Black Forest / first post-Meadows biome", "greydwarf")
group("valheim", 2.5, "Black Forest / burial chambers", "greydwarf_brute greydwarf_shaman skeleton skeleton_archer ghost rancid_remains")
group("valheim", 3.5, "Black Forest / stronger roaming enemy", "troll troll_log")
group("valheim", 2, "Meadows / first biome boss", "eikthyr")
group("valheim", 4, "Black Forest / second biome boss", "elder tentaroot")
group("valheim", 5.5, "Swamp / third biome", "draugr draugr_archer blob")
group("valheim", 6, "Swamp / third biome boss", "bonemass")
group("valheim", 8, "Mountains / fourth biome boss", "moder")
group("valheim", 8.5, "Plains / fifth biome enemies", "fuling deathsquito")

# Earliest normal stage/route estimates, NOT promises of a fixed spawn minute.
# Director credits, stage-clear gates, DLC stages and loops affect actual arrival.
group("ror2", 1.5, "Stage 1 common director enemies", "beetle lemurian wisp jellyfish")
group("ror2", 2.5, "Stage 1; higher-cost director enemies", "golem beetleguard")
group("ror2", 4, "Stage 1 teleporter bosses; ordinary appearances need director budget", "beetlequeen titan vagrant")
group("ror2", 4, "Stage 2+ / later director budget than basic Stage 1 enemies", "greaterwisp")
group("ror2", 4.5, "Stage 2+ teleporter / higher director-credit budget", "clayboss magmaworm")
group("ror2", 5.5, "Stage 3 route / later director selection", "imp")
group("ror2", 6.5, "Stage 3+ teleporter boss / high director cost", "impboss")
group("ror2", 7, "Stage 4 / late-stage director enemy", "claybruiser lemurianbruiser")
group("ror2", 7, "Late first-loop stages / DLC Void encounters", "voidjailer")
group("ror2", 8, "Stage 5 Sky Meadow route", "parent")
group("ror2", 8.5, "Stage 5 Sky Meadow teleporter boss", "grandparent")
group("ror2", 10, "Final / alternate final boss route", "brother brotherhurt voidraidcrab falsesonboss")

group("ds2", 1.5, "Things Betwixt / Forest of Fallen Giants opening", "ogre ogre_strong lastgiant")
group("ds2", 2.5, "Forest of Fallen Giants / early boss", "pursuer")
group("ds2", 4, "Lost Bastille / early Great Soul route", "ruinsentinels ruinsentinels_b ruinsentinels_c lostsinner")
group("ds2", 5, "Huntsman's Copse / Harvest Valley / Shaded Woods routes", "covetousdemon mytha najka rotten")
group("ds2", 7, "Drangleic Castle / late main route", "lookingglassknight lookingglassphantomhalberd lookingglassphantomugs")
group("ds2", 7.5, "Shrine of Amana / Aldia's Keep", "demonofsong guardiandragon")
group("ds2", 9, "Endgame memories / optional late covenant", "giantlord darklurker darklurkerclone")
group("ds2", 9.5, "Late Crown DLC", "siralonne ludzallen zallen charredloyceknight")
group("ds2", 10, "Crown of the Ivory King finale", "burntivoryking")

group("ds3", 1, "Cemetery of Ash / opening", "iudex_gundyr crystal_lizard")
group("ds3", 2, "High Wall of Lothric / early route", "vordt pus_of_man winged_knight_halberd winged_knight_twinaxes")
group("ds3", 2.5, "Undead Settlement", "hollow_slave_axe hollow_slave_flamberge hollow_slave_pick cathedral_evangelist boreal_outrider_knight")
group("ds3", 3.5, "Road of Sacrifices / Crucifixion Woods", "crystal_sage crystal_sage_clone corvian corvian_storyteller lycanthrope lycanthrope_hunter")
group("ds3", 4.5, "Cathedral of the Deep / Farron Keep", "cathedral_knight_crossbow cathedral_knight_greatsword cathedral_knight_mace man_grub man_grub_caster elder_ghru ghru_curved_sword ghru_dagger_talisman ghru_mad_bearded ghru_mad_horned ghru_spear darkwraith deep_accursed giant_slave massive_giant_slave")
group("ds3", 5, "Farron Keep / first Lord of Cinder", "abyss_watchers abyss_watchers_phase2 abyss_watcher_add abyss_watcher_red_eye")
group("ds3", 5.5, "Catacombs / Smouldering Lake", "bonewheel_skeleton carthus_sand_worm old_demon_king demon")
group("ds3", 6.5, "Irithyll / Anor Londo / Profaned Capital", "pontiff_sulyvahn pontiff_clone pontiff_knight_scythe pontiff_knight_sword fire_witch sulyvahns_beast jailer_handmaid monstrosity_of_sin aldrich yhorm")
group("ds3", 7.5, "Post-Lords Lothric Castle / optional late areas", "champion_gundyr oceiros dragonslayer_armour pus_of_man_castle mimic")
group("ds3", 9, "Grand Archives / late DLC", "lorian lorian_and_lothric lothric sister_friede friede_with_ariandel father_ariandel blackflame_friede corvian_knight_rapier corvian_knight_talons angel angel_pilgrim")
group("ds3", 9.5, "Ringed City / endgame DLC enemies", "ringed_knight_greatswords ringed_knight_spear ringed_knight_sword judicator")
group("ds3", 10, "Main / DLC finale", "soul_of_cinder soul_of_cinder_phase2 slave_knight_gael slave_knight_gael_phase2 midir")
group("bloodborne", 2, "Central Yharnam / opening bosses", "cleric_beast father_gascoigne")
group("bloodborne", 3.5, "Old Yharnam / Cathedral Ward", "blood_starved_beast vicar_amelia")
group("bloodborne", 5, "Hypogean Gaol / optional midgame route", "darkbeast_paarl")
group("bloodborne", 7, "Cainhurst / optional late route", "martyr_logarius")
group("bloodborne", 9, "Hunter's Nightmare / late DLC", "ludwig lady_maria")
group("bloodborne", 10, "Main / DLC finale", "gehrman orphan_of_kos")

# Longest matching name wins (e.g. Blackflame Monk before Fire Monk).
NATIVE_NAMES = [
    (1.5, "Limgrave / common opening enemies", "commoner|wandering noble|godrick foot|godrick soldier|rat|stray|wolf|man-bat|slug|land squirt|miranda sprout|shambling corpse|grave skeleton|demi-human|miner|stonedigger|scarab|spirit jellyfish|putrid flesh|crab"),
    (3, "Limgrave / Stormveil / early optional enemies", "godrick knight|exile soldier|kaiden|highwayman|giant dog|giant ant|giant skeleton|mad pumpkin|grafted scion|banished knight|guilty|living jar|ancestral follower|basilisk|imp|misbegotten|guardian golem|tree sentinel|leonine|demi-human chief|cemetery shade|tibia mariner|red wolf"),
    (4.5, "Liurnia / Caelid / underground midgame", "raya lucaria|glintstone|crystalian|perfumer|albinauric|omen|abductor virgin|bloodbane|fingercreeper|black knife|nox|silver tear|revenant|runebear|flying dragon|grafted monarch|godrick|royal carian|loretta|ancestor spirit|sanguine noble|magma wyrm|kindred of rot|larva of rot|vulgar militia|radahn soldier|radahn foot|redmane knight|fallen hawks|starcaller|battlemage|oracle envoy|erdtree guardian"),
    (6.5, "Altus / Leyndell / later optional routes", "leyndell|mausoleum|fire monk|depraved perfumer|large wormface|wormface|blackflame|fire prelate|page|erdtree avatar|ulcerated|crucible|draconic|bell bearing|elemer|dragonkin|death rite|fallingstar|valiant gargoyle|black blade|commander niall|great wyrm|naturalborn|astel|morgott|fell omen|godskin"),
    (8, "Mountaintops / Consecrated Snowfield / Farum Azula", "snowfield|azula beastman|putrid ancestral|ancient hero of zamor"),
    (2.5, "Limgrave / early Liurnia", "troll|marionette|warhawk|goat|snail"),
    (4.5, "Liurnia / Caelid / underground branches", "clayman|cuckoo knight|cleanrot|crayfish|omenkiller|graven school|frenzied nomad|giant silver tear"),
    (6, "Altus Plateau / Dominula", "dominula celebrant"),
    (8.5, "Haligtree / late optional areas", "haligtree|putrid avatar|mohg"),
    (8, "Shadow of the Erdtree / expansion enemies", "curseblade|death knight|bloodfiend|gravebird|fire knight|spider scorpion|horned warrior|inquisitor|great red bear|messmer soldier|ghostflame dragon|imp (lion|man-fly|commoner (pot)|disciple of rot|divine beast dancing lion"),
    (9, "Shadow of the Erdtree / late expansion areas", "golden hippopotamus|demi-human swordmaster"),
    (3.5, "Dark Souls I / Depths", "gaping dragon"),
    (5, "Dark Souls II / Brightstone Cove", "duke's dear freja|smelter demon"),
    (7.5, "Dark Souls III / Lothric Castle gate", "dancer of the boreal"),
    (9.5, "Dark Souls III / Archdragon Peak optional finale", "king of the storm|nameless king"),
    (4, "Elden Ring / Liurnia main boss", "rennala"),
    (5.5, "Elden Ring / Caelid Great Rune route", "starscourge radahn"),
    (7.5, "Elden Ring / Leyndell or Mt. Gelmir major boss", "god-devouring|rykard|morgott, the omen"),
    (9, "Elden Ring / Mountaintops and Farum Azula", "fire giant|beast clergyman|maliketh|placidusax|fortissax|godfrey|hoarah loux"),
    (10, "Elden Ring / final boss or late optional finale", "malenia|radagon|elden beast"),
    (8, "Shadow of the Erdtree / early main expansion boss", "rellana"),
    (9, "Shadow of the Erdtree / later main and optional bosses", "messmer|metyr|midra|putrescent|scadutree|commander gaius|romina"),
    (10, "Shadow of the Erdtree / expansion finale or late optional boss", "promised consort|bayle")
]


def seed(definition):
    id_, name = definition["id"], definition.get("display_name", "")
    role = "boss" if definition.get("kind") in ("boss", "miniboss") else "enemy"
    if id_ in ("ror2.claybruiser", "ror2.lemurianbruiser", "ror2.voidjailer"):
        role = "enemy"  # Ordinary source director mobs, despite the old lab tag.
    confidence = "estimated"
    if id_ == "tung.tung_tung_tung_sahur":
        return dict(rating=7, role="enemy", weight=3, special="favorite_tung", confidence="owner_directed",
                    source_progression="Special high-tier enemy; not a conventional progression game",
                    basis="Owner: strong enemy, more common. Weight 3 within eligible tier only; hit replacement capped to its rating.")
    if id_ == "granny.granny":
        return dict(rating=8, role="boss", weight=1, confidence="owner_directed",
                    source_progression="Standalone pursuer; explicit difficulty exception",
                    basis="Owner: hard boss because of 46,134 HP and high damage; existing stats preserved.")
    if id_ in BY_ID:
        rating, progression = BY_ID[id_]
    else:
        lower = name.lower()
        # For mixed native groups, classify each component by its most specific
        # name first, then take the strongest component's progression.
        matches = []
        for component in lower.split(" + "):
            choices = [(len(word), rating, progression) for rating, progression, words in NATIVE_NAMES
                       for word in words.split("|") if word in component]
            if choices:
                matches.append(max(choices))
        if matches:
            _, rating, progression = max(matches, key=lambda row: row[1])
        else:
            rating = 6 if role == "boss" else 5
            progression = "Unresolved source area; provisional mid-tier until source placement is reviewed"
            confidence = "provisional"
    basis = "Source progression design estimate; flexible routes use typical intended order, not speedrun access."
    if id_.startswith("ror2."):
        basis = "Earliest normal stage/route and director cost estimate; no fixed minute threshold. Stage 3/4 enemies rate above Stage 1/2; DLC/loop exceptions need source-card review."
    elif id_.startswith("minecraft."):
        basis = "Owner rarity policy: common mobs low, rarer patrol/mansion/raid mobs higher; Wither and Ender Dragon high."
    elif confidence == "provisional":
        basis = "Source identity/area unresolved; explicit provisional assignment, not researched progression or playtest evidence."
    # A full native group is one vote; simultaneous extra bodies add modest
    # pressure, rather than pretending every additional member is a later area.
    if id_.startswith("native.encounter."):
        count = 1 + len(definition.get("companions", []))
        rating = min(10, rating + min(1, .25 * (count - 1)))
        if count > 1:
            basis += f" Native composition has {count} simultaneous bodies."
    result = dict(rating=rating, role=role, weight=1, confidence=confidence,
                  source_progression=progression, basis=basis)
    if id_.startswith("ror2."):
        stage = re.search(r"Stage (\d+)", progression)
        result.update(source_first_stage=int(stage[1]) if stage else None,
                      source_min_stage_clears=None,
                      source_route="Final/alternate finale" if not stage else "Normal stage route estimate; DLC alternatives need card review")
    return result
