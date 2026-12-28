"""Vanilla combat references, derived from the owner's extracted regulation."""
from collections import defaultdict
import math
from statistics import median


CHANNELS = ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark")
ATTACK_RATES = ("physicsAttackPowerRate", "magicAttackPowerRate", "fireAttackPowerRate",
                "thunderAttackPowerRate", "darkAttackPowerRate", "staminaAttackRate")
STAT_RATES = ("maxHpRate", *ATTACK_RATES)
COMBAT_TABLES = ("BehaviorParam", "AtkParam_Npc", "Bullet", "SpEffectParam")


def load_matches(path, definitions, names):
    models = {}
    for id_, definition in definitions.items():
        if not id_.startswith("native.c"):
            continue
        _, model, role = id_.split(".")
        models[f"{model}.{role}"] = definition
        if model not in models or role == "enemy":
            models[model] = definition
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        model, reason, ids = (part.strip() for part in line.split("|"))
        anchor = models[model]
        for id_ in ids.split():
            if id_ in result:
                raise ValueError(f"Duplicate vanilla matchup for {id_}")
            result[id_] = dict(reference=model, reference_name=names.get(model.split(".")[0], anchor["display_name"]),
                               npc=anchor["spawn"]["npc_param"], traits=reason)
    missing = sorted(k for k, d in definitions.items() if d.get("origin") == "import" and k not in result)
    if missing:
        raise ValueError("Imported identities need a vanilla matchup: " + ", ".join(missing))
    return result


def effect_rates(npc, effects, *, exclude=(), reference=False):
    ids = {npc.get(f"spEffectID{i}", -1) for i in range(32)} - set(exclude)
    # Vanilla's stage/party/depth modifiers remain runtime-owned. The native
    # static correction is the NPC's declared role effect, normally in slot 3.
    if reference:
        ids = {i for i in ids if i == npc.get("spEffectID3") or not 7100 <= i < 7900}
    active = [effects[i] for i in sorted(ids) if i in effects and not effects[i].get("bGameClearBonus")
              and effects[i].get("effectEndurance", -1) < 0 and not 19300 <= i < 19600]
    return {k: math.prod(f.get(k, 1) for f in active) for k in STAT_RATES}


def effective_hp(npc, effects):
    return npc["hp"] * effect_rates(npc, effects, reference=True)["maxHpRate"]


def combat_tables(base, authored_rows):
    """Resolve copies in append order, as regulation does, and retain native tables separately."""
    combined = {name: dict(table) for name, table in base.items()}
    for row in authored_rows:
        table = combined.get(row["param"])
        if table is not None:
            parent = row.get("copy_from", row["id"])
            table[row["id"]] = {**table.get(parent, {}), **row.get("set", {})}
    return combined


class Attacks:
    def __init__(self, tables):
        self.variations = defaultdict(dict)
        for behavior in tables["BehaviorParam"].values():
            if behavior.get("refType") in (0, 1):
                self.variations[behavior["variationId"]][behavior["behaviorJudgeId"]] = behavior
        self.attacks = tables["AtkParam_Npc"]
        self.bullets = tables["Bullet"]

    def ids(self, variation, judges=None):
        attacks, bullets = set(), set()
        for judge, behavior in self.variations.get(variation, {}).items():
            if judges is not None and judge not in judges:
                continue
            (bullets if behavior["refType"] else attacks).add(behavior["refId"])
        seen = set()
        while bullets:
            id_ = bullets.pop()
            if id_ in seen or id_ not in self.bullets:
                continue
            seen.add(id_)
            bullet = self.bullets[id_]
            attacks.add(bullet.get("atkId_Bullet", -1))
            bullets.update(bullet.get(k, -1) for k in ("HitBulletID", "intervalCreateBulletId"))
        return attacks

    def strength(self, ids, rates=None):
        rates = rates or dict.fromkeys(ATTACK_RATES, 1)
        values = []
        for id_ in sorted(ids):
            row = self.attacks.get(id_, {})
            value = sum(row.get(k, 0) * rates[r] for k, r in zip(CHANNELS, ATTACK_RATES))
            if value > 0:
                values.append(value)
        return (median(values), len(values)) if values else (None, 0)


def phase_targets(fights, matches, definitions, native_npcs, effects):
    """Allocate an entire reference fight to the imported health pools.

    A carried phase has the same max HP as its predecessor. Fresh bars spend
    only the fraction reached before their scripted handoff.
    """
    targets = {}
    for root, fight in fights["fights"].items():
        profile = fights["profiles"][fight["profile"]]
        if fight["phases"] != profile["phases"]:
            raise ValueError(f"Phase count mismatch for {root}")
        native_bars = [effective_hp(native_npcs[npc], effects) for npc in profile["npcs"]]
        groups = [[]]
        member, entry = root, 1.0
        while member:
            if any(member == id_ for group in groups for id_, _ in group):
                raise ValueError(f"Cycle in health pools for {root}")
            successor = definitions.get(member, {}).get("successor", {})
            threshold = successor.get("at_hp_ratio", 0) if successor.get("id") else 0
            if not 0 <= threshold < entry:
                raise ValueError(f"Invalid health threshold for {member}")
            groups[-1].append((member, entry - threshold))
            member = successor.get("id")
            if member and not successor.get("carry_hp"):
                groups.append([])
            entry = threshold if successor.get("carry_hp") else 1.0
        if sum(map(len, groups)) > fight["phases"]:
            raise ValueError(f"Imported phase count exceeds its matchup for {root}")
        budgets = native_bars if len(native_bars) == len(groups) else [sum(native_bars) / len(groups)] * len(groups)
        for group, budget in zip(groups, budgets):
            hp = budget / sum(fraction for _, fraction in group)
            for id_, fraction in group:
                if id_ in targets or id_ not in matches:
                    raise ValueError(f"Missing or duplicate phase matchup: {id_}")
                targets[id_] = dict(hp=hp, fraction=fraction, fight=root, phases=fight["phases"],
                                    health_reference=profile["name"], fight_hp=sum(native_bars))
    return targets


def source_damage(attacks, npc, definition, rates, read, minecraft_roster, impact_variation):
    variation = npc["behaviorVariationId"]
    ids = attacks.ids(variation)
    controller = definition.get("controller", {})
    if controller.get("type") in ("minecraft", "valheim"):
        config = read(definition["folder"] / controller["config"])
        names = set(config.get("impacts", {}).values())
        judges = {attack["judge"] for attack in minecraft_roster["impact"]["attacks"]
                  if names.intersection(attack["clips"])}
        ids |= attacks.ids(impact_variation, judges)
    strength, count = attacks.strength(ids, rates)
    if controller.get("type") != "hd2" or not strength:
        return strength, count, 1
    config = read(definition["folder"] / controller["config"])
    weapon = config.get("weapon", {})
    rockets = config.get("rockets", {})
    opportunities = [(strength, 1)]
    for judge, shots in ((20, weapon.get("burst", 1) * weapon.get("pellets", 1)),
                         (28, rockets.get("salvo", 1))):
        hit, _ = attacks.strength(attacks.ids(variation, {judge}), rates)
        if hit:
            opportunities.append((hit * max(1, shots), max(1, shots)))
    strength, hits = max(opportunities)
    return strength, count, hits
