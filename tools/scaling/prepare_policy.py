"""Initialize the December 2026 HP policy; fill only missing progression fields."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/poopreign")]
import universal_pools


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def main():
    config = universal_pools.read(ROOT / "data/scaling.json")
    previous = universal_pools.read(ROOT / "data/scaling_runtime.json")
    policy = config.setdefault("hp_formula", dict(
        enabled=True, version="2026-12-08", match_clamp=[.6, 1.6],
        progression_base=.8, progression_slope=.5,
        old_hp={k: r["target_hp"] for k, r in previous["matchups"].items()},
        excluded_prefixes=["mhw.", "hd2.", "hk.", "tung."],
        excluded_ids=["granny.granny", "encounter.tung_guest", "minecraft.impact",
                      "minecraft.impact_ror2", "minecraft.end_crystal"],
        explicit_anchors=["ds3.ringed_knight_sword", "ds3.ringed_knight_spear", "ds3.ringed_knight_greatswords"],
        tier_overrides={**dict.fromkeys(["ds1.gwyn", "ds1.manus", "ds1.kalameet", "ds1.artorias",
            "ds3.soul_of_cinder", "ds3.midir", "ds3.slave_knight_gael", "sekiro.owl_father",
            "sekiro.isshin_sword_saint"], "legendary"),
            "ds1.iron_golem": "major", "ds1.bell_gargoyles": "major",
            "ds1.engorged_zombie": "elite", "ds1.black_knight_sword": "elite",
            "ds1.taurus_demon": "elite", "ds1.skeleton_beast": "miniboss",
            "ds3.crystal_lizard": "miniboss",
            **dict.fromkeys(["ds3.ringed_knight_sword", "ds3.ringed_knight_spear", "ds3.ringed_knight_greatswords"], "miniboss")},
        excluded_native_rows=[41000040, 41001040, 41002040],
        native_legendary_pools=[[49000010], [75000020], [75100020], [75200020], [75400020],
            [75600020], [75800010, 75802010], [76000010], [76100020, 76100010], [76200110] * 7],
        progression_aliases={"encounter.headless_sword_ape": "sekiro.headless_ape",
            "encounter.brown_ape": "sekiro.brown_ape", "encounter.god_devouring_serpent": "er.rykard.serpent",
            "encounter.margit": "er.morgott"}))
    config["basis"] = "Owner 2026-12-08: role-tier HP budget, visual/moveset anchor and source progression; damage calibration and native runtime context retained. See docs/SCALING_FORMULA.md."
    write(ROOT / "data/scaling.json", config)
    path = ROOT / "data/poopreign/difficulty_ratings.json"
    ratings = universal_pools.read(path)
    defs = universal_pools.definitions()
    # Route positions are editorial estimates on the established 1..10 scale.
    # Source pages establish areas, not the numerical interpolation.
    gaps = {
        "ds1.gravelord_nito": (8.5, "Tomb of the Giants / Lord Soul route", "tomb-of-the-giants"),
        "ds1.kalameet": (10, "Royal Wood / late optional DLC dragon", "areas"),
        "ds1.pinwheel": (5, "The Catacombs / typical pre-Lordvessel detour", "areas"),
        "ds1.quelaag": (4.5, "Blighttown / second Bell of Awakening", "areas"),
        "ds1.sanctuary_guardian": (9, "Oolacile Sanctuary / DLC entry after Lordvessel", "areas"),
        "ds1.four_kings": (8.5, "New Londo Ruins / Lord Soul route", "the-four-kings"),
        "ds1.gwyndolin": (6.5, "Anor Londo / optional Darkmoon Tomb", "areas"),
        "ds1.seath": (8.5, "Duke's Archives / Crystal Cave Lord Soul route", "areas"),
        "ds1.bonewheel_skeleton": (5, "Catacombs / Painted World", "areas"),
        "ds1.skeleton_beast": (8.5, "Tomb of the Giants / late Lord Soul route", "skeleton-beast"),
        "ds1.mushroom_parent": (4, "Darkroot Garden / Basin detour", "areas"),
        "ds1.mushroom_child": (4, "Darkroot Garden / Basin detour", "areas"),
        "ds1.armoredtusk": (3, "Undead Parish / early armored boar", "areas"),
        "ds1.serpentsoldier": (5.5, "Sen's Fortress / after both bells", "areas"),
        "ds1.serpentmage": (5.5, "Sen's Fortress / after both bells", "areas"),
        "ds1.humanityphantom": (10, "Chasm of the Abyss / late DLC", "areas"),
        "ds1.hydra": (4, "Darkroot Basin / optional early-midgame detour", "areas"),
        "ds1.giantskeleton": (7, "Catacombs / Tomb of the Giants", "giant-skeleton"),
        "ds3.stray_demon": (4.5, "Farron Keep / optional bridge detour", "https://darksouls3.wikidot.com/bosses:stray-demon"),
    }
    for id_, (rating, area, page) in gaps.items():
        entry = ratings["entries"].setdefault(id_, dict(defs[id_].get("spawn_difficulty", {})))
        if "progression_rating" in entry:
            continue
        entry.setdefault("rating", rating)
        entry.setdefault("weight", 1)
        entry.setdefault("role", "boss" if defs[id_].get("kind") in ("boss", "miniboss") else "enemy")
        entry.setdefault("basis", "Source-area route estimate for HP scaling; no combat-pressure adjustment.")
        entry.update(progression_rating=rating, source_progression=area,
            source_urls=page if page.startswith("https:") else "https://darksouls.wikidot.com/" + page,
            confidence="estimated", evidence_scope="area_context", research_date="2026-12-08",
            research_note="Codex: numeric route interpolation is a design estimate; area/access order is the cited evidence. Existing combat rating and holds preserved.")
    write(path, ratings)


if __name__ == "__main__":
    main()
