"""MONSTER HUNTER: WORLD think tables (.thk / .thklst) -> the runtime form Nightreign's DLL interprets, a readable dump
with node INDICES, and a Python reference interpreter used for offline simulation.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_think.py em002 [--dump] [--sim 600]

Execution model (Leviathon language reference + the AI editing tutorial, ezekial711 MonsterHunterWorldModding wiki):
- A context (thklst index: 0 Combat_Main, 1 Combat_Enter, 7 Rage_Enter, 9 / 10 Exhaust enter / end, ...) loads its THK
  and starts at that file's FIRST node. Context switches and interrupts (flinch, topple, status) always restart at the
  first node of the landing context; there is no return to the previous execution point.
- Nodes run segment by segment. Inside a segment: function (condition), flow control (if / elif / else / chance),
  action, call, directive. An inline function without flow control skips the rest of its segment when false.
- An action makes the monster perform it; the think waits until the action ends and continues with the same segment's
  call and then the next segment (a turn node followed by BITE_NO_BLEND, a tail spin followed by its distance-picked
  follow-up node).
- Calls push the position; `return` pops it and continues after the call; `repeat` restarts the current node; `reset`
  restarts at the context's first node. Reaching a node's end without a directive halts (here: reset next think).
- Local calls address nodes by INDEX in their file, external calls (thk 0x55 = the Global library) by node ID.
- Chance series: one branch runs, chosen with its percentage (the remainder: none).
- Registers: functions 0x80-0x93 unary on registers 0-19 (++ |- -- ## #- ||), 0x94-0xA7 binary (== >= > <= < != := +=
  -= *= /= %= #> #<), 0xA8-0xAF the two extended registers. Mutations return false, comparisons their result.
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_thk  # noqa: E402

GLOBAL = 55  # Global library file (thklst 55); extRefThkID holds 0x55 for it
CONTEXT_NAMES = {0: "Combat_Main", 1: "Combat_Enter", 2: "Search", 3: "Discover", 7: "Rage_Enter", 9: "Exhaust_Enter",
                 10: "Exhaust_End", 11: "Mount", 13: "Concealment", 15: "Non_Combat_Main", 17: "Combat_Area_Change",
                 18: "Non_Combat_Hit", 20: "Combat_Critical_HP", 23: "Combat_Turf_War_A", 29: "Target_Lost",
                 36: "Combat_Blinded", 37: "Combat_Blinded_Recovery", 50: "Combat_Turf_War_B", 55: "Global"}
UNARY = ["++", "|-", "--", "##", "#-", "||"]
BINARY = ["==", ">=", ">", "<=", "<", "!=", ":=", "+=", "-=", "*=", "/=", "%=", "#>", "#<"]


def register_op(fn):
    """(register index, unary?) for a register function, else None."""
    if 0x80 <= fn <= 0x93:
        return fn - 0x80, True
    if 0x94 <= fn <= 0xA7:
        return fn - 0x94, False
    if 0xA8 <= fn <= 0xAF:
        return 20 + (fn - 0xA8) // 2, (fn - 0xA8) % 2 == 0
    return None


def load(em):
    base = ROOT / f"extracted/mhw/files/em/{em}/00/data"
    contexts = mhw_thk.read_thklst(next(base.glob("*.thklst")))
    files = {}
    for path in sorted(base.glob(f"{em}_*.thk")):
        try:
            files[int(path.stem.split("_")[1])] = mhw_thk.read_thk(path)[1]
        except ValueError:
            continue  # em002_test.thk
    ctx = {}
    for i, p in enumerate(contexts):
        if p:
            ctx[i] = int(p.replace("\\", "/").split("_")[-1])
    return ctx, files


def export(em, action_names=None):
    """Runtime JSON: contexts (thklst index -> file), files (index -> nodes -> segments), all references resolved to
    (file, node index). Segment: [endRandom, flow, branch, function, p1, p2, call_file, call_node, action, a0..a4]."""
    ctx, files = load(em)
    gl = files.get(GLOBAL)
    gid = {}
    for k, (nid, _) in enumerate(gl or []):
        gid.setdefault(nid, k)
    out = {}
    for fi, nodes in files.items():
        rows = []
        for nid, segs in nodes:
            row = []
            for s in segs:
                cf, cn = -1, -1
                if s.ext_thk >= 0 and s.ext_node >= 0:
                    cf, cn = GLOBAL, gid.get(s.ext_node, -1)
                elif s.local_node >= 0:
                    cf, cn = fi, s.local_node
                r = s.raw
                row.append([s.end_random, s.flow, s.branch, s.function, s.p1, s.p2, cf, cn, s.action,
                            *s.action_params, r[11 + 10], r[11 + 11]])
            rows.append({"id": nid, "segments": row})
        out[str(fi)] = rows
    import mhw_roster  # the monster's own action names (Leviathon ActionDumps by MonsterType)
    names = action_names or mhw_thk.action_names(mhw_roster.action_table(em))
    return {"em": em, "contexts": {str(k): v for k, v in ctx.items()}, "files": out,
            "action_names": {str(k): v for k, v in sorted(names.items())}}


def dump(data, fnames=None):
    fnames = fnames or mhw_thk.function_names()
    anames = {int(k): v for k, v in data["action_names"].items()}
    lines = []
    for fi, nodes in sorted(data["files"].items(), key=lambda x: int(x[0])):
        ctxs = [CONTEXT_NAMES.get(int(c), c) for c, f in data["contexts"].items() if f == int(fi)]
        lines.append(f"===== thk{int(fi):02d} {'/'.join(map(str, ctxs))}")
        for k, node in enumerate(nodes):
            lines.append(f"#{k} (id {node['id']}):")
            depth = 1
            for er, flow, br, fn, p1, p2, cf, cn, act, a0, a1, a2, a3, a4 in node["segments"]:
                if er == 1:
                    lines.append("  end")
                    continue
                if br in (4, 8, 1, 0x10) or er in (0xC0, 0x80):
                    depth = max(1, depth - 1)
                head = {2: "if", 4: "elif" if fn > 2 else "else", 8: "endif", 0x10: "endall", 1: "endchance"}.get(br, "")
                if er == 0x40:
                    head = f"chance {p1}"
                elif er in (0xC0, 0x80):
                    head = f"orchance {p1}"
                cond = ""
                if fn > 2 and er not in (0x40, 0xC0, 0x80):
                    reg = register_op(fn)
                    if reg:
                        cond = f"r{reg[0]} {UNARY[p1] if reg[1] else BINARY[p1 % len(BINARY)]}" + ("" if reg[1] else f" {p2}")
                    else:
                        cond = f"[{fn:X}] {fnames.get(fn, '?')} p1={p1} p2={p2}"
                txt = " ".join(x for x in (head, cond) if x)
                if act > 0:
                    txt += f" -> {anames.get(act, act)}" + (f"({a0},{a1},{a2};{a3},{a4})" if any((a0, a1, a2, a3, a4)) else "")
                if cf >= 0:
                    txt += f" => {'G' if cf == GLOBAL else 'L'}#{cn}"
                txt += {4: " ;repeat", 8: " ;return", 0x80: " ;reset"}.get(flow, "")
                lines.append("  " * depth + txt.strip())
                if br in (2, 4) or er in (0x40, 0xC0, 0x80):
                    depth += 1
    return "\n".join(lines)


class Think:
    """Reference interpreter (the DLL's src/lab/mhw_think.cpp follows it line by line). `world.condition(fn, p1, p2)`
    answers non-register functions; registers and timers live here (timer unit: 1/100 s)."""

    def __init__(self, data, world, rng=None, transient=(), roll=None):
        self.files = {int(k): v for k, v in data["files"].items()}
        self.contexts = {int(k): v for k, v in data["contexts"].items()}
        self.world, self.rng = world, rng or random.Random(1)
        self.roll = roll or (lambda: self.rng.random() * 100)
        self.transient = set(transient)
        self.reg, self.timer = [0] * 24, [0.0] * 24
        self.restarted = False
        self.enter(1)

    def restart(self):
        self.restarted = True
        self.enter(0 if self.context in self.transient else self.context)

    def enter(self, context):
        self.context = context if context in self.contexts else 0
        self.file = self.contexts[self.context]
        self.node, self.seg, self.stack = 0, 0, []
        self.ifs, self.chances, self.resume = [], [], None

    def _register(self, fn, p1, p2, now):
        r, unary = register_op(fn)
        if unary:
            op = UNARY[p1 % len(UNARY)]
            if op == "++": self.reg[r] += 1
            elif op == "|-": self.reg[r] = 0
            elif op == "--": self.reg[r] -= 1
            elif op == "##": self.timer[r] = now
            elif op == "#-": self.reg[r] = int((now - self.timer[r]) * 100)
            elif op == "||": self.reg[r] = abs(self.reg[r])
            return False
        op = BINARY[p1 % len(BINARY)]
        v = self.reg[r]
        if op in ("==", ">=", ">", "<=", "<", "!="):
            return {"==": v == p2, ">=": v >= p2, ">": v > p2, "<=": v <= p2, "<": v < p2, "!=": v != p2}[op]
        if op == "#>": return (now - self.timer[r]) * 100 > p2
        if op == "#<": return (now - self.timer[r]) * 100 < p2
        if op == ":=": self.reg[r] = p2
        elif op == "+=": self.reg[r] += p2
        elif op == "-=": self.reg[r] -= p2
        elif op == "*=": self.reg[r] *= p2
        elif op == "/=": self.reg[r] = int(self.reg[r] / p2) if p2 else self.reg[r]
        elif op == "%=": self.reg[r] = self.reg[r] % p2 if p2 else self.reg[r]
        return False

    def _eval(self, fn, p1, p2, now):
        if fn <= 2:
            return True
        if register_op(fn):
            return self._register(fn, p1, p2, now)
        return bool(self.world.condition(fn, p1, p2))

    @staticmethod
    def _scan(segs, k, stop):
        """First index >= k at nesting depth 0 whose segment satisfies stop(er, br) (nested if / chance skipped)."""
        di = dc = 0
        while k < len(segs):
            er, br = segs[k][0], segs[k][2]
            if er == 1:
                return k
            if di == 0 and dc == 0 and stop(er, br):
                return k
            if br == 2: di += 1
            elif br == 8 and di: di -= 1
            elif br == 0x10: di = 0
            if er == 0x40: dc += 1
            elif br == 1 and dc: dc -= 1
            k += 1
        return k

    def step_segment(self, segs, k, now):
        """Flow control of segment k: True = its body (action / call / directive) runs, False = skip the body,
        None = the position was moved."""
        er, flow, br, fn, p1, p2 = segs[k][:6]
        if er == 0x40:
            self.chances.append([self.roll(), 0.0, False])
        if er in (0x40, 0xC0, 0x80):
            c = self.chances[-1] if self.chances else [0, 0, True]
            if c[2]:  # a branch already ran: jump to the end of the series
                self.seg = self._scan(segs, k + 1, lambda e, b: b == 1)
                return None
            c[1] += p1
            if c[0] >= c[1]:
                self.seg = self._scan(segs, k + 1, lambda e, b: b == 1 or e in (0xC0, 0x80))
                return None
            c[2] = True
            return True
        if br == 1:
            if self.chances: self.chances.pop()
            return True
        if br == 2:
            ok = self._eval(fn, p1, p2, now)
            self.ifs.append(ok)
            if not ok:
                self.seg = self._scan(segs, k + 1, lambda e, b: b in (4, 8, 0x10))
                return None
            return True
        if br == 4:
            if not self.ifs or self.ifs[-1]:
                self.seg = self._scan(segs, k + 1, lambda e, b: b in (8, 0x10))
                return None
            if not self._eval(fn, p1, p2, now):
                self.seg = self._scan(segs, k + 1, lambda e, b: b in (4, 8, 0x10))
                return None
            self.ifs[-1] = True
            return True
        if br == 8:
            if self.ifs: self.ifs.pop()
            return True
        if br == 0x10:
            self.ifs.clear()
            return True
        return self._eval(fn, p1, p2, now) if fn > 2 else True

    def next_action(self, now, budget=5000):
        """Run until an action is issued: (action id, params), or None when the context halted without one."""
        restarts = 0
        self.restarted = False

        def restarted():
            nonlocal restarts
            if not self.restarted:
                return False
            self.restarted = False
            restarts += 1
            return restarts >= 2
        while budget > 0:
            budget -= 1
            if self.resume is not None:  # the action of segment k ended: its call, then its directive
                k = self.resume
                self.resume = None
                segs = self.files[self.file][self.node]["segments"]
                if k < len(segs) and not self._tail(segs, k):
                    self.seg = k + 1
                if restarted():
                    return None
                continue
            segs = self.files[self.file][self.node]["segments"]
            if self.seg >= len(segs) or segs[self.seg][0] == 1:  # node end without a directive
                if self.stack:  # a callee that simply ends hands back to its caller
                    self._pop()
                    if restarted():
                        return None
                    continue
                self.restart()
                if restarted():
                    return None
                continue
            k = self.seg
            run = self.step_segment(segs, k, now)
            if run is None:
                continue
            if not run:
                self.seg = k + 1
                continue
            act = segs[k][8]
            if act > 0:
                self.resume = k
                return act, tuple(segs[k][9:14])
            if not self._tail(segs, k):
                self.seg = k + 1
            if restarted():
                return None
        raise RuntimeError("think loop without an action (budget)")

    def _pop(self):
        f, n, k, ifs, ch = self.stack.pop()
        self.file, self.node, self.ifs, self.chances = f, n, ifs, ch
        segs = self.files[f][n]["segments"]
        if not self._directive(segs[k][1]):  # the call's own directive runs after the callee returns
            self.seg = k + 1

    def _tail(self, segs, k):
        """Call + directive of segment k. True when the position changed."""
        flow, cf, cn = segs[k][1], segs[k][6], segs[k][7]
        if cf >= 0 and cn >= 0:
            if len(self.stack) > 64:
                raise RuntimeError("think call stack overflow")
            self.stack.append((self.file, self.node, k, self.ifs, self.chances))
            self.file, self.node, self.seg, self.ifs, self.chances = cf, cn, 0, [], []
            return True
        return self._directive(flow)

    def _directive(self, flow):
        if flow == 8:  # return
            if not self.stack:
                self.restart()
            else:
                self._pop()
            return True
        if flow == 4:  # repeat
            self.seg, self.ifs, self.chances = 0, [], []
            return True
        if flow == 0x80:  # reset
            self.restart()
            return True
        return False


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="?", default="em002")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    data = export(a.em)
    out = Path(a.out) if a.out else ROOT / f"extracted/mhw/thk_dump/{a.em}/think.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, separators=(",", ":")))
    if a.dump:
        (out.parent / "think_dump.txt").write_text(dump(data))
    print(out, sum(len(v) for v in data["files"].values()), "nodes")
