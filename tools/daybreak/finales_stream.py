"""Stream "finales" of the Daybreak addon: the owner's jumbled boss fights as data for the final arena.

    tools/.venv/Scripts/python.exe tools/daybreak/finales_stream.py          -> extracted/daybreak/finales/root/data/poopreign/finales.json, docs/FINALES.md
    tools/.venv/Scripts/python.exe tools/daybreak/finales_stream.py --check   validates only, writes nothing

Graphs come from tools/poopreign/nightlord_graph.py (same shape as nightlord_lab.json), then every body gets its own
offset and every "cleared" gate waits for ALL earlier rounds. Exits 1 on any violation. Never launches the game."""
import json, math, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/daybreak"), str(ROOT/"tools/poopreign")]
import nightlord_graph  # noqa: E402

ADDON = Path("C:/GameMashups/PoopreignTest")          # read only
OUT = ROOT/"extracted/daybreak/finales/root/data/poopreign/finales.json"
DOC = ROOT/"docs/FINALES.md"
MAX_BODIES, MAX_BOSSES, MAX_MODELS = 12, 5, 6
HP_LIMIT = {2: 18000, 3: 28000, 4: 36000, 5: 46000}   # whole fight, loop scaling not included
SPACING = 3.5                                         # NightlordPreview::Tick -> Director::Place(centre, index, 3.5)
# Never in a crowd: one body that cannot die or be reached blocks the run. Reason per id (Daybreak rows: read from its map events, 2.1.9 Hotfix-1).
BANNED = {
    **dict.fromkeys(("hd2.dropship", "hd2.gunship", "minecraft.end_crystal", "valheim.tentaroot", "vanilla.marionette_soldier"), "scenery, transport or summon"),
    **dict.fromkeys(("ds1.hydra", "mhw.jyuratodus"), "swims away"),
    **dict.fromkeys(("tung.tung_tung_tung_sahur", "encounter.tung_guest"), "touching it kills the player at once"),
    "daybreak.62000000": "Gael: another body takes over on a marker, m49_66 has to force the first one's death at 1 HP (90015478)",
    "daybreak.62000001": "Gael's second body, only woken by m49_66",
    "daybreak.21900080": "Radagon: m49_83 forces his end clip at 1 % HP",
    "daybreak.54000000": "Moon Presence: m49_85 makes its parts and has to restart its AI",
    "daybreak.95150012": "Darklurker: partner bodies made and killed by m49_87",
    "daybreak.95000010": "Burnt Ivory King: second phase helper bodies woken by m49_86",
    "daybreak.45021940": "Moonlit Glintstone Dragon: 12 m radius, flies",
    "daybreak.45110100": "Fortissax: 7 m radius, flies",
    "nr.c7710": "5.5 m radius, never run outside its own arena",
    "er.bayle": "12 m radius, flies", "er.placidusax": "10 m radius, flies and vanishes", "ds3.midir": "17 m radius, backs away",
    "ds2.guardiandragon": "8 m radius, keeps missing", "er.radagon.elden_beast": "10 m radius, swims away in its own arena",
    "er.fire_giant": "10 m radius, 29 m high, second body", "er.fire_giant.phase2": "7 m radius",
    "er.rykard": "7.5 m radius, made for the spear arena", "er.rykard.serpent": "becomes Rykard", "encounter.god_devouring_serpent": "becomes Rykard",
    "ror2.magmaworm": "under ground most of the time", "ror2.vagrant": "hovers and never lands", "ror2.jellyfish": "hovers over the head", "ror2.wisp": "flies",
    "mhw.barioth": "seen floating without doing anything", "ds3.sister_friede": "four bodies in a row, one runs far away",
}
MAX_RADIUS = 6.                                       # NpcParam.hitRadius: bigger bodies do not fit on the ring
# Rough fight model: 100 damage/s in a crowd (balance_stream.py assumes 170 against one Nightlord), 12 s to meet each entrance
CROWD_DPS, ENTRANCE_S, MINUTES = 100, 12, (3, 7)
# Pressure = damage/s on a player who avoids four hits of five: the four hardest hitters attack fully, everyone else half as often.
PLAYER_HP, LANDS, MIN_SECONDS = 1488, .2, 11          # HP of balance_stream's Nightlord role; seconds a full bar lasts without healing
SEEN = {"black_forest_army", "crossover_episode", "democracy_versus_wildlife", "every_lord_has_fallen", "mandatory_choir_practice", "the_lord_of_frenzied_flame"}  # played in the game, left as they are
ALLOWED_TWICE = ("granny.",)
# Daybreak's own versions (docs/DAYBREAK_OVERLAP.md)
DB = {"hatred": 70200010, "darklurker": 95150012, "ivory": 95000010, "malenia": 21200100, "maliketh": 21101050, "radagon": 21900080,
      "godfrey": 47200200, "radahn": 47301000, "messmer": 51300200, "metyr": 52000100, "midra": 50510100, "midra1": 50500002,
      "rellana": 53001000, "romina": 50301000, "gaius": 50000100, "gael": 62000000, "gundyr": 84000000, "manus": 85000000,
      "fortissax": 45110100, "alonne": 95250010, "sinner": 95100010, "najka": 95180010, "vordt": 22400000, "sulybeast": 22500000,
      "demonking": 83300000, "demon": 62201020, "taurus": 96000010, "dsa": 83000000, "rennala": 20310050,
      "gyoubu": 51050000, "beastman": 52503035, "crucible": 58000050, "darkbeast": 901200010, "martyr": 901300011}


def after(actors): return dict(a=actors)                               # when everything before is dead
def delay(s, actors): return dict(a=actors, trigger="delay", delay_s=s)  # joins the round s seconds after the previous entrance
def at(who, fraction, actors): return dict(a=actors, trigger="health_below", of=who, fraction=fraction)  # joins when `who` is this low


# (key, name, tagline, min_loop, weight, difficulty, stages)
OLD = [
 ("the_ape_convention", "The Ape Convention", "The keynote speaker throws things.", 3, 1, 7,
  [after("sekiro.chained_ogre*2"), dict(a="sekiro.guardian_ape*3", staggered=True, stagger_s=6), after("mhw.rajang")]),
 ("troll_toll", "Troll Toll", "You gotta pay the troll toll.", 3, 1, 4,
  [after("valheim.troll_log*3"), after("valheim.troll*2, vanilla.troll*1"), after("sekiro.chained_ogre*1, valheim.troll_log*1")]),
 ("pillager_raid", "Pillager Raid", "Somebody drank the bad potion.", 2, 1.2, 4,
  [after("minecraft.pillager*5, minecraft.vindicator*2"), after("minecraft.evoker, minecraft.pillager*3, minecraft.ravager"),
   delay(15, "minecraft.vindicator*4, minecraft.ravager")]),
 ("black_forest_army", "Black Forest Army", "The trees have formed a committee.", 2, 1.2, 3,
  [after("valheim.greydwarf*8, valheim.greydwarf_brute*2"), after("valheim.elder, valheim.greydwarf_shaman*2, valheim.greydwarf*4"), delay(20, "valheim.troll")]),
 ("dragon_party", "Dragon Party", "Bring your own fire resistance.", 3, 1, 8,
  [after("valheim.moder, minecraft.ender_dragon"), after("mhw.rathalos, mhw.bazelgeuse"), after("ds1.kalameet, mhw.nergigante")]),
 ("ornstein_smough", "Ornstein & Smough", "This time their boss came to watch.", 3, 1, 6,
  [after("ds1.black_knight_sword*2"), after("ds1.ornstein, ds1.smough"), after("ds1.gwyndolin")]),
 ("bell_gargoyles", "Bell Gargoyles", "Ring once for one. Do not ring twice.", 2, 1.2, 3,
  [after("ds1.undead_soldier*6"), after("ds1.bell_gargoyles"), at("ds1.bell_gargoyles", .5, "ds1.bell_gargoyles"), delay(25, "ds1.bell_gargoyles"), after("ds1.bell_gargoyles, ds1.undead_soldier*5")]),
 ("headless_ape_duo", "Headless Ape Duo", "Zero heads are better than one.", 3, 1, 6,
  [after("sekiro.guardian_ape*2"), after("sekiro.headless_ape"), delay(25, "encounter.headless_sword_ape")]),
 ("the_four_kings", "The Four Kings", "Nobody agreed on who gets the throne.", 3, 1, 6,
  [after("ds1.humanityphantom*5"), after("ds1.four_kings"), delay(20, "ds1.four_kings"), after("ds1.four_kings*2"), after("ds1.artorias")]),
 ("the_monkey_business", "The Monkey Business", "One of these is a bull. HR has been told.", 3, 1, 5,
  [after("minecraft.spider*3, valheim.greydwarf*3"), after("sekiro.guardian_ape, sekiro.blazing_bull"), delay(25, "sekiro.guardian_ape"), after("sekiro.chained_ogre, minecraft.spider*3")]),
 ("the_undead_union", "The Undead Union", "On strike until you are dead too.", 3, 1, 6,
  [after("minecraft.zombie*8, valheim.skeleton*3"), after("ds1.gravelord_nito, valheim.bonemass, minecraft.zombie*6"), delay(25, "valheim.draugr_archer*2")]),
 ("bugged_out", "Bugged Out", "Working as intended.", 3, 1, 6,
  [after("ror2.beetle*6, minecraft.spider*4, ror2.beetleguard"), after("ror2.beetlequeen, daybreak.najka"), delay(20, "minecraft.spider*5, ror2.beetleguard")]),
 ("lightning_round", "Lightning Round", "Ten seconds per question. All of them hurt.", 3, 1, 7,
  [after("minecraft.skeleton*4, valheim.skeleton*2"), after("sekiro.genichiro, valheim.eikthyr"), after("ds1.ornstein, mhw.tobi_kadachi")]),
 ("the_worm_problem", "The Worm Problem", "Have you tried salt?", 3, 1, 5,
  [after("ds3.man_grub*8"), after("ds3.carthus_sand_worm"), delay(25, "ds3.man_grub*4"), after("ds3.carthus_sand_worm, ds3.pus_of_man")]),
 ("the_swordmasters", "The Swordmasters", "Everyone here has practised. Except you.", 4, 1, 9,
  [after("sekiro.ashina_sword_soldier*4, ds1.black_knight_sword"), after("sekiro.isshin_sword_saint, sekiro.genichiro"),
   after("daybreak.sinner, encounter.headless_sword_ape"), after("ds3.soul_of_cinder, daybreak.alonne")]),
 ("the_abyss", "The Abyss", "It has a guest list, and you are on it.", 4, 1, 9,
  [after("ds1.humanityphantom*4, ror2.voidjailer"), after("daybreak.manus, ds1.artorias"), after("ror2.voidraidcrab, minecraft.wither")]),
 ("the_worst_zoo", "The Worst Zoo", "The gift shop is also hostile.", 3, 1, 6,
  [after("minecraft.spider*4, sekiro.senpou_rat*4"), after("ds1.sif, mhw.great_jagras"), at("ds1.sif", .5, "sekiro.guardian_ape"), after("sekiro.blazing_bull, mhw.tobi_kadachi")]),
 ("the_fire_department", "The Fire Department", "They start the fires. That is the department.", 3, 1, 7,
  [after("hd2.pyro_trooper*3, ror2.lemurian*4"), after("daybreak.hatred, ror2.lemurianbruiser"), delay(30, "hd2.pyro_trooper*4")]),
 ("the_skeleton_olympics", "The Skeleton Olympics", "The wheel event is very popular.", 3, 1, 7,
  [after("ds1.bonewheel_skeleton*2, valheim.skeleton*4"), after("ds1.gravelord_nito, ds3.bonewheel_skeleton*4"), delay(12, "ds1.bonewheel_skeleton*4")]),
 ("the_royal_rumble", "The Royal Rumble", "Three kings enter. You get hit by a chair.", 3, 1, 8,
  [after("ds1.black_knight_sword*3"), after("ds1.gwyn, sekiro.owl_father"), delay(30, "daybreak.godfrey")]),
 ("the_bug_kingdom", "The Bug Kingdom", "Long live the queen. Please stop her.", 3, 1, 6,
  [after("ror2.beetle*8"), after("ror2.beetlequeen, ror2.impboss, ror2.beetle*3, ror2.imp*3"), after("ror2.beetleguard*2, ror2.beetle*2")]),
 ("the_clay_army", "The Clay Army", "Pottery class got out of hand.", 3, 1, 6,
  [after("ror2.golem*2, ror2.claybruiser"), after("ror2.clayboss, ror2.titan, ror2.claybruiser"), delay(30, "ror2.clayboss")]),
 ("impocalypse", "Impocalypse", "They are small until they are not.", 3, 1, 5,
  [after("ror2.imp*8"), after("ror2.impboss, ror2.imp*5"), delay(25, "ror2.impboss"), after("ror2.impboss, ror2.imp*4")]),
 ("solar_catastrophe", "Solar Catastrophe", "Grandma brought her own sun.", 3, 1, 7,
  [after("ror2.lemurian*5, ror2.greaterwisp"), after("ror2.grandparent"), delay(25, "ror2.lemurianbruiser, ror2.parent*2")]),
 ("the_flying_circus", "The Flying Circus", "The ground was the safe part.", 3, 1, 7,
  [after("valheim.deathsquito*5, valheim.greydwarf*4"), after("valheim.moder, ds1.bell_gargoyles"), at("valheim.moder", .5, "ds1.sanctuary_guardian, mhw.paolumu")]),
 ("the_final_exam", "The Final Exam", "Closed book. Open wounds.", 5, .7, 10,
  [after("ds1.gwyn"), after("daybreak.manus"), after("daybreak.gundyr"), after("daybreak.alonne"), after("sekiro.isshin_sword_saint")]),
 ("ashina_palace_army", "Ashina Palace Army", "Hesitation is a team sport.", 4, 1, 8,
  [after("sekiro.ashina_sword_soldier*5, sekiro.ashina_gunner*3, sekiro.chained_ogre"), after("sekiro.genichiro, sekiro.isshin_sword_saint, sekiro.blazing_bull"), after("daybreak.hatred, daybreak.gyoubu")]),
 ("the_tasting_menu", "The Tasting Menu", "Five courses. You are the sixth.", 5, .7, 10,
  [after("ds3.soul_of_cinder"), after("ds3.abyss_watchers"), after("daybreak.alonne, daybreak.sinner"), after("daybreak.gundyr, daybreak.dsa"), after("daybreak.maliketh")]),
 ("demon_princes", "Demon Princes", "Every demon who ever claimed to be royalty.", 4, 1, 9,
  [after("ds1.capra_demon*2"), after("ds1.asylum_demon, ds3.stray_demon, ds2.covetousdemon"), after("daybreak.demonking, daybreak.demon, ds1.demon_firesage")]),
 ("the_monkey_industrial_complex", "The Monkey Industrial Complex", "Bananas are a controlled resource.", 4, 1, 9,
  [after("sekiro.chained_ogre, sekiro.blazing_bull"), after("sekiro.guardian_ape*2, sekiro.headless_ape"), after("encounter.brown_ape*2, mhw.rajang")]),
 ("oops_all_malenias", "Oops! All Malenias", "She has never known defeat. Any of her.", 4, .5, 10,
  [after("daybreak.malenia*2"), after("daybreak.malenia*3"), after("daybreak.malenia*3")]),
 ("the_fire_nation_attacks", "The Fire Nation Attacks", "Everything changed.", 4, 1, 8,
  [after("ror2.lemurian*6, hd2.pyro_trooper*3"), after("daybreak.hatred, ror2.lemurianbruiser*2"), after("mhw.fatalis")]),
 ("the_skeleton_war", "The Skeleton War", "You have one of them inside you.", 3, 1, 6,
  [after("valheim.skeleton*6, minecraft.skeleton*4"), after("ds1.gravelord_nito, valheim.bonemass, ds1.giantskeleton*4"), delay(20, "valheim.skeleton_archer*3, minecraft.skeleton*3")]),
 ("the_elden_ring_experience", "The Elden Ring Experience", "120 hours in one evening.", 4, 1, 9,
  [after("encounter.margit"), after("daybreak.rennala"), after("daybreak.radahn"), after("daybreak.maliketh"), after("daybreak.godfrey")]),
 ("the_abyss_watches_back", "The Abyss Watches Back", "It blinked first. That made it angry.", 4, 1, 9,
  [after("ds1.humanityphantom*5"), after("daybreak.manus"), at("daybreak.manus", .5, "ror2.voidraidcrab"), at("ror2.voidraidcrab", .5, "minecraft.wither")]),
 ("the_family_reunion", "The Family Reunion", "Dad invited the dog.", 4, 1, 8,
  [after("ds1.black_knight_sword*2"), after("ds1.gwyndolin, ds1.sif, ds1.ornstein"), after("ds1.gwyn")]),
 ("performance_test", "Performance Test", "Budget version. Please do not alt-tab.", 3, .7, 5,
  [after("minecraft.zombie*12"), after("ror2.beetle*3, valheim.greydwarf*3, minecraft.creeper*3, hd2.trooper*3"), after("mhw.radobaan, ds2.rotten, lotf.pieta, ror2.titan, valheim.elder")]),
 ("the_demon_nesting_doll", "The Demon Nesting Doll", "There is always a smaller one inside.", 3, 1, 6,
  [dict(a="ds1.asylum_demon", branches=[("ds1.asylum_demon", "ds3.stray_demon*2"), ("ds3.stray_demon", "ds1.capra_demon*2"), ("ds1.capra_demon", "ds1.mushroom_child*2")])]),
 ("silly_goblin_extreme", "Silly Goblin Party!", "The entertainment has a bat.", 3, .8, 7,
  [dict(a="valheim.fuling, valheim.greydwarf*9", repeat=2, intermission="valheim.troll_log*2")]),
 ("messmer_s_birthday_party", "Messmer's Birthday Party", "Do not blow out the candles.", 4, 1, 9,
  [after("ds1.serpentsoldier*5, ds1.black_knight_sword"), after("daybreak.messmer, daybreak.hatred"), at("daybreak.messmer", .5, "ror2.lemurianbruiser"), after("daybreak.messmer")]),
 ("radahn_s_daycare", "Radahn's Daycare", "The kids are fine. The staff is the problem.", 4, 1, 9,
  [after("ds1.mushroom_child*10"), after("daybreak.radahn, ds1.mushroom_child*6"), after("er.consort_radahn")]),
 ("the_snake_pit", "The Snake Pit", "Why did it have to be all of them?", 3, 1, 7,
  [after("ds1.serpentsoldier*5, ds1.serpentmage*2"), after("daybreak.messmer, ds2.mytha"), delay(20, "ds1.serpentsoldier*4, ds1.serpentmage*2"), after("ds2.mytha, ds1.serpentsoldier*3")]),
 ("the_ultimate_gank_squad", "The Ultimate Gank Squad", "They have a group chat about you.", 5, .8, 10,
  [after("daybreak.crucible"), after("daybreak.romina, daybreak.messmer, daybreak.rellana"), after("er.consort_radahn")]),
 ("furnace_of_nightmares", "Furnace of Nightmares", "The thermostat has been stolen.", 4, 1, 9,
  [after("ror2.lemurian*6"), after("daybreak.messmer, daybreak.demon"), delay(30, "ror2.lemurianbruiser"), after("daybreak.demonking, daybreak.demon")]),
 ("the_divine_beast_circus", "Silly Circus", "The wolf had a hidden talent.", 3, .8, 7,
  [after("daybreak.beastman"), dict(a="ds1.sif, sekiro.guardian_ape", branches=[("ds1.sif", "ds3.lycanthrope*2")]), after("sekiro.blazing_bull, ds1.mushroom_child*4")]),
 ("the_dlc_final_exam", "The DLC Final Exam", "Extra credit costs extra.", 5, .7, 10,
  [after("daybreak.rellana"), after("daybreak.romina"), after("daybreak.messmer"), after("daybreak.midra1"), after("er.consort_radahn")]),
 ("the_lord_of_frenzied_flame", "The Lord of Frenzied Flame", "May chaos take the frame rate.", 4, 1, 9,
  [after("daybreak.midra1"), after("daybreak.midra"), after("daybreak.midra"), at("daybreak.midra", .5, "daybreak.midra")]),
 ("tickle_my_toes", "Tickle My Toes", "Two mothers, twenty fingers, one giant foot.", 3, 1, 7,
  [after("ds3.man_grub*6"), after("daybreak.metyr"), after("daybreak.metyr"), after("ds3.yhorm")]),
 ("five_finger_discount", "Five Finger Discount", "Nothing here is worth stealing.", 4, 1, 8,
  [after("sekiro.chained_ogre*2"), after("daybreak.metyr, sekiro.headless_ape"), after("daybreak.metyr, encounter.headless_sword_ape*2")]),
 ("demon_ruins", "Demon Ruins", "Same demon. More of him.", 3, 1, 6,
  [after("daybreak.taurus"), after("daybreak.taurus*2"), after("daybreak.taurus*3")]),
 ("silly_goblin_time", "Silly Goblin Time", "It is always silly goblin time.", 3, 1, 5,
  [after("valheim.greydwarf*10, valheim.greydwarf_shaman*2"), after("valheim.fuling, valheim.greydwarf*9"), after("valheim.fuling*2, valheim.greydwarf_brute*6")]),
 ("my_favorite_game", "My Favorite Game", "Dark Souls 2 is good, actually.", 3, 1, 7,
  [after("ds2.charredloyceknight*4, ds2.ogre*2"), after("ds2.lookingglassknight, ds2.pursuer"), after("ds2.ruinsentinels, ds2.covetousdemon"), after("ds2.giantlord")]),
 ("granny", "Granny", "She heard that.", 4, .7, 9,
  [after("valheim.greydwarf*6"), after("granny.granny"), at("granny.granny", .5, "ds3.yhorm"), after("ds3.yhorm")]),
 ("granny_party", "Granny Party", "Bingo night. She has been drinking.", 4, .7, 9,
  [after("valheim.greydwarf*12"), after("granny.granny, valheim.greydwarf*9"), after("granny.granny, valheim.greydwarf_brute*6")]),
 ("thanksgiving_in_limveld", "Thanksgiving in Limveld", "One guest from every game. Nobody brought a dish.", 4, 1, 8,
  [after("mhw.great_jagras, minecraft.iron_golem"), after("valheim.eikthyr, ds2.rotten, ror2.clayboss, lotf.hushed"), after("ds3.yhorm, ds1.quelaag, sekiro.genichiro, encounter.margit")]),
 ("don_t_eat_too_many_chocolates", "Don't eat too many chocolates!", "This is what the box warned you about.", 5, .8, 10,
  [after("ds3.man_grub*5"), after("daybreak.metyr, ds2.mytha"), after("minecraft.ender_dragon, valheim.elder"), after("ror2.brother"), after("ds1.kalameet, mhw.deviljho")]),
 ("the_worst_blind_date", "The Worst Blind Date", "She brought a friend. He brought a hammer.", 3, 1, 8,
  [after("ds1.black_knight_sword*2"), after("daybreak.rellana, ds1.smough"), delay(30, "daybreak.crucible"), after("lotf.pieta, ds3.pontiff_sulyvahn")]),
 ("the_dragon_breeding_program", "The Dragon Breeding Program", "The paperwork is on fire.", 5, .8, 10,
  [after("ror2.lemurian*5"), after("minecraft.ender_dragon, valheim.moder"), after("ds1.kalameet, mhw.rathalos, mhw.bazelgeuse"), after("mhw.teostra"), after("mhw.fatalis")]),
]
NEW = [
 ("mandatory_choir_practice", "Mandatory Choir Practice", "The bell is not optional.", 2, 1.2, 4,
  [after("lotf.brotherknight*5, lotf.charredspirit*4"), after("lotf.bellman, lotf.radiantwitch*2"), at("lotf.bellman", .5, "lotf.pieta")]),
 ("every_lord_has_fallen", "Every Lord Has Fallen", "And every one of them landed on you.", 5, .8, 10,
  [after("lotf.bellman, lotf.visage"), after("lotf.pieta, lotf.hushed"), after("lotf.spurned"), after("lotf.tancred, lotf.reinhold"), after("lotf.lightreaper")]),
 ("the_divorce_lawyers", "The Divorce Lawyers", "Tancred gets the house. Reinhold is the house.", 3, 1, 8,
  [after("lotf.brotherknight*6, lotf.venatorix*2"), after("lotf.tancred"), at("lotf.tancred", .5, "lotf.reinhold")]),
 ("baby_shower_from_hell", "Baby Shower From Hell", "It has your eyes. It took them.", 3, 1, 7,
  [after("lotf.charredspirit*8"), after("lotf.umbralmama*2, lotf.charredspirit*4"), after("lotf.spurned"), delay(25, "lotf.rhogarhound*5")]),
 ("nobody_likes_a_critic", "Nobody Likes a Critic", "Two stars. The face was too big.", 3, 1, 5,
  [after("lotf.putrid*5, lotf.axesthrall*3"), after("lotf.visage, lotf.umbralassassin*3"), after("lotf.hushed, lotf.strider")]),
 ("reapers_day_off", "The Reaper's Day Off", "He spent it here.", 4, 1, 9,
  [after("lotf.umbralassassin*2, lotf.plagueknight*2"), after("lotf.lightreaper, mhw.rathalos"), after("minecraft.wither")]),
 ("helldive_difficulty_ten", "Helldive, Difficulty 10", "Say hello to democracy's paperwork.", 4, 1, 9,
  [after("hd2.trooper*7, hd2.commissar*1"), after("hd2.hulk, hd2.berserker*3, hd2.devastator*2"), after("hd2.factory_strider, hd2.trooper*4")]),
 ("jet_brigade_airshow", "Jet Brigade Airshow", "Please keep your head below the pilots.", 3, 1, 6,
  [after("hd2.jet_trooper*7, hd2.jet_commissar"), after("hd2.jet_berserker*3, hd2.jet_devastator*2, hd2.jet_claw_trooper*3"), after("hd2.jet_hulk_bruiser, hd2.jet_hulk_scorcher, hd2.jet_trooper*4")]),
 ("robot_union_strike", "Robot Union Strike", "Their demands are your legs.", 3, 1, 7,
  [after("hd2.shotgun_trooper*5, hd2.scout_strider*2"), after("hd2.shredder_tank, hd2.cyborg_rusher*4"), after("hd2.war_strider, hd2.cyborg_elite*2")]),
 ("wrong_quest_accepted", "Wrong Quest Accepted", "The cat did not pack a lunch for this.", 3, 1, 7,
  [after("mhw.great_jagras, mhw.dodogama"), after("mhw.anjanath, mhw.tobi_kadachi, mhw.radobaan"), after("mhw.nergigante, mhw.diablos")]),
 ("uninvited_bazelgeuse", "Bazelgeuse Was Not Invited", "He never is. He never cares.", 3, 1, 6,
  [after("mhw.dodogama"), after("mhw.paolumu, mhw.radobaan"), delay(20, "mhw.bazelgeuse"), after("mhw.bazelgeuse")]),
 ("elder_dragon_retirement_home", "Elder Dragon Retirement Home", "Visiting hours are over. So are you.", 5, .8, 10,
  [after("mhw.teostra, mhw.vaal_hazak"), after("mhw.behemoth, mhw.nergigante"), after("mhw.xeno_jiiva"), after("mhw.fatalis")]),
 ("gym_bros", "Gym Bros", "Nobody here skips anything except leg safety.", 4, 1, 9,
  [after("ror2.beetleguard*3"), after("mhw.radobaan, mhw.deviljho"), after("mhw.rajang, daybreak.godfrey")]),
 ("three_hours_into_a_run", "Three Hours Into a Run", "HAHAHAHA difficulty. Zero healing items.", 4, 1, 9,
  [after("ror2.imp*4, ror2.lemurian*4, ror2.golem*2"), after("ror2.impboss, ror2.titan, ror2.beetlequeen"), after("ror2.falsesonboss"), after("ror2.brother")]),
 ("creeper_aw_man", "Creeper? Aw Man", "So we back in the mine.", 2, 1.2, 4,
  [after("minecraft.creeper*8"), after("minecraft.enderman*2, minecraft.creeper*5, minecraft.skeleton*3"), after("minecraft.iron_golem*2, minecraft.spider*6"), after("minecraft.creeper*5, minecraft.enderman*2")]),
 ("block_game_speedrun", "Any% Block Game", "World record pace. Yours, for dying.", 4, 1, 8,
  [after("minecraft.zombie*6, minecraft.skeleton*4"), after("minecraft.enderman*4, minecraft.evoker"), after("minecraft.wither"), after("minecraft.ender_dragon, minecraft.enderman*3")]),
 ("viking_homeowners_association", "Viking Homeowners Association", "Your roof is one plank over the limit.", 3, 1, 6,
  [after("valheim.draugr_archer*2, valheim.blob*4"), after("valheim.eikthyr, valheim.elder"), after("valheim.bonemass, valheim.moder")]),
 ("take_your_hammer_to_work", "Take Your Hammer to Work Day", "Everything looks like a nail. You look like a nail.", 3, 1, 7,
  [after("sekiro.taro_hammer*3"), after("ds1.smough, minecraft.iron_golem, ds1.asylum_demon"), after("lotf.reinhold, valheim.troll_log*2")]),
 ("crossover_episode", "The Crossover Episode", "The budget went to the wrong places.", 4, 1, 9,
  [after("minecraft.creeper*3, hd2.trooper*4, valheim.greydwarf*4"), after("mhw.anjanath, lotf.pieta, ror2.impboss"), after("lotf.lightreaper, mhw.tobi_kadachi, hd2.hulk"), after("ror2.brother")]),
 ("democracy_versus_wildlife", "Democracy Versus Wildlife", "The wildlife and democracy both picked you.", 4, 1, 9,
  [after("hd2.trooper*5, lotf.rhogarhound*5"), after("mhw.diablos, hd2.scout_strider*2, hd2.rocket_devastator*2"), after("hd2.war_strider, mhw.deviljho")]),
 ("too_many_moons", "Too Many Moons", "One of them is looking at you.", 4, 1, 8,
  [after("ds1.gwyndolin, lotf.brotherknight*4"), after("daybreak.rennala, lotf.radiantwitch*2"), after("daybreak.rellana, ds1.gwyndolin")]),
]
# our clean id -> key of the authored design
RENAMED = {"the_tasting_menu": "eat_my_butthole", "the_demon_nesting_doll": "fat_cuck_nesting_doll", "five_finger_discount": "finger_your_butthole", "the_worst_blind_date": "sex_party"}
LEFT_OUT = {"kai_cenat_gaming_marathon": "too large, and a small version would only repeat Performance Test"}


def jsonc(p):
    t = Path(p).read_text(encoding="utf-8-sig")
    try: return json.loads(t)
    except ValueError: return json.loads(re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or "", t, flags=re.S))


class Catalog:
    """What the addon can spawn: registry.cpp's merge (definition, then catalog entry) and BossDef::playable()."""
    def __init__(self):
        self.d = {}
        for e in jsonc(ADDON/"data/enemies.json")["entries"]:
            j = {}
            if "definition" in e:
                p = ADDON/e["definition"]
                if not p.exists(): continue
                j = jsonc(p)
                if e.get("spawnable") and "controller" in j and not (p.parent/j["controller"]["config"]).exists(): e = {**e, "spawnable": False}
            j.update(e); self.d[e["id"]] = j
        self.radius = {}; self.hp = self.health()
        self.hit = {i: t.get("typical_hit") for i, t in jsonc(ROOT/"data/daybreak/balance_targets.json")["targets"].items()}

    def playable(self, i):
        s = self.d.get(i, {}).get("spawn", {})
        return bool(self.d.get(i, {}).get("spawnable") and s.get("model") and s.get("npc_param", 0) > 0)

    def health(self):
        """NpcParam.hp x its permanent maxHpRate effects, from the regulation of the addon build."""
        import regulation as R
        data, version = R.tables(ADDON/"mod")
        raw = {n: R.Raw(data[n]) for n in ("NpcParam", "SpEffectParam")}; schema = {n: R.schema_for(ROOT, "NR", n, version) for n in raw}
        row = lambda n, i: schema[n].decode(raw[n].by_id[i][2]); out = {}
        for i, d in self.d.items():
            npc = d.get("spawn", {}).get("npc_param", 0)
            if npc not in raw["NpcParam"].by_id: continue
            n = row("NpcParam", npc); hp = n["hp"]; self.radius[i] = max(n["hitRadius"], n["chrHitRadius"])
            for k in range(32):
                e = n.get(f"spEffectID{k}", -1)
                if e > 0 and e in raw["SpEffectParam"].by_id:
                    e = row("SpEffectParam", e)
                    if e["effectEndurance"] < 0: hp *= e["maxHpRate"]
            out[i] = round(hp)
        return out

    def forms(self, i):
        """[(everything alive in this form)] of one spawn order: the root with companions, then each successor.
        "reinforcements" (Four Kings) only run for the Boss Lab's single boss, not for crowds: list every King yourself."""
        out = []
        while i:
            d = self.d[i]; out.append([i]+[c["id"] for c in d.get("companions", [])])
            i = None if d.get("single_source_phase") else d.get("successor", {}).get("id")
        return out

    def required(self, i):
        # The Vagrant's jellyfish drift off and refill: only the Vagrant itself has to die.
        return sorted({m for f in self.forms(i) for m in f if m != "ror2.jellyfish" or i == m})

    def total(self, i): return sum(self.hp.get(m, 0) for f in self.forms(i) for m in f)


def actors(text):
    out = []
    for part in text.split(","):
        i, _, n = part.strip().partition("*")
        if i.startswith("daybreak.") and i[9:] in DB: i = f"daybreak.{DB[i[9:]]}"
        out.append(dict(id=i, count=int(n or 1)))
    return out


def full(i): return f"daybreak.{DB[i[9:]]}" if i.startswith("daybreak.") and i[9:] in DB else i


def design(key, name, stages, difficulty):
    out = []
    for n, s in enumerate(stages):
        t = {k: v for k, v in s.items() if k != "a"}; t["actors"] = actors(s["a"]); t.setdefault("trigger", "previous_cleared" if n else "start")
        if "of" in t: t["of"] = full(t["of"])
        if "branches" in t: t["branches"] = [dict(parent=full(p), spawn=actors(a)) for p, a in t["branches"]]
        if "intermission" in t: t["intermission"] = dict(actors=actors(t["intermission"]))
        out.append(t)
    return dict(id="custom.nightlord."+key, name=name, status="APPROVED", difficulty=difficulty, stages=out)


def place(graph, cat):
    """One actor entry per body, offset so that the final position (engine spiral + offset) is a ring slot.
    Bosses stand on the 8 m ring, the rest on 13 m; each entrance of a round turns the ring so nobody lands on another."""
    slot = {}
    for s in graph["segments"]:
        bodies = [a["id"] for a in s["actors"] for _ in range(a["count"])]; out = []
        branch = s["gate"]["kind"] == "death"; seen = slot.setdefault(s["round"], [0, 0])
        for n, i in enumerate(bodies):
            r = SPACING*math.sqrt(n); a = n*2.39996323
            big = cat.d.get(i, {}).get("kind") in ("boss", "miniboss") or cat.hp.get(i, 0) > 2000
            if branch: ring, angle = (3.5 if len(bodies) > 1 else 0), 2*math.pi*n/len(bodies)
            elif big and len(bodies) == 1 and not seen[0]: ring, angle = 0, 0; seen[0] = 1
            else:
                k = 0 if big else 1; m = 5 if big else 12
                ring, angle = (8, 13)[k], 2*math.pi*((seen[k]*2 % m) if big else (seen[k]*5 % m))/m+(.6 if big else .26); seen[k] += 1
            out.append(dict(id=i, count=1, offset=[round(ring*math.cos(angle)-r*math.cos(a), 2), round(ring*math.sin(angle)-r*math.sin(a), 2)]))
        s["actors"] = out


def build(row, cat):
    key, name, tagline, loop, weight, difficulty, stages = row
    d = design(key, name, stages, difficulty)
    g = nightlord_graph.prepare(d, [], lambda pool, k: pool[0], max_active=64)
    for s in g["segments"]:
        # prepare() waits for the last entrance only; survivors of earlier entrances must fall too
        if s["gate"]["kind"] == "cleared": s["gate"]["segments"] = [o["index"] for o in g["segments"] if o["index"] < s["index"] and o["round"] < s["round"]]
    ids = sorted({a["id"] for s in g["segments"] for a in s["actors"]})
    unknown = [i for i in ids if not cat.playable(i)]
    if unknown: raise ValueError(f"not in the addon or not spawnable: {unknown}")
    place(g, cat)
    label = lambda i: cat.d[i].get("health_bar_name") or cat.d[i].get("display_name", i)
    g["required_members"] = {i: cat.required(i) for i in ids}
    g["source_phases"] = {i: [dict(id=f[0], name=label(f[0]), members=sorted(set(f))) for f in cat.forms(i)] for i in ids}
    return dict(id="finale."+key, name=name, tagline=tagline, min_loop=loop, weight=weight, difficulty=difficulty,
                bodies_max=peak(g, cat)[0], hp_total=sum(cat.total(a["id"]) for s in g["segments"] for a in s["actors"]), graph=g)


def peak(g, cat):
    """(bodies, bosses, models) at the worst moment. A round = everything that can overlap; a death branch replaces its parent."""
    seg = g["segments"]; worst = [0, 0, 0]
    for r in g["rounds"]:
        members = set(r["segments"])
        def cost(i, k):
            return max(sum(k == 0 or cat.d[m]["kind"] == "boss" for m in f) for f in cat.forms(i))
        def most(n, k):
            kids = {}
            for c in seg[n]["branches"]:
                if c in members: kids.setdefault((seg[c]["gate"]["actor"], seg[c]["gate"].get("instance", 0)), []).append(c)
            total, ordinal = 0, {}
            for a in seg[n]["actors"]:
                o = ordinal.get(a["id"], 0); ordinal[a["id"]] = o+1
                total += max(cost(a["id"], k), sum(most(c, k) for c in kids.get((a["id"], o), [])))
            return total
        roots = [n for n in members if seg[n]["gate"]["kind"] != "death" or seg[n]["gate"]["segment"] not in members]
        models = {cat.d[m]["spawn"]["model"] for n in members for a in seg[n]["actors"] for f in cat.forms(a["id"]) for m in f}
        worst = [max(worst[0], sum(most(n, 0) for n in roots)), max(worst[1], sum(most(n, 1) for n in roots)), max(worst[2], len(models))]
    return worst


def minutes(e): return (e["hp_total"]/CROWD_DPS+ENTRANCE_S*len(e["graph"]["segments"]))/60


def seconds(g, cat):
    """How long a full health bar lasts in the worst round when everything of it is alive together."""
    worst = 0
    for r in g["rounds"]:
        rate = []
        for n in r["segments"]:
            if g["segments"][n]["gate"]["kind"] == "death" and n != r["segments"][0]: continue   # takes its parent's place
            for a in g["segments"][n]["actors"]:
                boss = cat.d[a["id"]]["kind"] in ("boss", "miniboss") or cat.hp.get(a["id"], 0) > 2000; rate.append((cat.hit.get(a["id"]) or (550.5 if boss else 154))/(3 if boss else 4))
        rate.sort(reverse=True); worst = max(worst, LANDS*(sum(rate[:4])+sum(rate[4:])/2))
    return PLAYER_HP/worst


def start(graph, kind="nightlord_lab"):
    """NightlordPreview::Start, check for check (src/poopreign/nightlord_preview.cpp). Raises like the C++."""
    def need(ok, why):
        if not ok: raise ValueError(why)
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    index = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0
    need(kind == "nightlord_lab" and graph["design"].startswith("custom.nightlord.") and graph["segments"] and graph["rounds"], "invalid encounter graph/namespace")
    segments = graph["segments"]; need(isinstance(graph["name"], str), "name")
    for n, s in enumerate(segments):
        need(s["index"] == n, "nonconsecutive segment indices"); gate = s["gate"]; k = gate["kind"]
        need(k in ("start", "initial_delay", "cleared", "released", "delay", "death", "health_below"), "unsupported test gate")
        if "segment" in gate: need(index(gate["segment"]) and gate["segment"] < n, "test gate references a future segment")
        if "delay_s" in gate: need(number(gate["delay_s"]) and gate["delay_s"] >= 0, "invalid test delay")
        if "fraction" in gate: need(number(gate["fraction"]) and 0 < gate["fraction"] <= 1, "invalid health trigger")
        for p in gate.get("segments", []): need(index(p) and p < n, "test clear gate references a future segment")
        if "delay_s" in s: need(number(s["delay_s"]) and s["delay_s"] >= 0, "invalid wave delay")
        need(s["actors"], "empty test segment"); need("positions" not in s, "invalid invasion placement count")
        for a in s["actors"]:
            need(index(a["count"]) and 1 <= a["count"] <= 128 and a["id"], "invalid test actor quantity/identity")
            o = a.get("offset", [0, 0]); need(len(o) == 2 and all(map(number, o)), "invalid test actor offset")
            need(all(isinstance(m, str) for m in graph.get("required_members", {}).get(a["id"], [])), "required_members")
        # what Ready() / Parent() read later without a check of their own
        need(isinstance(s["round"], int), "round")
        if k == "cleared": need(gate["segments"], "clear gate waits for nothing")
        if k in ("delay", "initial_delay"): need("delay_s" in gate, "delay missing")
        if k in ("delay", "released", "death", "health_below"): need("segment" in gate, "gate without segment")
        if k in ("death", "health_below"):
            same = sum(a["count"] for a in segments[gate["segment"]]["actors"] if a["id"] == gate["actor"])
            need(gate.get("instance", 0) < same, "gate parent is not in that segment")
        if k == "health_below": need("fraction" in gate, "fraction missing")
    member = [0]*len(segments)
    for r in graph["rounds"]:
        need(isinstance(r["name"], str) and r["segments"], "invalid test health-bar round")
        for i in r["segments"]:
            need(index(i) and i < len(segments), "invalid/duplicate health-bar membership"); member[i] += 1
            need(segments[i]["round"] == graph["rounds"].index(r), "segment names another round")
    need(all(m == 1 for m in member), "invalid/duplicate health-bar membership")


def stage_count(row):
    return sum(s.get("repeat", 1)*(1+bool(s.get("intermission")))-bool(s.get("intermission"))+len(s.get("branches", [])) for s in row[6])


def check(e, row, cat):
    bad = []
    try: start(e["graph"])
    except (ValueError, KeyError, TypeError) as x: bad.append(f"Start would refuse: {x}")
    ids = {a["id"] for s in e["graph"]["segments"] for a in s["actors"]}
    for i in ids:
        if not cat.playable(i): bad.append(f"{i} is not spawnable")
        for m in cat.required(i):
            if m in BANNED: bad.append(f"{m} is banned: {BANNED[m]}")
            if cat.radius.get(m, 0) > MAX_RADIUS: bad.append(f"{m} has a radius of {cat.radius[m]:.1f} m")
        if cat.d[i].get("encounter_role") in ("summon", "support"): bad.append(f"{i} cannot be an objective")
        if not cat.hp.get(i): bad.append(f"{i} has no NpcParam row")
        for m in cat.required(i):
            if m not in cat.d or not cat.d[m].get("spawn", {}).get("npc_param"): bad.append(f"{i}: later form {m} is missing")
    bodies, bosses, models = peak(e["graph"], cat)
    if bodies > MAX_BODIES: bad.append(f"{bodies} bodies at once")
    if bosses > MAX_BOSSES: bad.append(f"{bosses} bosses at once")
    if models > MAX_MODELS: bad.append(f"{models} models at once")
    if not 2 <= stage_count(row) <= 5: bad.append(f"{stage_count(row)} stages")
    if not (isinstance(e["min_loop"], int) and 2 <= e["min_loop"] <= 5 and 1 <= e["difficulty"] <= 10 and e["weight"] > 0): bad.append("min_loop / difficulty / weight")
    elif e["hp_total"] > HP_LIMIT[e["min_loop"]]: bad.append(f"{e['hp_total']} HP is too much for loop {e['min_loop']}")
    if row[0] not in SEEN:
        if not MINUTES[0] <= round(minutes(e), 1) <= MINUTES[1]: bad.append(f"about {minutes(e):.1f} minutes")
        if seconds(e["graph"], cat) < MIN_SECONDS: bad.append(f"a wave kills in {seconds(e['graph'], cat):.0f} s")
    if e["bodies_max"] != bodies: bad.append("bodies_max")
    if "\n" in e["tagline"] or not 0 < len(e["tagline"]) <= 80: bad.append("tagline")
    for s in e["graph"]["segments"]:
        spots = []
        for n, a in enumerate(s["actors"]):
            r, t = SPACING*math.sqrt(n), n*2.39996323; spots.append((r*math.cos(t)+a["offset"][0], r*math.sin(t)+a["offset"][1]))
        size = [min(cat.radius.get(a["id"], .5), MAX_RADIUS) for a in s["actors"]]
        if any(math.dist(p, q) < max(3, size[x]+size[y]) for x, p in enumerate(spots) for y, q in enumerate(spots[:x])): bad.append(f"segment {s['index']}: two bodies on one spot")
        if any(math.hypot(*p) > 13.1 for p in spots): bad.append(f"segment {s['index']}: outside the ring")
    return bad


def words(e, row, cat):
    """The stages in plain words for the table."""
    def who(text):
        n = lambda i: re.sub(r" \((c\d+|phase \d|Sword)\)$", "", NAMES.get(i) or cat.d[i].get("display_name", i))
        return ", ".join((f"{a['count']} x " if a["count"] > 1 else "")+n(a["id"]) for a in actors(text))
    out = []
    for n, s in enumerate(row[6]):
        t = who(s["a"])
        if s.get("trigger") == "delay": t = f"after {s['delay_s']} s also {t}"
        elif s.get("trigger") == "health_below": t = f"when {who(s['of'])} is at {round(s['fraction']*100)} %, also {t}"
        if s.get("staggered"): t += f" (one every {s['stagger_s']} s)"
        if s.get("repeat", 1) > 1: t += f", {s['repeat']} waves with {who(s['intermission'])} between them"
        for p, a in s.get("branches", []): t += f"; each {who(p)} that dies leaves {who(a)}"
        out.append(t)
    return " **Then** ".join(x[0].upper()+x[1:]+"." for x in out)


NAMES = {f"daybreak.{DB[k]}": v for k, v in dict(malenia="Malenia", maliketh="Maliketh", radagon="Radagon", godfrey="Godfrey", radahn="Starscourge Radahn",
         messmer="Messmer", metyr="Metyr", alonne="Sir Alonne", midra="Midra", midra1="Midra (first form)", rellana="Rellana", romina="Romina", gaius="Gaius", gael="Gael", gundyr="Champion Gundyr",
         manus="Manus", demonking="Old Demon King", najka="Najka", taurus="Taurus Demon", demon="Fire Demon", dsa="Dragonslayer Armour",
         rennala="Rennala", gyoubu="Gyoubu").items()} | {"hd2.hulk": "Hulk"}


def doc(entries, rows, cat):
    out = ["# Finales", "", "The jumbled boss fights that can come with the Nightlord of a run: the crowd fights first while the Nightlord waits, then the Nightlord fights with a third of its health. Made by `tools/daybreak/finales_stream.py`; edit the lists there, not this file.", "",
           f"{len(entries)} fights. \"From loop\" is the earliest loop a fight can appear in. HP is the whole fight before loop scaling.", "",
           "| Fight | From loop | Difficulty | Most alive | HP | What happens |", "|---|---|---|---|---|---|"]
    for e, r in sorted(zip(entries, rows), key=lambda x: (x[0]["min_loop"], x[0]["difficulty"], x[0]["name"])):
        out.append(f"| {e['name']} | {e['min_loop']} | {e['difficulty']} | {e['bodies_max']} | {round(e['hp_total'], -2):,} | {words(e, r, cat)} |")
    out += ["", "## Limits", "", f"Checked by the script: 3 to 7 minutes (rough: {CROWD_DPS} damage per second against a crowd plus {ENTRANCE_S} s per entrance), at most {MAX_BODIES} bodies, "
            f"{MAX_BOSSES} bosses and {MAX_MODELS} models at once, no body wider than {MAX_RADIUS:.0f} m, and a full health bar of {PLAYER_HP} lasts at least {MIN_SECONDS} s without healing when four of five hits are avoided. "
            "Loop scaling is not included. The six fights played in the game (" + ", ".join(sorted(e["name"] for e, r in zip(entries, rows) if r[0] in SEEN)) + ") are exempt from the length and damage rules.", "",
            "## Never used", "", "One body that cannot die or be reached blocks the run at the Nightlord. These are refused by the script:", ""]
    out += [f"- `{i}`: {why}" for i, why in BANNED.items()]
    out += ["", "Malenia only appears in \"Oops! All Malenias\": in Daybreak her map event makes her immortal until her second phase and plays that phase. Nothing does that here, so she should simply die at 0 HP, but this has not been seen in the game."]
    out += ["", "Left out: "+"; ".join(f"{k.replace('_', ' ')} ({v})" for k, v in LEFT_OUT.items())+"."]
    DOC.write_text("\n".join(out)+"\n", encoding="utf8")


def main():
    cat = Catalog(); rows = OLD+NEW; entries, failed = [], []
    for row in rows:
        try: e = build(row, cat)
        except (ValueError, KeyError) as x: failed.append((row[0], [str(x)])); continue
        if bad := check(e, row, cat): failed.append((row[0], bad))
        entries.append(e)
        b = peak(e["graph"], cat)
        print(f"{e['name'][:32]:32} loop {e['min_loop']}  difficulty {e['difficulty']:>2}  stages {stage_count(row)}  bodies {b[0]:>2}  bosses {b[1]}  models {b[2]}  hp {e['hp_total']:>6}  {minutes(e):.1f} min  bar lasts {seconds(e['graph'], cat):.0f} s")
    if len({r[0] for r in rows}) != len(rows) or len({r[1] for r in rows}) != len(rows): failed.append(("all", ["duplicate key or name"]))
    authored = {e["id"].split(".")[-1] for e in jsonc(ROOT/"data/poopreign/custom_nightlords.json")["entries"]}
    ours = {RENAMED.get(r[0], r[0]) for r in OLD}
    if authored-ours-set(LEFT_OUT) or ours-authored: failed.append(("all", [f"authored designs not covered: {sorted(authored-ours-set(LEFT_OUT))}; unknown keys: {sorted(ours-authored)}"]))
    used = {a["id"] for e in entries for s in e["graph"]["segments"] for a in s["actors"]}
    lotf = {i for i, d in cat.d.items() if i.startswith("lotf.") and d.get("kind") == "boss"}
    if lotf-used: failed.append(("all", [f"LotF bosses in no fight: {sorted(lotf-used)}"]))
    for p in ALLOWED_TWICE:
        n = sum(any(a["id"].startswith(p) for s in e["graph"]["segments"] for a in s["actors"]) for e in entries)
        if n > 2: failed.append(("all", [f"{p} in {n} fights"]))
    loops = {n: sum(e["min_loop"] == n for e in entries) for n in (2, 3, 4, 5)}
    if not 3 <= loops[2] <= 5: failed.append(("all", [f"{loops[2]} fights from loop 2"]))
    if loops[3] <= max(loops[4], loops[5]): failed.append(("all", ["most fights must be loop 3"]))
    print(f"\n{len(entries)} fights ({len(NEW)} new); from loop: {loops}")
    if failed:
        for k, why in failed: print(f"FAILED {k}: {'; '.join(why)}")
        return 1
    if "--check" not in sys.argv:
        text = json.dumps(dict(schema=1, entries=entries), indent=1, ensure_ascii=False)+"\n"
        OUT.parent.mkdir(parents=True, exist_ok=True); tmp = OUT.with_suffix(".tmp"); tmp.write_text(text, encoding="utf8"); tmp.replace(OUT)
        doc(entries, rows, cat); print("wrote", OUT, "and", DOC)
    return 0


if __name__ == "__main__": raise SystemExit(main())
