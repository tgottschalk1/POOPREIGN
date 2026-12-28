"""Which monster states (think condition 0x101, the monster's state register) gate which actions, per monster.

The think tables branch on [101] p1=N (Nergigante's spike level, Paolumu's balloon, Jyuratodus's mud coat,
Tobi-Kadachi on a tree, ...). The DLL pins the register at ai.json `mhw.states` (default 0) unless a `mhw.modes`
entry drives it, so every branch that needs another value never runs. This lists, for each value, the actions issued
under branches requiring it (directly or through the Global nodes they call), from extracted/mhw/thk_dump/<em>.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_states.py [em103 ...] [--fn 101]
"""
import argparse
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DUMP = ROOT / "extracted/mhw/thk_dump"
IF = re.compile(r"^(\s*)(if|elif) \[([0-9A-F]+)\][^p]*p1=(-?\d+)")
ELSE = re.compile(r"^(\s*)(else|endif)\b")
ACT = re.compile(r"^\s*-> (\w+)")
GOTO = re.compile(r"=> G#(\d+)")
NODE = re.compile(r"^#(\d+) \(id (\d+)\):")
TABLE = re.compile(r"^=+ ?thk(\d+)|^# thk(\d+)|^THK (\d+)")


def parse(text, fn):
    """{(table, node): [(conditions on fn as tuple of p1, action or ('G', n))]} - a block's conditions are the [fn]
    tests of its enclosing if / elif branches."""
    table = None
    out = defaultdict(list)
    node = None
    stack = []  # (indent, p1 or None)
    for line in text.splitlines():
        if line.startswith("=") or line.lower().startswith("thk") or line.startswith("# thk"):
            m = re.search(r"thk(\d+)", line)
            if m:
                table = int(m.group(1))
            continue
        m = NODE.match(line)
        if m:
            node, stack = int(m.group(1)), []
            continue
        if node is None:
            continue
        m = IF.match(line)
        if m:
            ind = len(m.group(1))
            while stack and stack[-1][0] >= ind:
                stack.pop()
            stack.append((ind, int(m.group(4)) if m.group(3) == fn else None))
            continue
        m = ELSE.match(line)
        if m:
            ind = len(m.group(1))
            while stack and stack[-1][0] > ind:
                stack.pop()
            if stack and stack[-1][0] == ind:
                stack[-1] = (ind, None)  # else / endif: the tested value no longer applies
                if m.group(2) == "endif":
                    stack.pop()
            continue
        conds = tuple(p for _, p in stack if p is not None)
        a = ACT.match(line)
        if a:
            out[(table, node)].append((conds, a.group(1)))
        for g in GOTO.findall(line):
            out[(table, node)].append((conds, ("G", int(g))))
    return out


def report(em, fn="101"):
    path = DUMP / em / "think_dump.txt"
    if not path.exists():
        return None
    blocks = parse(path.read_text(encoding="utf8", errors="replace"), fn)
    glob = {n: items for (t, n), items in blocks.items() if t == 55}
    by_state = defaultdict(set)

    def expand(g, seen):
        acts = set()
        if g in seen:
            return acts
        seen.add(g)
        for conds, it in glob.get(g, []):
            if isinstance(it, tuple):
                acts |= expand(it[1], seen)
            else:
                acts.add(it)
        return acts
    for (t, n), items in blocks.items():
        for conds, it in items:
            if not conds:
                continue
            acts = expand(it[1], set()) if isinstance(it, tuple) else {it}
            for v in conds:
                by_state[v] |= acts
    return dict(sorted(by_state.items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ems", nargs="*")
    ap.add_argument("--fn", default="101")
    a = ap.parse_args()
    ems = a.ems or sorted(p.name for p in DUMP.iterdir() if p.is_dir())
    for em in ems:
        r = report(em, a.fn.upper())
        if not r:
            continue
        print(f"== {em}")
        for v, acts in r.items():
            print(f"  [{a.fn}]={v}: {len(acts)} actions: {', '.join(sorted(acts))[:600]}")


if __name__ == "__main__":
    main()
