"""Path-wise evaluation of DARK SOULS III battle goal functions (Lua 5.0 listings from tools/convert/lua50_dis.py).

A small abstract interpreter, not a decompiler: it walks every control-flow path of one function (Activate or an
ActNN) and records, per path, its probability, the distance / HP ranges it requires, and what it does:
  - Activate: the act weights handed to Common_Battle_Activate (SETTABLE weights[n] = w on that path)
  - ActNN:    the AddSubGoal calls in order (goal name, animation id, success distance) and Approach_* distances
Values the source game computes at runtime are modelled explicitly:
  GetRandam_Int / _Float      a uniform random variable; comparisons split its interval (exact branch probabilities)
  GetDist(TARGET_ENE_0)        the target distance; comparisons split the path's distance interval (no probability)
  GetHpRate(TARGET_SELF)       uniform over the phase's HP range given in the context
  GetNpcThinkParamID           the variant's think id (context);  HasSpecialEffectId(TARGET_SELF, id): context effects
  GetMapHitRadius(TARGET_SELF) the NpcParam hit radius (context); Get/SetStringIndexedNumber: per path
  SetCoolTime(.., anim, s, odds) the odds (the clip's cooldown is recorded as an event)
  anything else                unknown: both branches, probability 1/2 each; target-direction tests are recorded so a
                               caller can separate attacks the source only uses behind / beside the target
Paths below MIN_PROB or beyond MAX_PATHS are dropped and counted (never silently).
"""
import ast
import re

MIN_PROB = 1e-4
MAX_PATHS = 20000
INS = re.compile(r"^\s*(\d+) \[[^\]]*\] (\w+) ?(.*)$")


class Var:
    """Symbolic value: kind 'rand' (interval), 'dist', 'hp', or 'unknown' (description)."""
    __slots__ = ("kind", "id", "desc", "lo", "hi", "integer", "p", "side", "dist")

    def __init__(self, kind, vid=0, desc="", lo=0.0, hi=0.0, integer=False, p=0.5, side=None, dist=None):
        self.kind, self.id, self.desc, self.lo, self.hi, self.integer = kind, vid, desc, lo, hi, integer
        # unknown predicates: prior probability of being true, target side ('front' / 'side' / 'rear') and the
        # distance range a true result implies (InsideRange's min / max distance)
        self.p, self.side, self.dist = p, side, dist

    def __repr__(self):
        return f"<{self.kind} {self.desc or self.id}>"


class Path:
    __slots__ = ("pc", "regs", "prob", "rand", "dist", "hp", "events", "tables", "dirs", "strings", "weights", "steps")

    def __init__(self):
        self.pc, self.regs, self.prob = 0, {}, 1.0
        self.rand, self.dist, self.hp = {}, (0.0, 999.0), (0.0, 1.0)
        self.events, self.tables, self.dirs, self.strings, self.weights, self.steps = [], {}, [], {}, None, 0

    def fork(self):
        p = Path()
        p.pc, p.regs, p.prob = self.pc, dict(self.regs), self.prob
        p.rand, p.dist, p.hp = dict(self.rand), self.dist, self.hp
        p.events, p.tables = list(self.events), {k: dict(v) for k, v in self.tables.items()}
        p.dirs, p.strings, p.weights, p.steps = list(self.dirs), dict(self.strings), self.weights, self.steps
        return p


def parse(body):
    """(constants, [(op, operand text)]) of one function body from bb_ai.functions()."""
    consts = []
    m = re.search(r"constants: (\[.*\])", body)
    if m:
        try:
            consts = ast.literal_eval(m[1])
        except (ValueError, SyntaxError):
            consts = []
    code = []
    for line in body.splitlines():
        mm = INS.match(line)
        if mm and int(mm[1]) == len(code):
            code.append((mm[2], mm[3]))
    return consts, code


def literal(text):
    text = text.strip()
    if text.startswith("r") and text[1:].isdigit():
        return ("reg", int(text[1:]))
    try:
        return ("const", ast.literal_eval(text))
    except (ValueError, SyntaxError):
        return ("const", text)


def rk(path, operand):
    kind, v = literal(operand)
    return path.regs.get(v) if kind == "reg" else v


def truth(v):
    if isinstance(v, Var):
        return None
    return v not in (None, False)


def is_target(v, name):
    return isinstance(v, tuple) and v == ("G", name)


class Context:
    """numbers: AI number slots (GetNumber / SetNumber) in steady combat, e.g. {0: 1.0} once an opening act ran."""
    def __init__(self, think=0, effects=(), radius=0.0, hp=(0.0, 1.0), strings=None, numbers=None):
        self.think, self.effects, self.radius, self.hp = think, set(effects), radius, hp
        self.strings, self.numbers = dict(strings or {}), dict(numbers or {})


def steady_numbers(funcs):
    """AI number slots as acts leave them: the last SetNumber(slot, value) any non-Initialize function performs."""
    out = {}
    for name, body in funcs.items():
        if name in ("Initialize", "Activate"):
            continue
        for slot, value in re.findall(r"SELF r(?:\d+) = r\d+\['SetNumber'\]\s*\n\s*\d+ \[\?\] LOADK r\d+ (-?[\d.]+)\s*\n"
                                      r"\s*\d+ \[\?\] LOADK r\d+ (-?[\d.]+)", body):
            out[float(slot)] = float(value)
    return out


DIRECTION_CALLS = {"InsideRange", "InsideDir", "IsInsideTarget", "IsInsideTargetEx", "IsInsideTargetCustom", "IsTargetInSight"}
DIRS = {"AI_DIR_TYPE_F": 0.0, "AI_DIR_TYPE_B": 180.0, "AI_DIR_TYPE_L": -90.0, "AI_DIR_TYPE_R": 90.0}
# Priors for runtime states the evaluator cannot know (probability that the predicate is true).
PRIORS = {"HasSpecialEffectAttribute": 0.05, "IsTargetGuard": 0.2, "IsActiveGoal": 0.1, "IsFinishTimer": 0.5,
          "HasSpecialEffectId": 0.1, "IsTargetOutOfRangeInterruptSlot": 0.1, "IsInterupt": 0.1, "IsLadderAct": 0.0,
          "IsRiding": 0.0, "IsTargetRiding": 0.0, "IsLanding": 0.0, "IsOnNearMesh": 1.0, "IsExistMeshOnLine": 0.9}


def side_of(angle):
    a = abs(((angle + 180.0) % 360.0) - 180.0)
    return "front" if a < 60 else "rear" if a > 120 else "side"


def direction(name, args):
    """Unknown predicate for a target-direction test with a cone prior and the implied distance range."""
    desc = f"dir:{name}:{[x[1] if isinstance(x, tuple) else x for x in args]}"
    nums = [x for x in args if isinstance(x, float)]
    dir_name = next((x[1] for x in args if isinstance(x, tuple) and x[1] in DIRS), None)
    if name == "InsideRange" and len(nums) >= 2:   # InsideRange(ai, goal, angle, width, min dist, max dist)
        lo = nums[2] if len(nums) > 2 and nums[2] >= 0 else 0.0
        hi = nums[3] if len(nums) > 3 and nums[3] >= 0 else 999.0
        return Var("unknown", desc=desc, p=min(1.0, nums[1] / 360.0), side=side_of(nums[0]), dist=(lo, hi))
    if dir_name is not None and nums:            # IsInsideTarget(target, AI_DIR_TYPE_x, cone width)
        return Var("unknown", desc=desc, p=min(1.0, nums[0] / 360.0), side=side_of(DIRS[dir_name]))
    return Var("unknown", desc=desc, p=0.5)


def call(path, ctx, fn, args, counter):
    """Abstract result of one call; records events on the path."""
    kind, name = (fn[0], fn[1]) if isinstance(fn, tuple) else ("?", str(fn))
    a = args
    if kind == "M":
        if name in ("GetRandam_Int", "GetRandam_Float") and len(a) >= 2 and all(isinstance(x, float) for x in a[:2]):
            counter[0] += 1
            v = Var("rand", counter[0], name, a[0], a[1], name.endswith("Int"))
            path.rand[v.id] = (a[0], a[1])
            return v
        if name == "GetDist" and a and is_target(a[0], "TARGET_ENE_0"):
            return Var("dist")
        if name == "GetHpRate" and a and is_target(a[0], "TARGET_SELF"):
            return Var("hp")
        if name == "GetNpcThinkParamID":
            return float(ctx.think)
        if name == "HasSpecialEffectId" and len(a) >= 2 and is_target(a[0], "TARGET_SELF") and isinstance(a[1], float):
            return int(a[1]) in ctx.effects
        if name == "HasSpecialEffectId":
            return Var("unknown", desc=f"call:HasSpecialEffectId:{a[1] if len(a) > 1 else '?'}", p=PRIORS["HasSpecialEffectId"])
        if name == "GetMapHitRadius" and a and is_target(a[0], "TARGET_SELF"):
            return float(ctx.radius)
        if name == "GetStringIndexedNumber" and a and isinstance(a[0], str):
            return float(path.strings.get(a[0], ctx.strings.get(a[0], 0.0)))
        if name == "SetStringIndexedNumber" and len(a) >= 2 and isinstance(a[0], str):
            if isinstance(a[1], float):
                path.strings[a[0]] = a[1]
            return None
        if name == "GetNumber" and a and isinstance(a[0], float):
            key = ("num", a[0])
            if key in path.strings:
                return path.strings[key]
            if a[0] in ctx.numbers:
                return ctx.numbers[a[0]]
            return Var("unknown", desc=f"call:GetNumber:{a[0]}", p=0.5)
        if name == "SetNumber" and len(a) >= 2 and isinstance(a[0], float) and isinstance(a[1], float):
            path.strings[("num", a[0])] = a[1]
            return None
        if name == "AddSubGoal":
            goal = a[0][1] if a and isinstance(a[0], tuple) and a[0][0] == "G" else str(a[0] if a else "?")
            path.events.append({"call": "AddSubGoal", "goal": goal, "args": [x if isinstance(x, (float, str, bool)) or x is None
                                                                             else repr(x) for x in a[1:]]})
            return None
        if name in DIRECTION_CALLS:
            return direction(name, a)
        return Var("unknown", desc=f"call:{name}", p=PRIORS.get(name, 0.5))
    if kind == "G":
        if name.startswith("Approach") or name.startswith("Approach_or_Leave"):
            dists = [x for x in a[2:] if isinstance(x, float)]
            path.events.append({"call": name, "args": [x if isinstance(x, (float, str, bool)) else repr(x) for x in a[2:]],
                                "stop": dists[0] if dists else None})
            return None
        if name == "SetCoolTime" and len(a) >= 5:
            # common_func_FDP.SetCoolTime returns argument 6 while cooling,
            # argument 5 otherwise. The cooled weight is often 1, not zero.
            if isinstance(a[2], float) and isinstance(a[3], float):
                path.events.append({"call": "SetCoolTime", "anim": int(a[2]), "seconds": a[3],
                                    "weight": a[4] if isinstance(a[4], (float, int)) else 0,
                                    "cooled_weight": a[5] if len(a) > 5 and isinstance(a[5], (float, int)) else 0})
            return a[4]
        if name == "Common_Battle_Activate":
            table = next((x for x in a[2:] if isinstance(x, tuple) and x[0] == "T"), None)
            if table is not None:
                path.weights = dict(path.tables.get(table[1], {}))
            return None
        if name in DIRECTION_CALLS:
            return direction(name, a[2:])
        return Var("unknown", desc=f"call:{name}", p=PRIORS.get(name, 0.5))
    return Var("unknown", desc="call:?")


def compare(op, x, y):
    """True / False for concrete values, else None."""
    if isinstance(x, Var) or isinstance(y, Var):
        return None
    try:
        return {"EQ": x == y, "LT": x < y, "LE": x <= y}[op]
    except TypeError:
        return False if op == "EQ" else None


def split_interval(op, var_left, lo, hi, k, integer):
    """((true lo, hi), (false lo, hi)) of var for 'var op k' (var_left) or 'k op var'."""
    eps = 1.0 if integer else 1e-9
    if op == "EQ":
        t = (k, k) if lo <= k <= hi else None
        return t, (lo, hi)  # the false part is the whole interval minus a point
    if var_left:   # var < k / var <= k
        top = k - eps if op == "LT" else k
        return ((lo, min(hi, top)) if lo <= min(hi, top) else None,
                (max(lo, top + eps), hi) if max(lo, top + eps) <= hi else None)
    bottom = k + eps if op == "LT" else k   # k < var / k <= var
    return ((max(lo, bottom), hi) if max(lo, bottom) <= hi else None,
            (lo, min(hi, bottom - eps)) if lo <= min(hi, bottom - eps) else None)


def size(iv, integer):
    if iv is None:
        return 0.0
    return (iv[1] - iv[0] + 1) if integer else max(iv[1] - iv[0], 1e-9)


def branch(path, op, x, y, ctx):
    """[(path, outcome)] for a comparison; splits symbolic operands."""
    c = compare(op, x, y)
    if c is not None:
        return [(path, c)]
    var, k, left = (x, y, True) if isinstance(x, Var) else (y, x, False)
    if isinstance(var, Var) and isinstance(k, float) and var.kind == "rand":
        lo, hi = path.rand[var.id]
        t, f = split_interval(op, left, lo, hi, k, var.integer)
        whole = size((lo, hi), var.integer)
        out = []
        for iv, outcome in ((t, True), (f, False)):
            if iv is None:
                continue
            p = path.fork()
            share = size(iv, var.integer) / whole if not (op == "EQ" and not outcome) else 1 - size(t, var.integer) / whole
            p.prob *= share
            if not (op == "EQ" and not outcome):
                p.rand[var.id] = iv
            out.append((p, outcome))
        return out
    if isinstance(var, Var) and isinstance(k, float) and var.kind in ("dist", "hp"):
        lo, hi = path.dist if var.kind == "dist" else path.hp
        t, f = split_interval(op, left, lo, hi, k, False)
        out = []
        for iv, outcome in ((t, True), (f, False)):
            if iv is None or iv[1] - iv[0] < 0:
                continue
            p = path.fork()
            if var.kind == "dist":
                p.dist = iv
            else:
                p.prob *= size(iv, False) / max(size((lo, hi), False), 1e-9)
                p.hp = iv
            out.append((p, outcome))
        return out
    if isinstance(var, Var) and isinstance(k, bool) and op == "EQ":   # 'pred == false' / 'pred == true'
        return [(p, value == k) for p, value in predicate(path, var)]
    out = []
    for outcome in (True, False):
        p = path.fork()
        p.prob *= 0.5
        p.dirs.append((None, outcome, f"{op} {var!r} vs {k!r}"))
        out.append((p, outcome))
    return out


def predicate(path, v):
    """[(path, truth value)] of an unknown predicate, with its prior, recorded side and implied distance range."""
    prior = v.p if isinstance(v, Var) else 0.5
    out = []
    for value in (True, False):
        share = prior if value else 1.0 - prior
        if share <= 0:
            continue
        p = path.fork()
        p.prob *= share
        p.dirs.append((v.side if isinstance(v, Var) else None, value, v.desc if isinstance(v, Var) else repr(v)))
        if isinstance(v, Var) and v.dist and value:
            lo, hi = max(p.dist[0], v.dist[0]), min(p.dist[1], v.dist[1])
            if lo > hi:
                continue
            p.dist = (lo, hi)
        out.append((p, value))
    return out or [(path.fork(), False)]


def run(body, ctx, max_paths=MAX_PATHS):
    """Every terminated path of one function body: list of Path, plus a report of dropped paths."""
    consts, code = parse(body)
    start = Path()
    start.hp = ctx.hp
    start.regs = {0: ("O", "ai"), 1: ("O", "goal"), 2: ("O", "param")}
    queue, done, dropped, counter, tables = [start], [], {"low_probability": 0, "path_limit": 0, "loops": 0}, [0], [0]
    while queue:
        path = queue.pop()
        alive = True
        while alive:
            if path.pc >= len(code):
                done.append(path)
                break
            path.steps += 1
            if path.steps > 4000:
                dropped["loops"] += 1
                break
            op, text = code[path.pc]
            nxt = path.pc + 1
            r = path.regs
            if op == "MOVE":
                a, b = (int(x) for x in re.findall(r"[ab](\d+)", text)[:2])
                r[a] = r.get(b)
            elif op == "LOADK":
                m = re.match(r"r(\d+) (.*)$", text)
                r[int(m[1])] = ast.literal_eval(m[2])
            elif op == "LOADBOOL":
                a, b, c = (int(x) for x in re.findall(r"[abc](\d+)", text))
                r[a] = bool(b)
                if c:
                    nxt = path.pc + 2
            elif op == "LOADNIL":
                a, b, _ = (int(x) for x in re.findall(r"[abc](\d+)", text))
                for i in range(a, b + 1):
                    r[i] = None
            elif op == "GETGLOBAL":
                m = re.match(r"r(\d+) '(\w+)'", text)
                r[int(m[1])] = ("G", m[2])
            elif op in ("GETTABLE", "SELF"):
                m = re.match(r"r(\d+) = r(\d+)\[(.*)\]$", text)
                a, b, key = int(m[1]), int(m[2]), rk(path, m[3])
                obj = r.get(b)
                if op == "SELF":
                    r[a + 1] = obj
                    r[a] = ("M", key) if isinstance(key, str) else Var("unknown", desc="method")
                elif isinstance(obj, tuple) and obj[0] == "T":
                    # Common_Clear_Param zero-fills the act tables: an unset entry reads as 0
                    r[a] = path.tables.get(obj[1], {}).get(key, 0.0)
                else:
                    r[a] = Var("unknown", desc=f"index:{key}")
            elif op == "SETTABLE":
                m = re.match(r"r(\d+)\[(.*)\] = (.*)$", text)
                obj = r.get(int(m[1]))
                if isinstance(obj, tuple) and obj[0] == "T":
                    path.tables.setdefault(obj[1], {})[rk(path, m[2])] = rk(path, m[3])
            elif op == "NEWTABLE":
                a = int(re.findall(r"a(\d+)", text)[0])
                tables[0] += 1
                r[a] = ("T", tables[0])
                path.tables[tables[0]] = {}
            elif op in ("ADD", "SUB", "MUL", "DIV", "POW"):
                m = re.match(r"r(\d+) = (.*) , (.*)$", text)
                x, y = rk(path, m[2]), rk(path, m[3])
                if isinstance(x, float) and isinstance(y, float):
                    try:
                        r[int(m[1])] = {"ADD": x + y, "SUB": x - y, "MUL": x * y, "DIV": x / y if y else 0.0, "POW": x ** y}[op]
                    except OverflowError:
                        r[int(m[1])] = Var("unknown", desc="overflow")
                else:
                    r[int(m[1])] = Var("unknown", desc=f"arith:{op}")
            elif op == "UNM":
                a, b, _ = (int(x) for x in re.findall(r"[abc](\d+)", text))
                r[a] = -r[b] if isinstance(r.get(b), float) else Var("unknown", desc="unm")
            elif op == "NOT":
                a, b, _ = (int(x) for x in re.findall(r"[abc](\d+)", text))
                t = truth(r.get(b))
                r[a] = (not t) if t is not None else Var("unknown", desc="not")
            elif op == "CONCAT":
                a = int(re.findall(r"a(\d+)", text)[0])
                r[a] = Var("unknown", desc="concat")
            elif op == "JMP":
                nxt = int(text.split("->")[1])
            elif op in ("EQ", "LT", "LE"):
                m = re.match(r"(not )?(.*) vs (.*)$", text)
                flag = m[1] is None   # lua50_dis prints 'not' when A == 0
                outcomes = branch(path, op, rk(path, m[2]), rk(path, m[3]), ctx)
                for p, outcome in outcomes[1:]:
                    p.pc = path.pc + (1 if outcome == flag else 2)
                    queue.append(p)
                path, outcome = outcomes[0]
                nxt = path.pc + (1 if outcome == flag else 2)
            elif op == "TEST":
                a, b, c = (int(x) for x in re.findall(r"[abc](\d+)", text))
                v = path.regs.get(b)
                t = truth(v)
                if t is None:
                    alts = predicate(path, v)
                    for p, outcome in alts[1:]:
                        if outcome == bool(c):
                            p.regs[a] = v
                        p.pc = path.pc + (1 if outcome == bool(c) else 2)
                        queue.append(p)
                    path, t = alts[0]
                if t == bool(c):
                    path.regs[a] = v
                    nxt = path.pc + 1
                else:
                    nxt = path.pc + 2
            elif op == "CALL":
                m = re.match(r"r(\d+)\((\d+|var) args\) -> (\d+|var) results", text)
                a = int(m[1])
                n = int(m[2]) if m[2] != "var" else 0
                fn = r.get(a)
                args = [r.get(a + 1 + i) for i in range(n)]
                if isinstance(fn, tuple) and fn[0] == "M":
                    args = args[1:]   # SELF put the object in a + 1
                res = call(path, ctx, fn, args, counter)
                r[a] = res
                if m[3] == "var" or (m[3].isdigit() and int(m[3]) > 1):
                    for i in range(1, 4):
                        r[a + i] = Var("unknown", desc="multi")
            elif op in ("RETURN", "TAILCALL"):
                if op == "TAILCALL":
                    a = int(re.findall(r"a(\d+)", text)[0])
                    fn = r.get(a)
                    n = int(re.findall(r"b(\d+)", text)[0]) - 1
                    args = [r.get(a + 1 + i) for i in range(max(0, n))]
                    if isinstance(fn, tuple) and fn[0] == "M":
                        args = args[1:]
                    call(path, ctx, fn, args, counter)
                done.append(path)
                break
            elif op in ("FORLOOP", "TFORLOOP", "TFORPREP"):
                dropped["loops"] += 1
                alive = False
                break
            elif op in ("CLOSURE", "GETUPVAL", "SETUPVAL", "SETGLOBAL", "SETLIST", "SETLISTO", "CLOSE"):
                if op in ("CLOSURE", "GETUPVAL"):
                    r[int(re.findall(r"r?a?(\d+)", text)[0])] = Var("unknown", desc=op.lower())
            path.pc = nxt
            if path.prob < MIN_PROB:
                dropped["low_probability"] += 1
                alive = False
        if len(done) + len(queue) > max_paths:
            dropped["path_limit"] += len(queue)
            break
    return done, dropped
