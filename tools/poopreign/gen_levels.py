"""POOPREIGN levels past 15 (owner 2026-11-01: uncapped, costs and bonuses continuing at the vanilla rate).

    tools/.venv/Scripts/python.exe tools/poopreign/gen_levels.py

Writes, for tools/convert/build_sekiro_regulation.py:
  data/poopreign/regulation_rows.json     extra HeroStatusParam keyframes per hero + per-level attack SpEffects
  data/poopreign/leveling_amendments.json the engine's level cap (PlayerCommonParam row 0, bytes 0x6E-0x6F)

Engine facts (nightreign.exe static analysis 2026-11-01, docs/LEVELING.md):
  * Cap: every max-level check (HUD "can level up", level-up dialog, level apply 0x6710B3) reads PlayerCommonParam
    row 0 offset 0x6E as an s16 (vanilla 15; paramdef names the two bytes unknownByte_3 / unknownByte_4).
  * Rune cost of reaching level L (0x6C7CD0) is a formula, CalcCorrectGraph row 200:
    (init + slope * max(0, L + 80 - boundary)) * (L + 80)^2 + adjust = (0.6 (L - 1) - 0.05) (L + 80)^2,
    so it already continues past 15 at the vanilla rate; nothing is changed there.
  * Stats: PlayerGameData::SetLevel walks the hero's HeroStatusParam rows (hero*10000 + i) upward while
    level > totalLevel and interpolates linearly between neighbours, so extra keyframes extend every stat.

Each stat continues on its hero's own vanilla level 12 -> 15 slope (x leveling.stat_scale) until it reaches the
signed-byte limit of the table (127). A keyframe is placed at every level where one more stat reaches the limit,
so the engine's linear interpolation reproduces each slope exactly; the last keyframe is where the last growing
stat saturates. Past that level the stats stay at 127 (a limit of HeroStatusParam itself).
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATS = ("statVigor", "statMind", "statEndurance", "statStrength", "statDexterity", "statIntelligence", "statFaith", "statArcane",
         "abilityReinforce", "revenantSpiritReinforce", "executorBeastReinforce")
LIMIT = 127
CAP_FIELDS = ("unknownByte_3", "unknownByte_4")  # PlayerCommonParam 0x6E / 0x6F, read together as the s16 max level


def keyframes(l12, l15, scale, cap):
    slope = {k: (l15[k] - l12[k]) / 3.0 * scale for k in STATS}
    saturate = {k: 15 + (LIMIT - l15[k]) / slope[k] for k in STATS if slope[k] > 0 and l15[k] < LIMIT}
    levels = sorted({min(cap, max(16, round(v))) for v in saturate.values()})
    out = []
    for level in levels:
        out.append((level, {k: int(min(LIMIT, round(l15[k] + slope[k] * (level - 15)))) for k in STATS}))
    return out


# Attribute -> bonus curves (CalcCorrectGraph) end at attribute 99, so a stat past 99 adds nothing. Measured
# 2026-11-01: HP (row 100, Vigor) grew +20 per Vigor point to 2,060 at 99 and stayed there. These rows are
# extended to the s8 limit 127 on their own final linear slope; values at 99 and below are unchanged.
#   0-16 weapon attribute scaling, 100 HP (Vigor), 101 FP (Mind), 104 stamina (Endurance)
ATTRIBUTE_GRAPHS = (*range(0, 17), 100, 101, 104)


def extend_graph(f):
    """Amendment moving the curve's end from attribute 99 to 127 along its last linear segment, or None."""
    stage = [f[f"stageMaxVal{i}"] for i in range(5)]
    grow = [f[f"stageMaxGrowVal{i}"] for i in range(5)]
    adj = [f[f"adjPt_maxGrowVal{i}"] for i in range(4)]
    if 99 not in stage:
        return None
    j = stage.index(99)
    if j == 0 or adj[j - 1] != 1 or stage[j - 1] >= 99 or any(s != 99 for s in stage[j:]):
        return None  # not a curve ending linearly at 99: leave it exactly as shipped
    slope = (grow[j] - grow[j - 1]) / (stage[j] - stage[j - 1])
    top = grow[j] + slope * (LIMIT - 99)
    out = {}
    if j == 4:  # the last segment itself becomes longer: same line, new end point
        out = {"stageMaxVal4": float(LIMIT), "stageMaxGrowVal4": top}
    else:       # degenerate tail (stages j..4 all at 99): open one more segment 99 -> 127 with the same slope
        for i in range(j + 1, 5):
            out[f"stageMaxVal{i}"] = float(LIMIT)
            out[f"stageMaxGrowVal{i}"] = top
        out[f"adjPt_maxGrowVal{j}"] = 1.0
    return out


# Damage past 15. Vanilla attack comes from attribute scaling, whose curves flatten (CalcCorrectGraph 0: +72 from
# 24 to 49, +48 to 74, +24 to 99), so continuing the stats adds only ~10 % from 15 to 32. Measured vanilla gain:
# every hero's attack grows LINEARLY by ~3.4 % of its level-15 attack per level from 1 to 15 (main attribute on
# a 73 % scaling weapon, curve 0). Past 15 a per-level player SpEffect (attack power x, all five elements) keeps
# that line: total(L) = 1 + rate (L - 15), the multiplier supplying what the stats no longer add.
ATTACK_EFFECT_BASE = 99992000  # + level; applied to the main player by the DLL (src/lab/leveling.cpp)
ATTACK_FIELDS = ("physicsAttackPowerRate", "magicAttackPowerRate", "fireAttackPowerRate", "thunderAttackPowerRate", "darkAttackPowerRate")
DAMAGE_STATS = ("statStrength", "statDexterity", "statIntelligence", "statFaith")


def graph_value(f, x):
    stage = [f[f"stageMaxVal{i}"] for i in range(5)]
    grow = [f[f"stageMaxGrowVal{i}"] for i in range(5)]
    x = max(stage[0], min(stage[4], x))
    for i in range(4):
        if stage[i] <= x <= stage[i + 1] and stage[i + 1] > stage[i]:
            ratio = (x - stage[i]) / (stage[i + 1] - stage[i])
            adj = f[f"adjPt_maxGrowVal{i}"]
            ratio = ratio ** adj if adj > 0 else 1 - (1 - ratio) ** -adj
            return grow[i] + (grow[i + 1] - grow[i]) * ratio
    return grow[4] if x >= stage[4] else grow[0]


def attack_rows(vanilla, keyframes_by_hero, curve, cap, rate=None):
    """Per-level attack multipliers: (vanilla per-level rate, rows). curve = the extended CalcCorrectGraph 0."""
    model = lambda stat: 1 + 0.73 * graph_value(curve, stat) / 100  # a 73 % scaling weapon, as the measurement
    heroes = []
    for hero, frames in keyframes_by_hero.items():
        l1, l15 = vanilla[hero * 10000], vanilla[hero * 10000 + 3]
        key = max(DAMAGE_STATS, key=lambda k: l15[k])
        heroes.append((model(l1[key]), model(l15[key]), key, [(15, l15)] + frames))
    if rate is None:
        rate = sum((a15 - a1) / 14 / a15 for a1, a15, _, _ in heroes) / len(heroes)

    def stat_at(frames, key, level):
        for (l0, v0), (l1_, v1) in zip(frames, frames[1:]):
            if l0 <= level <= l1_:
                return v0[key] + (v1[key] - v0[key]) * (level - l0) / (l1_ - l0)
        return frames[-1][1][key]

    rows = []
    for level in range(16, cap + 1):
        stat_gain = sum(model(stat_at(f, k, level)) / a15 for _, a15, k, f in heroes) / len(heroes)
        mult = round((1 + rate * (level - 15)) / stat_gain, 4)
        rows.append({"param": "SpEffectParam", "id": ATTACK_EFFECT_BASE + level, "copy_from": 5255,
                     "name": f"[POOPREIGN] level {level} attack", "set": {
                         "effectEndurance": -1.0, "effectTargetSelf": 1, "effectTargetAI": 1, "effectTargetLive": 1,
                         "effectTargetGhost": 1, "dontDeleteOnDead": 1, **{k: mult for k in ATTACK_FIELDS}}})
    return rate, rows


def main():
    cfg = json.loads((ROOT / "data/poopreign/config.json").read_text())["leveling"]
    scale, cap = float(cfg.get("stat_scale", 1.0)), int(cfg.get("max_level", 999))
    if not 15 <= cap <= 32767:
        raise SystemExit("leveling.max_level must be 15..32767 (the engine reads it as an s16)")
    rows = json.loads((ROOT / "extracted/nightreign/params/HeroStatusParam.json").read_text())["rows"]
    # The export may come from an already installed regulation: use only the game's own rows.
    vanilla = {r["id"]: r["fields"] for r in rows if not str(r.get("name") or "").startswith("[POOPREIGN]")}
    out, by_hero = [], {}
    for hero in sorted({i // 10000 for i in vanilla}):
        l12, l15 = vanilla.get(hero * 10000 + 2), vanilla.get(hero * 10000 + 3)
        if not l12 or not l15 or l15["totalLevel"] != 15 or hero * 10000 + 4 in vanilla:
            continue
        frames = keyframes(l12, l15, scale, cap)
        by_hero[hero] = frames
        for n, (level, values) in enumerate(frames):
            out.append({"param": "HeroStatusParam", "id": hero * 10000 + 4 + n, "copy_from": hero * 10000 + 3,
                        "name": f"[POOPREIGN] hero {hero} level {level}", "set": {"totalLevel": level, **values}})
        print(f"hero {hero}: keyframes " + ", ".join(str(r["set"]["totalLevel"]) for r in out if r["id"] // 10000 == hero))
    graphs = {r["id"]: r["fields"] for r in json.loads((ROOT / "extracted/nightreign/params/CalcCorrectGraph.json").read_text())["rows"]}
    curve = {**graphs[0], **(extend_graph(graphs[0]) or {})}
    rate, attack = attack_rows(vanilla, by_hero, curve, cap, cfg.get("attack_per_level"))
    out += attack
    print(f"attack: +{rate:.2%} of level-15 attack per level (vanilla 1 -> 15); multiplier L16 {attack[0]['set']['physicsAttackPowerRate']}, "
          f"L32 {attack[16]['set']['physicsAttackPowerRate']}, L{cap} {attack[-1]['set']['physicsAttackPowerRate']}")
    (ROOT / "data/poopreign/regulation_rows.json").write_text(json.dumps({
        "comment": "Generated by tools/poopreign/gen_levels.py: POOPREIGN rows appended to the regulation by tools/convert/build_sekiro_regulation.py.",
        "rows": out}, indent=1) + "\n")
    low, high = cap & 0xFF, cap >> 8
    amendments = [{"param": "PlayerCommonParam", "id": 0, "amend_existing": True,
                   "set": {CAP_FIELDS[0]: low - 256 if low > 127 else low, CAP_FIELDS[1]: high}}]
    for gid in ATTRIBUTE_GRAPHS:
        change = extend_graph(graphs[gid]) if gid in graphs else None
        if change:
            amendments.append({"param": "CalcCorrectGraph", "id": gid, "amend_existing": True, "set": change})
            print(f"graph {gid}: extended to {LIMIT}: {change}")
        else:
            print(f"graph {gid}: left as shipped")
    (ROOT / "data/poopreign/leveling_amendments.json").write_text(json.dumps({
        "comment": f"Generated by tools/poopreign/gen_levels.py: level cap {cap} (config.json leveling.max_level). The engine reads "
                   "PlayerCommonParam row 0 bytes 0x6E-0x6F as one s16 max level (vanilla 15); the paramdef splits it into two s8. "
                   "CalcCorrectGraph attribute curves continue past 99 to 127 on their own last slope.",
        "rows": amendments}, indent=1) + "\n")
    print(f"level cap {cap}; {len(out) - len(attack)} keyframe rows, {len(attack)} attack effects; {len(amendments) - 1} extended curves")


if __name__ == "__main__":
    main()
