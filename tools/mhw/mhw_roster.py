"""The MHW -> Nightreign monster roster (owner list, 2026-11-05): ids every MHW tool shares.

    em       MHW monster folder (em/<em>/<variant>/)
    game_id  SharpPluginLoader MonsterType = Leviathon ActionDumps file number (common/ActionDumps/em<game_id:03d>.txt,
             common/monIds.txt column 4); the reference lab targets and quest search use it too
    dst      Nightreign character id (c6700-c6799 reserved for MHW)
    dlc      "base" or "iceborne" (Iceborne monsters exist in the owner's install: em013 / em023 / em042 indexed)

Order = the owner's list. Rathalos (c6700) and Deviljho (c6701) were imported first.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEV = ROOT / "extracted/mhw/thirdparty/Leviathon/common"

ROSTER = [
    # key,            name,           em,      game_id, dst,     dlc
    ("rathalos",      "Rathalos",      "em002", 1,  "c6700", "base"),
    ("great_jagras",  "Great Jagras",  "em101", 7,  "c6702", "base"),
    ("jyuratodus",    "Jyuratodus",    "em108", 29, "c6703", "base"),
    ("anjanath",      "Anjanath",      "em100", 0,  "c6704", "base"),
    ("radobaan",      "Radobaan",      "em114", 35, "c6705", "base"),
    ("dodogama",      "Dodogama",      "em116", 37, "c6706", "base"),
    ("nergigante",    "Nergigante",    "em103", 25, "c6707", "base"),
    ("teostra",       "Teostra",       "em027", 18, "c6708", "base"),
    ("xeno_jiiva",    "Xeno'jiiva",    "em105", 26, "c6709", "base"),
    ("behemoth",      "Behemoth",      "em121", 15, "c6710", "base"),
    ("tobi_kadachi",  "Tobi-Kadachi",  "em109", 30, "c6711", "base"),
    ("diablos",       "Diablos",       "em007", 12, "c6712", "base"),
    ("paolumu",       "Paolumu",       "em110", 31, "c6713", "base"),
    ("bazelgeuse",    "Bazelgeuse",    "em118", 39, "c6714", "base"),
    ("vaal_hazak",    "Vaal Hazak",    "em115", 36, "c6715", "base"),
    ("deviljho",      "Deviljho",      "em043", 20, "c6701", "base"),
    ("leshen",        "Leshen",        "em127", 23, "c6716", "base"),
    ("fatalis",       "Fatalis",       "em013", 101, "c6717", "iceborne"),
    ("rajang",        "Rajang",        "em023", 91, "c6718", "iceborne"),
    ("barioth",       "Barioth",       "em042", 63, "c6719", "iceborne"),
]

# think-mode actions every monster drops: owner brief (grabs, mounting, turf wars, ecology, area changes, fleeing),
# map features Nightreign's arenas lack (walls, tunnels, double floors), searches (the hunter is always in sight)
SKIP_COMMON = (r"^(CATCH_|NEW_CATCH|GRAPPLE_|RIDE_|SNIFF|PEEP_|MARKING|PREDATOR_|EAT$|MEAT_EAT|CORPSE_|SLEEP$|DYING_SLEEP|"
               r"SUNBATH|DRINK|LIFE_SEARCH|LOST_SEARCH|HALF_LOST_SEARCH|JUMP_DOWN|JUMP_UP|JUMP_.*WALL|WALL_|GLIDE_WALL|DOUBLE_FLOOR|"
               r"GATE_BREAK|DASH_TUNNEL|DYING_|DAMAGE_FLOOR_FALL|REFRESH_FLY)")  # JUMP_ATTACK_2 is a real slam: only wall / ledge jumps
# engine-side actions the think tables do not issue but the import needs recorded: locomotion, turns, damage reactions,
# death, flight state changes
ENGINE = (r"^(IDLE|IDLE_TIRED|WALK|WALK_COMBAT|DASH|DASH_COMBAT|RUN|QUICK_TURN|NORMAL_TURN|BACK_TURN|SNAKE_TURN|TAKE_OFF|"
          r"LANDING|TIRED|DEAD|DIE|DAMAGE_(SMALL|LOW|MIDDLE|HIGH|AIR|FLY|DOWN|DROP_TO_GROUND|HEAD_BREAK|TAIL_BREAK|"
          r"PARTS_BREAK|STUN)|PARTS_BREAK|THREAT)")

FIELDS = ("key", "name", "em", "game_id", "dst", "dlc")
BY_EM = {r[2]: dict(zip(FIELDS, r)) for r in ROSTER}
BY_KEY = {r[0]: dict(zip(FIELDS, r)) for r in ROSTER}


def entry(em_or_key):
    e = BY_EM.get(em_or_key) or BY_KEY.get(em_or_key)
    if e is None:
        raise KeyError(f"{em_or_key}: not in tools/mhw/mhw_roster.py")
    return e


def action_table(em):
    """ActionDumps file stem holding this monster's action names. The game's own dump from the reference lab
    (<em>_lab.txt, tools/mhw/mhw_labnames.py) wins: Leviathon's file numbers are NOT the MonsterType for most monsters
    (2026-11-06: Jyuratodus type 29 matches em019, Anjanath matches none; Great Jagras 7 = em007, Deviljho 20 = em020).
    Rathalos / Deviljho keep the tables their reviewed builds use."""
    if em not in ("em002", "em043") and (LEV / "ActionDumps" / f"{em}_lab.txt").exists():
        return f"{em}_lab"
    if em in TABLE_OVERRIDE:
        return TABLE_OVERRIDE[em]
    return f"em{BY_EM[em]['game_id']:03d}" if em in BY_EM else "em001"


# Leviathon has no dump for MonsterType 0 (Anjanath): its subspecies Fulgur Anjanath (em100_01, type 68) shares the em100
# action classes (checked: the think tables' actions resolve to Anjanath's moves, see MHW_ROSTER_PREP.md)
TABLE_OVERRIDE = {"em100": "em068"}


# ------------------------------------------------------------------ spawn difficulty (docs/SPAWN_DIFFICULTY.md)
# Progression = the monster's first quest tier on the full MHW + Iceborne route, on the scale of the reviewed Rathalos
# (Low Rank 5 star = 5.0) and Deviljho (High Rank 7 star = 6.5) profiles: LR 1-5 star = 1.0-5.0, HR 6 / 7 / 8 / 9 star =
# 5.5 / 6.5 / 7.0 / 7.5, MR 1 / 2 / 3 / 4 / 5 / 6 star = 7.5 / 8.0 / 8.5 / 9.0 / 9.3 / 9.6. Quest tiers: poedb's quest
# list per monster (cached extracted/mhw/poedb/<key>.html, 2026-11-05). Challenge adjustment = editorial estimate of
# combat pressure (not measured Nightreign difficulty).
STAR = {"1": 1.0, "2": 2.0, "3": 3.0, "4": 4.0, "5": 5.0, "6": 5.5, "7": 6.5, "8": 7.0, "9": 7.5,
        "M1": 7.5, "M2": 8.0, "M3": 8.5, "M4": 9.0, "M5": 9.3, "M6": 9.6}
DIFFICULTY = {  # em: (first story / main quest tier, its quest, challenge adjustment, why)
    "em101": ("1", "Learning the Clutch / The Great Jagras Hunt (Ancient Forest)", 0.5,
              "the first large monster of the story; lunges, rolls and swallow-inflated body slams"),
    "em108": ("3", "Sinister Shadows in the Swamp (Wildspire Waste)", 0.0, "mud-spit and tail-swipe Low Rank piscine wyvern"),
    "em100": ("4", "The Encroaching Anjanath (Ancient Forest)", 0.5, "relentless bites, nose fire breath, enraged sail mode"),
    "em114": ("4", "Radobaan Roadblock (Rotten Vale)", 0.0, "rolling bone-armour charges, slow otherwise"),
    "em116": ("6", "Dodogama Drama (Elder's Recess)", -0.5, "early High Rank, mostly slow bites and blast-rock spits"),
    "em103": ("8", "The Eater of Elders (Ancient Forest)", 0.5, "very aggressive elder; spike dive bomb, little downtime"),
    "em027": ("8", "Teostra the Infernal (Elder's Recess)", 0.5, "fire aura, blast powder and the Supernova"),
    "em105": ("9", "Land of Convergence (Origin of the Elder Crossing)", 0.5, "the base game's final boss; beams, charged mode"),
    "em121": ("9", "A Visitor from Eorzea (Extreme) (Elder's Recess, event)", 1.0,
              "a four-player raid designed around roles: Ecliptic Meteor, Charybdis, comets"),
    "em109": ("3", "Flying Sparks: Tobi-Kadachi (Ancient Forest)", 0.0, "agile thunder fanged wyvern, charges its fur"),
    "em007": ("5", "Horned Tyrant Below the Sands (Wildspire Waste)", 0.5, "charges, burrow ambushes, high damage"),
    "em110": ("4", "Ballooning Problems (Coral Highlands)", -0.5, "slow floating wyvern with wind blasts"),
    "em118": ("7", "Bazelgeuse in the Field of Fire (Elder's Recess)", 0.5, "carpet bombing scales and diving slams"),
    "em115": ("8", "Hellish Fiend Vaal Hazak (Rotten Vale)", 0.0, "effluvium (max HP drain) and a long breath"),
    "em127": ("9", "Contract: Trouble in the Ancient Forest (Witcher 3 collab event)", -0.5,
              "an event monster with teleports and crow swarms, softer than the HR 9 star elders"),
    "em013": ("M6", "The Black Dragon (Castle Schrade)", 0.4, "Iceborne's final boss, the hardest fight of the game"),
    "em023": ("M6", "Reveal Thyself, Destroyer (Iceborne)", 0.0, "fast combos, grabs and the enraged beam"),
    "em042": ("M3", "Blizzard Blitz (Hoarfrost Reach)", 0.0, "early Master Rank flying wyvern; ice tusks and spins"),
}


def spawn_difficulty(em):
    """docs/SPAWN_DIFFICULTY.md profile for a roster monster (boss.json spawn_difficulty)."""
    tier, quest, adj, why = DIFFICULTY[em]
    e = BY_EM[em]
    prog = STAR[tier]
    rank = ("Master Rank " + tier[1:]) if tier.startswith("M") else (("Low" if int(tier) <= 5 else "High") + " Rank " + tier)
    from urllib.parse import quote
    return {"rating": round(min(10.0, prog + adj), 1), "role": "boss", "weight": 1, "confidence": "estimated",
            "source_progression": f"MHW{' Iceborne' if e['dlc'] == 'iceborne' else ''} {rank} star: {quest}",
            "basis": f"Progression: first quest tier on the full MHW + Iceborne route ({prog}). Combat pressure "
                     f"{adj:+.1f}: {why}. Editorial estimate, not measured Nightreign difficulty.",
            "progression_rating": prog, "challenge_adjustment": adj, "evidence_scope": "individual_or_encounter",
            "research_date": "2026-11-05",
            "source_urls": f"https://mhw.poedb.tw/eng/monster/{e['game_id']}/{quote(e['name'])}" + chr(10)
                           + f"https://monsterhunterworld.wiki.fextralife.com/{quote(e['name'].replace(' ', '+'))}"}
