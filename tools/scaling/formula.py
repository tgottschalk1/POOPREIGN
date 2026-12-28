"""Build-time role/progression HP budgets; native expedition context stays native."""
from collections import defaultdict
import math
from statistics import median, quantiles

from scaling import matches

TIERS = ("enemy", "elite", "miniboss", "major", "legendary")
POISE_FIELDS = ("superArmorDurability", "superArmorRecoverCorrection", "toughness",
                "toughnessRecoverCorrection", "superArmorBrakeKnockbackDist")


def bands(definitions, npcs, effects, roles, policy):
    """One observation per model/role, rather than per placement or stat variant."""
    samples = defaultdict(lambda: defaultdict(list))
    named = {int(n) // 10000 for role in ("field_boss", "night_boss", "nightlord")
             for n in roles[role]}
    for id_, d in definitions.items():
        if not id_.startswith("native.c") or d.get("kind") == "support":
            continue
        npc = d["spawn"]["npc_param"]
        f = npcs[npc]
        correction = f.get("spEffectID3", -1)
        model = int(d["spawn"]["model"][1:])
        if d.get("kind") == "enemy" and 7700 <= correction < 7730:
            tier = "enemy"
        elif model not in named and 7730 <= correction < 7750:
            tier = "elite"
        else:
            continue
        samples[tier][model].append(npc)
    for role, tier in (("field_boss", "miniboss"), ("night_boss", "major")):
        for raw, name in roles[role].items():
            npc = int(raw)
            if npc in policy["excluded_native_rows"] or any(s in name for s in
                    ("Prelude", " Add)", "Horse", "Steed", "Sprout")):
                continue
            samples[tier][npc // 10000].append(npc)
    result = {}
    for tier in TIERS:
        observations = []
        if tier == "legendary":
            groups = policy["native_legendary_pools"]
        else:
            # Select the real row nearest the model median; retain its poise donor.
            groups = [[min(ids, key=lambda n: (abs(matches.effective_hp(npcs[n], effects) -
                median(matches.effective_hp(npcs[i], effects) for i in ids)), n))]
                for _, ids in sorted(samples[tier].items())]
        for ids in groups:
            hp = sum(matches.effective_hp(npcs[n], effects) for n in ids)
            if hp <= 0:
                raise ValueError("Nonpositive native tier sample")
            observations.append(dict(npcs=ids, hp=hp, donor=ids[0]))
        values = [o["hp"] for o in observations]
        q1, _, q3 = quantiles(values, n=4, method="inclusive")
        result[tier] = dict(median=median(values), p25=q1, p75=q3,
                            count=len(values), samples=observations)
    return result


def progression(id_, definitions, ratings, policy):
    alias = policy.get("progression_aliases", {}).get(id_, id_)
    r = ratings.get(alias, {})
    value = r.get("progression_rating")
    if value is None:
        # Inline spawn difficulty is a route estimate, never silently use its
        # combat-pressure-adjusted rating as measured progression.
        return None, dict(status="unresolved", source=id_, area=r.get("source_progression", ""))
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 1 <= value <= 10:
        raise ValueError("Invalid source progression: " + id_)
    return (value - 1) / 9, dict(status=r.get("confidence", "estimated"), source=alias,
        area=r["source_progression"], urls=r.get("source_urls", ""), rating=value)


def tier_for(id_, d, reference, npcs, choices, policy, p):
    if id_ in policy["tier_overrides"]:
        return policy["tier_overrides"][id_], "explicit scaling classification"
    roles = {role for c in choices.values() if id_ in c["source_registry_ids"] for role in c["roles"]}
    if "nightlord" in roles or (d.get("kind") == "boss" and p is not None and p >= .95):
        return "legendary", "final/late-DLC source boss or selected Nightlord"
    if roles.intersection(("night1", "night2", "nightboss")):
        return "major", "resolved owner night role"
    if roles.intersection(("field_boss", "poi_boss")) or d.get("kind") in ("boss", "miniboss"):
        return "miniboss", "resolved field/POI role or source boss/miniboss floor"
    if npcs[reference["npc"]].get("spEffectID3", 0) >= 7730:
        return "elite", "heavy/elite vanilla match"
    return "enemy", "ordinary source actor"


def budget(match_hp, tier_median, p, policy, explicit=False):
    clamped = max(policy["match_clamp"][0] * tier_median,
                  min(policy["match_clamp"][1] * tier_median, match_hp))
    # Log-space blend: the similar-enemy match leads, the role tier pulls outliers in.
    w = policy.get("match_weight", .5)
    anchor = match_hp if explicit else math.exp(w * math.log(clamped) + (1 - w) * math.log(tier_median))
    return anchor * (policy["progression_base"] + policy["progression_slope"] * p), anchor


def apply(references, phases, definitions, npcs, effects, ratings, choices, native_roles, policy):
    distribution = bands(definitions, npcs, effects, native_roles, policy)
    result = {}
    phase_roots = {k: v["fight"] for k, v in phases.items()}
    for id_, reference in references.items():
        root = phase_roots.get(id_, id_)
        d = definitions.get(root, {})
        old = policy["old_hp"].get(id_)
        meta = dict(old_hp=old)
        result[id_] = meta
        if id_.startswith(tuple(policy["excluded_prefixes"])) or id_ in policy["excluded_ids"]:
            meta.update(policy="preserved exception", tier="exception", p=None)
            continue
        p, evidence = progression(root, definitions, ratings, policy)
        tier, basis = tier_for(root, d, references.get(root, reference), npcs, choices, policy, p)
        meta.update(tier=tier, tier_basis=basis, p=p, progression=evidence)
        if p is None:
            meta["policy"] = "withheld: source identity/progression unresolved"
            continue
        ref = references.get(root, reference)
        match_hp = matches.effective_hp(npcs[ref["npc"]], effects)
        # A phase match supplies a whole-fight visual anchor, not one body.
        if root in phases:
            match_hp = phases[root]["fight_hp"]
        target, anchor = budget(match_hp, distribution[tier]["median"], p, policy,
                                root in policy["explicit_anchors"])
        donor = min(distribution[tier]["samples"], key=lambda o: (abs(math.log(o["hp"] / anchor)), o["donor"]))["donor"]
        if root in policy["explicit_anchors"]:
            donor = ref["npc"]
        meta.update(policy="tier/progression", anchor=anchor, fight_hp=target, hp=target,
                    poise_donor=donor, poise={k: npcs[donor][k] for k in POISE_FIELDS if k in npcs[donor]})
    # Preserve the existing per-bar/fraction contract while replacing the budget.
    for id_, phase in phases.items():
        meta = result[id_]
        if "hp" in meta:
            meta["hp"] = meta["fight_hp"] * phase["hp"] / phase["fight_hp"]
    return result, distribution


def follow_parents(targets, policy):
    """Clones, adds and riders keep their source HP relation to the fight they belong to:
    old HP x the parent's new/old ratio (Crystal Sage illusions stay one-hit, Lothric stays
    weaker than Lorian). Runs after allocate(), so the parent's per-bar HP is final."""
    for id_, parent in policy.get("follow_parent", {}).items():
        meta, p = targets.get(id_), targets.get(parent, {})
        if meta is None or not meta.get("old_hp") or "hp" not in p or not p.get("old_hp"):
            continue
        ratio = p["hp"] / p["old_hp"]
        for k in ("anchor", "fight_hp", "poise_donor", "poise", "composition", "split_basis"):
            meta.pop(k, None)
        meta.update(policy="follows parent fight", parent=parent, parent_ratio=ratio,
                    hp=meta["old_hp"] * ratio)


def allocate(targets, phases, fights, definitions, source_npcs, source_effects):
    """Source-authored relative bar sizes; carried pools spend only their fought fraction."""
    for root in fights["fights"]:
        if "hp" not in targets.get(root, {}):
            continue
        members = {k: v for k, v in phases.items() if v["fight"] == root}
        # A prospective import without authored stats retains the existing
        # explicit reference-bar split until source rows become available.
        if any(definitions.get(k, {}).get("spawn", {}).get("npc_param") not in source_npcs for k in members):
            for k in members:
                targets[k]["split_basis"] = "prospective: existing native reference bar ratios"
            continue
        weights = {k: definitions[k].get("pipeline", {}).get("hp") or
                   matches.effective_hp(source_npcs[definitions[k]["spawn"]["npc_param"]], source_effects)
                   for k in members}
        # Carried bodies must have one max HP, even when authored templates differ.
        member, pool_hp = root, weights[root]
        while member in members:
            weights[member] = pool_hp
            successor = definitions[member].get("successor", {})
            member = successor.get("id")
            if member in members and not successor.get("carry_hp"):
                pool_hp = weights[member]
        total = sum(weights[k] * v["fraction"] for k, v in members.items())
        for k in members:
            targets[k].update(hp=targets[root]["fight_hp"] * weights[k] / total,
                              split_basis="converted source HP ratios (pipeline.hp where present); carried pool counted once")
    for root, composition in fights.get("compositions", {}).items():
        if "hp" not in targets.get(root, {}):
            continue
        members = composition["members"]
        available = {k: weight for k, weight in members.items()
                     if definitions.get(k, {}).get("spawn", {}).get("npc_param") in source_npcs}
        if not available:
            continue
        budget_hp = targets[root]["fight_hp"]
        # Missing source bodies cannot consume HP from the only playable body.
        # Keep the full available fight budget and expose incomplete composition.
        for k, weight in available.items():
            if "hp" not in targets.get(k, {}):
                raise ValueError("Composition member has no scaling progression: " + k)
            targets[k].update(hp=budget_hp * weight / sum(available.values()), fight_hp=budget_hp,
                              composition=root, split_basis=composition["basis"],
                              missing_members=sorted(set(members) - set(available)))
