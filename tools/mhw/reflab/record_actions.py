"""Record every action of the lab's target monster: force it, log until the AI picks its next action.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/record_actions.py [--ids 83,60] [--names em001]

Needs the MHW lab running with the monster present (mhwlab.py start + `cmd quest <id>`). Output: the recorder's
session file (labels a<id>), summarised to extracted/mhw/reflab/<monster>_actions.json by summarize().
Dropped by the owner's brief (never forced): mounting, turf wars, ecology, traps / environment, fleeing.
"""
import argparse
import json
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parents[3]
LAB = Path("C:/GameMashups/MHWRefLab")
CMD = LAB / "reflab_cmd.txt"
LEV = ROOT / "extracted/mhw/thirdparty/Leviathon/common/ActionDumps"
# Whole name tokens: a bare substring match ("EAT") also dropped every BREATH attack (2026-11-01).
DROP = re.compile(r"(^|_)(RIDE|CHARMMOUNT|GRAPPLE|PREDATOR|EAT|DRINK|SLEEP|SUNBATH|SNIFF|MARKING|PEEP|PANIC|CLIMB|TRAP|IVY|"
                  r"ROCK|WATER|QUICKSAND|FLOOR|DRAGON|CLAWGRAB|CAPTURE|OTOMO|FLASH|DYING|CATCH|SHOUKI|SEARCH|LOST|FRIEND|"
                  r"WAKEUP|REST|SMELL|CAUTION)(_|$)")


def send(*lines):
    CMD.write_text("\n".join(lines) + "\n")
    for _ in range(40):
        if not CMD.exists():
            return
        time.sleep(0.1)
    raise RuntimeError("lab did not consume a command (game closed or plugin not loaded?)")


def session():
    return max((LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)


def events(path, start):
    with open(path, encoding="utf8") as f:
        f.seek(start)
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                pass


def actions(table):
    names = {}
    for line in (LEV / f"{table}.txt").read_text().splitlines():
        m = re.search(r"ID:(\d+),Name:ACTION::(\w+)", line)
        if m:
            names[int(m.group(1))] = m.group(2)
    return names


NEUTRAL = re.compile(r"^(IDLE|WALK|RUN|DASH|NORMAL_TURN|QUICK_TURN|SNAKE_TURN|GLIDE|STEP_)")


def frozen(seconds=5.0):
    """True when the target monster does not animate: some quests hold their monster still until a story / arena
    trigger (quest 66852 Rathalos, quest 241 Great Jagras: every forced action logged one motion at frame 0-1 for the
    whole 15 s cap, 2026-11-06). Records a short probe and counts distinct (motion, frame) pairs."""
    path = session()
    start = path.stat().st_size
    send("record on probe")
    time.sleep(seconds)
    send("record off")
    time.sleep(0.5)
    frames = [e for e in events(path, start) if e.get("ev") == "frame"]
    distinct = {(tuple(e.get("anim") or ()), round(float(e.get("frame") or 0))) for e in frames}
    print(f"probe: {len(frames)} frames, {len(distinct)} distinct motion frames", flush=True)
    return len(distinct) < 10


def record(ids, names, cap=15.0, place="warp 1200 0", retry=()):
    """Force each action and record until the AI is neutral again. With `retry` (placements, e.g. "front 300"), an
    action whose force did not take (MHW plays another action: Xeno'jiiva BACK_STEP -> SCRATCH, LASER_JAB -> nothing;
    the hunter's place decides what the monster may do) is forced again from each placement until it plays."""
    send("god on")
    results = {}
    for aid in ids:
        for n, where in enumerate([place, *retry]):
            path = session()
            start = path.stat().st_size
            label = f"a{aid}"  # summarize keeps the last take per label: the loop stops at the take that played
            send(where, f"record on {label}")
            time.sleep(0.3)
            send(f"force {aid}")
            t0, done = time.time(), False
            while time.time() - t0 < cap and not done:
                time.sleep(0.5)
                seen = [e for e in events(path, start) if e.get("ev") == "action"]
                # Stop once the AI is back to neutral behaviour: follow-up actions (breath -> shot) stay in the record.
                done = any(e["id"] != aid and NEUTRAL.match(names.get(e["id"], "")) for e in seen[1:])
            send("record off")
            played = any(e.get("ev") == "action" and e.get("id") == aid for e in events(path, start))
            print(f"a{aid} {names.get(aid, '?')} [{where}]: {time.time() - t0:.1f}s {'PLAYED' if played else 'not played'}", flush=True)
            if played:
                results[aid] = (n, where, label)
                break
            time.sleep(1.0)
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids")
    ap.add_argument("--names", default="em001")
    ap.add_argument("--from", dest="start", type=int, default=0, help="resume: skip action ids below this")
    ap.add_argument("--place", default="warp 1200 0",
                    help="hunter placement before each action (retry pass: 'front 700' = straight ahead of the monster)")
    ap.add_argument("--wake", type=float, default=0.0,
                    help="seconds with the hunter right in front before the frozen probe (Leshen waits for the hunter)")
    ap.add_argument("--retry", help="';'-separated placements tried in turn until the forced action plays "
                                    "(e.g. 'front 250;front 500;front 900;warp 1500 0')")
    ap.add_argument("--retry-log", help="json file: action id -> [take, placement, label] of the take that played")
    a = ap.parse_args()
    names = actions(a.names)
    ids = [int(x) for x in a.ids.split(",")] if a.ids else sorted(i for i, n in names.items() if i > 0 and not DROP.search(n))
    ids = [i for i in ids if i >= a.start]
    print(f"{len(ids)} actions")
    send("god on", "warp 1200 0")
    time.sleep(1)
    if a.wake > 0:  # some quests start their monster only when the hunter comes close (Leshen, quest 50910)
        send("front 300")
        time.sleep(a.wake)
        send("warp 1200 0")
        time.sleep(1)
    if frozen(10.0 if a.wake > 0 else 5.0):
        print("FROZEN: the monster does not animate in this quest (pick another quest)", flush=True)
        raise SystemExit(3)
    res = record(ids, names, place=a.place, retry=[x for x in (a.retry or "").split(";") if x])
    if a.retry:
        out = Path(a.retry_log) if a.retry_log else None
        if out:
            out.write_text(json.dumps({str(k): v for k, v in res.items()}, indent=1))
        print(f"played {len(res)}/{len(ids)}: {sorted(res)}", flush=True)
