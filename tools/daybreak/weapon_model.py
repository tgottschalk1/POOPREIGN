"""How much damage the Monster Hunter weapons should do, and how much their moves do per second. Used by loot_damage.py and bowgun_stage.py when
they write daybreak_damage.json, and by weapon_balance.py, which prints and checks every imported weapon.

A weapon is compared with the native class closest to it (CLASS_OF, our choice) through class_share(): the class's R1 damage per second as a share
of the native greataxe's, averaged over rarities and levels 1-15. The share is nearly the same at every rarity, so one number per class keeps
"a higher rarity is always better" true. Values: tools/nightwatch/data/native_dps.py."""
import json
import math
from pathlib import Path
import statistics

import weapon_mhw

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "extracted/nightwatch/native/native_dps.json"
MELEE = ("20", "23", "25", "26", "27", "28", "30", "31", "32", "36", "38")  # what the guns are compared with (make_weapons.py uses the same)
CLASS_OF = {"Great Sword": 26, "Long Sword": 29, "Sword and Shield": 23, "Dual Blades": 24, "Hammer": 35, "Hunting Horn": 35, "Lance": 36,
            "Gunlance": 36, "Switch Axe": 32, "Charge Blade": 25, "Insect Glaive": 38}
NATIVE_SHARE = json.loads((ROOT / "data/daybreak/native_share.json").read_text(encoding="utf-8"))["native_share"]  # what is left of a native hit after defence
MELEE_TARGET = 1.12   # middle (geometric) of the plain Y chain and the best loop, x the native class
GUN_TARGET = {"Light Bowgun": 0.92, "Heavy Bowgun": 1.0}  # mean of the ammo types, x the mean native melee class
PIERCE_BODIES = 2     # contacts of a piercing shot on an ordinary body (3 only along a long one)


def native():
    if not NATIVE.exists():
        raise SystemExit("run tools/nightwatch/data/native_dps.py first")
    return json.loads(NATIVE.read_text(encoding="utf-8"))


def class_share(cls, d=None):
    d = d or native()
    return statistics.geometric_mean([d[t][str(cls)][1][k] / d[t]["32"][1][k] for t in "0123" if str(cls) in d[t] for k in range(15)])


def melee_share(d=None):
    d = d or native()
    return statistics.geometric_mean([statistics.mean(d[t][c][1][k] for c in MELEE if c in d[t]) / d[t]["32"][1][k] for t in "0123" for k in range(15)])


def _values(j, role, until=1e9):
    v = j["weapon"]["motion_values"].get(role, [])
    return [a for a, (s, _) in zip(v if isinstance(v, list) else [v], j["attacks"].get(role, [])) if s / 60 < until]


def _length(j, role):
    sp = j["motions"][role]
    aid = sp.get("id") or j["anim_base"] + j["bank_offset"][sp["bank"]] + sp["motion"]
    return json.loads((weapon_mhw.CACHE / f"a000_{aid:06d}.json").read_text(encoding="utf8"))["duration"] - 0.12


def best_loop(j):
    """(motion value per second, roles) of the best repeatable loop of the weapon's graph: every input at its earliest moment, every hit lands,
    gauges full. An upper bound of good play. Great Sword: the three full charges."""
    if "moves" in j:
        m = j["moves"]
        roles = [r[-1] for r in m["charge"]["release"]]
        at = [m["graph"][r]["edges"].get("YS", {}).get("at") or _length(j, r) for r in roles]
        return sum(sum(_values(j, r)) for r in roles) / (3 * m["charge"]["levels_s"][-1] + sum(at)), roles
    nodes, start = j["graph"]["nodes"], j["graph"]["start"]
    edges = []
    for key, n in nodes.items():
        if n["role"] not in j["motions"]:
            continue
        end = _length(j, n["role"])
        edges += [(key, e["to"], sum(_values(j, n["role"], e["at"])), max(e["at"], 0.05)) for e in n["edges"] if e["to"] in nodes]
        edges.append((key, n.get("auto", start), sum(_values(j, n["role"], end)), end if key != start else 1.0))

    def cycle(rate):  # a loop that beats `rate`, by Bellman-Ford
        gain, via = dict.fromkeys(nodes, 0.0), {}
        for _ in range(len(nodes) + 1):
            last = None
            for a, b, mv, t in edges:
                if gain[a] + mv - rate * t > gain[b] + 1e-9:
                    gain[b], via[b], last = gain[a] + mv - rate * t, (a, mv, t), b
            if last is None:
                return None
        for _ in nodes:
            last = via[last][0]
        out, at = [], last
        while not out or at != last:
            out.append((nodes[via[at][0]]["role"], *via[at][1:]))
            at = via[at][0]
        return out[::-1]
    rate, found = 0.0, []
    while c := cycle(rate + 1e-6):  # each found loop is strictly better than the one before
        rate, found = sum(x[1] for x in c) / sum(x[2] for x in c), [x[0] for x in c]
    return rate, found


def bonus(key):
    """the state a good player keeps up: Spirit aura of the Long Sword, power charge of the Hammer"""
    m = json.loads((ROOT / "data/weapons/weapon_mechanics.json").read_text(encoding="utf-8")).get(key, {})
    return max(m.get("aura_mult", [1.0])) * m.get("power_mult", 1.0)


def melee(path, d=None):
    """{neutral, best: motion value per second, target: x greataxe for the neutral chain}"""
    from loot_damage import chain
    j = json.loads(Path(path).read_text(encoding="utf8"))
    hits, seconds, roles = chain(j)
    neutral, (best, loop) = sum(hits) / seconds, best_loop(j)
    best *= bonus(Path(path).stem)
    return dict(name=j["weapon"]["class"], neutral=neutral, best=best, loop=loop, hits=hits, seconds=seconds, roles=roles,
                target=NATIVE_SHARE * MELEE_TARGET * class_share(CLASS_OF[j["weapon"]["class"]], d) / math.sqrt(best / neutral))


def ammo_rate(a, clip):
    """motion value per second of one ammo type, reloads included"""
    hits = min(a["hits"], PIERCE_BODIES) if a["key"] == "pierce" else a["hits"]
    return clip * a["mv"] * hits / (clip * a["next_shot"] + a["reload_free"])


def gun_rates(gun, clips=None):
    clips = clips or {a["key"]: a["clip"] for a in gun["ammo"]}
    return {a["key"]: ammo_rate(a, clips[a["key"]]) for a in gun["ammo"] if clips.get(a["key"])}


def gun_factor(cls, rates, d=None):
    """HP per motion value for one HP/s of the native greataxe"""
    return NATIVE_SHARE * GUN_TARGET[cls] * melee_share(d) / statistics.mean(rates.values())
