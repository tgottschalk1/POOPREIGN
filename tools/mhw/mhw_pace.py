"""Length of every action, source vs ours.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_pace.py [bosses dir] [em ...]

Source: time from the action event to the next one (free events; else forced ones, clip seconds = time x recorded rate, cut-off
recordings left out). Ours: the chain's clips up to their cancel points. Follow-ups the engine issues are added on both sides.
"""
import collections
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_free  # noqa: E402
import mhw_roster  # noqa: E402
import mhw_thk  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOTAL = []
SPREAD = {}  # em -> {action: (max - min of its source lengths, takes)}
LEAD = .1  # the controller hands over this long before a clip's end


def source(em):
    """{action: (median s, n, 'free' | 'forced')}, {action: most common next action}"""
    free, forced, nxt = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(collections.Counter)
    for path in sorted((mhw_free.RECORDS / em).glob("session-*.jsonl")):
        for s, _ in mhw_free.spans(path):
            for (t, a), (u, b) in zip(s, s[1:]):
                if u - t < 25:
                    free[a].append(u - t)
                    nxt[a][b] += 1
        open_, speeds = None, []
        for line in path.open(encoding="utf8", errors="replace"):
            if '"ev":"frame"' in line:
                if open_:
                    speeds.append(json.loads(line).get("speed", 1))
                continue
            e = json.loads(line) if line.startswith("{") and line.rstrip().endswith("}") else {}
            if e.get("ev") == "action":
                if open_ and open_[2] == e.get("label") and e["t"] - open_[0] > .1:
                    rate = statistics.median(speeds) if speeds else 1
                    if rate > .3:
                        forced[open_[1]].append((e["t"] - open_[0]) * rate)
                        nxt[open_[1]][e["id"]] += 1
                open_, speeds = ((e["t"], e["id"], e["label"]) if e.get("label") else None), []
            elif e.get("ev") == "cmd" and not e["cmd"].startswith("force"):
                open_ = None
    SPREAD[em] = {a: (max(v) - min(v), len(v)) for a, v in ((a, free[a] or forced[a]) for a in set(free) | set(forced)) if v}
    out = {}
    for a in set(free) | set(forced):
        v, kind = (free[a], "free") if free[a] else (forced[a], "forced")
        out[a] = (statistics.median(v), len(v), kind)
    return out, nxt


def ours(ai, clips, attack):
    f = ai["attacks"][str(attack)]
    total = 0
    for s in [attack, *(f.get("combo_branches") or [{"clips": []}])[0]["clips"]]:
        x = ai["attacks"][str(s)]
        length, loop = clips[x["animation"]]
        cut = x.get("cancel_at") or 1e9
        total += cut if loop and cut < 1e9 else min(cut, length - LEAD)  # only a looping clip is held past its end
    return total


if __name__ == "__main__":
    bosses = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "extracted/daybreak/mhw/root/bosses")
    only = sys.argv[2:]
    for f in sorted((bosses / "MHW").glob("*/boss.json")):
        em = json.loads(f.read_text(encoding="utf8"))["source"]["em"]
        if only and em not in only:
            continue
        ai = json.loads((f.parent / "ai.json").read_text(encoding="utf8"))
        clips = {c["id"]: (c["duration"], c.get("loop", False)) for c in json.loads((f.parent / "animations.json").read_text(encoding="utf8"))["animations"]}
        src, nxt = source(em)
        rows = []
        for a, act in ai["mhw"]["actions"].items():
            if act["kind"] != "chain" or int(a) not in src:
                continue
            o = ours(ai, clips, act["attack"])
            s, n, kind = src[int(a)]
            # engine follow-ups: the source length may span the next one to three actions (START > loop > END)
            sums, at, total = [s], int(a), s
            for _ in range(3):
                at = nxt[at].most_common(1)[0][0] if nxt.get(at) else None
                if at not in src or ai["mhw"]["actions"].get(str(at), {}).get("kind") in ("walk", "run", "turn", "wait"):
                    break
                total += src[at][0]
                sums.append(total)
            s = min(sums, key=lambda v: abs(o - v))
            rows.append((o - s, act["name"], round(s, 2), round(o, 2), n, kind, act["name"].startswith("DAMAGE")))
        err = [abs(r[0]) for r in rows]
        print(em, f.parent.name, f"{len(rows)} chains, within 0.3 s: {sum(e <= .3 for e in err) / max(1, len(err)):.0%}, median error {statistics.median(err) if err else 0:.2f} s")
        worst = [r for r in rows if abs(r[0]) > max(.5, .15 * r[2])]
        TOTAL.extend(err)
        for r in sorted(worst, key=lambda r: -abs(r[0]))[:20 if only else 6]:
            print("    ", r[1], f"source {r[2]} ours {r[3]} ({r[5]} n={r[4]})")
    print(f"ALL {len(TOTAL)} chains, within 0.3 s: {sum(e <= .3 for e in TOTAL) / max(1, len(TOTAL)):.0%}, median error {statistics.median(TOTAL):.2f} s")
