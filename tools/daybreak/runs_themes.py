"""Stream `runs`: who appears where. Data only; encounters_stream.py builds it, runs_coverage.py checks it."""
# real bosses by the registry, but not by the owner (docs/DAYBREAK_RUN_DESIGN.md): never a night boss
NIGHT_OUT = {"mhw.great_jagras"}
# excluded from the standalone's pools by policy (invasion roster, pre-night reserves); the addon places them itself
OWN = ["ror2.voidjailer", "sekiro.long_arm_centipede_giraffe", "ds3.angel_pilgrim", "ds3.crystal_lizard"]
NIGHT_EXTRA = {}
# Never in camps, waves, the open world, field or night arenas: they only arrive with an invasion (owner, 2026-12-23: "the helldivers robots ...
# only spawn in as invasions"). runs_coverage.py counts the units data/poopreign/invasions_run.json sends as placed.
INVASION_ONLY = ("hd2.",)
# numbers of stream hk
HK_MAPS = range(4850, 4890)   # 4872+ are the Terraria nights

# ---- opening wave of a night boss: [(id, count)], 3 to 7 bodies. Compositions the owner reviewed are taken from
# night_approach_proposals.json where every member is an import we keep; everything else is here.
WAVES = {
    # Dark Souls 1
    "ds1.asylum_demon": [("ds1.undead_soldier", 3), ("ds1.armored_hollow", 2)],
    "ds1.capra_demon": [("ds1.undead_assassin", 3), ("ds1.armored_hollow", 2)],
    "ds1.hydra": [("ds1.crystal_golem", 2), ("ds1.golden_crystal_golem", 1)],
    "ds1.pinwheel": [("ds1.bonewheel_skeleton", 2), ("ds1.giantskeleton", 1), ("ds1.skeleton_beast", 1)],
    "ds1.gravelord_nito": [("ds1.giantskeleton", 2), ("ds1.skeleton_beast", 2), ("ds1.bonewheel_skeleton", 1)],
    "ds1.gwyndolin": [("ds1.serpentsoldier", 2), ("ds1.serpentmage", 2)],
    "ds1.quelaag": [("ds1.mushroom_parent", 1), ("ds1.mushroom_child", 3)],
    "ds1.kalameet": [("ds1.humanityphantom", 4)],
    "ds1.four_kings": [("ds1.humanityphantom", 5)],
    "ds1.sanctuary_guardian": [("ds1.mushroom_child", 4), ("ds1.mushroom_parent", 1)],
    "ds1.bell_gargoyles": [("ds1.balder_knight_sword", 2), ("ds1.undead_soldier", 2)],
    "ds1.sif": [("ds1.mushroom_child", 2), ("ds1.mushroom_parent", 1)],
    "ds1.stray_demon": [("ds1.undead_soldier", 2), ("ds1.black_knight_sword", 1)],
    "ds1.iron_golem": [("ds1.serpentsoldier", 2), ("ds1.serpentmage", 1), ("ds1.balder_knight_sword", 1)],
    "ds1.smough": [("ds1.sentinel", 2)],
    "ds1.ornstein": [("ds1.sentinel", 2)],
    "ds1.demon_firesage": [("ds1.armoredtusk", 1), ("ds1.black_knight_sword", 1)],
    "ds1.artorias": [("ds1.humanityphantom", 4)],
    "ds1.gwyn": [("ds1.black_knight_sword", 3)],
    # Dark Souls 2: ogres and charred knights are the only DS2 troops
    "ds2.lastgiant": [("ds2.ogre", 2), ("ds1.undead_soldier", 2)],
    "ds2.covetousdemon": [("ds2.ogre", 2), ("ds2.ogre_strong", 1)],
    "ds2.pursuer": [("ds2.charredloyceknight", 1), ("ds1.undead_soldier", 3)],
    "ds2.demonofsong": [("ds2.ogre", 2), ("ds2.ogre_strong", 1)],
    "ds2.mytha": [("ds1.serpentsoldier", 2), ("ds1.serpentmage", 1), ("ds2.charredloyceknight", 1)],
    "ds2.rotten": [("ds2.ogre", 2), ("ds2.ogre_strong", 1)],
    "ds2.guardiandragon": [("ds2.charredloyceknight", 2), ("ds2.ogre_strong", 1)],
    "ds2.giantlord": [("ds2.ogre_strong", 2), ("ds2.charredloyceknight", 1)],
    "ds2.ludzallen": [("ds2.charredloyceknight", 3)],
    # Dark Souls 3
    "ds3.iudex_gundyr": [("ds3.hollow_slave_axe", 2), ("ds3.hollow_slave_pick", 2), ("ds3.crystal_lizard", 1)],
    "ds3.crystal_sage": [("ds3.ghru_dagger_talisman", 2), ("ds3.ghru_curved_sword", 2), ("ds3.ghru_spear", 1)],
    "ds3.abyss_watchers": [("ds3.ghru_spear", 2), ("ds3.ghru_mad_horned", 1), ("ds3.darkwraith", 1)],
    "ds3.yhorm": [("ds3.jailer_handmaid", 2), ("ds3.hollow_slave_flamberge", 2)],
    "ds3.aldrich": [("ds3.cathedral_evangelist", 1), ("ds3.cathedral_knight_mace", 1), ("ds3.man_grub", 2)],
    "ds3.pontiff_sulyvahn": [("ds3.pontiff_knight_sword", 1), ("ds3.pontiff_knight_scythe", 1), ("ds3.fire_witch", 1)],
    "ds3.oceiros": [("ds3.man_grub", 2), ("ds3.man_grub_caster", 1), ("ds3.angel_pilgrim", 1)],
    "ds3.lorian": [("ds3.winged_knight_halberd", 1), ("ds3.winged_knight_twinaxes", 1), ("ds3.angel_pilgrim", 1)],
    "ds3.soul_of_cinder": [("ds3.ringed_knight_sword", 1), ("ds3.ringed_knight_spear", 1), ("ds3.angel_pilgrim", 1)],
    "ds3.sister_friede": [("ds3.corvian", 3), ("ds3.corvian_storyteller", 1)],
    "ds3.midir": [("ds3.ringed_knight_sword", 1), ("ds3.ringed_knight_spear", 1), ("ds3.ringed_knight_greatswords", 1)],
    # Sekiro
    "sekiro.genichiro": [("sekiro.ashina_sword_soldier", 3), ("sekiro.ashina_gunner", 1), ("sekiro.taro_hammer", 1)],
    "sekiro.guardian_ape": [("sekiro.long_arm_centipede_giraffe", 1), ("sekiro.senpou_rat", 2)],
    "sekiro.headless_ape": [("sekiro.long_arm_centipede_giraffe", 1), ("sekiro.senpou_rat", 2)],
    "sekiro.corrupted_monk": [("sekiro.senpou_rat", 2), ("sekiro.taro_bell", 1), ("sekiro.taro_hammer", 1)],
    "sekiro.owl_father": [("sekiro.senpou_rat", 3), ("sekiro.ashina_gunner", 1)],
    "sekiro.isshin_sword_saint": [("sekiro.ashina_sword_soldier", 3), ("sekiro.ashina_gunner", 2)],
    # Risk of Rain 2
    "ror2.beetlequeen": [("ror2.beetle", 4), ("ror2.beetleguard", 1)],
    "ror2.titan": [("ror2.golem", 2), ("ror2.lemurian", 2)],
    "ror2.vagrant": [("ror2.jellyfish", 5)],
    "ror2.clayboss": [("ror2.claybruiser", 1), ("ror2.imp", 2)],
    "ror2.magmaworm": [("ror2.lemurian", 3), ("ror2.wisp", 2)],
    "ror2.impboss": [("ror2.imp", 4)],
    "ror2.grandparent": [("ror2.parent", 2), ("ror2.wisp", 2)],
    "ror2.brother": [("ror2.golem", 2), ("ror2.greaterwisp", 1), ("ror2.beetle", 2)],
    "ror2.voidraidcrab": [("ror2.voidjailer", 2)],
    "ror2.falsesonboss": [("ror2.golem", 1), ("ror2.greaterwisp", 1), ("ror2.lemurian", 3)],
    # Minecraft / Valheim
    "minecraft.wither": [("minecraft.skeleton", 3), ("minecraft.zombie", 2)],
    "minecraft.ender_dragon": [("minecraft.enderman", 4)],
    "valheim.eikthyr": [("valheim.greydwarf", 4)],
    "valheim.elder": [("valheim.greydwarf", 3), ("valheim.greydwarf_shaman", 1), ("valheim.greydwarf_brute", 1)],
    "valheim.bonemass": [("valheim.blob", 2), ("valheim.draugr", 2), ("valheim.rancid_remains", 1)],
    "valheim.moder": [("valheim.fuling", 3), ("valheim.deathsquito", 1)],
    # Elden Ring has no imported troops: closest look and mood
    "er.rykard.serpent": [("ds1.serpentsoldier", 2), ("ds1.serpentmage", 2)],
    "er.fire_giant": [("valheim.troll", 1), ("valheim.troll_log", 1)],
    "er.placidusax": [("ds2.charredloyceknight", 2), ("ds3.winged_knight_twinaxes", 1)],
    "er.radagon.elden_beast": [("ds3.winged_knight_halberd", 2), ("ds3.angel_pilgrim", 1)],
    "er.bayle": [("ds2.charredloyceknight", 2), ("ds2.ogre_strong", 1)],
    "er.consort_radahn": [("ds3.ringed_knight_sword", 1), ("ds3.ringed_knight_spear", 1), ("ds3.darkwraith", 1)],
    "er.putrescent_knight": [("ds1.giantskeleton", 1), ("ds1.bonewheel_skeleton", 2), ("valheim.ghost", 2)],
    "er.scadutree_avatar": [("valheim.greydwarf_brute", 2), ("valheim.greydwarf_shaman", 1), ("ds1.mushroom_parent", 1)],
    # guests without troops of their own
    "tung.tung_tung_tung_sahur": [("minecraft.zombie", 3), ("minecraft.creeper", 1)],
    "granny.granny": [("ds3.hollow_slave_axe", 3), ("ds1.undead_assassin", 1)],
    # Monster Hunter has no small monsters: beasts, or whoever hunts there
    "mhw.jyuratodus": [("valheim.blob", 2), ("valheim.draugr", 2)],
    "mhw.tobi_kadachi": [("valheim.greydwarf", 4)],
    "mhw.paolumu": [("ror2.wisp", 3), ("ror2.jellyfish", 2)],
    "mhw.radobaan": [("ds1.skeleton_beast", 1), ("valheim.skeleton", 3)],
    "mhw.anjanath": [("ds1.armoredtusk", 2), ("valheim.greydwarf", 2)],
    "mhw.dodogama": [("ror2.lemurian", 4)],
    "mhw.diablos": [("ds1.armoredtusk", 2), ("ror2.beetleguard", 1)],
    "mhw.rathalos": [("ds3.lycanthrope", 2), ("ds1.armoredtusk", 1)],
    "mhw.bazelgeuse": [("minecraft.creeper", 4)],
    "mhw.deviljho": [("ds3.lycanthrope", 2), ("ds3.lycanthrope_hunter", 1)],
    "mhw.vaal_hazak": [("valheim.rancid_remains", 1), ("valheim.skeleton", 2), ("valheim.blob", 1)],
    "mhw.nergigante": [("ds3.lycanthrope_hunter", 1), ("ds1.armoredtusk", 2)],
    "mhw.teostra": [("ror2.lemurian", 4), ("ror2.greaterwisp", 1)],
    "mhw.xeno_jiiva": [("ds1.crystal_golem", 2), ("ror2.greaterwisp", 1)],
    "mhw.barioth": [("ds3.corvian", 3), ("ds3.lycanthrope", 1)],
    "mhw.behemoth": [("ds1.armoredtusk", 2), ("minecraft.vindicator", 2)],
    "mhw.rajang": [("ds2.ogre_strong", 1), ("ds2.ogre", 2)],
    "mhw.fatalis": [("ds1.balder_knight_sword", 2), ("ds1.armored_hollow", 3)],
    # Lords of the Fallen
    "lotf.pieta": [("lotf.brotherknight", 3), ("lotf.radiantwitch", 1)],
    "lotf.bellman": [("lotf.brotherknight", 2), ("lotf.hallowedbrother", 1)],
    "lotf.visage": [("lotf.umbralassassin", 1), ("lotf.charredspirit", 3)],
    "lotf.hushed": [("lotf.putrid", 3), ("lotf.strider", 1)],
    "lotf.spurned": [("lotf.rhogarhound", 3), ("lotf.marauder", 1)],
    "lotf.tancred": [("lotf.axesthrall", 2), ("lotf.brotherknight", 2)],
    "lotf.reinhold": [("lotf.plagueknight", 1), ("lotf.charredspirit", 3)],
    "lotf.lightreaper": [("lotf.marauder", 1), ("lotf.axesthrall", 2), ("lotf.rhogarhound", 1)],
}

# ---- camps: site mNN_NN, Daybreak's variation whose places, chests and grace are used, chief, troops, strong troops (one each on the
# toughest places). One source game per camp. 30xx seaside forts, 32xx great camps (open air: large bodies), 34xx great ruins, 38xx great churches.
def camp(site, base, name, chief, common, heavy, size=14):
    return dict(site=site, base=base, name=name, chief=chief, common=common, heavy=heavy, size=size)
CAMPS = [
    camp(3000, 1, "Petrichor camp", "ror2.lemurianbruiser", ["ror2.lemurian", "ror2.beetle", "ror2.imp", "ror2.wisp"], ["ror2.beetleguard"]),
    camp(3000, 1, "Darkwraith raiders", "ds3.darkwraith", ["ds3.ghru_mad_bearded", "ds3.ghru_dagger_talisman"], ["ds3.darkwraith", "ds3.fire_witch"], 11),
    camp(3010, 0, "Illager camp", "minecraft.ravager", ["minecraft.pillager", "minecraft.vindicator"], ["minecraft.evoker", "minecraft.vex"]),
    camp(3010, 0, "Settlement of the hollow slaves", "ds3.giant_slave", ["ds3.hollow_slave_axe", "ds3.hollow_slave_flamberge", "ds3.hollow_slave_pick"], ["ds3.cathedral_evangelist"]),
    camp(3020, 0, "Undead Burg camp", "ds1.balder_knight_sword", ["ds1.undead_soldier", "ds1.armored_hollow", "ds1.undead_assassin"], ["ds1.balder_knight_sword", "ds1.armoredtusk"]),
    camp(3020, 0, "Mist noble's retreat", "sekiro.mist_noble", ["sekiro.senpou_rat", "sekiro.ashina_sword_soldier"], ["sekiro.taro_bell", "sekiro.long_arm_centipede_giraffe"], 11),
    camp(3030, 0, "High Wall garrison", "ds3.pus_of_man", ["ds3.hollow_slave_axe", "ds3.hollow_slave_pick"], ["ds3.winged_knight_halberd", "ds3.winged_knight_twinaxes", "ds3.lycanthrope"]),
    camp(3030, 0, "Senpou temple guard", "sekiro.taro_bell", ["sekiro.senpou_rat", "sekiro.ashina_gunner"], ["sekiro.taro_hammer", "sekiro.taro_hammer"], 12),
    camp(3200, 1, "Ashina camp", "sekiro.chained_ogre", ["sekiro.ashina_sword_soldier", "sekiro.ashina_sword_soldier", "sekiro.ashina_gunner"], ["sekiro.taro_hammer", "sekiro.taro_bell"], 16),
    camp(3200, 1, "Beetle hive", "ror2.beetleguard", ["ror2.beetle"], ["ror2.beetleguard", "ror2.beetleguard"], 14),
    camp(3200, 1, "Greydwarf nest", "valheim.troll", ["valheim.greydwarf", "valheim.greydwarf", "valheim.greydwarf_shaman"], ["valheim.greydwarf_brute", "valheim.troll_log"], 14),
    camp(3210, 0, "Ogre den", "ds2.ogre_strong", ["ds2.ogre", "ds2.charredloyceknight"], ["ds2.ogre_strong"], 9),
    camp(3210, 0, "Ashina siege line", "sekiro.blazing_bull", ["sekiro.ashina_sword_soldier", "sekiro.ashina_sword_soldier", "sekiro.ashina_gunner"], ["sekiro.taro_hammer", "sekiro.chained_ogre"], 11),
    camp(3220, 1, "Clay men's camp", "ror2.claybruiser", ["ror2.lemurian", "ror2.jellyfish", "ror2.wisp"], ["ror2.golem", "ror2.greaterwisp", "ror2.parent"], 12),
    camp(3220, 1, "Plains fuling camp", "valheim.fuling", ["valheim.fuling", "valheim.fuling", "valheim.deathsquito"], [], 9),
    camp(3220, 1, "Tusk herd of the Burg", "ds1.armoredtusk", ["ds1.undead_soldier", "ds1.armored_hollow"], ["ds1.armoredtusk", "ds1.balder_knight_sword"], 12),
    camp(3230, 0, "Overworld at night", "minecraft.iron_golem", ["minecraft.zombie", "minecraft.skeleton", "minecraft.spider", "minecraft.creeper"], ["minecraft.enderman", "minecraft.enderman"], 14),
    camp(3230, 0, "Farron swamp", "ds3.lycanthrope_hunter", ["ds3.ghru_curved_sword", "ds3.ghru_spear", "ds3.ghru_dagger_talisman", "ds3.ghru_mad_bearded"], ["ds3.ghru_mad_horned", "ds3.darkwraith", "ds3.lycanthrope"], 13),
    camp(3230, 0, "Swamp of the draugr", "valheim.rancid_remains", ["valheim.draugr", "valheim.draugr_archer", "valheim.blob"], ["valheim.ghost", "valheim.rancid_remains"], 10),
    camp(3400, 1, "Ringed City ruins", "ds3.judicator", ["ds3.hollow_slave_flamberge", "ds3.hollow_slave_axe"], ["ds3.ringed_knight_sword", "ds3.ringed_knight_spear", "ds3.ringed_knight_greatswords", "ds3.crystal_lizard"], 12),
    camp(3400, 1, "Catacombs of the giants", "ds1.skeleton_beast", ["ds1.bonewheel_skeleton", "ds1.giantskeleton"], ["ds1.skeleton_beast"], 10),
    camp(3410, 1, "Archives of the serpent men", "ds1.golden_crystal_golem", ["ds1.serpentsoldier", "ds1.serpentsoldier", "ds1.serpentmage"], ["ds1.crystal_golem", "ds1.crystal_golem"], 12),
    camp(3410, 1, "Profaned Capital", "ds3.massive_giant_slave", ["ds3.jailer_handmaid", "ds3.hollow_slave_pick", "ds3.bonewheel_skeleton"], ["ds3.monstrosity_of_sin", "ds3.mimic"], 12),
    camp(3420, 0, "Burial chambers", "valheim.rancid_remains", ["valheim.skeleton", "valheim.skeleton_archer"], ["valheim.ghost", "valheim.ghost"], 11),
    camp(3420, 0, "Sunken crypt", "valheim.draugr", ["valheim.draugr", "valheim.draugr_archer"], ["valheim.blob", "valheim.blob"], 10),
    camp(3800, 1, "Cathedral of the Deep", "ds3.deep_accursed", ["ds3.cathedral_knight_mace", "ds3.cathedral_knight_crossbow", "ds3.man_grub"], ["ds3.cathedral_knight_greatsword", "ds3.cathedral_evangelist"], 11),
    camp(3800, 1, "Lothric chapel", "ds3.pus_of_man_castle", ["ds3.man_grub", "ds3.hollow_slave_axe"], ["ds3.winged_knight_twinaxes", "ds3.winged_knight_halberd", "ds3.man_grub_caster"], 11),
    camp(3810, 0, "Irithyll chapel", "ds3.fire_witch", ["ds3.pontiff_knight_sword", "ds3.pontiff_knight_scythe"], ["ds3.fire_witch"], 8),
    camp(3810, 1, "Painted chapel", "ds3.corvian_storyteller", ["ds3.corvian"], ["ds3.corvian_storyteller"], 11),
    camp(3830, 1, "Darkroot garden", "ds1.mushroom_parent", ["ds1.mushroom_child", "ds1.mushroom_child", "ds1.humanityphantom"], ["ds1.mushroom_parent", "ds1.crystal_golem"], 9),
    camp(3010, 0, "Rhogar incursion", "lotf.marauder", ["lotf.axesthrall", "lotf.charredspirit", "lotf.rhogarhound"], ["lotf.marauder"], 11),
    camp(3230, 0, "Shuja hunting ground", "lotf.strider", ["lotf.putrid", "lotf.putrid", "lotf.charredspirit"], ["lotf.plagueknight", "lotf.strider"], 11),
    camp(3420, 0, "Umbral rift", "lotf.umbralmama", ["lotf.charredspirit", "lotf.putrid"], ["lotf.umbralassassin", "lotf.plagueknight"], 10),
    camp(3830, 1, "Hallowed Sentinels", "lotf.hallowedbrother", ["lotf.brotherknight", "lotf.brotherknight"], ["lotf.radiantwitch", "lotf.venatorix"], 9),
    camp(3800, 1, "Silver hall guard", "ds1.sentinel", ["ds1.balder_knight_sword"], ["ds1.sentinel", "ds1.black_knight_sword"], 7),
    camp(3020, 0, "Dwellers of the Depths", "ds1.butcher", ["ds1.engorged_zombie", "ds1.infested_barbarian_club", "ds1.undead_assassin"], ["ds1.butcher"], 10),
]
CAMP_SHARE = .7    # of a site's lots, all new variations together (.45 until 2026-12-27; owner: "didnt see as much variation in basic encampments")
# An ordinary enemy never leads a camp alone (owner, 2026-12-27): two of them, three where the shared health leaves each enough and the bodies are small.
PACK_OF_THREE = {"ds3.darkwraith", "ds1.butcher", "sekiro.taro_bell", "valheim.fuling", "ds3.lycanthrope_hunter", "valheim.draugr", "ds3.fire_witch", "ds3.corvian_storyteller"}

# ---- open world: small groups, one game each; the first ones that were used least are taken first
WORLD = [
    ["ds1.undead_soldier", "ds1.armored_hollow", "ds1.undead_assassin"], ["ror2.lemurian", "ror2.lemurian", "ror2.beetle"],
    ["valheim.greydwarf", "valheim.greydwarf", "valheim.greydwarf_shaman"], ["ds3.jailer_handmaid", "ds3.jailer_handmaid", "ds3.bonewheel_skeleton"],
    ["sekiro.ashina_sword_soldier", "sekiro.ashina_sword_soldier", "sekiro.ashina_gunner"], ["minecraft.zombie", "minecraft.skeleton", "minecraft.creeper"],
    ["ds3.hollow_slave_axe", "ds3.hollow_slave_flamberge", "ds3.hollow_slave_pick"], ["ror2.beetle", "ror2.beetle", "ror2.beetleguard"],
    ["valheim.draugr", "valheim.draugr_archer", "valheim.blob"], ["valheim.greydwarf", "valheim.troll_log", "valheim.greydwarf_brute"],
    ["minecraft.pillager", "minecraft.vindicator", "minecraft.pillager"], ["ds1.armoredtusk", "ds1.undead_soldier", "ds1.undead_soldier"],
    ["ds3.ghru_spear", "ds3.ghru_curved_sword", "ds3.ghru_dagger_talisman"], ["ror2.wisp", "ror2.wisp", "ror2.jellyfish"],
    ["valheim.skeleton", "valheim.skeleton_archer", "valheim.ghost"], ["ds2.ogre", "ds2.ogre", "ds2.charredloyceknight"],
    ["ds3.lycanthrope", "ds3.lycanthrope", "ds3.lycanthrope_hunter"], ["ds3.pontiff_knight_sword", "ds3.pontiff_knight_sword", "ds3.pontiff_knight_scythe"],
    ["sekiro.senpou_rat", "sekiro.senpou_rat", "sekiro.taro_hammer"], ["minecraft.spider", "minecraft.spider", "minecraft.enderman"],
    ["ds1.serpentsoldier", "ds1.serpentsoldier", "ds1.serpentmage"], ["ror2.imp", "ror2.imp", "ror2.imp"],
    ["valheim.troll", "valheim.greydwarf", "valheim.greydwarf"], ["ds3.corvian", "ds3.corvian", "ds3.corvian_storyteller"],
    ["ds1.mushroom_child", "ds1.mushroom_child", "ds1.mushroom_parent"], ["ds3.cathedral_knight_crossbow", "ds3.cathedral_knight_mace", "ds3.cathedral_evangelist"],
    ["ds3.crystal_lizard", "ds3.man_grub", "ds3.man_grub"], ["ror2.golem", "ror2.lemurian", "ror2.lemurian"],
    ["ds3.darkwraith", "ds3.ghru_mad_bearded", "ds3.ghru_mad_horned"], ["ds1.balder_knight_sword", "ds1.armored_hollow", "ds1.armored_hollow"],
    ["valheim.fuling", "valheim.fuling", "valheim.deathsquito"], ["ds1.bonewheel_skeleton", "ds1.bonewheel_skeleton", "ds1.giantskeleton"],
    ["lotf.brotherknight", "lotf.brotherknight", "lotf.radiantwitch"], ["lotf.axesthrall", "lotf.charredspirit", "lotf.charredspirit"],
    ["lotf.rhogarhound", "lotf.rhogarhound", "lotf.marauder"], ["lotf.putrid", "lotf.putrid", "lotf.strider"],
    ["ds1.infested_barbarian_club", "ds1.engorged_zombie", "ds1.butcher"], ["ds1.balder_knight_sword", "ds1.balder_knight_sword", "ds1.black_knight_sword"],
    ["lotf.hallowedbrother", "lotf.venatorix", "lotf.brotherknight"], ["lotf.plagueknight", "lotf.umbralassassin", "lotf.charredspirit"],
]
WORLD_PER_MAP = 4   # native groups per map file that share their place with one of ours
# RandomAppearParam: exact complements (Daybreak's group, ours); the first number has the larger half
MASKS = [(1011, 1010), (1020, 1021), (1030, 1031), (1041, 1040), (1051, 1050), (1061, 1060), (1080, 1081), (1090, 1091), (1100, 1101),
         (2010, 2011), (2020, 2021), (2031, 2030), (2041, 2040), (3010, 3011), (3020, 3021), (3030, 3031), (3041, 3040), (3051, 3050), (3061, 3060)]
FIELD_EXTRA = set()   # field bosses beyond the owner's review list
