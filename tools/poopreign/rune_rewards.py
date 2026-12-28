"""Rating-based death rewards, calibrated from unmodified Nightreign NPC data."""
from collections import defaultdict
import math
from statistics import median

import difficulty
import universal_pools

POLICY = difficulty.ROOT / "data/poopreign/rune_rewards.json"


def chains(members, definitions, ratings):
    """Independent combatants earn independently; successor bodies share one kill.

    A successor's companions can have the same `after` value as that successor.
    Match the actual successor identity as well, so they do not become phases.
    Optional controller helpers never receive a reward or a share of another kill.
    """
    phase_parent = {}
    for index, member in enumerate(members):
        parent = member.get("after")
        if parent is not None and definitions[members[parent]["registry"]].get("successor", {}).get("id") == member["registry"]:
            phase_parent[index] = parent
    groups = defaultdict(list)
    for index, member in enumerate(members):
        if not member["required"]:
            continue
        root = index
        seen = set()
        while root in phase_parent:
            if root in seen:
                raise ValueError("Cyclic rune reward phase chain")
            seen.add(root)
            root = phase_parent[root]
        groups[root].append(index)
    result = []
    for indices in groups.values():
        profiles = [difficulty.profile(definitions[members[i]["registry"]], ratings) for i in indices]
        terminals = [i for i in indices if not any(phase_parent.get(child) == i for child in indices)]
        if len(terminals) != 1:
            raise ValueError("Rune reward requires one terminal body per phase chain")
        result.append(dict(indices=indices, terminal=terminals[0],
                           registry=members[indices[0]]["registry"],
                           role="boss" if any(p["role"] == "boss" for p in profiles) else "enemy",
                           rating=max(p["rating"] for p in profiles)))
    return result


class RuneRewards:
    def __init__(self, rates, ratings, receipt=None):
        if set(rates) != {"enemy", "boss"} or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0
                for v in rates.values()):
            raise ValueError("Rune rewards need positive enemy and boss calibration rates")
        self.rates = rates
        self.ratings = ratings
        self.receipt = receipt or dict(schema=1, method="native_median_runes_per_rating", runes_per_rating=rates)

    @classmethod
    def calibrate(cls, definitions, controllers, npcs, ratings, expand, policy):
        if policy.get("schema") != 1 or policy.get("method") != "native_median_runes_per_rating":
            raise ValueError("Unknown rune reward policy")
        # Complete native encounters establish which bodies are actual combatants.
        # Bare Nightlord/support references and inaccessible phases are excluded.
        native_defs = {k: d for k, d in definitions.items() if d.get("native_assets")}
        entries, _ = universal_pools.build_pools(native_defs, controllers)
        observations = defaultdict(dict)
        for entry in entries:
            members = expand(entry)
            for chain in chains(members, definitions, ratings):
                source_npcs = [definitions[members[i]["registry"]]["spawn"]["npc_param"] for i in chain["indices"]]
                reward = sum(max(0, int(npcs.get(npc, {}).get("getSoul", 0))) for npc in source_npcs)
                if reward <= 0:
                    continue  # Zero-rune helpers/scripts are not economic anchors.
                models = tuple(definitions[members[i]["registry"]]["spawn"]["model"] for i in chain["indices"])
                key = chain["role"], models
                signature = tuple(source_npcs), chain["rating"]
                observations[key].setdefault(signature, dict(registry=chain["registry"],
                    name=definitions[chain["registry"]].get("display_name", chain["registry"]),
                    npc_params=source_npcs, rating=chain["rating"], native_base_runes=reward))
        samples = []
        for (role, models), values in sorted(observations.items()):
            values = sorted(values.values(), key=lambda v: (v["npc_params"], v["rating"], v["registry"]))
            samples.append(dict(role=role, models=list(models),
                runes_per_rating=median(v["native_base_runes"] / v["rating"] for v in values), observations=values))
        rates = {}
        for role in ("enemy", "boss"):
            values = [s["runes_per_rating"] for s in samples if s["role"] == role]
            if not values:
                raise ValueError("No positive native rune references for " + role)
            multiplier = policy.get("role_multipliers", {}).get(role)
            if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or not math.isfinite(multiplier) or multiplier <= 0:
                raise ValueError("Invalid rune reward multiplier for " + role)
            rates[role] = median(values) * multiplier
        receipt = dict(schema=1, method=policy["method"], runes_per_rating=rates,
                       role_multipliers=policy["role_multipliers"], native_reference_samples=samples,
                       formula="max(1, floor(rating * runes_per_rating[role] + 0.5))",
                       phase_policy="one payment on each required combatant's terminal phase; optional helpers zero")
        return cls(rates, ratings, receipt)

    def allocate(self, members, definitions):
        allocations = [0] * len(members)
        rewards = []
        for chain in chains(members, definitions, self.ratings):
            amount = max(1, math.floor(chain["rating"] * self.rates[chain["role"]] + .5))
            if amount > 2147483647:
                raise ValueError("Rune reward exceeds NpcParam getSoul range")
            allocations[chain["terminal"]] = amount
            rewards.append({**chain, "base_runes": amount})
        return allocations, rewards
