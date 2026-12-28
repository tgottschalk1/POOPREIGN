"""Attack choice weights of a DARK SOULS II AI script (EzState .esd), read out of its own state machines.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_esd_eval.py c3180              -> the band table (static read)
    tools/.venv/Scripts/python.exe tools/ds2/ds2_esd_eval.py c3180 --sample ai318000 2147483628   -> the old sampler

Two readers live here.

`weights(chr_id, behaviour)` (static, the one ds2_ai.py should use) reads the band table straight out of the
bytecode. DS2's battle loops are all built the same way:

    a distance dispatcher   a state whose conditions compare the distance to the target against constants
                            (test 7001 >= d, or test 7018(lo, hi) "target between lo and hi"), one branch per band;
    a roll dispatcher       inside each band, command 1:1 (slot, 1, 100) rolls d100 into a slot and the next state's
                            conditions cut that roll into disjoint ranges (2-9, 12-24, ...), one action per range.
                            Rolls that land in a gap re-roll, so a range's width is that action's weight.

The weight of an action in a band is therefore the width of its roll range, read exactly, with no sampling. Ranges
whose condition carries an extra game-state test are still counted at their full width (the test only makes the
script re-roll, which renormalises the others) and the test is reported in `conditional_on`. A band whose roll ranges
are not a disjoint partition, or whose branches do not resolve to actions, falls back to uniform weights and says so
in `fallback` - it never guesses.

DS2 chr-ESD function meanings used here, worked out from how the scripts use them (soulstruct prints them under
unrelated DS1 names - DS2's AI table is a different namespace):
    command 1:1 (slot, lo, hi)    roll a random integer into a slot        (prints as 'ChangeUpperBodyAnim')
    test 1 (slot)                 the slot's rolled value                  (prints as 'IsAttackAnimEnd')
    test 2 (slot) / test 3 ()     timers in seconds
    test 7001 ()                  distance to the target, m
    test 7002 ()                  angle to the target, deg
    test 7018 (lo, hi)            1 when the distance is inside [lo, hi]
    command 1:5204 (action, x)    request action <action>
    command 1:5300 (slot, value)  write shared flag <slot>   /  test 5900 (slot) reads it back
    test 5091 (action)            action <action> is available now (its argument is always the action the guarded
                                  branch goes on to request)
    test 5200 ()                  remaining HP, percent (compared against 50 / 80 at phase splits)
    command 1:5206 (v, x)         writes the state test 5004 () reads back (the scripts set it and then wait for
                                  5004 to agree, and clear it with `5:5206 (5004 () != 0, 0, 0)`); what the state
                                  *means* is NOT known
An action id is an EnemyBehavior* motion group when it is below 30 (group GG picks table GG//10 and action GG%10,
as in ds2_attacks.py) and EnemyComboBehaviorParam combo (id - 50) when it is 50 or above. That last one is read off
the data: the highest 5x id a script requests is exactly 50 + (its last combo row), checked on all eight extracted
characters (c6260 has combos 0-4 and requests 50-54; c5030 / c5061 have combos 0-1 and request 50-51; c3096 has
0-2 and requests 50-52), and every motion group this reader ends up emitting has a65 clips on its character.

Still unknown, and reported per branch in `conditional_on` rather than guessed: 5004, 5093, 5014, 5207 and the
5050 / 5054 reaction-flag families. 5900 is known as "read shared flag" but what a particular flag value means
(the Pursuer only allows action 13 while flag 0 is 39 or 46) is not.
"""
import random
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_esd  # noqa: E402
import ds2_attacks  # noqa: E402
from ds2_common import SRC, params, read_json, write_json  # noqa: E402

ONGOING = object()
MAX_STEPS = 400
COMBO_BASE = 50  # action id 50 + k = EnemyComboBehaviorParam combo k
MAX_COMBO = 16


# ======================================================================================================================
# EzState expression bytecode -> syntax tree
# ======================================================================================================================
BINARY = {0x8C: "+", 0x8E: "-", 0x8F: "*", 0x90: "/", 0x91: "<=", 0x92: ">=", 0x93: "<", 0x94: ">",
          0x95: "==", 0x96: "!=", 0x98: "and", 0x99: "or"}
FLIP = {"<": ">=", ">": "<=", "<=": ">", ">=": "<"}


def tree(code, regs=None):
    """EzState expression bytecode -> nested tuples: ('call', fid, args), ('>=', l, r), ('arg', k), literals.

    `regs` are the eight registers; DS2 shares them between the conditions of one state (a later condition loads a
    subexpression an earlier one stored), so a caller walking a whole state passes one list through all of them."""
    stack, parts, i = [], [], 0
    regs = [None] * 8 if regs is None else regs
    b = bytes(code)
    while i < len(b):
        op = b[i]
        if op <= 0x7F:
            stack.append(op - 64); i += 1
        elif op == 0x80:
            stack.append(struct.unpack_from("<f", b, i + 1)[0]); i += 5
        elif op == 0x81:
            stack.append(struct.unpack_from("<d", b, i + 1)[0]); i += 9
        elif op == 0x82:
            stack.append(struct.unpack_from("<i", b, i + 1)[0]); i += 5
        elif 0x84 <= op <= 0x8A:
            n = op - 0x84
            args = stack[len(stack) - n:] if n else []
            del stack[len(stack) - n:]
            stack.append(("call", stack.pop(), tuple(args))); i += 1
        elif op == 0x8D:
            stack.append(("neg", stack.pop())); i += 1
        elif 0x8C <= op <= 0x99:
            r, left = stack.pop(), stack.pop()
            stack.append((BINARY[op], left, r)); i += 1
        elif op == 0xA1:
            break
        elif op == 0xA5:
            end = i + 1
            while b[end:end + 2] != b"\0\0":
                end += 2
            stack.append(b[i + 1:end].decode("utf-16-le", "replace")); i = end + 2
        elif op == 0xA6:
            i += 1
        elif 0xA7 <= op <= 0xAE:
            regs[op - 0xA7] = stack[-1]; i += 1
        elif 0xAF <= op <= 0xB6:
            stack.append(regs[op - 0xAF]); i += 1
        elif op == 0xB7:  # short-circuit: everything before this must hold too
            parts.append(stack[-1]); i += 1
        elif op == 0xB8:
            stack.append(("arg", stack.pop())); i += 1
        elif op == 0xB9:
            stack.append(("status",)); i += 1
        elif op == 0xBA:
            stack.append(("ongoing",)); i += 1
        else:
            raise ValueError(f"EzState byte {op:#x}")
    if stack:
        parts.append(stack[-1])
    return parts[0] if len(parts) == 1 else ("and*", *parts)


def conjuncts(node, negated=False, out=None):
    """The `and`-ed leaves of a test, each as (leaf, negated); `x != 0` / `x == 1` are unwrapped."""
    out = [] if out is None else out
    if not isinstance(node, tuple):
        out.append((node, negated))
        return out
    if node[0] == "and*":
        for part in node[1:]:
            conjuncts(part, negated, out)
    elif node[0] == "and":
        conjuncts(node[1], negated, out)
        conjuncts(node[2], negated, out)
    elif node[0] in ("!=", "==") and isinstance(node[2], (int, float)) and isinstance(node[1], tuple) \
            and node[1][0] in ("and", "and*", "or", "<", ">", "<=", ">=", "==", "!=", "call", "neg"):
        flip = (node[0] == "!=" and node[2] == 1) or (node[0] == "==" and node[2] == 0)
        conjuncts(node[1], negated ^ flip, out)
    else:
        out.append((node, negated))
    return out


def calls(node, out=None):
    """Every ('call', fid, args) in a tree, as (fid, args)."""
    out = [] if out is None else out
    if isinstance(node, tuple):
        if node[0] == "call":
            out.append((node[1], node[2]))
            for a in node[2]:
                calls(a, out)
        else:
            for a in node[1:] if isinstance(node[0], str) else node:
                calls(a, out)
    return out


def _bound(leaves, match, integral=True):
    """(lo, hi) implied by comparisons of `match(expr)` against literals, or (None, None).

    `integral` closes a strict comparison onto the next whole number (roll slots hold integers); distances are
    continuous, so there `< 4` just means the band stops at 4."""
    lo = hi = None
    step = 1 if integral else 0
    for leaf, neg in leaves:
        if not (isinstance(leaf, tuple) and leaf[0] in ("<", ">", "<=", ">=")):
            continue
        left, right = leaf[1], leaf[2]
        if not (match(left) and isinstance(right, (int, float))):
            continue
        op = FLIP[leaf[0]] if neg else leaf[0]
        if op in (">", ">="):
            value = right + step if op == ">" else right
            lo = value if lo is None else max(lo, value)
        else:
            value = right - step if op == "<" else right
            hi = value if hi is None else min(hi, value)
    return lo, hi


def roll_range(node, slot):
    """(lo, hi) the condition requires of roll slot `slot`, or None."""
    lo, hi = _bound(conjuncts(node), lambda e: isinstance(e, tuple) and e[0] == "call" and e[1] == 1
                    and e[2] and e[2][0] == slot)
    return None if lo is None and hi is None else (lo, hi)


def distance_range(node):
    """(near, far, explicit) metres the condition requires: test 7018(lo, hi) states both ends (explicit), a
    chain of `test 7001 >= d` conditions states only one and the bands have to be cut against each other."""
    for fid, args in calls(node):
        if fid == 7018 and len(args) == 2 and all(isinstance(a, (int, float)) for a in args):
            return float(args[0]), float(args[1]), True
    lo, hi = _bound(conjuncts(node), lambda e: isinstance(e, tuple) and e[0] == "call" and e[1] == 7001 and not e[2],
                    integral=False)
    if lo is None and hi is None:
        return None
    return (float(lo) if lo is not None else 0.0, float(hi) if hi is not None else 999.0, False)


# ======================================================================================================================
# machine structure
# ======================================================================================================================
def branches(state):
    """[(test tree, next state id)] of a state. soulstruct nests conditions (an outer test with sub-tests that carry
    the real targets): both tests have to hold, so they are and-ed together here."""
    out, regs = [], [None] * 8

    def walk(cond, prefix):
        try:
            node = tree(cond.test_ezl, regs)
        except Exception:
            node = None
        both = node if prefix is None else ("and*", prefix, node) if node is not None else prefix
        if cond.subconditions:
            for sub in cond.subconditions:
                walk(sub, both)
        else:
            out.append((both, cond.next_state_id))
    for cond in state.conditions:
        walk(cond, None)
    return out


def state_commands(state):
    """Every command a state can run (enter / exit / the pass commands of its conditions)."""
    out = list(state.enter_commands) + list(getattr(state, "exit_commands", []))
    stack = list(state.conditions)
    while stack:
        cond = stack.pop()
        stack.extend(cond.subconditions)
        out.extend(cond.pass_commands)
    return out


def cmd_args(cmd):
    """A command's arguments as trees; conditional commands (bank 5) drop their leading predicate."""
    try:
        args = [tree(a) for a in cmd.args]
    except Exception:
        return None
    return args[1:] if cmd.bank == 5 else args


def executors(esd):
    """{machine id: argument index it forwards to command 5204} - the machines that mean 'perform action <arg>'."""
    found = {}
    everything = [(mid, cmd) for mid, states in esd.state_machines.items()
                  for st in states.values() for cmd in state_commands(st)]
    for mid, cmd in everything:
        if cmd.index == 5204:
            args = cmd_args(cmd)
            if args and isinstance(args[0], tuple) and args[0][0] == "arg":
                found[mid] = args[0][1]
    for _ in range(8):  # a machine that forwards its own argument into an executor is one too
        grew = False
        for mid, cmd in everything:
            if cmd.bank != 6 or cmd.index not in found or mid in found:
                continue
            args = cmd_args(cmd)
            k = found[cmd.index]
            if args and k < len(args) and isinstance(args[k], tuple) and args[k][0] == "arg":
                found[mid] = args[k][1]
                grew = True
        if not grew:
            break
    return found


def command_actions(cmd, execs):
    """The action ids one command requests, read from literal arguments only."""
    args = cmd_args(cmd)
    if args is None:
        return []
    if cmd.index == 5204 and args and isinstance(args[0], (int, float)):
        return [int(args[0])]
    if cmd.bank == 6 and cmd.index in execs:
        k = execs[cmd.index]
        if k < len(args) and isinstance(args[k], (int, float)):
            return [int(args[k])]
    return []


def machine_actions(esd, mid, execs, depth=2, seen=None):
    """Every action id a machine can request (following calls into machines that take no action argument)."""
    seen = set() if seen is None else seen
    if mid in seen or mid not in esd.state_machines or depth < 0:
        return []
    seen.add(mid)
    out = []
    for state in esd.state_machines[mid].values():
        for cmd in state_commands(state):
            out += command_actions(cmd, execs)
            if cmd.bank == 6 and cmd.index not in execs:
                out += machine_actions(esd, cmd.index, execs, depth - 1, seen)
    return out


def branch_actions(esd, mid, state_id, execs, depth=3, seen=None):
    """The action ids a branch target commits to: its own calls, else the ones a few states further on."""
    seen = set() if seen is None else seen
    states = esd.state_machines[mid]
    if state_id not in states or (mid, state_id) in seen or depth < 0:
        return []
    seen.add((mid, state_id))
    state = states[state_id]
    out = []
    for cmd in state.enter_commands:
        out += command_actions(cmd, execs)
        if cmd.bank == 6 and cmd.index not in execs and cmd.index in esd.state_machines:
            out += machine_actions(esd, cmd.index, execs)
    if out:
        return out
    for _, nxt in branches(state):  # the target only turned or waited: follow it on
        out += branch_actions(esd, mid, nxt, execs, depth - 1, seen)
    return out


def implied_actions(esd, mid, state_id, depth=2, seen=None):
    """Actions a branch names through `test 5091 (action)` instead of a literal argument.

    Some scripts (c6790) do not pass the action to a machine: the branch writes a shared flag and a common
    dispatcher further down reads it. Every one of those branches still guards itself with 5091 of the action it is
    about to ask for (checked over every 5091 use in the eight extracted scripts), so the test names the action."""
    seen = set() if seen is None else seen
    states = esd.state_machines.get(mid, {})
    if state_id not in states or (mid, state_id) in seen or depth < 0:
        return []
    seen.add((mid, state_id))
    out = []
    for node, nxt in branches(states[state_id]):
        if node is None:
            continue
        out += [int(a[0]) for f, a in calls(node) if f == 5091 and a and isinstance(a[0], (int, float))]
    if out:
        return out
    for _, nxt in branches(states[state_id]):
        out += implied_actions(esd, mid, nxt, depth - 1, seen)
    return out


def roll_dispatch(esd, mid, state_id):
    """The roll table of a state: {'slot', 'die', 'entries': [(lo, hi, [action], [guard fids])]} or None."""
    states = esd.state_machines[mid]
    state = states.get(state_id)
    if state is None:
        return None
    by_slot, execs = {}, executors(esd)
    for node, nxt in branches(state):
        if node is None:
            continue
        for fid, args in calls(node):
            if fid != 1 or not args or not isinstance(args[0], (int, float)):
                continue
            slot = int(args[0])
            span = roll_range(node, slot)
            if span is None or span[0] is None or span[1] is None:
                continue
            guards = sorted({f for f, _ in calls(node) if f not in (1, 2, 3, 7001, 7002, 7018)})
            acts = sorted(set(branch_actions(esd, mid, nxt, execs)))
            if not acts:
                acts = sorted(set(implied_actions(esd, mid, nxt)))
            by_slot.setdefault(slot, []).append((int(span[0]), int(span[1]), acts, guards))
            break
    if not by_slot:
        return None
    slot, entries = max(by_slot.items(), key=lambda kv: len(kv[1]))
    die = None
    for st in states.values():
        for cmd in st.enter_commands:
            if cmd.index == 1 and cmd.bank == 1:
                args = cmd_args(cmd)
                if args and len(args) >= 3 and all(isinstance(a, (int, float)) for a in args[:3]) and int(args[0]) == slot:
                    span = (int(args[1]), int(args[2]))
                    die = span if die is None else (min(die[0], span[0]), max(die[1], span[1]))
    return {"slot": slot, "die": die, "state": state_id, "entries": entries}


def find_roll_dispatch(esd, mid, state_id=None, depth=3, seen=None):
    """The roll table reached from a band branch: in the branch's own machine, or in the machine it calls."""
    seen = set() if seen is None else seen
    if (mid, state_id) in seen or depth < 0 or mid not in esd.state_machines:
        return None
    seen.add((mid, state_id))
    states = esd.state_machines[mid]
    if state_id is not None:
        table = roll_dispatch(esd, mid, state_id)
        if table and len(table["entries"]) > 1:
            return dict(table, machine=mid)
        state = states.get(state_id)
        if state is None:
            return None
        for cmd in state.enter_commands:  # the band branch calls the machine that rolls
            if cmd.bank == 6 and cmd.index in esd.state_machines:
                sub = find_roll_dispatch(esd, cmd.index, None, depth - 1, seen)
                if sub:
                    return sub
        for _, nxt in branches(state):
            sub = find_roll_dispatch(esd, mid, nxt, depth - 1, seen)
            if sub:
                return sub
        return None
    best = None
    for sid in sorted(states):
        table = roll_dispatch(esd, mid, sid)
        if table and len(table["entries"]) > 1 and (best is None or len(table["entries"]) > len(best["entries"])):
            best = dict(table, machine=mid)
    return best


def _minus(piece, claimed, eps=0.01):
    """What is left of one interval after the intervals already claimed by earlier conditions are removed."""
    pieces = [piece]
    for lo, hi in claimed:
        nxt = []
        for a, b in pieces:
            if lo > a + eps:
                nxt.append((a, min(b, lo)))
            if hi < b - eps:
                nxt.append((max(a, hi), b))
            if not (lo > a + eps or hi < b - eps):
                continue
        pieces = [(a, b) for a, b in nxt if b - a > eps]
    return pieces


def distance_dispatch(esd):
    """Every state that splits the fight by distance: [(machine, state, [(near, far, branch state, test)])].

    Conditions are tried in order, so each one only really owns the part of its range that no condition above it
    already claimed (`test 7001 >= d` chains name one edge each; `test 7018(lo, hi)` chains can still overlap). A
    trailing `else` takes whatever is left. A band left with nothing is a duplicate of an earlier one behind an
    extra test (an HP check, say) and is kept with a zero-width range so the caller can see it."""
    out = []
    for mid, states in esd.state_machines.items():
        for sid, state in states.items():
            bands, claimed = [], []
            for node, nxt in branches(state):
                span = distance_range(node) if node is not None else None
                if span:
                    lo, hi = span[0], span[1]
                elif node == 1 and claimed:
                    lo, hi = 0.0, 999.0  # the trailing `else` band: everything not claimed yet
                else:
                    continue
                left = _minus((lo, hi), claimed)
                if left:
                    lo, hi = max(left, key=lambda p: p[1] - p[0])
                    claimed.append((lo, hi))
                else:
                    lo = hi = lo  # fully shadowed: a duplicate band behind another test
                bands.append((lo, hi, nxt, node))
            if len([b for b in bands if b[1] > b[0]]) > 1:
                out.append((mid, sid, bands))
    return out


# ======================================================================================================================
# the band table
# ======================================================================================================================
def partition(entries):
    """A roll dispatcher's conditions, in order, cut into the roll values each one actually catches.

    Conditions are tried top to bottom, so a condition only gets what the ones above it left. DS2 writes these two
    ways and the same rule reads both: disjoint ranges with gaps (`roll > 11 and roll < 25`, the gaps re-roll) and
    cumulative thresholds (`roll > 0 and roll < 60`, then `< 70`, then `< 80` - each catching the slice above the
    last). Returns (kept entries, dropped entries) - a dropped entry is either a repeat of one above it or the same
    table written again for another shared-flag value, which this reader does not follow."""
    out, ceiling, dropped = [], None, []
    for rlo, rhi, acts, guards in entries:
        lo = rlo if ceiling is None else max(rlo, ceiling + 1)
        ceiling = rhi if ceiling is None else max(ceiling, rhi)
        if lo > rhi:
            dropped.append((rlo, rhi, acts, guards))
            continue
        out.append((lo, rhi, acts, guards))
    return out, dropped


def main_script(chr_id):
    """The character's main AI script (the .esd with the most state machines)."""
    best = None
    for path in sorted((SRC / chr_id / "files").glob("ai*.esd")):
        try:
            esd = ds2_esd.load(path)
        except Exception:
            continue
        if best is None or len(esd.state_machines) > len(best[1].state_machines):
            best = (path.stem, esd)
    if best is None:
        raise FileNotFoundError(f"no readable ai*.esd under {SRC / chr_id / 'files'}")
    return best


def action_motion(behaviour, action):
    """('motion', GG) / ('combo', k, GG) / None for an ESD action id, through the behaviour's param rows."""
    if 0 <= action < 30:
        return {"kind": "motion", "action": action, "motion": action}
    if COMBO_BASE <= action < COMBO_BASE + MAX_COMBO:
        k = action - COMBO_BASE
        motion = params("EnemyComboBehaviorParam").get(behaviour, {}).get(f"combo{k}AttackMotionId", 0)
        if motion:
            return {"kind": "combo", "action": action, "combo": k, "motion": motion}
        return None
    return None


def weights(chr_id, behaviour=None, script=None, entry=None):
    """The battle loop's per-distance attack weights, read out of the EzState bytecode.

    Returns {'chr', 'script', 'behaviour', 'bands': [{'min_dist', 'max_dist', 'weights': {motion group: weight},
    'actions', 'conditional_on', 'reroll', 'unmapped'}], 'fallback': [...], 'notes': [...]}.
    `weights` is keyed by the EnemyBehavior* motion group (the GG of a65_GG_WRS0), which is what ds2_ai.py keys its
    attack heads on; combos that share a motion group have their roll ranges added together. `fallback` lists the
    bands that could not be read and must stay uniform; `conditional_on` lists the game-state tests that gate a
    branch and were NOT resolved - those weights only apply while the test passes.
    """
    name, esd = (script, ds2_esd.load(SRC / chr_id / "files" / f"{script}.esd")) if script else main_script(chr_id)
    if behaviour is None:
        ids = ds2_attacks.behaviour_ids(chr_id)
        behaviour = ids[0] if ids else int(chr_id[1:]) * 100
    execs = executors(esd)
    notes, fallback = [], []

    # the battle loop = the distance dispatcher whose bands resolve to the most actions
    best = None
    for mid, sid, bands in distance_dispatch(esd):
        if entry is not None and mid != entry:
            continue
        tables = [(lo, hi, find_roll_dispatch(esd, mid, tgt)) for lo, hi, tgt, _ in bands]
        score = sum(len(t["entries"]) for _, _, t in tables if t)
        if score and (best is None or score > best[0]):
            best = (score, mid, sid, bands, tables)
    if best is None:
        return {"chr": chr_id, "script": name, "behaviour": behaviour, "bands": [], "fallback": ["whole script"],
                "notes": ["no distance dispatcher with resolvable roll tables: weights stay uniform"]}
    _, mid, sid, bands, tables = best

    out_bands = []
    for (lo, hi, tgt, node), (_, _, table) in zip(bands, tables):
        span = (round(lo, 2), round(hi, 2))
        extra = sorted({f for f, _ in calls(node)} - {7001, 7018, 1, 2, 3}) if node is not None else []
        if hi <= lo:
            notes.append(f"a second table for distance {span[0]} m sits behind tests {extra} (machine {mid} state "
                         f"{tgt}): not read, the unconditional one is used")
            continue
        if table is None:
            fallback.append(f"band {span[0]}-{span[1]} m: no roll table behind it (machine {mid} state {tgt})")
            continue
        entries, dropped = partition(table["entries"])
        kept_guards = {g for e in entries for g in e[3]}
        alt = [d for d in dropped if set(d[3]) - kept_guards]
        if len(dropped) > len(alt):
            notes.append(f"band {span[0]}-{span[1]} m: {len(dropped) - len(alt)} roll range(s) repeat one above "
                         f"them in machine {table['machine']} state {table['state']} and never fire")
        if alt:
            notes.append(f"band {span[0]}-{span[1]} m: {len(alt)} roll range(s) are a second table behind tests "
                         f"{sorted({g for d in alt for g in d[3]})}: not read, the first table is used")
        if not entries:
            fallback.append(f"band {span[0]}-{span[1]} m: no reachable roll range (machine {table['machine']} "
                            f"state {table['state']})")
            continue
        die = table["die"] or (min(e[0] for e in entries), max(e[1] for e in entries))
        weight, actions, conditional, unmapped = Counter(), {}, {}, []
        for rlo, rhi, acts, guards in entries:
            width = rhi - rlo + 1
            resolved = [action_motion(behaviour, a) for a in acts]
            resolved = [r for r in resolved if r]
            if not resolved:
                unmapped.append({"roll": [rlo, rhi], "width": width, "action_ids": acts})
                continue
            for r in resolved:  # a branch that could go several ways splits its width
                weight[r["motion"]] += width / len(resolved)
                actions.setdefault(str(r["motion"]), []).append(r)
                if guards:
                    conditional.setdefault(str(r["motion"]), []).extend(guards)
        if not weight:
            fallback.append(f"band {span[0]}-{span[1]} m: no roll range resolved to an attack action")
            continue
        total = die[1] - die[0] + 1
        out_bands.append({
            "min_dist": span[0], "max_dist": span[1],
            "weights": {str(g): round(w) for g, w in sorted(weight.items())},
            "actions": {g: sorted({(a["kind"], a.get("combo", a["action"])) for a in v}) for g, v in actions.items()},
            "conditional_on": {g: sorted(set(v)) for g, v in conditional.items()},
            "reroll": round(100 * (1 - sum(weight.values()) / total)) if total else None,
            "unmapped": unmapped,
            "source": {"machine": table["machine"], "state": table["state"], "slot": table["slot"], "die": list(die)},
        })
    out_bands.sort(key=lambda b: b["min_dist"])
    # cross-check: every motion group read out of the script must have attack clips (a65_GG_...) on the character
    manifest = SRC / chr_id / "export/clips/manifest.json"
    if manifest.exists():
        clips = {c["anim_id"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        have = {c // 10000 % 100 for c in clips if c // 1000000 == 65}
        missing = sorted({int(g) for b in out_bands for g in b["weights"]} - have)
        if missing:
            notes.append(f"motion groups {missing} have no a65 clip on this character: their weights are dropped")
            for band in out_bands:
                for g in list(band["weights"]):
                    if int(g) in missing:
                        del band["weights"][g]
    gated = sorted({f for b in out_bands for v in b["conditional_on"].values() for f in v})
    if gated:
        notes.append(f"unresolved game-state tests gating some branches: {gated} - those weights hold only while the "
                     f"test passes; the roll range is counted in full because a failed test only re-rolls")
    if any(b["unmapped"] for b in out_bands):
        notes.append("action ids outside the motion-group (<30) and combo (50+) ranges are not mapped: see 'unmapped'")
    return {"chr": chr_id, "script": name, "behaviour": behaviour, "entry": {"machine": mid, "state": sid},
            "bands": out_bands, "fallback": fallback, "notes": list(dict.fromkeys(notes))}


# ======================================================================================================================
# the sampler (kept: it runs the script instead of reading it, useful to check the static read)
# ======================================================================================================================
class Run:
    """Executes a script: states run their enter commands, conditions are tested in order, sub-machines are called
    with their arguments and return through their (7, -1) pass commands. Unknown game-state tests return 0 ('nothing
    special happening') or a coin flip; the result counts how often a run had to guess."""

    def __init__(self, esd, distance, angle, groups, rng, unknown="zero"):
        self.esd, self.distance, self.angle, self.groups, self.rng = esd, distance, angle, groups, rng
        self.unknown = unknown
        self.slots, self.flags, self.guesses, self.result = {}, {}, 0, None

    def test(self, fid, args):
        if fid == 1:
            return self.slots.get(int(args[0]) if args else 0, 0)
        if fid in (2, 3):
            return 999.0
        if fid == 7001:
            return self.distance
        if fid == 7002:
            return self.angle
        if fid == 7018 and len(args) == 2:
            return int(args[0] <= self.distance <= args[1])
        if fid == 5900:  # shared flag written by command 1:5300
            return self.flags.get(int(args[0]) if args else 0, 0)
        if fid == 5004:  # the state command 5206 sets (the scripts set it and then wait for this to agree)
            return self.flags.get("5206", 0)
        self.guesses += 1
        if self.unknown == "zero":
            return 0
        return self.rng.random() < 0.5 and 1 or 0

    def eval(self, code, frame):
        stack, regs, i = [], [None] * 8, 0
        b = bytes(code)
        while i < len(b):
            op = b[i]
            if op <= 0x7F:
                stack.append(op - 64)
                i += 1
            elif op == 0x80:
                stack.append(struct.unpack_from("<f", b, i + 1)[0])
                i += 5
            elif op == 0x81:
                stack.append(struct.unpack_from("<d", b, i + 1)[0])
                i += 9
            elif op == 0x82:
                stack.append(struct.unpack_from("<i", b, i + 1)[0])
                i += 5
            elif 0x84 <= op <= 0x8A:
                n = op - 0x84
                args = stack[len(stack) - n:] if n else []
                del stack[len(stack) - n:]
                fid = stack.pop()
                stack.append(self.test(int(fid), args))
                i += 1
            elif op == 0x8D:
                stack.append(-stack.pop())
                i += 1
            elif 0x8C <= op <= 0x99:
                r, l = stack.pop(), stack.pop()
                if op == 0x8C: v = l + r
                elif op == 0x8E: v = l - r
                elif op == 0x8F: v = l * r
                elif op == 0x90: v = l / r if r else 0
                elif op == 0x91: v = int(l <= r)
                elif op == 0x92: v = int(l >= r)
                elif op == 0x93: v = int(l < r)
                elif op == 0x94: v = int(l > r)
                elif op == 0x95: v = int(l == r)
                elif op == 0x96: v = int(l != r)
                elif op == 0x98: v = int(bool(l) and bool(r))
                elif op == 0x99: v = int(bool(l) or bool(r))
                else: raise ValueError(f"EzState operator {op:#x}")
                stack.append(v)
                i += 1
            elif op == 0xA1:
                break
            elif op == 0xA5:
                end = i + 1
                while b[end:end + 2] != b"\0\0":
                    end += 2
                stack.append(b[i + 1:end].decode("utf-16-le", "replace"))
                i = end + 2
            elif op == 0xA6:
                i += 1
            elif 0xA7 <= op <= 0xAE:
                regs[op - 0xA7] = stack[-1]
                i += 1
            elif 0xAF <= op <= 0xB6:
                stack.append(regs[op - 0xAF])
                i += 1
            elif op == 0xB7:
                if not stack[-1]:
                    return 0
                i += 1
            elif op == 0xB8:
                k = int(stack.pop())
                stack.append(frame["args"][k] if k < len(frame["args"]) else 0)
                i += 1
            elif op == 0xB9:
                stack.append(frame.get("status", 0))
                i += 1
            elif op == 0xBA:
                stack.append(ONGOING)
                i += 1
            else:
                raise ValueError(f"EzState byte {op:#x}")
        return stack[-1] if stack else 0

    def commands(self, cmds, frame, stack):
        for c in cmds:
            args = [self.eval(a, frame) for a in c.args]
            if c.bank == 1 and c.index == 1 and len(args) >= 3:  # roll a random slot
                lo, hi = int(args[1]), int(args[2])
                self.slots[int(args[0])] = self.rng.randint(min(lo, hi), max(lo, hi))
            elif c.bank == 1 and c.index == 5300 and len(args) >= 2:  # write a shared flag
                self.flags[int(args[0])] = args[1]
            elif c.bank == 1 and c.index == 5206 and args:  # the state test 5004 reads back
                self.flags["5206"] = args[0]
            elif c.bank == 1 and c.index == 5204 and args:
                self.commit(int(args[0]), "request")
            elif c.bank == 6:
                if args and int(args[0]) in self.groups:
                    self.commit(int(args[0]), f"machine {c.index}")
                if self.result is None and c.index in self.esd.state_machines:
                    frame["status"] = ONGOING
                    stack.append({"machine": c.index, "state": None, "args": args, "parent": frame})
            elif c.bank == 7:  # return from the called machine
                frame["returned"] = args[0] if args else 1
            if self.result is not None:
                return

    def commit(self, action, how):
        if self.result is None and action in self.groups:
            self.result = (action, how)

    def step(self, stack):
        frame = stack[-1]
        states = self.esd.state_machines[frame["machine"]]
        if frame["state"] is None:
            frame["state"] = 0 if 0 in states else min(states)
            self.commands(states[frame["state"]].enter_commands, frame, stack)
            return
        if frame.get("status") is ONGOING:
            return  # a child runs
        state = states[frame["state"]]

        def pick(conds):
            for cond in conds:
                if self.eval(cond.test_ezl, frame):
                    if cond.subconditions:
                        sub = pick(cond.subconditions)
                        if sub is not None:
                            return sub
                        continue
                    return cond
            return None
        cond = pick(state.conditions)
        if cond is None:
            return
        self.commands(state.exit_commands, frame, stack)
        self.commands(cond.pass_commands, frame, stack)
        if "returned" in frame:  # this machine returned: resume the caller with its status
            stack.pop()
            parent = frame["parent"]
            if parent is not None:
                parent["status"] = frame["returned"]
            return
        if cond.next_state_id in states:
            frame["state"] = cond.next_state_id
            self.commands(states[cond.next_state_id].enter_commands, frame, stack)


def battle_loop(chr_id, script, groups, distances=(1.5, 4, 8, 15), runs=60):
    """The script's battle loop: the argument-free machine that commits to attacks most often over the distances."""
    esd = ds2_esd.load(SRC / chr_id / "files" / f"{script}.esd")
    best = None
    for m in sorted(esd.state_machines):
        code = [c for st in esd.state_machines[m].values() for cond in st.conditions for c in [cond.test_ezl]]
        if any(0xB8 in bytes(c) for c in code):
            continue  # uses MACHINE_ARGS: a callee, not a loop
        rows = sample_weights(chr_id, script, m, groups, distances=distances, runs=runs)
        score = sum(sum(r["weights"].values()) for r in rows) * len({k for r in rows for k in r["weights"]})
        if score and (best is None or score > best[0]):
            best = (score, m, rows)
    return best


def sample_weights(chr_id, script, entry, groups, distances=(0.5, 1.5, 2.5, 3.5, 5, 7, 10, 14, 20), runs=300,
                   angle=0.0, seed=1, unknown="zero"):
    esd = ds2_esd.load(SRC / chr_id / "files" / f"{script}.esd")
    rng = random.Random(seed)
    table = []
    for d in distances:
        hits, how, guesses, idle = Counter(), Counter(), 0, 0
        for _ in range(runs):
            run = Run(esd, d, angle, set(groups), rng, unknown)
            stack = [{"machine": entry, "state": None, "args": [], "parent": None}]
            for _ in range(MAX_STEPS):
                if run.result is not None or not stack:
                    break
                run.step(stack)
            guesses += run.guesses
            if run.result is None:
                idle += 1
                continue
            hits[run.result[0]] += 1
            how[run.result[1]] += 1
        table.append({"distance": d, "weights": dict(hits.most_common()), "no_attack": idle, "guessed_tests": round(guesses / runs, 1),
                      "via": dict(how.most_common(4))})
    return table


def main():
    if "--sample" in sys.argv:
        i = sys.argv.index("--sample")
        chr_id, script = sys.argv[1], sys.argv[i + 1]
        clips = {c["anim_id"] for c in read_json(SRC / chr_id / "export/clips/manifest.json")["clips"] if c["status"] == "ok"}
        groups = sorted({c // 10000 % 100 for c in clips if c // 1000000 == 65})
        esd = ds2_esd.load(SRC / chr_id / "files" / f"{script}.esd")
        entries = [int(sys.argv[i + 2])] if len(sys.argv) > i + 2 else sorted(m for m in esd.state_machines if m < 1000)
        for entry in entries:
            print("== entry", entry, "groups", groups)
            for row in sample_weights(chr_id, script, entry, groups):
                print(row)
        return
    for chr_id in sys.argv[1:]:
        table = weights(chr_id)
        print(f"\n==== {chr_id}  {table['script']}  behaviour {table['behaviour']}  entry {table.get('entry')}")
        for band in table["bands"]:
            print(f"  {band['min_dist']:>6.1f} - {band['max_dist']:<6.1f} m  weights {band['weights']}"
                  f"  reroll {band['reroll']}%  via machine {band['source']['machine']} state {band['source']['state']}")
            if band["conditional_on"]:
                print(f"           conditional_on {band['conditional_on']}")
            if band["unmapped"]:
                print(f"           unmapped {band['unmapped']}")
            print(f"           actions {band['actions']}")
        for line in table["fallback"]:
            print("  FALLBACK (uniform):", line)
        for line in table["notes"]:
            print("  note:", line)
        write_json(SRC / chr_id / "ai_weights.json", table)


if __name__ == "__main__":
    main()
