"""How much un-forced monster behaviour the raw reference recordings hold.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_free.py

Frames (positions) exist only inside `record on` .. `record off`, i.e. around forced actions. Outside, only action events
with a time stamp exist (no distance to the hunter). Free = label "", no force / warp / front in the 6 s before, until the next command.
"""
import collections
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_roster  # noqa: E402
import mhw_thk  # noqa: E402

RECORDS = Path("C:/GameMashups/MHWRefLab/records")
STOP = ("force", "warp", "front", "record", "quest", "freeze", "target")


def spans(path):
    """[[(t, action id)]] of free action events."""
    quiet, cur, out = -1e9, [], []
    for line in path.open(encoding="utf8", errors="replace"):
        if '"ev":"frame"' in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("ev") == "cmd" and e["cmd"].split()[0] in STOP:
            if cur:
                out.append((cur, e["t"]))
            cur, quiet = [], e["t"] + (0 if e["cmd"].startswith(("target", "quest")) else 6)
        elif e.get("ev") == "action" and not e.get("label") and e["t"] >= quiet:
            cur.append((e["t"], e["id"]))
    if cur:
        out.append((cur, cur[-1][0]))
    return out


if __name__ == "__main__":
    for d in sorted(p for p in RECORDS.iterdir() if p.is_dir()):
        try:
            names = mhw_thk.action_names(mhw_roster.action_table(d.name[:5]))
        except Exception:  # not in the roster
            names = {}
        secs, n, seen = 0.0, 0, collections.Counter()
        for f in sorted(d.glob("session-*.jsonl")):
            for s, end in spans(f):
                if len(s) > 1:
                    secs += s[-1][0] - s[0][0]
                    n += len(s)
                    seen.update(names.get(a, a) for _, a in s)
        print(d.name, f"{secs / 60:.1f} min, {n} actions", seen.most_common(7), flush=True)
