"""Every monster action's motion chain, rebuilt from the RAW lab sessions with animation-tree resolution (offline).

extracted/mhw/reflab/<em>_actions.json only kept motions MHW's hook announced and read tree indices as bank-0 motions, so
directional wind-ups (X_START: a 3-way aim blend) were missing and some openers were unrelated ground motions. Here:
- a frame's anim id below 4096 that no hook announced is an animation-tree node; its leaf is confirmed by the motion length;
- an action's take runs on through the actions MHW's think tables never pick (X_START -> X_L -> X_END: engine follow-ups);
- em013's forced tours ran one force late with a frozen monster: the motion shown at force N (frame 0) belongs to force N-1.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_takes.py em118 [...]   -> extracted/mhw/takes23/<em>.json
"""
import collections
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_clips  # noqa: E402
import mhw_lmt  # noqa: E402
import mhw_roster  # noqa: E402
import mhw_think  # noqa: E402
import mhw_thk  # noqa: E402
import mhw_tree  # noqa: E402

OUT = ROOT / "extracted/mhw/takes23"


@lru_cache(None)
def root_turn(em, packed):
    """(net yaw deg, travel along the start heading m, sideways m) of a motion's own root track."""
    mot = mhw_clips._lmt(em, "00", packed >> 12).get(packed & 4095)
    if mot is None:
        return None
    r = {t.usage % 3: t for t in mot.tracks if t.bone == -1}
    n, acc, prev = int(mot.frames), 0.0, None
    if 0 in r:
        for f in range(0, n + 1, 3):
            y = mhw_clips.yaw_of(mhw_clips.nr_quat(tuple(mhw_lmt.sample(r[0], f))))
            acc += math.remainder(y - prev, 2 * math.pi) if prev is not None else 0
            prev = y
    p = [mhw_lmt.sample(r[1], f) if 1 in r else (0, 0, 0) for f in (0, n)]
    return round(math.degrees(acc), 1), round(float(p[1][2] - p[0][2]) / 100, 2), round(float(p[1][0] - p[0][0]) / 100, 2)


def leaves(nodes, raw):
    return [x for x in nodes[raw][4:] if x >= 0] if raw < len(nodes) else []


def neutral(em, ls):
    """The straight-ahead leaf of a blend."""
    return min(ls, key=lambda x: (abs((root_turn(em, x) or (999,))[0]) > 20, ls.index(x)))


def fan(em, nodes, lengths, raw):
    """[(turn deg, packed)] of a blend node and its mirror-image neighbours (nodes are laid out in left / right pairs)."""
    base = leaves(nodes, raw)
    if len(base) < 2:
        return []
    out = {}
    for k in (raw, raw - 1, raw + 1):
        ls = leaves(nodes, k) if 0 <= k < len(nodes) else []
        if len(ls) != len(base) or nodes[k][1] != nodes[raw][1] or [lengths.get(x) for x in ls] != [lengths.get(x) for x in base]:
            continue
        for x in ls:
            t = root_turn(em, x)
            if t is None or (k != raw and abs(t[0]) < 20):
                continue
            deg = int(round(t[0] / 90) * 90)
            out.setdefault(deg, x)
    return sorted(out.items(), key=lambda v: abs(v[0]))


def recover(em):
    nodes, lengths = mhw_tree.inputs(em)
    names = mhw_thk.action_names(mhw_roster.action_table(em))
    data = mhw_think.export(em)
    import build_mhw_enemy as B
    import mhw_autocfg
    think = (B.MONSTERS.get(em) or mhw_autocfg.draft(em))["think"]
    reach = set(B.think_reachable(data, think))
    follow = (B.MONSTERS.get(em) or mhw_autocfg.draft(em)).get("follow", {})
    def words(a):
        return _words(names.get(a, ""))

    def engine(a, opener):
        """An action the tables never issue, continuing the opener's own move (shares its name's words)."""
        if a in reach or re.search(r"DAMAGE|DIE|DEAD|IDLE|WALK|DASH$|DASH_NO|TURN$|CAUGHT|TRAP", names.get(a, "IDLE")):
            return a not in reach and names.get(opener, "").startswith("DAMAGE") and "DAMAGE" in names.get(a, "") and a in follow.get(opener, ())
        return a in follow.get(opener, ()) or bool(words(a) & words(opener))
    found = collections.defaultdict(collections.Counter)
    info, lag = {}, collections.defaultdict(collections.Counter)
    fan_of = {}
    checks = collections.Counter()
    for path in sorted((mhw_tree.RECORDS / em).glob("session-*.jsonl")):
        lines = path.read_text(encoding="utf8", errors="replace").splitlines()
        # forced tours of a frozen monster: motion shown at a force = the previous force's opener
        prev, pend = None, None
        for i, line in enumerate(lines):
            if '"cmd":"force ' in line:
                m = re.search(r'"force (\d+)', line)
                pend = (prev, int(m.group(1)))
                prev = int(m.group(1))
            elif pend and '"ev":"frame"' in line:
                try:
                    e, nx = json.loads(line), json.loads(next(x for x in lines[i + 1:i + 6] if '"ev":"frame"' in x))
                except (ValueError, StopIteration):
                    pend = None
                    continue
                if "anim" in e and e["frame"] == 0 and (nx["frame"] == 0 or nx.get("speed") == 0 and nx["frame"] > 3) and pend[0] is not None:
                    raw = e["anim"][0] * 4096 + e["anim"][1]
                    ls = leaves(nodes, raw) if raw < 4096 else []
                    hit = [x for x in ls if abs(lengths.get(x, -9) - e["max"]) <= .6]
                    if hit:
                        lag[pend[0]][neutral(em, hit)] += 1
                        fan_of[neutral(em, hit)] = fan(em, nodes, lengths, raw)
                    elif lengths.get(raw) is not None and abs(lengths[raw] - e["max"]) <= .6:
                        lag[pend[0]][raw] += 1
                pend = None
        segs = []
        try:
            stream = list(mhw_tree.runs(path, checks, lengths))
        except KeyError:  # sessions recorded before the frame events carried the motion
            continue
        for r in stream:
            if r["t1"] - r["t0"] < .02:
                continue
            aid, raw = r["key"]
            clip, ls = None, leaves(nodes, raw) if raw < 4096 and not r["direct"] else []
            hit = [x for x in ls if abs(lengths.get(x, -9) - r["max"]) <= .6]
            if hit:
                # a speed blend's clock follows one leaf; the straight member is what the chain plays
                clip = neutral(em, ls)
                fan_of[clip] = fan(em, nodes, lengths, raw)
            elif lengths.get(raw) is not None and abs(lengths[raw] - r["max"]) <= 1.1:
                clip = raw
            segs.append((aid, clip, r["start"], r["end"], r["max"], sum(r["speed"]) / len(r["speed"]), r["t0"], r["t1"]))
        i = 0
        while i < len(segs):
            a, j = segs[i][0], i
            while j < len(segs) and segs[j][0] == a:
                j += 1
            k = j
            while k < len(segs) and engine(segs[k][0], a):
                k += 1
            take = [s for s in segs[i:k]]
            while take and take[0][2] > 3:  # the tail of the motion before
                take = take[1:]
            nxt = segs[k][0] if k < len(segs) else None
            if take and all(s[1] is not None and s[5] > .3 and s[3] > 2 for s in take):
                out = []
                for s in take:
                    if out and out[-1][1] == s[1]:
                        out[-1][3] += 1
                        out[-1][2] = min(1.0, max(out[-1][2], s[3] / max(1, s[4])))
                        continue
                    out.append([s[0], s[1], s[3] / max(1, s[4]), 1, s[5]])
                key = tuple(o[1] for o in out)
                # interrupted by a hit reaction = no clean take
                cut = nxt is not None and re.search(r"DAMAGE|DIE|DEAD", names.get(nxt, "")) is not None
                found[a][key] += 0.1 if cut else 1
                info.setdefault((a, key), []).append([[o[0], o[1], round(o[2], 3), o[3], round(o[4], 2)] for o in out])
            i = max(j, i + 1)
    acts = {}
    for a in sorted(set(found) | set(lag)):
        rec = {"name": names.get(a, str(a)), "picked": a in reach}
        if found.get(a):
            key, n = max(found[a].items(), key=lambda v: (v[1] >= 1, len(v[0]) if v[1] >= 1 else 0, v[1]))
            best = max(info[(a, key)], key=lambda t: min(o[2] for o in t))
            rec.update(source="take", n=n, others=[[f"{x >> 12}:{x & 4095}" for x in k] for k in found[a] if k != key][:4])
        elif lag.get(a):
            c = lag[a].most_common(1)[0][0]
            best = [[a, c, 1.0, 1, 1.0]]
            rec.update(source="lag", n=lag[a][c])
        rec["seq"] = [{"action": o[0], "bank": o[1] >> 12, "motion": o[1] & 4095, "frames": lengths[o[1]], "played": o[2], "loops": o[3],
                       "speed": o[4], "fan": [[d, x >> 12, x & 4095] for d, x in fan_of.get(o[1], [])]} for o in best]
        if lag.get(a):
            c = lag[a].most_common(1)[0][0]
            rec["lag"] = f"{c >> 12}:{c & 4095}"
        acts[str(a)] = rec
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{em}.json").write_text(json.dumps(acts, indent=1))
    pk = {a for a in reach}
    have = {int(a) for a in acts}
    print(em, "actions", len(acts), "takes", sum(r["source"] == "take" for r in acts.values()), "lag", sum(r["source"] == "lag" for r in acts.values()),
          "picked without any", len([a for a in pk - have]), flush=True)
    return acts


# em013 (Fatalis): only its openers were seen (frozen monster); the motions after them are the bank's own continuations,
# each joint checked by pose (mhw_continuity gap 0.1-4 deg, every other motion of the banks is 8+). Loops hold the given s.
S = lambda b, *ms: [(b, m, 0.0) for m in ms]  # noqa: E731
STAGE = [*S(8, 240, 250, 253), (8, 254, 5.0), *S(8, 255, 257)]
FINISH = {"em013": {
    4: S(4, 1), 5: S(4, 5), 6: S(4, 9), 7: S(4, 16), 8: S(4, 7), 17: S(1, 11, 12), 18: S(1, 10, 12), 19: S(1, 3, 5), 21: S(4, 11), 22: S(4, 13),
    30: S(0, 10), 32: S(0, 8), 33: S(7, 19, 25), 34: S(7, 10, 25), 35: S(7, 37), 36: S(7, 53),
    37: [(9, 20, 0.0), (9, 26, 2.4), (9, 28, 0.0)], 41: [(9, 23, 0.0), (9, 26, 2.4), (9, 29, 0.0)],
    45: [(9, 23, 0.0), (9, 26, 2.4), (9, 30, 0.0)], 49: [(9, 20, 0.0), (9, 26, 2.4), (9, 31, 0.0)],
    53: [(7, 194, 0.0), (7, 203, 3.0), (7, 207, 0.0)], 58: [(7, 200, 0.0), (7, 203, 1.8), (7, 204, 0.0)],
    63: [(7, 197, 0.0), (7, 203, 3.0), (7, 188, 0.0)], 68: [(7, 191, 0.0), (7, 203, 1.8), (7, 186, 0.0)],
    73: S(7, 150, 153), 78: S(7, 74, 83), 79: S(7, 91, 115), 80: S(7, 103, 115), 81: S(9, 52, 57), 84: S(9, 69, 71), 86: S(9, 73, 75),
    88: S(7, 216, 225, 228), 89: S(7, 211, 225, 231, 234, 240, 243, 246), 91: S(7, 211, 225, 250, 253, 256, 225, 228),
    94: S(7, 268, 275, 281, 284, 290, 293, 296), 96: S(7, 268, 275, 300, 303, 306, 275, 278), 98: S(7, 339, 342, 348, 351, 357, 360, 366),
    100: S(8, 438, 445, 451, 454, 460, 463), 102: S(8, 141, 147, 150), 103: S(8, 141, 147, 153, 156, 162, 165, 168),
    105: S(8, 141, 147, 172, 177, 180, 149, 150), 107: S(7, 371, 373), 109: S(8, 194), 110: S(8, 181), 129: S(7, 320, 323), 130: S(7, 314, 325),
    134: S(8, 332), 135: S(7, 471), 136: S(8, 314), 137: S(7, 491, 493, 494), 138: S(7, 491, 493, 495), 139: S(8, 188), 140: S(7, 385, 383),
    143: S(7, 399, 400), 146: S(8, 358, 364, 368), 149: S(8, 354, 357, 366), 152: S(7, 440), 153: S(7, 451), 154: S(7, 507), 155: S(8, 341), 156: S(8, 343),
    217: S(3, 1), 220: S(3, 16), 223: S(3, 116), 225: [(3, 31, 0.0), (3, 33, 4.0), (3, 34, 0.0)], 227: [(3, 32, 0.0), (3, 33, 4.0), (3, 35, 0.0)],
    229: [(3, 62, 0.0), (3, 64, 0.0), (3, 66, 0.0)],
    240: S(3, 131, 39), 242: S(3, 141, 40),
    157: STAGE + S(1, 3, 5), 158: STAGE + S(1, 3, 4)},
    # Radobaan: 10:54 = the 165-frame curl-up, 8:64 = the roll (26 m per 58-frame cycle, two cycles), 8:78 (+ its turned
    # variants) = the restart out of the curled stop 8:84, 8:65 / 8:32 = uncurl / stamp
    "em114": {116: [(10, 54, 0.0), (8, 64, 1.93), (8, 65, 0.0)], 117: [(10, 54, 0.0), (8, 64, 1.93), (8, 32, 0.0)],
              119: [(10, 54, 0.0), (8, 64, 1.93), (8, 84, 0.0)], 120: [(8, 78, 0.0), (8, 64, 1.93), (8, 84, 0.0)],
              121: [(8, 78, 0.0), (8, 64, 1.93), (8, 65, 0.0)], 122: [(8, 78, 0.0), (8, 64, 1.93), (8, 32, 0.0)],
              129: [(10, 108, 0.0), (8, 64, 1.93), (8, 65, 0.0)], 130: [(10, 107, 0.0), (8, 64, 1.93), (8, 65, 0.0)],
              134: [(10, 113, 0.0), (8, 64, 1.93), (8, 65, 0.0)]}}


@lru_cache(None)
def twins(em):
    """{packed: packed motions that share its data block but are played with the other mirror flag}."""
    import struct
    by = collections.defaultdict(list)
    for path in sorted((ROOT / f"extracted/mhw/files/em/{em}/00/mot").glob(f"{em}_*/{em}_[0-9][0-9].lmt")):
        d, b = path.read_bytes(), int(path.stem[-2:])
        for i, o in enumerate(struct.unpack_from(f"<{struct.unpack_from('<H', d, 6)[0]}Q", d, 16)):
            if o:
                by[(b, struct.unpack_from("<Q", d, o)[0], struct.unpack_from("<I", d, o + 12)[0])].append((b * 4096 + i, d[o + 67] & 1))
    return {k: [q for q, f in v if f != fl] for v in by.values() for k, fl in v}


def joint(em, a, b):
    """Pose jump (deg, + 20 per metre of height) from the end of motion a to the start of b."""
    import mhw_continuity as C
    fr = mhw_clips._lmt(em, "00", a >> 12)[a & 4095].frames
    p, q = C.pose(em, a >> 12, a & 4095, fr), C.pose(em, b >> 12, b & 4095, 0)
    return C.gap(p[0], q[0])


def follow_side(em, first, rest):
    """The follow-ups after `first`, each on the side (mirror twin) whose start pose continues the motion before it."""
    out, prev = [], first
    for x in rest:
        opts = [x, *sorted(twins(em).get(x, []), key=lambda t: abs(t - x))[:2]]
        g = [joint(em, prev, o) for o in opts]
        k = min(range(len(opts)), key=lambda i: g[i])
        prev = opts[k] if g[k] < g[0] - 3 else x
        out.append(prev)
    return out


TAIL_LOG = []
GENERIC = {"FLY", "ATTACK", "START", "END", "L", "R", "TO", "SHORT", "LONG", "MID", "NEAR", "FAR", "UP", "STEP", "GROUND", "LOOP", "S", "RANGE",
           "SWITCH", "L2", "L4", "SINGLE", "MULTI", "NEXT", "FRONT", "BACK", "SIDE", "DIST", "NOT", "COMBAT", "AIR", "TURN", "DASH", "DAMAGE", "TIRED"}


def _words(name):
    return set(re.sub(r"\d", "", name).split("_")) - GENERIC - {""}


def lost_tail(em, aid, name, steps, actions, cfg, names, lengths):
    """[(packed, seconds)] the earlier recording plays after the take's last motion. A session where a follow-up could not
    be matched gives no take, so a shorter interrupted one won: topples lost their loops on the ground, take-offs and the
    vertical kick their second half. Only the action's own continuation: same action, or a follow-up sharing its name."""
    old = actions.get(str(aid), {}).get("sequence", [])
    own = _words(name)
    allowed = {aid, *(f for f in cfg["follow"].get(aid, ()) if own & _words(names.get(f, "")) and "CATCH" not in names.get(f, ""))}
    last, at = steps[-1][0], None
    for i, s in enumerate(old):
        if s["action"] not in allowed:
            old = old[:i]
            break
        if s["bank"] * 4096 + s["motion"] == last:
            at = i
    if name == "DAMAGE_DOWN" and at is not None and at + 1 == len(old):  # Radobaan: only the fall; its stun lies down with the same opener
        stun = next((r["sequence"] for r in actions.values() if isinstance(r, dict) and r.get("name") == "DAMAGE_STUN"), [])
        if stun and stun[0]["bank"] * 4096 + stun[0]["motion"] == last:
            old, at = stun, 0
    if at is None and len(steps) == 1 and old and old[0]["action"] != aid and not any(s["action"] == aid for s in old):
        at = -1  # the recorder knew only the follow-up (Bazelgeuse's dash 8:63 > 8:62), the take only the wind-up (8:54)
    if at is None:
        return []
    out = []
    for s in old[at + 1:]:
        x = s["bank"] * 4096 + s["motion"]
        sec = (s["frames"][1] - s["frames"][0]) / 60 / max(.25, s["speed"])
        if lengths.get(x) is None:
            break
        if out and out[-1][0] == x:
            out[-1] = (x, round(out[-1][1] + sec, 3))
        else:
            out.append((x, round(sec, 3)))
    if out:
        TAIL_LOG.append((em, name, [f"{x >> 12}:{x & 4095}" for x, _ in steps], [(f"{x >> 12}:{x & 4095}", sec) for x, sec in out],
                         [names.get(s["action"], "?") for s in old[at + 1:]][:4]))
    return out


def apply(em, cfg, actions):
    """Replace the recorded sequences by the rebuilt takes. cfg["_fans"][action] = [(turn deg, (bank, motion), [follow-ups])]
    of the opener's angle variants. Returns the action names whose chains are final (no inferred neighbours)."""
    path = OUT / f"{em}.json"
    if not path.exists():
        return set()
    takes = json.loads(path.read_text())
    nodes, lengths = mhw_tree.inputs(em)
    node_of = {}
    for i in range(len(nodes)):
        for x in leaves(nodes, i):
            node_of.setdefault(x, i)
    names = mhw_thk.action_names(mhw_roster.action_table(em))
    done, fans = set(), {}
    keep = set(cfg["think"].get("explicit", {}).values()) if cfg.get("think") else set()
    todo = {int(a): None for a, r in takes.items() if r["source"] == "take" and int(a) not in keep}
    todo.update(FINISH.get(em, {}))
    for aid, spec in todo.items():
        name = names.get(aid, str(aid))
        rec = takes.get(str(aid), {"seq": []})
        if spec:
            steps = [(b * 4096 + m, sec) for b, m, sec in spec]
        else:
            steps, opener = [], None
            for s in rec["seq"]:
                x = s["bank"] * 4096 + s["motion"]
                near = abs(node_of.get(x, -9) - node_of.get(steps[0][0], -99)) <= 1 if steps else False
                # its side twin has the same length; a landing's touch-down (1:1 > 1:5 > 1:6) sits next to it in the tree but has not
                if steps and s["action"] == aid and (x == steps[0][0] or near and abs(lengths.get(x, -9) - lengths.get(steps[0][0], 99)) <= 2):
                    break  # the tables picked the same action again
                dur = s["frames"] / 60
                part = (s["loops"] - 1 + s["played"]) * dur if s["loops"] > 1 or s["played"] < .93 else 0.0
                steps.append((x, round(part, 3)))
        if steps and not spec and name.endswith("LANDING"):  # a touch-down the session interrupted still plays out
            steps[-1] = (steps[-1][0], 0.0)
        if not steps or any(lengths.get(x) is None for x, _ in steps):
            continue
        if not spec:
            steps += lost_tail(em, aid, name, steps, actions, cfg, names, lengths)
        first = steps[0][0]
        side = follow_side(em, first, [x for x, _ in steps[1:]])
        joined = [steps[0]]
        for x, (_, sec) in zip(side, steps[1:]):
            if joined[-1][0] == x and len(joined) > 1:  # both sides of one glide loop: it goes on, not once less
                joined[-1] = (x, round((joined[-1][1] or lengths[x] / 60) + (sec or lengths[x] / 60), 3))
            else:
                joined.append((x, sec))
        steps = joined
        actions[str(aid)] = {"name": name, "sequence": [
            {"action": aid, "action_name": name, "bank": x >> 12, "motion": x & 4095, "motion_frames": lengths[x], "speed": 1.0,
             "frames": [0, round((sec or lengths[x] / 60) * 60, 2)], "duration_s": round(sec or lengths[x] / 60, 3), "t": 0,
             "travel_m": [0.0, 0.0]} for x, sec in steps]}
        cfg["follow"][aid] = ()
        cfg["think"].get("alias", {}).pop(name, None)
        done.add(name)
        if first in node_of:
            fan_ = fan(em, nodes, lengths, node_of[first])
            if fan_ and any(d for d, _ in fan_):
                rest = [x for x, _ in steps[1:]]
                fans[name] = [(d, (x >> 12, x & 4095), [(y >> 12, y & 4095) for y in follow_side(em, x, rest)]) for d, x in fan_ if x in lengths]
    cfg["_fans"] = fans
    return done


@lru_cache(None)
def pick_weights(em):
    """action name -> how often MHW's think tables issued it in 1500 simulated picks (mhw_think_sim)."""
    import subprocess
    out = subprocess.run([sys.executable, str(ROOT / "tools/mhw/mhw_think_sim.py"), em, "--actions", "1500"], capture_output=True,
                         text=True, encoding="utf8").stdout
    n = collections.Counter()
    for k, name in re.findall(r"^\s+(\d+) (?:air|gnd) (\S+)", out, re.M):
        n[name] += int(k)
    return n


def combat_stance(em, cfg):
    """Idle and walk from the stance the ground attacks end in. The drafts took the first idle the lab saw, which is the calm /
    tired pose for most of the roster (Bazelgeuse 0:1: 23 deg per joint away from every attack end; 0:6: 5 deg), so each
    attack began and ended with a blend through a stand-up. Only a looping bank-0 motion that is clearly nearer wins."""
    import statistics

    import mhw_continuity as con
    ends = []
    for r in json.loads((OUT / f"{em}.json").read_text()).values():
        if not r["picked"] or not r["seq"] or re.search(r"FLY|GLID|LANDING|TAKE_OFF|DAMAGE|DIE|TURN|WALK|RUN|IDLE|WAIT", r["name"]):
            continue
        q = r["seq"][-1]
        n = con.frames(em, q["bank"], q["motion"])
        p = con.pose(em, q["bank"], q["motion"], n * min(1.0, q["played"]) if q["played"] < .95 else n)
        if p and abs(p[1]) < 2:
            ends.append(p[0])
    if len(ends) < 4:
        return
    # (mirrored attacks end in the mirrored twin of the idle: only the nearer 40 % of the ends vote)
    far = lambda bm: statistics.mean(sorted(con.gap(e, con.pose(em, *bm, 0)[0]) for e in ends)[:max(3, len(ends) * 2 // 5)])  # noqa: E731
    bank = mhw_clips._lmt(em, "00", 0)
    loops = [(0, m) for m, mo in (bank.items() if hasattr(bank, "items") else enumerate(bank)) if mo and mo.loop_frame == 0 and mo.frames >= 60 and con.pose(em, 0, m, 0)]
    travel = {bm: abs((root_turn(em, bm[0] * 4096 + bm[1]) or (0, 0))[1]) for bm in loops}
    old = tuple(cfg["loco"]["idle"])
    best = min((bm for bm in loops if travel[bm] < .3), key=far, default=old)
    if best != old and far(best) < far(old) - 1.5:
        print(f"{em}: idle {old[0]}:{old[1]} ({far(old):.1f} deg from the attack ends) -> {best[0]}:{best[1]} ({far(best):.1f})")
        cfg["loco"]["idle"] = best
        for k, v in cfg["turn"].items():
            if tuple(v) == old:
                cfg["turn"][k] = best
    walk = tuple(cfg["loco"]["walk"])
    if walk in loops and travel[walk] > 1:  # the same gait in the combat posture
        same = [bm for bm in loops if con.frames(em, *bm) == con.frames(em, *walk) and .6 < travel[bm] / travel[walk] < 1.7]
        near = min(same, key=far)
        if near != walk and far(near) < far(walk) - 1.5:
            print(f"{em}: walk {walk[0]}:{walk[1]} -> {near[0]}:{near[1]} (combat posture)")
            cfg["loco"]["walk"] = near


# Flight loops read from the recorded GLIDE takes (start motion 1:21 / 1:53 / 1:69, then its loop) and the root tracks. The drafts gave
# Paolumu and Barioth the hover 1:1 (0 m/s) as their glide, Nergigante the glide 1:1 (15.5 m/s) as its hover, and the rest a hover as
# the flying walk: they hung in the air, or slid forward while "waiting" (owner 2026-12-24 "the flying is very janky").
FLIGHT_LOCO = {
    "em110": {"walk": (1, 104), "run": (1, 104)},                     # 12.9 m/s
    "em042": {"walk": (1, 75), "run": (1, 75)},                       # 16.6 m/s
    "em103": {"idle": (1, 19), "walk": (1, 1), "run": (1, 1)},        # hover at 6 m; glide 15.5 m/s
    "em105": {"walk": (1, 1)}, "em027": {"walk": (1, 10)}, "em118": {"walk": (1, 108)},
}


def locomotion(em, cfg):
    """Turn motions from the monster's own turn actions (their blend nodes hold 0 / -90 / +90 / -180 / +180). The drafts took
    the walk's start motions for turns, and one side of them mirrored to the other."""
    path = OUT / f"{em}.json"
    if not path.exists():
        return
    if em != "em013":  # Fatalis has its own stance tables
        combat_stance(em, cfg)
    takes = {r["name"]: r for r in json.loads(path.read_text()).values()}

    def pick(*cands):
        for c in cands:
            r = takes.get(c)
            fan_ = {d: (b, m) for d, b, m in r["seq"][0]["fan"]} if r and r["seq"] else {}
            if {-90, 90} <= set(fan_):
                return {"left90": fan_[-90], "right90": fan_[90], "left180": fan_.get(-180, fan_[-90]), "right180": fan_.get(180, fan_[90])}
        return None
    t = pick("QUICK_TURN", "NORMAL_TURN", "TURN", "BACK_TURN")
    if t:
        cfg["turn"].update(t)
    if "air" in cfg:
        t = pick("QUICK_TURN_FLY", "NORMAL_TURN_FLY", "TURN_FLY")
        if t:
            cfg["air"]["turn"].update(t)
        cfg["air"]["loco"].update(FLIGHT_LOCO.get(em, {}))


if __name__ == "__main__":
    show = "-v" in sys.argv
    for monster in [a for a in sys.argv[1:] if a != "-v"]:
        acts = recover(monster)
        if show:
            for a, r in acts.items():
                print(a, r["name"], r["source"], r["n"], "" if r["picked"] else "(engine)", " ".join(
                    f"{s['bank']}:{s['motion']}" + (f"/{s['played']:.2f}" if s["played"] < .95 else "") + (f"x{s['loops']}" if s["loops"] > 1 else "")
                    + (str([d for d, *_ in s["fan"]]).replace(" ", "") if s["fan"] else "") for s in r["seq"]), "lag " + r["lag"] if r.get("lag") else "")
