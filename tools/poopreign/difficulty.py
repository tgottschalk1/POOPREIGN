"""Shared, build-time spawn ratings. Does not alter HP/damage or install assets."""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RATINGS = ROOT / "data/poopreign/difficulty_ratings.json"
POLICY = ROOT / "data/poopreign/spawn_policy.json"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def profile(definition, ratings):
    """An import may declare spawn_difficulty in boss.json; explicit data wins."""
    value = definition.get("spawn_difficulty", ratings.get(definition["id"]))
    if not value:
        raise ValueError("missing spawn difficulty: " + definition["id"])
    if value.get("integration_hold"):
        raise ValueError("spawn difficulty pending integration review: " + definition["id"] + ": " + value.get("integration_note", "explicit provisional/reference profile"))
    rating, weight = value.get("rating"), value.get("weight", 1)
    if isinstance(rating, bool) or not isinstance(rating, (int, float)) or not math.isfinite(rating) or not 1 <= rating <= 10:
        raise ValueError("spawn rating must be 1..10: " + definition["id"])
    if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not math.isfinite(weight) or weight <= 0:
        raise ValueError("spawn weight must be positive: " + definition["id"])
    if value.get("role") not in ("enemy", "boss") or not value.get("source_progression") or not value.get("basis"):
        raise ValueError("spawn rating needs role, source_progression and basis: " + definition["id"])
    return value


def annotate(entries, defs, ratings):
    """Rate the whole first-phase encounter, including later phases/companions."""
    accepted, excluded = [], []
    for entry in entries:
        roots = [a["id"] for s in entry["spawn"]["stages"] for a in s["actors"]]
        members = entry.get("members", roots)
        try:
            members = set(members)
            pending = list(members)
            while pending:
                d = defs[pending.pop()]
                children = [d.get("successor", {}).get("id"), *[c["id"] for c in d.get("companions", [])]]
                for child in children:
                    if child and child not in members:
                        members.add(child)
                        pending.append(child)
            profiles = {id_: profile(defs[id_], ratings) for id_ in sorted(members)}
            root_profiles = [profiles[id_] for id_ in roots]
        except (ValueError, KeyError) as error:
            excluded.append(dict(encounter=entry["id"], reason=str(error)))
            continue
        # Only an explicit root role override changes separation. A reserved TUNG
        # successor is a dependency, never another independent boss lottery vote.
        boss = any(p["role"] == "boss" for p in root_profiles)
        rating = max(p["rating"] for p in profiles.values())
        root_count = max(sum(a.get("count", 1) for a in s["actors"]) for s in entry["spawn"]["stages"])
        rating = round(min(10, rating + .35 * math.log2(max(1, root_count))), 2)
        pools = ["boss", "field_boss", "poi", "night1", "night2"] if boss else ["enemy", "poi", "roaming"]
        if entry.get("night_only"):
            pools = ["boss", *[p for p in entry["pools"] if p in ("night1", "night2")]]
        accepted.append({**entry, "members": sorted(members), "difficulty": rating, "weight": max(p.get("weight", 1) for p in root_profiles),
                         "pools": pools, "health_bar": (entry.get("health_bar") or entry["name"]) if boss else "",
                         "rating_basis": "; ".join(dict.fromkeys(p["basis"] for p in profiles.values())),
                         "rating_confidence": sorted({p.get("confidence", "estimated") for p in profiles.values()}),
                         "special": next((p["special"] for p in root_profiles if p.get("special")), "")})
    return accepted, excluded


class SpawnPolicy:
    def __init__(self, root=ROOT):
        self.data = read(root / "data/poopreign/spawn_policy.json")
        self.ratings = read(root / "data/poopreign/difficulty_ratings.json")["entries"]
        self.map_context = read(root / "data/poopreign/map_m60.json")
        aliases = root / "tools/smithbox/Assets/Aliases/NR/MapNames.json"
        self.map_names = {r["ID"]: r["Name"] for r in read(aliases)} if aliases.exists() else {}

    def band(self, location):
        return self.data["locations"][location]

    def location(self, map_name, parts, boss=False, night=0, wave=0):
        if night:
            return f"night{night}"
        if wave:
            return f"night{wave}_wave"
        # Overrides are exact: safe place to record an owner-corrected site or
        # an explicit elite boss without guessing from base HP alone.
        overrides = self.data.get("slot_overrides", {})
        for p in parts:
            for suffix in (p["Name"], str(p["EntityData"]["EntityID"])):
                if map_name + "/" + suffix in overrides:
                    return overrides[map_name + "/" + suffix]
        if map_name in self.data.get("map_overrides", {}):
            site = self.data["map_overrides"][map_name]
        else:
            area, block, _, variant = map(int, map_name[1:].split("_"))
            piece = str(area * 100 + block)
            site = self.data["piece_tiers"].get(piece)
            if area == 60:
                site = self.overworld_location(map_name, parts, variant)
            if site is None:
                label = self.map_names.get(map_name, "").lower()
                site = next((rule["location"] for rule in self.data["name_rules"]
                             if any(word in label for word in rule["contains"])), "open_field")
        if not boss:
            return site
        # Strong POIs carry harder leaders too. A plain field boss is medium;
        # explicit elite models and evergaols are a separate stronger band.
        if site in ("central_castle", "shifting_earth"):
            return "hard_area_boss"
        if site == "ruins_swamp":
            return "elite_field_boss"
        elite = self.data["elite_boss_models"]
        if site == "evergaol" or any(p["ModelName"] in elite for p in parts):
            return "elite_field_boss"
        if site == "starter_camp_church":
            return "starter_site_boss"
        if site == "mausoleum_small_castle":
            return "small_castle_boss"
        return "field_boss"

    def overworld_location(self, map_name, parts, variant):
        # Do not mark the entire expedition hard just because a Shifting Earth
        # variant is active. These grid bounds describe the affected geography.
        # They are editable planning estimates, explicitly pending map review.
        ids = [p["EntityData"]["EntityID"] for p in parts if 1000000000 <= p["EntityData"]["EntityID"] < 2000000000]
        if ids:
            grid = ((ids[0] - 1000000000) // 1000000, ids[0] % 1000000 // 10000)
        else:
            grid = tuple(map(int, map_name[1:].split("_")[1:3]))
        variant_family = variant // 10
        for zone in self.data["shifting_earth_zones"]:
            if variant_family == zone["variant_family"] and zone["grid_x"][0] <= grid[0] <= zone["grid_x"][1] and zone["grid_z"][0] <= grid[1] <= zone["grid_z"][1]:
                return "shifting_earth"
        # Main castle is authored into the world tile, unlike small castle pieces.
        for zone in self.data["central_castle_zones"]:
            if list(grid) != zone["grid"]:
                continue
            for p in parts:
                x, z = p["Position"]["X"], p["Position"]["Z"]
                if zone["x"][0] <= x <= zone["x"][1] and zone["z"][0] <= z <= zone["z"][1]:
                    return "central_castle"
        return "open_field"

    def draw(self, entries, location, rng):
        band = self.band(location)
        poi_groups = sorted((e for e in entries if e.get("authored_custom") and e.get("owner_any_poi")
                       and e.get("placement") == "poi"), key=lambda e: e["id"])
        rare = poi_groups if location in ("field_boss", "starter_site_boss", "small_castle_boss", "elite_field_boss", "hard_area_boss") else []
        if rare:
            chances = [e["rare_probability"] for e in rare]
            if any(not isinstance(p,(int,float)) or isinstance(p,bool) or not 0<p<=.05 for p in chances) or sum(chances)>.1:
                raise ValueError("Rare authored POI probabilities must be explicit, bounded chances")
            roll = rng.random()
            for e, chance in zip(rare, chances):
                if roll < chance:
                    return e, chance
                roll -= chance
        eligible = sorted((e for e in entries if e not in poi_groups and band["min"] <= e["difficulty"] <= band["max"]), key=lambda e: e["id"])
        if not eligible:
            raise ValueError(f"No compatible rated encounter in {location} ({band['min']}..{band['max']}); add a rating/site override; band was not widened")
        weights = [e.get("weight", 1) * math.exp(-abs(e["difficulty"] - band["target"]) / self.data["spread"]) for e in eligible]
        roll = rng.random() * sum(weights)
        for entry, weight in zip(eligible, weights):
            roll -= weight
            if roll < 0:
                return entry, weight
        return eligible[-1], weights[-1]
