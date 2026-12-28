"""Apply the curated online-research pass to design data only; no game/tests/install.

Sources were consulted 2026-11-01. Numbers below are this mod's editorial ratings,
never represented as ratings published by a wiki, a poll average or combat tests.
Run explicitly with --apply; do not rerun over subsequent owner balance edits.
"""
import argparse
from collections import Counter
import json
import re

import difficulty
import difficulty_workbook

DATE = "2026-11-01"
SOURCES = {}


def source(key, game, kind, title, url, notes, access="page"):
    SOURCES[key] = dict(game=game, type=kind, title=title, url=url,
                        accessed=DATE, access=access, notes=notes)


source("ds1_areas", "Dark Souls 1", "progression", "Wikidot: connected areas and bosses", "https://darksouls.wikidot.com/areas", "Area connections and boss locations; flexible routes are not a strict numeric order.")
source("ds1_bosses", "Dark Souls 1", "progression", "Wikidot: bosses", "https://darksouls.wikidot.com/bosses", "Boss locations and required/optional status.")
source("ds1_black_knight", "Dark Souls 1", "mechanics", "Wikidot: Black Knight", "https://darksouls.wikidot.com/black-knight", "Early Burg placement is dangerous despite early access; later rows have different HP.", "search_excerpt")
source("ds1_stray", "Dark Souls 1", "progression", "Wikidot: Stray Demon", "https://darksouls.wikidot.com/stray-demon", "Return visit to the Asylum, not Sen's Fortress.", "search_excerpt")
source("ds1_parry", "Dark Souls 1", "mechanics", "Wikidot: parry", "https://darksouls.wikidot.com/parry", "Gwyn can be parried in DS1; that source advantage is not assumed to transfer to Nightreign.", "search_excerpt")
source("ds1_opinion", "Dark Souls 1", "community_opinion", "Players compare boss difficulty", "https://www.reddit.com/r/darksouls/comments/1cbt5mw/", "Discussion, not a representative survey. Manus/Artorias/O&S and parry-dependent Gwyn illustrate build dependence.")
source("ds2_areas", "Dark Souls II", "progression", "Wikidot: areas", "https://darksouls2.wikidot.com/areas", "Branching route connections; Forest/Bastille versus Drangleic and DLC.")
source("ds2_bosses", "Dark Souls II", "progression", "Wikidot: bosses and locations", "https://darksouls2.wikidot.com/bosses", "Boss location and optional status; companions are not extra independent bosses.")
source("ds2_opinion", "Dark Souls II", "community_survey", "DS2 boss difficulty ranking results", "https://www.reddit.com/r/DarkSouls2/comments/hu0xbt/", "User-posted ranking: Covetous last, Last Giant near bottom, Darklurker/Lud and Zallen/Sir Alonne near top. Sample methodology not established.")
source("ds2_smelter", "Dark Souls II", "progression", "Wikidot: Iron Keep", "https://darksouls2.wikidot.com/iron-keep", "Red Smelter Demon belongs to Iron Keep; blue variant is a different DLC encounter.", "search_excerpt")
source("ds3_route", "Dark Souls III", "progression", "GamesRadar: boss guide", "https://www.gamesradar.com/dark-souls-3-boss-guide-walkthrough/", "Base-game sequence and optional bosses; guide order is context, not a difficulty score.")
source("ds3_mimic", "Dark Souls III", "progression", "Neoseeker: High Wall walkthrough", "https://www.neoseeker.com/dark-souls-iii/walkthrough/High_Wall_of_Lothric", "The High Wall already has a Mimic. Its initial 7.5 late-game classification was wrong.", "search_excerpt")
source("ds3_ariandel", "Dark Souls III", "progression", "Ashes of Ariandel content", "https://darksouls.fandom.com/wiki/Ashes_of_Ariandel", "Corvian Knights belong to this expansion, not the Grand Archives.", "search_excerpt")
source("ds3_opinion", "Dark Souls III", "community_opinion", "Hardest DS3 boss discussion/poll", "https://www.reddit.com/r/darksouls3/comments/1uy2z2r/hardest_ds3_boss/", "Comments favor Friede/Midir but disagree over Gael and builds. Poll totals not available in fetched text; no invented percentages.")
source("sekiro_route", "Sekiro", "progression_and_guide", "PowerPyx: chronological boss guide", "https://www.powerpyx.com/sekiro-shadows-die-twice-boss-guide-all-bosses/", "Route-dependent chronology, illusion versus True Monk, and encounter mechanics. Old stealth/cheese advice is not assumed current or portable.")
source("mist_noble", "Sekiro", "mechanics", "Gamepressure: Mist Noble", "https://www.gamepressure.com/sekiro-shadows-die-twice/mist-noble/zfc0ff", "A mechanically weak encounter despite its Hidden Forest location; allows a documented exception to progression.")
source("sekiro_opinion", "Sekiro", "community_opinion", "Hardest bosses excluding Isshin and Demon of Hatred", "https://www.reddit.com/r/Sekiro/comments/1axmin1/", "Discussion contains deliberate Mist Noble jokes. Jokes are not difficulty evidence; ordinary opinions are build/skill dependent.")
source("bb_world", "Bloodborne", "progression", "Bloodborne Wiki: world and progression", "https://www.bloodborne-wiki.com/p/world.html", "World progression context; does not imply that late access makes every boss equally difficult.")
source("bb_bosses", "Bloodborne", "progression", "Bloodborne Wiki: boss index", "https://www.bloodborne-wiki.com/p/bosses.html", "Base-game and DLC encounter context. Bloodborne remains planned, not enabled by these ratings.")
source("bb_logarius", "Bloodborne", "progression", "Bloodborne Wiki: Martyr Logarius", "https://www.bloodborne-wiki.com/2015/03/martyr-logarius.html", "Cainhurst optional branch.")
source("bb_ludwig", "Bloodborne", "mechanics", "Bloodborne Wiki: Ludwig", "https://www.bloodborne-wiki.com/2015/10/ludwig.html", "DLC boss with Accursed/Holy Blade phases.")
source("bb_orphan", "Bloodborne", "progression", "Bloodborne Wiki: Orphan of Kos", "https://www.bloodborne-wiki.com/2015/11/orphan-of-kos.html", "Fishing Hamlet finale.", "search_excerpt")
source("bb_maria", "Bloodborne", "progression", "Bloodborne Wiki: Lady Maria", "https://www.bloodborne-wiki.com/2015/11/lady-maria-of-astral-clocktower.html", "Astral Clocktower in The Old Hunters.", "search_excerpt")
source("bb_opinion", "Bloodborne", "community_survey", "Bloodborne boss survey: hardest/easiest sections", "https://www.reddit.com/r/bloodborne/comments/gzam2a/", "Use HARDEST/EASIEST sections, not favorites: Orphan leads hardest; Ludwig and Logarius also draw votes. Convenience sample; favorite votes are not difficulty votes.")
source("ror2_director", "Risk of Rain 2", "spawn_data", "Wiki.gg: director spawn-card table", "https://riskofrain2.wiki.gg/wiki/Director", "Indexed spawn categories, credit costs, stage conditions and environments. Direct page access returned 403; only visible indexed excerpts were used. Do not turn stage conditions into a fixed minute.", "search_excerpt")
source("ror2_older_director", "Risk of Rain 2", "spawn_data", "Fandom: earlier director table", "https://riskofrain2.fandom.com/wiki/Directors", "Cross-check older base/SotV pools against newer wiki.gg expansion pools; differences are version/scope caveats.", "search_excerpt")
source("ror2_greater", "Risk of Rain 2", "mechanics", "Wiki.gg: Greater Wisp", "https://riskofrain2.wiki.gg/wiki/Greater_Wisp", "High credit cost; not inherently a Stage 2 unlock.", "search_excerpt")
source("ror2_early_wisp", "Risk of Rain 2", "community_observation", "Greater Wisp on Stage 1 reports", "https://www.reddit.com/r/riskofrain/comments/1mzsagi/", "Players report rare Stage 1 appearances, consistent with expensive cards rather than an absolute Stage 2 gate.", "search_excerpt")
source("ror2_templar", "Risk of Rain 2", "mechanics", "Wiki.gg: Clay Templar", "https://riskofrain2.wiki.gg/wiki/Clay_Templar", "Dangerous sustained fire, but interruptible and sensitive to cover; high cost is not a universal Stage 4 lock.", "search_excerpt")
source("ror2_opinion", "Risk of Rain 2", "community_opinion", "Immediate enemy threat discussion", "https://www.reddit.com/r/riskofrain/comments/12yba15/", "Elder Lemurians and Templars attract threat reports. Exclude elite/item modifiers when rating ordinary imports.")
source("ror2_counterpoint", "Risk of Rain 2", "community_opinion", "Players disagree about enemy threat tiers", "https://www.reddit.com/r/riskofrain/comments/1ege7mn/", "Counterexamples note Templar cover/counterplay and survivor dependence; no universal danger ranking.", "search_excerpt")
source("ror2_queen", "Risk of Rain 2", "mechanics", "Wiki.gg: Beetle Queen", "https://riskofrain2.wiki.gg/wiki/Beetle_Queen", "Can summon Beetle Guards, allowing early summoned appearances distinct from director appearances.", "search_excerpt")
source("ror2_void_seed", "Risk of Rain 2", "spawn_data", "Wiki.gg: Void Seed", "https://riskofrain2.wiki.gg/wiki/Seed", "Optional Void Seed context is not a fixed numbered normal stage.", "search_excerpt")
source("valheim_bosses", "Valheim", "progression_and_guide", "Valheim Wiki: boss strategies", "https://valheim.fandom.com/wiki/Boss_strategies", "First four biome bosses are Eikthyr, Elder, Bonemass, Moder. Preparation and resistance matter.", "search_excerpt")
source("valheim_creatures", "Valheim", "progression", "Valheim Wiki: creatures by biome", "https://valheim.fandom.com/wiki/Creatures", "Black Forest roster includes skeletons, ghosts, rancid remains, greydwarfs and trolls.", "search_excerpt")
source("valheim_squito", "Valheim", "mechanics", "Valheim Wiki: Deathsquito", "https://valheim.fandom.com/wiki/Deathsquito", "Plains creature; high burst and low health.", "search_excerpt")
source("valheim_plains", "Valheim", "mechanics", "Windows Central: Plains enemies", "https://www.windowscentral.com/valheim-plains-guide", "Fuling/Deathsquito context and shield counterplay.", "search_excerpt")
source("valheim_opinion", "Valheim", "community_opinion", "What was your hardest boss?", "https://www.reddit.com/r/valheim/comments/w47a0r/", "Bonemass experiences depend heavily on preparation. Ignore modded/starred bosses and accidental double summons.")
source("valheim_squito_opinion", "Valheim", "community_opinion", "Deathsquito counterplay discussion", "https://www.reddit.com/r/valheim/comments/1g8ckqa/", "Some players find them lethal, others easy to block; avoid treating surprise deaths as universal duel difficulty.", "search_excerpt")
source("mc_evoker", "Minecraft", "official_mechanics", "Mojang: Meet the Evoker", "https://www.minecraft.net/en-us/article/meet-evoker", "Mansion spellcaster, fangs, summoned wall-passing Vexes; source description supports a rarity/threat distinction.")
source("mc_vex", "Minecraft", "official_mechanics", "Mojang: Meet the Vex", "https://www.minecraft.net/en-us/article/meet-vex", "Summoned flying harassment with deliberate limitations.")
source("mc_raid", "Minecraft", "spawn_data", "Minecraft Wiki: raids", "https://minecraft.wiki/w/Raid", "Raid waves and difficulty-dependent composition; a ravager is not exclusively a final-wave mob.", "search_excerpt")
source("mc_wither", "Minecraft", "official_mechanics", "Mojang: Meet the Wither", "https://www.minecraft.net/en-us/article/meet-wither", "Deliberately summoned boss; owner requests a high rating.")
source("mc_edition", "Minecraft", "community_opinion", "Java versus Bedrock Wither discussion", "https://www.reddit.com/r/Minecraft/comments/1e4h7f3/", "Edition matters: do not import Bedrock-only boss difficulty claims into a Java-derived roster.", "search_excerpt")
source("er_route", "Elden Ring", "progression", "Eldenpedia: recommended level by location", "https://eldenring.wiki.gg/wiki/Recommended_Level_by_Location", "Region scaling/level context only; individual native model variants still need placement evidence.", "search_excerpt")
source("er_fire_monk", "Elden Ring", "progression", "Fire Monk locations", "https://eldenring.fandom.com/wiki/Fire_Monk", "Fire Monks already occur in Liurnia, not only Mountaintops.", "search_excerpt")
source("er_zamor", "Elden Ring", "progression", "Ancient Hero of Zamor locations", "https://eldenring.fandom.com/wiki/Ancient_Hero_of_Zamor", "Weeping Evergaol is an early optional variant; later Zamor enemies must not be conflated.", "search_excerpt")
source("er_opinion", "Elden Ring", "community_opinion", "Malenia versus Consort Radahn discussion", "https://www.reddit.com/r/Eldenring/comments/1frp1km/", "Opposing build/patch-dependent views support keeping both top-tier, not declaring a universal winner.")
source("er_opinion_counter", "Elden Ring", "community_opinion", "Post-nerf Consort Radahn versus Malenia", "https://www.reddit.com/r/Eldenring/comments/1rggnp8/is_consort_radahn_really_harder_than_malenia/", "Patch state and builds change experiences; rankings remain subjective.", "search_excerpt")
source("er_maliketh_opinion", "Elden Ring", "community_opinion", "Players name their hardest boss", "https://www.reddit.com/r/eldenringdiscussion/comments/1wwx841/which_boss_was_the_hardest_to_you/", "Includes Maliketh difficulty reports, alongside differing Messmer/Consort experiences.", "search_excerpt")
source("ror2_wisp", "Risk of Rain 2", "spawn_data", "Wiki.gg: Lesser Wisp", "https://riskofrain2.wiki.gg/wiki/Lesser_Wisp", "Director cost 10 in the viewed indexed entry.", "search_excerpt")
source("ror2_meridian", "Risk of Rain 2", "progression", "Wiki.gg: environments and Prime Meridian", "https://riskofrain2.wiki.gg/wiki/Stage_4", "False Son belongs to the Path of the Colossus finale; numerical expedition stage depends on how the route is entered.", "search_excerpt")

REVISIONS = {}


def revise(ids, base, delta, refs, note, progression=None, community="", **extra):
    for id_ in ids.split():
        REVISIONS[id_] = dict(progression_rating=base, challenge_adjustment=delta,
                              source_refs=refs.split(), research_note=note,
                              community_notes=community, **extra)
        if progression:
            REVISIONS[id_]["source_progression"] = progression


# Progression is the main input; source mechanics/opinion usually adjusts by at
# most 1.5 points. Exceptional gimmicks are explicitly named rather than hidden.
revise("ds1.asylum_demon", 1, .5, "ds1_bosses ds1_areas", "Opening boss; tutorial position does not make it ordinary hollow fodder.")
revise("ds1.black_knight_sword", 2.5, 1, "ds1_black_knight", "Optional early Burg elite; avoid rating it like the surrounding hollows.")
revise("ds1.capra_demon", 3.5, .5, "ds1_bosses ds1_opinion", "Early boss with a difficult source encounter context; only a modest portable adjustment.", community="Arena and dogs contribute to source reputation; a solo open-arena import does not inherit that entire difficulty.")
revise("ds1.ornstein", 6.5, .5, "ds1_bosses ds1_opinion", "Anor Londo milestone; modest individual pressure adjustment.", community="Source opinions usually concern the Ornstein/Smough duo; do not assign the entire duo's difficulty to a solo actor.")
revise("ds1.smough", 6.5, 0, "ds1_bosses ds1_opinion", "Anor Londo milestone; retain source progression for the individual body.", community="Duo difficulty depends on the paired encounter; solo Smough is not that whole fight.")
revise("ds1.stray_demon", 5.5, 0, "ds1_stray ds1_areas", "Correct area label without inventing a mandatory return time.", progression="Undead Asylum revisited; optional return after reaching the Parish lift")
revise("ds1.gwyn", 10, -.75, "ds1_bosses ds1_parry ds1_opinion", "Finale progression retained; modest conditional adjustment rather than automatically hardest.", community="Source parrying can simplify Gwyn; Nightreign parry equivalence is unverified, so no large downgrade.")
revise("ds1.artorias", 9, .5, "ds1_bosses ds1_opinion", "Late DLC challenge; community difficulty is supplemental.")
revise("ds1.manus", 10, 0, "ds1_bosses ds1_opinion", "DLC finale; already at scale ceiling.")

revise("ds2.pursuer", 2.5, 1, "ds2_bosses ds2_opinion", "Early encounter with stronger first-playthrough pressure.")
revise("ds2.covetousdemon", 5, -1.5, "ds2_bosses ds2_opinion", "Mid-route location, unusually low combat challenge.", progression="Earthen Peak; middle of the Iron Keep branch", community="The cited community ranking places Covetous Demon at its easiest end; this is not a population-wide score.")
revise("ds2.demonofsong", 7.5, -1, "ds2_bosses ds2_opinion", "Late access does not imply top-tier duel pressure.", progression="Shrine of Amana; late main route")
revise("ds2.guardiandragon", 7.5, -.5, "ds2_bosses ds2_opinion", "Optional counterplay and relatively low reported pressure temper late progression.", progression="Aldia's Keep; late main route")
revise("ds2.giantlord", 9, -1, "ds2_bosses ds2_opinion", "Endgame access, but lower reported combat pressure than the hardest optional bosses.", progression="Memory of Jeigh; endgame")
revise("ds2.ruinsentinels ds2.ruinsentinels_b ds2.ruinsentinels_c", 4, .5, "ds2_bosses ds2_opinion", "Bastille multi-body difficulty; keep individual increment modest.", community="Source ranking is for the group; simultaneous actors remain one encounter and receive composition pressure separately.")
revise("ds2.darklurker ds2.darklurkerclone", 9, .5, "ds2_bosses ds2_opinion", "Late optional covenant encounter; group mechanics contribute.")
revise("ds2.burntivoryking", 10, -.5, "ds2_bosses ds2_opinion", "DLC finale remains high without claiming it is universally hardest.", community="Source soldier preparation changes the encounter; do not transfer runback/preparation difficulty blindly.")
revise("ds2.rotten", 5, 0, "ds2_bosses ds2_areas", "Correct the mixed route label while retaining the current milestone rating.", progression="Black Gulch; one of the four Great Soul branches")
revise("ds2.mytha", 5, 0, "ds2_bosses ds2_areas", "Earthen Peak route; source poison-arena preparation does not automatically transfer.", progression="Earthen Peak; Harvest Valley / Iron Keep branch")
revise("ds2.najka", 5, 0, "ds2_bosses ds2_areas", "Shaded Woods branch, distinct from Earthen Peak.", progression="Shaded Ruins; Shaded Woods / Brightstone Cove branch")
revise("ds2.lostsinner", 4, .25, "ds2_bosses ds2_opinion", "Early Great Soul branch; darkness/preparation affects source reports.", progression="Sinner's Rise after Lost Bastille; Great Soul branch")

revise("ds3.iudex_gundyr", 1, 1, "ds3_route", "Opening boss with a transformation; remains low-tier, above basic opening enemies.")
revise("ds3.crystal_lizard", 1, 1.5, "ds3_route", "Optional opening-area Ravenous Crystal Lizard; combat pressure exceeds ordinary tutorial enemies.", evidence_scope="area_context")
revise("ds3.mimic", 2.5, 1.5, "ds3_mimic", "Correct first appearance: an optional High Wall elite, not a late Castle-only enemy.", progression="High Wall of Lothric; optional early Mimic, with later repeated placements")
revise("ds3.pontiff_sulyvahn ds3.pontiff_clone", 6.5, .75, "ds3_route ds3_opinion", "Mid-late main route; offensive pressure warrants a modest increase.", community="Opinions depend on parrying/build; clone row follows the parent encounter, not an independent difficulty vote.")
revise("ds3.yhorm", 6.5, -.5, "ds3_route", "Source Storm Ruler gimmick is contextual; use only a small downgrade.", community="Source gimmick convenience is not guaranteed in Nightreign.")
revise("ds3.champion_gundyr", 7.5, .5, "ds3_route ds3_opinion", "Late optional rematch; more pressure than the tutorial encounter.")
revise("ds3.sister_friede ds3.friede_with_ariandel ds3.father_ariandel ds3.blackflame_friede", 9, .75, "ds3_ariandel ds3_opinion", "Late-intended Ashes of Ariandel encounter; first phase carries its complete encounter rating.", progression="Painted World of Ariandel; DLC finale (early access possible)", community="Discussion frequently highlights Friede/Midir; exact ordering varies by build and player.")
revise("ds3.corvian_knight_rapier ds3.corvian_knight_talons", 8.5, .5, "ds3_ariandel", "Correct the source area; late-intended DLC enemy despite flexible entry.", progression="Painted World of Ariandel / Corvian Settlement; DLC route")
revise("ds3.soul_of_cinder ds3.soul_of_cinder_phase2", 10, -.5, "ds3_route ds3_opinion", "Finale position retained; combat reports do not consistently place it above late DLC bosses.")

revise("sekiro.chained_ogre", 2.5, .5, "sekiro_route", "Early miniboss with punishing grabs; small portable pressure adjustment.")
revise("sekiro.genichiro sekiro.way_of_tomoe", 5, .75, "sekiro_route sekiro_opinion", "Castle skill-check; associated later phase inherits the first encounter's source milestone.")
revise("sekiro.mist_noble", 5, -3.5, "mist_noble sekiro_route sekiro_opinion", "Explicit weak-gimmick exception: midgame location but negligible direct combat pressure.", progression="Ashina Depths / Hidden Forest; midgame route", community="The community's 'hardest Mist Noble' comments are a running joke, not evidence of high difficulty.", exception="weak_gimmick")
revise("sekiro.long_arm_centipede_giraffe", 5.5, -.5, "sekiro_route", "Midgame route with a narrow, repeatable counterplay pattern.")
revise("sekiro.guardian_ape sekiro.guardian_ape_headless", 6.5, .5, "sekiro_route sekiro_opinion", "Midgame branch boss; complete beast/headless encounter remains one entry.")
revise("sekiro.headless_ape sekiro.brown_ape", 6.5, .75, "sekiro_route", "Optional follow-up after Guardian Ape; simultaneous pressure is separate from source order.")
revise("sekiro.corrupted_monk sekiro.corrupted_monk_phase2", 8, 0, "sekiro_route", "Registry uses the multi-life True Monk; distinguish it from the earlier illusion.", progression="Fountainhead Palace entrance / True Corrupted Monk; late main route")
revise("sekiro.owl_father sekiro.demon_of_hatred", 9.5, .25, "sekiro_route sekiro_opinion", "Late optional encounters with strong reported challenge; maintain finale-adjacent tier.")

revise("bloodborne.father_gascoigne", 2, 1, "bb_bosses bb_opinion", "Opening mandatory boss; stronger combat pressure than Cleric Beast despite similar source position.")
revise("bloodborne.blood_starved_beast", 3.5, .5, "bb_bosses bb_opinion", "Early optional Old Yharnam fight; modest pressure adjustment.")
revise("bloodborne.martyr_logarius", 7, .75, "bb_logarius bb_opinion", "Cainhurst optional encounter; community survey supplies supplemental challenge evidence.")
revise("bloodborne.ludwig", 9, .75, "bb_ludwig bb_opinion", "Late-intended DLC entry boss with strong reported challenge.", community="Use the survey's hardest-boss section, not Ludwig's much larger favorite-boss vote total.")
revise("bloodborne.lady_maria", 9, -.25, "bb_maria bb_opinion", "DLC progression stays high; popularity is not a reason to inflate difficulty.", community="Maria's favorite ranking is much higher than her hardest ranking; parrying and build affect reports.")
revise("bloodborne.gehrman", 10, -.75, "bb_bosses bb_opinion", "Finale access retained; not assigned the same combat ceiling as Orphan automatically.")
revise("bloodborne.orphan_of_kos", 10, 0, "bb_orphan bb_opinion", "DLC finale; community survey supports keeping the ceiling tier.")

# The earliest number is route-specific evidence, not a universal minute or a
# promise that all current online DLC cards exist in the owner's installed build.
revise("ror2.greaterwisp", 3, 1, "ror2_director ror2_greater ror2_early_wisp", "Stage 1 is possible; expensive cards delay practical appearances.", progression="Stage 1 eligible on documented early maps; expensive director choice", source_first_stage=1, source_typical_stage=2, source_director_cost=200, source_route="Early standard maps; credit pressure, no Stage 2 hard lock", source_min_stage_clears=0)
revise("ror2.claybruiser", 4.5, 1, "ror2_director ror2_templar ror2_opinion ror2_counterpoint", "Aphelian Sanctuary permits an earlier normal route than the old Stage 4 label.", progression="Stage 2 Aphelian Sanctuary; Aqueduct has a later per-card gate", source_first_stage=2, source_typical_stage=3, source_director_cost=125, source_min_stage_clears=0, source_route="SotV Stage 2 route; Aqueduct card starts at Stage 3", community="Sustained fire is threatening; cover/stuns and survivor kits can greatly reduce the danger.")
revise("ror2.magmaworm", 5.5, .5, "ror2_director ror2_older_director", "Correct baseline first normal teleporter environment to Stage 3 Rallypoint Delta.", progression="Stage 3 Rallypoint Delta and later standard environments", source_first_stage=3, source_typical_stage=3, source_director_cost=800, source_min_stage_clears=0, source_route="Normal stage pools; special realms/artifacts excluded")
revise("ror2.beetleguard", 2.5, .5, "ror2_director ror2_queen", "First-stage summons and Stage 2 normal director appearances are separate routes.", progression="Stage 1 via Beetle Queen summon; Stage 2 standard director pools", source_first_stage=1, source_typical_stage=2, source_director_cost=40, source_min_stage_clears=0, source_route="Summon counts as early appearance; not an assertion of a Stage 1 ordinary director card")
revise("ror2.imp", 4.5, 0, "ror2_director ror2_older_director", "Baseline Stage 3 enemy; newly documented expansion routes can appear earlier.", progression="Typical base-game Stage 3; current online expansion tables list earlier routes", source_first_stage=1, source_typical_stage=3, source_director_cost=28, source_min_stage_clears=0, source_route="Stage 1 Viscous Falls in current online table; owner build/DLC match not established")
revise("ror2.impboss", 6, .25, "ror2_director ror2_older_director", "Baseline Stage 3 boss with an earlier route in newer expansion tables.", progression="Typical base-game Stage 3 boss; expansion exceptions recorded separately", source_first_stage=1, source_typical_stage=3, source_director_cost=800, source_min_stage_clears=0, source_route="Stage 1 Viscous Falls listed online; retain typical-route pressure, not a universal Stage 3 lock")
revise("ror2.lemurianbruiser", 6, .75, "ror2_director ror2_older_director ror2_opinion ror2_counterpoint", "Typical Stage 4 threat, with earlier DLC/special-route eligibility.", progression="Typical base-game Stage 4; earlier optional/expansion appearances possible", source_first_stage=1, source_typical_stage=4, source_director_cost=115, source_min_stage_clears=0, source_route="Current table: early expansion maps; older normal pool Stage 4; Stage 2 Aqueduct secret elites are a special encounter", community="High burst is repeatedly reported; elite aspects are excluded from the ordinary rating.")
revise("ror2.parent", 6.5, .25, "ror2_director ror2_older_director", "The old Stage-5-only claim is too strong for the expanded environment tables.", progression="Typical Sky Meadow Stage 5; earlier current expansion pools also documented", source_first_stage=1, source_typical_stage=5, source_director_cost=100, source_min_stage_clears=0, source_route="Newer Stage 1 environments listed online; Verdant Falls card has a Stage 5 condition; local DLC match pending")
revise("ror2.grandparent", 8.5, .5, "ror2_director ror2_opinion", "Retain a late-stage boss tier, with area-pressure danger.", progression="Late normal-stage boss / Sky Meadow route", source_first_stage=5, source_typical_stage=5, source_director_cost=1150, source_route="Baseline Sky Meadow; expanded pools may add alternatives", community="Overheat/area pressure can punish mistakes; movement and cover change the matchup.")
revise("ror2.voidjailer", 6.5, .75, "ror2_director ror2_void_seed ror2_opinion", "Optional Void context is not a fixed normal stage unlock.", progression="Void Seed / Void Locus special route; no universal numbered-stage gate", source_first_stage=None, source_typical_stage=None, source_director_cost=450, source_min_stage_clears=None, source_route="Optional Void encounter; first appearance depends on route and director", community="Immobilization and Void combinations are dangerous; do not import an elite-only one-shot claim as ordinary difficulty.")
revise("ror2.falsesonboss", 9.5, .5, "ror2_meridian", "An alternate finale, not automatically an ordinary Stage 4 boss rating.", progression="Prime Meridian / Path of the Colossus finale", source_first_stage=None, source_route="Alternate finale; route entry determines run stage; import remains shelved")

revise("valheim.troll valheim.troll_log", 3.5, .5, "valheim_creatures", "Black Forest heavy enemy; ordinary biome progression with a modest combat-pressure increment.")
revise("valheim.rancid_remains", 2.5, .5, "valheim_creatures", "Black Forest dungeon variant; keep below later Swamp/Plains enemies.")
revise("valheim.bonemass", 6, .5, "valheim_bosses valheim_opinion", "Third biome boss; preparation-sensitive rather than universally harder than every later boss.", community="Use ordinary encounters only; modded stars, accidental duplicate summons and unprepared weapon choices are not general difficulty data.")
revise("valheim.moder", 8, -.5, "valheim_bosses valheim_opinion", "Fourth biome progression remains above Bonemass; smaller combat adjustment reflects matchup dependence.")
revise("valheim.deathsquito", 8.5, -.5, "valheim_squito valheim_plains valheim_squito_opinion", "Plains danger remains high, moderated for low health and block/counterplay.", community="Surprise kills are common in reports; an isolated informed duel is easier than an unexpected Plains landing.")
revise("minecraft.evoker minecraft.vex", 4.5, .5, "mc_evoker mc_vex", "Rare mansion/raid spellcaster chain; mobility and walls increase pressure while staying well below the two bosses.")
revise("minecraft.ravager", 5, .25, "mc_raid", "Rare raid beast; correct the claim that it only appears in the latest waves.", progression="Raid waves (can start in wave 3); uncommon encounter, not an endgame-only spawn")
revise("minecraft.wither", 9, 0, "mc_wither mc_edition", "Keep the owner's high boss tier and the Java-derived scope.", community="Bedrock-only difficulty claims are not applied to the Java-derived import.")

# Broad area corrections for native/catalog counterparts. Numeric model aliases
# are resolved only from local metadata, never guessed from an online tier list.
NATIVE_REVISIONS = [
    (r"^Fire Monk(?: x\d+)?$", 4, .5, "er_fire_monk", "Liurnia Fire Monk camps; later variants exist", "Correct early source appearance rather than treating all Fire Monks as Mountaintops enemies."),
    (r"^Ancient Hero of Zamor$", 3.5, 1, "er_zamor", "Weeping Evergaol optional boss; later variants also exist", "Use the early optional boss context; do not equate every variant with late Zamor Ruins enemies."),
    (r"^Smelter Demon$", 5.5, 1, "ds2_smelter ds2_opinion", "Dark Souls II / Iron Keep; midgame optional boss", "Correct the earlier Brightstone Cove label; retain extra combat pressure."),
    (r"^Dancer of the Boreal Valley$", 7.5, .5, "ds3_route ds3_opinion", "Dark Souls III / late-intended High Wall return", "Early trigger access does not make Dancer opening fodder."),
    (r"^King of the Storm \(Nameless King\)$", 9.5, .25, "ds3_route ds3_opinion", "Dark Souls III / Archdragon Peak optional finale", "Rate the complete King of Storm/Nameless encounter as one late optional fight.")
]


def run():
    path = difficulty.RATINGS
    data = difficulty.read(path)
    defs = difficulty_workbook.roster()
    aliases_path = difficulty.ROOT / "tools/smithbox/Assets/Aliases/ER/Characters.json"
    aliases = {r["ID"]: r["Name"] for r in difficulty.read(aliases_path)}
    contexts = {"ds1": ["ds1_areas", "ds1_bosses"], "ds2": ["ds2_areas", "ds2_bosses"],
                "ds3": ["ds3_route"], "sekiro": ["sekiro_route"],
                "bloodborne": ["bb_world", "bb_bosses"], "valheim": ["valheim_creatures", "valheim_bosses"],
                "minecraft": ["mc_raid", "mc_evoker"], "ror2": ["ror2_director", "ror2_older_director"],
                "er": ["er_route"], "nr": ["er_route"], "native": ["er_route"], "vanilla": ["er_route"]}
    changes, coverage = [], Counter()
    for id_, p in data["entries"].items():
        if id_ not in defs or id_.startswith("mhw."):
            continue
        previous = p["rating"]
        p.setdefault("rating_before_research", previous)
        if p.get("confidence") == "owner_directed":
            p.update(evidence_scope="owner_override", research_date=DATE,
                     research_note="Owner-directed exception preserved; online opinion does not override this preference.")
            coverage["owner_override"] += 1
            continue
        prefix = id_.split(".")[0]
        refs = contexts.get(prefix, [])
        p.update(progression_rating=p.get("progression_rating", previous),
                 challenge_adjustment=p.get("challenge_adjustment", 0),
                 source_refs=refs, community_notes="No individual community adjustment assigned.",
                 evidence_scope="identity_unresolved" if p.get("confidence") == "provisional" else "area_context",
                 research_date=DATE,
                 research_note="Online route/area context consulted; this specific actor/variant was not independently verified. Existing estimate retained.")
        revision = REVISIONS.get(id_)
        name = re.sub(r"\bc\d{4}\b", lambda m: aliases.get(m[0], m[0]), defs[id_].get("display_name", ""))
        if prefix in ("native", "nr"):
            for pattern, base, delta, sources, progression, note in NATIVE_REVISIONS:
                # A compound root's strongest member is handled separately;
                # don't demote a Fire Monk + Fire Prelate group by substring.
                if re.fullmatch(pattern, name):
                    revision = dict(progression_rating=base, challenge_adjustment=delta,
                                    source_refs=sources.split(), source_progression=progression, research_note=note,
                                    community_notes="Community data is supplemental and context-dependent.")
        if revision:
            p.update(revision)
            p["rating"] = round(max(1, min(10, p["progression_rating"] + p["challenge_adjustment"])), 2)
            p["confidence"] = "researched"
            p["evidence_scope"] = revision.get("evidence_scope", "individual_or_encounter")
            p["basis"] = "Online source progression plus an editorial combat-pressure adjustment. " + p["research_note"]
        # Correct a phase whose name's 'Black Blade' substring previously
        # matched the weaker generic native family rule.
        if id_ in ("er.maliketh", "er.maliketh.phase2"):
            p.update(rating=9.5, progression_rating=9, challenge_adjustment=.5,
                     source_progression="Elden Ring / Crumbling Farum Azula; Beast Clergyman and Maliketh encounter",
                     confidence="researched", evidence_scope="area_context", source_refs=["er_route", "er_maliketh_opinion"],
                     research_note="Phase identity corrected: the successor belongs to the same endgame encounter, not a generic Black Blade family.",
                     basis="Endgame progression; modest combat-pressure increment. Phase association comes from the existing registry.")
        # Extra numeric detail is only attached where the viewed excerpt
        # established it; unknown values are left absent rather than guessed.
        if id_ == "ror2.wisp":
            p["source_director_cost"] = 10
            p["source_refs"].append("ror2_wisp")
        if prefix == "ror2":
            p["source_stage_scope"] = "Typical base/SotV progression; current online expansion exceptions explicitly recorded. Owner's local card/version match unverified."
        p["source_refs"] = list(dict.fromkeys(p["source_refs"]))
        p["source_urls"] = "\n".join(SOURCES[ref]["url"] for ref in p["source_refs"])
        coverage[p["evidence_scope"]] += 1
        if p["rating"] != p["rating_before_research"] or revision or id_.startswith("er.maliketh"):
            changes.append(dict(id=id_, name=defs[id_].get("display_name", id_),
                                before=p["rating_before_research"], after=p["rating"],
                                progression_rating=p["progression_rating"], challenge_adjustment=p["challenge_adjustment"],
                                note=p["research_note"], source_refs=p["source_refs"]))
    data["research_pass"] = dict(date=DATE, sources="data/poopreign/difficulty_research.json", coverage=dict(coverage),
                                 note="Progression and community-informed editorial ratings, not playtested Nightreign balance. Area-context citations do not verify every actor placement.")
    data["comment"] = "Shared 1..10 spawn selection ratings. Online research dated 2026-11-01; per-row evidence scope distinguishes individually reviewed encounters from area-context estimates and unresolved identities. Owner overrides preserved; MHW omitted. No tests/build/install."
    report = dict(schema=1, researched=DATE, methodology=dict(
        formula="rating = clamp(progression_rating + challenge_adjustment, 1, 10)",
        priority="Source progression primary; ordinary opinion/mechanics adjustments usually limited to +/-1.5; weak-gimmick exceptions explicitly named.",
        interpretation="All numeric ratings and deltas are this mod's design judgments, not published wiki ratings or survey averages.",
        community="Convenience samples and personal opinions; no population-level consensus implied. Exclude runbacks, cheese, edition mismatches and elite/modded variants where they do not transfer.",
        coverage="Area-context references are not individual enemy audits. Unresolved numeric identities remain provisional. Individual source checks do not verify Nightreign combat.",
        ror2="Earliest route and typical stage are separate; director stage conditions are map-specific. No universal spawn-minute claim; current online DLC pools are not assumed identical to the owner's install."),
        sources=SOURCES, coverage=dict(coverage), changes=changes,
        numeric_changes=sum(c["before"] != c["after"] for c in changes),
        status="DESIGN ONLY: no tests, game launch, build or install; Rathalos untouched")
    difficulty_workbook.write(path, data)
    difficulty_workbook.write(difficulty.ROOT / "data/poopreign/difficulty_research.json", report)
    print(json.dumps(dict(sources=len(SOURCES), coverage=dict(coverage), numeric_changes=report["numeric_changes"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", required=True)
    parser.parse_args()
    run()
