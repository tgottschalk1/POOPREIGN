"""Owner-authored POI leader variants; source definitions and nights stay intact."""
from copy import deepcopy
import math

import universal_pools

ROOT = universal_pools.ROOT
POLICY = ROOT / "data/poopreign/poi_leaders.json"


def policy():
    value = universal_pools.read(POLICY)
    if value.get("schema") != 1:
        raise ValueError("Unknown owner POI leader policy")
    for group, recipe in value["groups"].items():
        for actor in recipe["actors"]:
            if isinstance(actor["count"], bool) or not isinstance(actor["count"], int) or not 1 <= actor["count"] <= 128:
                raise ValueError("Explicit bounded leader count required: " + group)
            hp = actor.get("hp_multiplier", 1)
            if isinstance(hp, bool) or not isinstance(hp, (int, float)) or not math.isfinite(hp) or not 1 <= hp <= 3:
                raise ValueError("Invalid POI-only leader HP multiplier: " + group)
    return value


def apply_specs(groups):
    config = policy()
    result = []
    expanded=[]
    for group in deepcopy(groups):
        if group["id"]=="poi_group.fiery_demons":
            ror=deepcopy(group)
            group.update(game="Dark Souls 1",area="Demon Ruins",enemy_ids=["ds1.taurus_demon"],allowed_games=["Dark Souls 1"],matching_basis="source game and area")
            ror.update(id="poi_group.ror2_fire",game="Risk of Rain 2",area="Petrichor fire creatures",
                       enemy_ids=["ror2.lemurian","ror2.imp","ror2.wisp","ror2.greaterwisp"],boss_review_ids=[],
                       allowed_games=["Risk of Rain 2"],matching_basis="source game fire theme",notes="Elder Lemurian leads the separate RoR2 fire group.")
            expanded.append(ror)
        if group["id"]=="poi_group.forest_guardians":
            group["boss_review_ids"]=[k for k in group["boss_review_ids"] if k!="ds1.sif"]
            group["notes"]="Ancient forest guards support The Elder. Owner removed the Sif association; source identities and holds remain unchanged."
        expanded.append(group)
    for group in expanded:
        if group["id"] in config["removed_groups"]:
            continue
        recipe = config["groups"].get(group["id"])
        if recipe:
            group["enemy_ids"] = [x for x in group["enemy_ids"] if x not in recipe.get("remove_guard_ids", [])]
            group["leader_recipe_id"] = recipe["id"]
            group["leader_scope"] = recipe.get("scope", "poi")
            group["notes"] = recipe["owner_notes"] + " " + recipe.get("notes", recipe.get("scope_confirmation", ""))
        result.append(group)
    return result


def describe(recipe, definitions):
    blockers = []
    dependencies = set()
    import boss_review
    for actor in recipe["actors"]:
        for id_ in boss_review.closure(actor["id"], definitions):
            d = definitions.get(id_, {})
            if d.get("status") not in boss_review.AVAILABLE:
                blockers.append(id_ + ": " + d.get("status", "MISSING"))
            dependencies.add(id_)
        if not definitions.get(actor["id"], {}).get("spawnable"):
            blockers.append("Not independently spawnable: " + actor["id"])
    return dict(id=recipe["id"], name=recipe["name"], game=recipe["game"],
                status="OWNER_AUTHORED_RECIPE", roster_available=not blockers, blockers=blockers,
                dependencies=sorted(dependencies), owner_notes=recipe["owner_notes"],
                construction_requirements=[], actors=deepcopy(recipe["actors"]))


def entries(candidates, definitions, config=None):
    config = config or policy()
    available = {e.get("canonical_registry"): e for e in candidates if e.get("canonical_registry")}
    authored = {e.get("authored_source"): e for e in candidates if e.get("authored_source")}
    result = []
    for group, recipe in {**config["groups"],**config.get("castle_leaders",{})}.items():
        if any(a["id"] not in available for a in recipe["actors"]):
            continue  # Existing controller/asset/source eligibility stays authoritative.
        stages = []
        if recipe.get("source_authored"):
            original = authored.get(recipe["source_authored"])
            if not original:
                continue
            expected = [(a["id"], a["count"]) for a in recipe["actors"]]
            from collections import Counter
            actual = Counter()
            for stage in original["spawn"]["stages"]:
                for actor in stage["actors"]:
                    actual[actor["id"]] += actor["count"]
            if dict(actual) != dict(expected):
                raise ValueError("Source goblin POI recipe changed; do not silently change its count")
            stages = deepcopy(original["spawn"]["stages"])
        else:
            actors = []
            for source in recipe["actors"]:
                for _ in range(source["count"]):
                    index = len(actors)
                    radius, angle = 3.5*math.sqrt(index), index*2.39996323
                    actors.append(dict(source, count=1, offset=[radius*math.cos(angle), radius*math.sin(angle)]))
            stages = [dict(phase="main", trigger="start", actors=actors)]
        rating = max(available[a["id"]]["difficulty"] for a in recipe["actors"])
        rating = round(min(10, rating + .35*math.log2(sum(a["count"] for a in recipe["actors"]))), 2)
        if recipe.get("source_authored"):
            rating = original["difficulty"]
        castle = recipe.get("scope") == "castle_only"
        result.append(dict(id=recipe["id"], name=recipe["name"], enabled=True, status="IMPLEMENTED",
                           difficulty=rating, weight=1, health_bar=recipe["name"],
                           pools=["boss", "field_boss" if castle else "poi_boss"],
                           reviewed_roles=["field_boss" if castle else "poi_boss"],
                           spawn=dict(stages=stages), authored_custom=True, active_actor_budget=128,
                           owner_theme_group=group, poi_leader_recipe=recipe["id"],
                           castle_only_field_boss=castle, placement="castle" if castle else "poi",
                           castle_theme=recipe.get("castle_theme"),
                           rating_basis="owner-authored POI composition; source ratings retained",
                           members=sorted({a["id"] for a in recipe["actors"]})))
    return result
