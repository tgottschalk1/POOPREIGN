"""Offline simulation of an MHW monster's think tables (tools/mhw/mhw_think.py Think) against a simple hunter model:
which actions the AI picks, how often, in which order, and which condition functions it asks (unknown ones listed
with their call sites). Validates the interpreter and the world condition table before the DLL runs it.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_think_sim.py em002 [--actions 3000] [--rank 1] [--trace]
"""
import argparse
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_think  # noqa: E402

AIR_ON = {"TAKE_OFF", "TAKE_OFF_SWITCH_PATTERN_BY_DIST", "BACK_STEP_BREATH_TO_AIR", "SUDDEN_RISE", "SUDDEN_RISE_FROM_FLY",
          "THREAT_FLY", "JUMP_ATTACK_WALL_UP", "GLIDE_WALL_UP"}
AIR_OFF = {"LANDING", "DOUBLE_KICK_FLY2", "BACK_STEP_BREATH_TO_GROUND", "GLIDE_CHARGE", "SUDDEN_DROP", "DAMAGE_DROP_TO_GROUND",
           "GLIDE_WALL_DOWN", "JUMP_ATTACK_WALL_DOWN", "SHORT_DOWN_STEP_FLY"}


class World:
    """Hunter at a random distance / bearing that drifts; the monster's flight follows its take-off / landing actions."""

    def __init__(self, conditions, rng, rank=1):
        self.c, self.rng, self.rank = conditions, rng, rank
        self.dist, self.angle, self.height = 10.0, 0.0, 0.0
        self.flying = self.enraged = self.fatigued = False
        self.asked, self.sites = Counter(), {}
        self.where = None

    def condition(self, fn, p1, p2):
        self.asked[(fn, p1)] += 1
        if self.where:
            self.sites.setdefault((fn, p1, p2), self.where())
        return self.c(self, fn, p1, p2)


KINDS = {}  # action id -> installed kind (chain / walk / run / turn / wait / skip): skipped picks are not performed
STATES = {}  # fn -> state value: the condition is p1 == value (ai.json "states")
MODES = []  # ai.json "modes" (as the DLL: p1 == the mode value, set by actions, timeouts, engine-issued entries)
MODE = {}   # fn -> current value
PAIR = set()  # mode fns tested as (p1, p2) pairs (ai.json modes "pair")
FIXED = {}  # fn -> answer: the monster's ai.json "conditions" (installed bosses/MHW/<folder>/ai.json)
CHANCES = {}  # fn -> percent: the monster's ai.json "chances" (answered at random, as the DLL)
_CHANCE_RNG = random.Random(7)


def default_conditions(w, fn, p1, p2):
    if fn in MODE:
        if fn in PAIR:  # (p1, p2) == (value // 100, value % 100): Teostra's nova charge
            return p1 * 100 + p2 == MODE[fn]
        return p1 == MODE[fn]
    if fn in FIXED:
        return FIXED[fn]
    if fn in STATES:
        return p1 == STATES[fn]
    if fn in CHANCES:
        return _CHANCE_RNG.random() * 100 < CHANCES[fn]
    d = w.dist * 100
    if fn in (6, 8, 0xA, 0xC): return d <= p1
    if fn in (7, 9, 0xB, 0xD): return d > p1
    if fn == 0xE: return abs(w.height * 100) <= p1
    if fn == 0xF: return abs(w.height * 100) > p1
    if fn == 0x10: return (w.height > 1) if p1 == 1 else (w.height < -1)  # above / below the target
    if fn in (0x14, 0x16):
        a = (w.angle % 360) if fn == 0x16 else (-w.angle % 360)
        lo, hi = p1 % 360, p2 % 360
        return lo <= a <= hi if lo <= hi else (a >= lo or a <= hi)
    if fn == 0x1C: return True
    if fn == 0x1E: return w.enraged
    if fn == 0x1F: return w.fatigued
    if fn == 0x70: return w.flying
    if fn == 0xB8: return p1 == w.rank
    if fn == 0x37: return False  # quest id checks (story quests)
    if fn in (3, 4, 5): return True  # target selection: the hunter / an area point
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="?", default="em002")
    ap.add_argument("--actions", type=int, default=3000)
    ap.add_argument("--rank", type=int, default=1)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--registry", type=Path, default=ROOT / "bosses", help="bosses folder, including a staged registry")
    a = ap.parse_args()
    data = mhw_think.export(a.em)
    names = {int(k): v for k, v in data["action_names"].items()}
    for ai in (a.registry / "MHW").glob("*/ai.json"):
        mj = json.loads(ai.read_text()).get("mhw") or {}
        if (ai.parent / "boss.json").exists() and json.loads((ai.parent / "boss.json").read_text()).get("source", {}).get("em") == a.em:
            FIXED.update({int(k): v for k, v in (mj.get("conditions") or {}).items()})
            STATES.update({int(k): v for k, v in (mj.get("states") or {}).items()})
            CHANCES.update({int(k): v for k, v in (mj.get("chances") or {}).items()})
            KINDS.update({int(k): v["kind"] for k, v in (mj.get("actions") or {}).items()})
            MODES[:] = mj.get("modes") or []
            PAIR.update(mo["fn"] for mo in MODES if mo.get("pair"))
    rng = random.Random(a.seed)
    w = World(default_conditions, rng, a.rank)
    # as the DLL: the fight starts in Discover (3), the enter / rage / exhaust contexts run once and hand over to 0
    t = mhw_think.Think(data, w, random.Random(a.seed + 1), transient=(1, 3, 7, 9, 10))
    t.enter(3)
    w.where = lambda: f"thk{t.file:02d}#{t.node}"
    seen, pairs, now, prev, skipped = Counter(), Counter(), 0.0, None, Counter()
    halts = 0
    since, enter_at = {}, {}
    for mo in MODES:
        MODE[mo["fn"]] = mo.get("initial", 0); since[mo["fn"]] = 0.0
        enter_at[mo["fn"]] = rng.uniform(*mo.get("enter_every_s", [30, 50]))
    for i in range(a.actions):
        engine = None
        for mo in MODES:
            fn = mo["fn"]
            if mo.get("timeout_s") and MODE[fn] != mo.get("timeout_value", mo.get("initial", 0)) and MODE[fn] != mo.get("initial", 0)                     and now - since[fn] >= mo["timeout_s"]:
                MODE[fn] = mo.get("timeout_value", mo.get("initial", 0)); since[fn] = now
            # hp_below (DLL: once below that HP fraction): the sim has no HP - the fight passes it after (1 - hp_below) of
            # the picks
            if mo.get("hp_below") is not None and not mo.get("_hp_done") and i >= a.actions * (1 - mo["hp_below"]):
                mo["_hp_done"] = True
                MODE[fn] = mo.get("hp_value", mo.get("initial", 0)); since[fn] = now
            # passive build-up (DLL set_every_s / set_value: Nergigante's spikes, Vaal Hazak's effluvium, Xeno'jiiva's charge)
            if mo.get("set_value") is not None and MODE[fn] == mo.get("initial", 0):
                delay = mo.setdefault("_delay", rng.uniform(*mo.get("set_every_s", [40, 60])))
                if now - since[fn] >= delay:
                    MODE[fn] = mo["set_value"]; since[fn] = now
                    mo["_delay"] = rng.uniform(*mo.get("set_every_s", [40, 60]))
            if mo.get("enter") is not None and MODE[fn] == mo.get("initial", 0) and not w.flying and now >= enter_at[fn]:
                enter_at[fn] = now + rng.uniform(*mo.get("enter_every_s", [30, 50]))
                engine = mo["enter"]
        if engine is not None:
            for mo in MODES:
                if str(engine) in mo.get("on_action", {}):
                    MODE[mo["fn"]] = mo["on_action"][str(engine)]; since[mo["fn"]] = now
            seen[(names.get(engine, str(engine)) + " (engine)", w.flying)] += 1
            now += 2.0
            continue
        if i % 40 == 0:
            w.enraged = rng.random() < .3
            w.fatigued = rng.random() < .1
        r = t.next_action(now)
        if r is None:
            halts += 1
            if a.trace and halts <= 5:
                print(f"{now:7.1f} d={w.dist:5.1f} a={w.angle:4.0f} HALT at {w.where()}")
            now += .5
            continue
        act, params = r
        n = names.get(act, str(act))
        if KINDS and KINDS.get(act, "skip") == "skip":  # as the DLL: thinks on without performing it
            skipped[n] += 1
            continue
        for mo in MODES:
            if str(act) in mo.get("on_action", {}) and MODE[mo["fn"]] != mo["on_action"][str(act)]:
                MODE[mo["fn"]] = mo["on_action"][str(act)]; since[mo["fn"]] = now
        seen[(n + (f" [mode {MODE}]" if MODES and a.trace else ""), w.flying)] += 1
        pairs[(prev, n)] += 1
        prev = n
        if a.trace and i < 200:
            print(f"{now:7.1f} d={w.dist:5.1f} a={w.angle:4.0f} fly={int(w.flying)} -> {n} {params}")
        if n in AIR_ON: w.flying = True
        if n in AIR_OFF: w.flying = False
        w.dist = max(1.0, min(40.0, w.dist + rng.uniform(-6, 6)))
        w.angle = (w.angle + rng.uniform(-90, 90)) % 360
        now += 2.0
    print(f"{sum(seen.values())} actions, {halts} halts" + (f", {sum(skipped.values())} skipped picks "
          f"{dict(skipped.most_common(6))}" if KINDS else ""))
    for (n, fly), k in seen.most_common():
        print(f"  {k:5d} {'air' if fly else 'gnd'} {n}")
    fn_names = __import__("mhw_thk").function_names()
    print("conditions asked (unknown ones with a call site):")
    for (fn, p1), k in sorted(w.asked.items(), key=lambda x: -x[1]):
        if fn_names.get(fn, "?") == "?" or fn in (0x2E, 0x3, 0x5):
            site = next((v for kk, v in w.sites.items() if kk[0] == fn and kk[1] == p1), "")
            print(f"  {k:6d} [{fn:X}] p1={p1} {fn_names.get(fn, '?')} at {site}")


if __name__ == "__main__" and "--parity" not in sys.argv:
    main()


def lcg_roll(seed=12345):
    """Shared with tests/mhw_think_test.cpp: x = (x * 1103515245 + 12345) mod 2^31, roll = (x >> 8) % 10000 / 100."""
    state = [seed]

    def roll():
        state[0] = (state[0] * 1103515245 + 12345) % (1 << 31)
        return ((state[0] >> 8) % 10000) / 100.0
    return roll


def parity_world(i, flying):
    """Deterministic hunter state for step i (same formulas in tests/mhw_think_test.cpp)."""
    return {"dist": 1 + (i * 37 % 400) / 10.0, "angle": float(i * 53 % 360), "height": 0.0, "flying": flying,
            "enraged": (i // 40) % 3 == 0, "fatigued": (i // 50) % 7 == 3}


def parity(em, steps, out):
    data = mhw_think.export(em)
    names = {int(k): v for k, v in data["action_names"].items()}

    class W:
        rank = 1
        def condition(self, fn, p1, p2):
            return parity_condition(self.s, fn, p1, p2)
    w = W()
    t = mhw_think.Think(data, w, transient=(1, 7, 9, 10), roll=lcg_roll())
    flying, trace = False, []
    for i in range(steps):
        w.s = parity_world(i, flying)
        if i == 300: t.enter(7)
        if i == 500: t.enter(9)
        r = t.next_action(i * 2.0)
        act = r[0] if r else 0
        trace.append(act)
        n = names.get(act, "")
        if n in AIR_ON: flying = True
        if n in AIR_OFF: flying = False
    Path(out).write_text(json.dumps({"steps": steps, "actions": trace, "air_on": sorted(AIR_ON), "air_off": sorted(AIR_OFF)}))
    print(out, len(set(trace)), "distinct actions")


def parity_condition(s, fn, p1, p2):
    """Condition table of the parity run (mirrors tests/mhw_think_test.cpp)."""
    d = s["dist"] * 100
    if fn in (6, 8, 0xA, 0xC): return d <= p1
    if fn in (7, 9, 0xB, 0xD): return d > p1
    if fn == 0xE: return abs(s["height"] * 100) <= p1
    if fn == 0xF: return abs(s["height"] * 100) > p1
    if fn == 0x10: return s["flying"] if p1 == 0 else False
    if fn == 0x13: return s["flying"] if p1 == 0 else False
    if fn in (0x14, 0x16):
        a = s["angle"] % 360 if fn == 0x16 else (360 - s["angle"]) % 360
        lo, hi = p1 % 360, p2 % 360
        return lo <= a <= hi if lo <= hi else (a >= lo or a <= hi)
    if fn == 0x1C: return True
    if fn == 0x1E: return s["enraged"]
    if fn == 0x1F: return s["fatigued"]
    if fn == 0x70: return s["flying"]
    if fn == 0xB8: return p1 == 1
    if fn == 3: return p1 in (1, 2, 13, 49, 50, 66)
    if fn in (4, 5): return True
    return False


if __name__ == "__main__" and "--parity" in sys.argv:
    parity(sys.argv[1], 1000, sys.argv[sys.argv.index("--parity") + 1])
