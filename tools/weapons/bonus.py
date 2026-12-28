"""Passive bonus tables of an imported weapon: the native pattern of its rarity, in the table family of its native weapon type."""
SWORDS = (2000000, 2040000, 2060000, 2140000)   # native swords, common to legendary
SLOTS = [f"attachEffectTableId_{n}" for n in range(1, 7)]


def bonus(custom, codec, native, rarity):
    """custom = R.Raw(EquipParamCustomWeapon), native = the weapon row that is copied."""
    family = codec.decode(custom.by_id[native][2])[SLOTS[0]]//1000-501200   # melee 501200, reach 501000, bows 501600
    row = codec.decode(custom.by_id[SWORDS[rarity]][2])
    return {s: row[s]+family*1000 if row[s]//1000 in (501200, 505200) else row[s] for s in SLOTS}
