"""Playback rates and trip rules of the MHW monsters (ai.json "mhw": rates, rage.speed, stamina.tired_speed, parts.topple_every).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_rates.py                      # table
    tools/.venv/Scripts/python.exe tools/mhw/mhw_rates.py --apply <bosses dir> # patch the ai.json files of a staged registry

An action's own rate = the median recorded playback rate of a motion, with the state it was recorded in divided out: a
monster recorded tired runs everything at its tired rate, an enraged one at its rage rate (mhw_dtt). A rate shared by many
actions is such a state too, so only rates that stay rare count (elder dragons were recorded at an unexplained common rate).
"""
import collections
from functools import lru_cache
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_dtt  # noqa: E402
import mhw_roster  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TRIP_EVERY = 2  # both legs share one pool here: every second flinch of it trips the monster (estimate)


@lru_cache(None)
def rates(em):
    path = ROOT / f"extracted/mhw/takes23/{em}.json"
    if not path.exists():
        return {}
    states = [1.0]
    for f in (lambda: mhw_dtt.tired_speed(em), lambda: mhw_dtt.anger(em)[0]["mult"][0]):
        try:
            states.append(f())
        except (FileNotFoundError, ValueError, IndexError):
            pass
    seen, users = collections.defaultdict(list), collections.Counter()
    for r in json.loads(path.read_text()).values():
        own = set()
        for s in r["seq"]:
            if s["played"] > .15:
                seen[s["bank"], s["motion"]].append(s["speed"])
                own.add(round(s["speed"], 2))
        users.update(own)
    base = set(states) | {v for v, n in users.items() if n >= 8}
    mixed = {a * b for a in base for b in base}  # tired inside another state
    slow = min(states)
    out = {}
    for (bank, motion), v in seen.items():
        x = statistics.median(v)
        # between the tired rate and just above 1 a take may only have been partly tired / enraged: not the action's own
        if slow - .05 < x < 1.12 or any(abs(x - m) < .045 for m in mixed) or not .6 <= x <= 2.0:
            continue
        out[str(10000 + bank * 1000 + motion)] = round(x, 2)
    return out


def mhw_roster_ems():
    return [p.stem[:5] for p in (ROOT / "extracted/mhw/takes23").glob("em???.json")]


def rates_block(key):
    r = rates(mhw_roster.entry(key)["em"])
    return {"rates": r} if r else {}


def trip_parts(parts):
    return [{**p, "topple_every": TRIP_EVERY} if p["zone"] == "under" else p for p in parts]


# A roar whose own clip got no graph slot plays the monster's short one instead of nothing (rage entry): {em: {skipped: stand-in}}
STAND_IN = {"em100": {"DISCOVER": "THREAT_SHORT"}, "em118": {"THREAT_FLY": "THREAT_SHORT_FLY"}}


def stand_ins(em, actions):
    by = {a["name"]: a for a in actions.values()}
    for name, other in STAND_IN.get(em, {}).items():
        if by.get(name, {}).get("kind") == "skip" and by.get(other, {}).get("kind") == "chain":
            by[name].update(kind="chain", attack=by[other]["attack"], **({"air": True} if by[other].get("air") else {}))
            print("   ", name, "plays", other)


def trim(em, ai, clips):
    """Cut a chain that runs clearly longer than the source action, where at least four source takes agree within 0.25 s.
    Only the last clip that still plays is shortened, never below 60 % of it; whole surplus follow-ups are left alone (they may be
    the engine's own next action). Take-offs, landings and flight actions belong to the flight work."""
    import mhw_pace
    src, _ = mhw_pace.source(em)
    for a, act in ai["mhw"]["actions"].items():
        if act["kind"] != "chain" or int(a) not in src or any(w in act["name"] for w in ("FLY", "LANDING", "TAKE_OFF", "GLIDE", "DAMAGE")):
            continue
        f = ai["attacks"][str(act["attack"])]
        if f.get("combo_branches"):
            continue
        length, loop = clips[f["animation"]]
        s, spread = src[int(a)][0], mhw_pace.SPREAD[em][int(a)]
        now = mhw_pace.ours(ai, clips, act["attack"])
        if not loop and spread[1] >= 4 and spread[0] <= .25 and now > s + max(.3, .15 * s) and s >= .6 * length:
            f["cancel_at"] = round(s, 3)
            print(f"    {act['name']} {now:.2f} -> {s:.2f} s ({spread[1]} takes)")


def apply(bosses):
    for f in sorted((Path(bosses) / "MHW").glob("*/boss.json")):
        em = json.loads(f.read_text(encoding="utf8"))["source"]["em"]
        anims = json.loads((f.parent / "animations.json").read_text(encoding="utf8"))["animations"]
        clips = {str(c["id"]) for c in anims}
        p = f.parent / "ai.json"
        a = json.loads(p.read_text(encoding="utf8"))
        m = a["mhw"]
        m["parts"] = trip_parts(m["parts"])
        m["rates"] = {k: v for k, v in rates(em).items() if k in clips}
        if m.get("rage"):
            m["rage"]["speed"] = max(1.0, mhw_dtt.anger(em)[0]["mult"][0])
        if m.get("stamina"):
            m["stamina"]["tired_speed"] = mhw_dtt.tired_speed(em)
        stand_ins(em, m["actions"])
        trim(em, a, {c["id"]: (c["duration"], c.get("loop", False)) for c in anims})
        p.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
        print(em, f.parent.name.ljust(12), "rage", m.get("rage", {}).get("speed"), "tired", m.get("stamina", {}).get("tired_speed"), "clip rates", m["rates"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--apply"]:
        apply(sys.argv[2])
    else:
        for e in sorted(mhw_roster_ems()):
            print(e, rates(e))
