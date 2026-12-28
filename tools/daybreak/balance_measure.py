"""Read vanilla expedition fights from original layouts, maps, events and regulation."""
from collections import defaultdict
import json
import math
import os
from pathlib import Path
import re
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "extracted/daybreak"
OUT = WORK / "balance"
INV = ROOT / "extracted/nightreign/native_encounters/inventory"
# Soulstruct opens a log on import. Keep that and its configuration private.
profile = OUT / "profile"
(profile / "AppData/Roaming/soulstruct").mkdir(parents=True, exist_ok=True)
old = os.environ.get("USERPROFILE")
os.environ["USERPROFILE"] = str(profile)
try:
    import regulation as reg
    from scaling import matches
finally:
    if old is None:
        del os.environ["USERPROFILE"]
    else:
        os.environ["USERPROFILE"] = old

BOSSES = ("field_boss", "night1", "night2", "nightlord")
ROLES = ("enemy", "elite", *BOSSES)
SLOTS = [f"spEffectID{i}" for i in range(32)]
FIELDS = {
    "NpcParam": ["hp", "behaviorVariationId", "rewardItemLot_2", *SLOTS],
    "SpEffectParam": ["effectEndurance", "bGameClearBonus", *matches.STAT_RATES],
    "BehaviorParam": ["variationId", "behaviorJudgeId", "refType", "refId"],
    "Bullet": ["atkId_Bullet", "HitBulletID", "intervalCreateBulletId"],
    "AtkParam_Npc": matches.CHANNELS,
}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


class Tables:
    def __init__(self, path):
        self.raw, self.version = reg.tables(path)
        self.tables = {}

    def __getitem__(self, name):
        if name not in self.tables:
            schema = reg.schema_for(ROOT, "NR", name, self.version)
            if name in FIELDS:
                schema.fields = {k: schema.fields[k] for k in FIELDS[name]}
            self.tables[name] = {i: schema.decode(r[2]) for i, r in reg.Raw(self.raw[name]).by_id.items()}
        return self.tables[name]


def damage(attacks, ids, rates):
    values = {}
    for i in sorted(ids):
        row = attacks.attacks.get(i, {})
        power = sum(row.get(c, 0) * rates[r] for c, r in zip(matches.CHANNELS, matches.ATTACK_RATES))
        if power > 0:
            values[i] = power
    return values


def players(t):
    # Lower envelope of playable hero curves at the chosen route levels.
    curve = t["CalcCorrectGraph"][100]
    heroes = t["HeroStatusParam"]
    result = {}
    for role, level in zip(ROLES, (2, 3, 4, 6, 10, 12)):
        vig = min(math.floor(heroes[h+1]["statVigor"] + (level-2) *
                             (heroes[h+2]["statVigor"]-heroes[h+1]["statVigor"]) / 10)
                  for h in range(10000, 100001, 10000))
        j = next(k for k in range(1, 5) if curve[f"stageMaxVal{k}"] >= vig)
        lo = curve[f"stageMaxVal{j-1}"]
        base = curve[f"stageMaxGrowVal{j-1}"]
        hp = base + (curve[f"stageMaxGrowVal{j}"]-base)*(vig-lo)/(curve[f"stageMaxVal{j}"]-lo)
        result[role] = dict(level=level, vigor=vig, hp=round(hp), cap=math.floor(hp*.95))
    return result


def vanilla(policy):
    t = Tables(reg.GAME)
    npc, fx, attacks = t["NpcParam"], t["SpEffectParam"], matches.Attacks(t)
    samples = {role: [] for role in ROLES}

    def sample(role, site, ids, evidence):
        hits, actors = [], []
        for i in ids:
            f = npc[i]
            rates = matches.effect_rates(f, fx, reference=True)
            dmg = damage(attacks, attacks.ids(f["behaviorVariationId"]), rates)
            corrections = [e for e in sorted({f[k] for k in SLOTS}) if e in fx and
                           (e == f["spEffectID3"] or not 7100 <= e < 7900)
                           and not 19300 <= e < 19600 and not fx[e]["bGameClearBonus"]
                           and fx[e]["effectEndurance"] < 0 and any(fx[e][k] != 1 for k in matches.STAT_RATES)]
            actors.append(dict(npc=i, base=f["hp"], effects=corrections, rates=rates,
                               hp=f["hp"]*rates["maxHpRate"], attacks=dmg))
            if dmg:
                hits.append(median(dmg.values()))
        if not actors or min(a["hp"] for a in actors) <= 1:
            raise ValueError((site, ids))
        samples[role].append(dict(site=site, basis=evidence, actors=actors,
                                  hp=sum(a["hp"] for a in actors), hit=median(hits) if hits else None))

    def load(site):
        prefix = INV / (site + "_00_00")
        return (read(prefix.with_suffix(".msb.json"))["Enemies"],
                prefix.with_suffix(".emevd.txt").read_text(encoding="utf-8-sig"))

    # Named completion pools beyond X0800. Exclude tails, horses, reinforcements,
    # pre-boss troops and alternate copies of the same actor.
    more = {4928: [810], 5200: [810], 5202: [810, 820, 830], 5203: [801],
            4820: [801], 4880: [810], 4925: [810], 5213: [801]}
    for night in (1, 2):
        layouts = t["LotResultPlayAreaParam"].values()
        for code in sorted({r[f"bossId{night}"] for r in layouts}):
            site = f"m{code//100}_{code%100:02}"
            parts, events = load(site)
            if not re.search(rf"90065900, {code}0800, {night},", events):
                raise ValueError(f"Layout/event mismatch: {site}")
            by_entity = {p["EntityData"]["EntityID"]: p["NpcParamId"] for p in parts}
            offsets = [800, *more.get(code, [])]
            sample(f"night{night}", site, [by_entity[code*10000+i] for i in offsets],
                   f"bossId{night}, 90065900, entities {offsets}")

    for path in sorted(INV.glob("m46_??_00_00.msb.json")):
        site = path.name[:6]
        parts, events = load(site)
        groups = defaultdict(list)
        for p in parts:
            i, ent = p["NpcParamId"], p["EntityData"]
            if i not in npc or npc[i]["hp"] <= 1 or i in policy["excluded_native_rows"]:
                continue
            variant = ent["Variation"]
            if "90045002," in events:
                if not re.search(rf"90045002, \d+, {variant},", events):
                    continue
                key = f"evergaol {variant}"
            elif npc[i]["rewardItemLot_2"] > 0 and str(ent["EntityID"]) in events:
                key = "field reward"
            else:
                continue
            groups[key].append(i)
        for key, ids in groups.items():
            sample("field_boss", site + " " + key, ids, "90045002 variation" if "evergaol" in key else "event reward actor")

    # Native nightlord templates, including the seven-body shared Balancer budget.
    sites = ["m19_00", "m16_10", "m16_11", "m18_00", "m32_00"]
    places = {}
    for site in sites:
        parts, events = load(site)
        for part in parts:
            entity = part["EntityData"]["EntityID"]
            if entity and str(entity) in events:
                places[part["NpcParamId"]] = site
    for group in policy["native_legendary_pools"]:
        sample("nightlord", "+".join(sorted({places[i] for i in group})), group, "event-linked native legendary pool")

    # Use actual camp soldiers rather than unused NPC templates.
    candidates = defaultdict(dict)
    for p in sorted(INV.glob("m[345]*.msb.json")):
        if p.name[:3] not in ("m30", "m32", "m34", "m38", "m50"):
            continue
        for a in read(p)["Enemies"]:
            i = a["NpcParamId"]
            if i not in npc or i in policy["excluded_native_rows"]:
                continue
            f = npc[i]
            if f["hp"] <= 1 or f["rewardItemLot_2"] > 0 or not 7700 <= f["spEffectID3"] < 7750:
                continue
            if not attacks.strength(attacks.ids(f["behaviorVariationId"]))[0]:
                continue
            role = "enemy" if f["spEffectID3"] < 7730 else "elite"
            candidates[role, a["ModelName"]].setdefault(i, p.name[:6])
    for (role, model), options in sorted(candidates.items()):
        hp = {i: matches.effective_hp(npc[i], fx) for i in options}
        center = median(hp.values())
        i = min(hp, key=lambda i: (abs(hp[i]-center), i))
        sample(role, options[i] + " " + model, [i], f"combat row, role correction {npc[i]['spEffectID3']}")
    heroes = players(t)
    for role, group in samples.items():
        for s in group:
            guarded = []
            for actor in s["actors"]:
                hits = actor["attacks"].values()
                if hits:
                    guarded.append(median(hits)*min(1., heroes[role]["cap"]/(1.5*max(hits))))
            s["guarded"] = median(guarded) if guarded else None
    return samples, heroes, t

