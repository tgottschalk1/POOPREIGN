"""Action name table from the reference lab's own dump (`cmd dumpactions`: the game's action class names, set 1) in the
Leviathon ActionDumps format, for monsters whose Leviathon dump is missing or belongs to another monster.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_labnames.py em100 [--write]

Compares the dump with the roster's table (mhw_roster.action_table) and, with --write, saves
extracted/mhw/thirdparty/Leviathon/common/ActionDumps/<em>_lab.txt (class names in UPPER_SNAKE; a Leviathon name is
kept where it is the same name spelled differently, JUMP_ATTACK_2 vs JumpAttack2). Anjanath (em100) needs it: its
table borrowed from Fulgur Anjanath (em068) is shifted (ID 18 = Bite, em068 says TAIL_WIND; 198 of 214 differ).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_roster  # noqa: E402
import mhw_thk  # noqa: E402

LAB = Path("C:/GameMashups/MHWRefLab/records")
NL = chr(10)
DUMPS = ROOT / "extracted/mhw/thirdparty/Leviathon/common/ActionDumps"


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def snake(name):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    s = re.sub(r"(?<=[A-Za-z])(?=\d)", "_", s)
    return s.upper()


def game_names(em, paths=None):
    """id -> class name (set 1) from the newest session of the monster that holds a dump (or the given sessions)."""
    for path in paths or sorted((LAB / em).glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        out = {}
        with open(path, encoding="utf8") as f:
            for line in f:
                if '"actionname"' in line:
                    e = json.loads(line)
                    if e.get("set") == 1 and e.get("name"):
                        out[e["id"]] = e["name"].split("::")[-1]
                elif out and '"ev":"action"' in line:
                    break
        if out:
            return out
    return {}


def compare(em):
    game = game_names(em)
    lev = mhw_thk.action_names(mhw_roster.action_table(em))
    mism = [(i, lev.get(i), game[i]) for i in sorted(game) if norm(lev.get(i, "")) != norm(game[i])]
    return game, lev, mism


def table(game, lev):
    return {i: (lev[i] if norm(lev.get(i, "")) == norm(n) else snake(n)) for i, n in sorted(game.items())}


def write(em, paths=None):
    """Write ActionDumps/<em>_lab.txt from the monster's lab dump; the roster then uses it (mhw_roster.action_table).
    The Leviathon names of the best-matching Leviathon dump are kept where they agree."""
    game = game_names(em, paths)
    if not game:
        return None
    best = max((p.stem for p in DUMPS.glob("em*.txt") if not p.stem.endswith("_lab")),
               key=lambda f: sum(1 for i, n in game.items() if norm(mhw_thk.action_names(f).get(i, "")) == norm(n)))
    t = table(game, mhw_thk.action_names(best))
    out = DUMPS / f"{em}_lab.txt"
    out.write_text(NL.join(f"[lab]Group:1,ID:{i},Name:ACTION::{n}" for i, n in t.items()) + NL)
    return out


if __name__ == "__main__":
    for em in [a for a in sys.argv[1:] if not a.startswith("--")]:
        game, lev, mism = compare(em)
        print(f"{em}: {len(game)} game names, table {mhw_roster.action_table(em)}: {len(mism)} differ")
        for m in mism[:12]:
            print("   ", m)
        if "--write" in sys.argv and game:
            print("wrote", write(em))
