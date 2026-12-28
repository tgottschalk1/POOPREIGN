"""Recover reviewed animation-tree takes from existing MHW reference recordings (offline).

Run this once to generate the builder inputs under extracted/mhw/fidelity22.
The plugin reports a tree index in CurrentAnimation for unhooked blends. The v7
animation tree is a flat array of 32-byte records. Its leaves use the SAME
packed ids as OnEntityAnimation. Do not globally reinterpret bank zero.
"""
import collections
import json
from pathlib import Path
import struct
import sys

import mhw_roster
import mhw_thk

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/mhw/fidelity22"
RECORDS = Path("C:/GameMashups/MHWRefLab/records")
# Reviewed runs, (action id, tree index or direct packed motion). Include the engine
# follow-ups, never the next independent pick. Exact MAX and an advancing clock required.
TAKES = {
    "em023": [[(51, 39)], [(75, 171), (77, 190)], [(94, 244), (94, 246)]],
    "em101": [[(46, 74)], [(67, 61)]],
    "em013": [[(4, 4*4096+1)], [(53, 111), (54, 7*4096+203), (56, 7*4096+207)],
              [(68, 110), (69, 7*4096+203), (71, 7*4096+186)], [(77, 96)],
              [(88, 118), (88, 124), (88, 126)],
              [(91, 115), (91, 123), (92, 138), (92, 363), (92, 365), (92, 123), (92, 125)],
              [(93, 144), (93, 148), (93, 150)], [(110, 263)],
              [(115, 326), (116, 328), (116, 9*4096+6), (116, 9*4096+8)],
              [(131, 185), (132, 189)]],
    "em109": [[(28, 46)], [(41, 53)]],
    "em042": [[(72, 51)], [(89, 93), (89, 155), (89, 156)]],
    "em027": [[(55, 15)], [(144, 171)]],
    "em103": [[(83, 63)]],
    "em105": [[(32, 278)], [(36, 25)], [(43, 251)], [(44, 283)], [(45, 286)],
              [(52, 258)], [(60, 300)]],
}


def inputs(em):
    mot = ROOT / "extracted/mhw/files/em" / em / "00/mot"
    tree = (mot / f"{em}_tree/{em}_tree.at").read_bytes()
    version, layout, count = struct.unpack_from("<3I", tree)
    if (version, layout) != (0x18091001, 7) or len(tree) != 12 + count * 32:
        raise ValueError(f"{em} unsupported AT")
    nodes = list(struct.iter_unpack("<8i", tree[12:]))
    lengths = {}
    for path in mot.glob(f"*/{em}_[0-9][0-9].lmt"):
        bank = int(path.stem[-2:])
        data = path.read_bytes()
        count = struct.unpack_from("<H", data, 6)[0]
        for i, offset in enumerate(struct.unpack_from(f"<{count}Q", data, 16)):
            if offset:
                lengths[bank*4096+i] = struct.unpack_from("<I", data, offset+12)[0] - 1
    return nodes, lengths


def runs(path, checks, lengths):
    last = hook = None
    for line in path.open(encoding="utf8"):
        if '"ev":"anim"' not in line and '"ev":"frame"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e["ev"] == "anim":
            hook = (e["lmt"]*4096 + e["motion"], e["t"])
            continue
        packed = e["anim"][0]*4096 + e["anim"][1]
        key = (e["action"][1], packed)
        if (last and last["key"] == key and e["max"] == last["max"]
                and e["frame"] >= last["end"] - 0.5 and e["t"] - last["t1"] < .15):
            last.update(end=e["frame"], t1=e["t"])
            last["speed"].append(e["speed"])
            continue
        if last:
            yield last
        direct = bool(hook and hook[0] == packed and 0 <= e["t"] - hook[1] <= .09)
        if direct and lengths.get(packed) == e["max"]:
            checks["hook_max_matches"] += 1
        last = dict(key=key, direct=direct, max=e["max"], start=e["frame"], end=e["frame"],
                    t0=e["t"], t1=e["t"], speed=[e["speed"]])
    if last:
        yield last


def resolved(em, path, want=("frame",)):
    """The session's frame / hit events, each with "keys": the (bank, motion)s it played. An anim id below 4096 that the hook
    did not announce is an animation-tree node: its keys are the node's leaves (confirmed by the motion length)."""
    nodes, lengths = _INPUTS[em] if em in _INPUTS else _INPUTS.setdefault(em, inputs(em))
    hook, keys, last = None, [], None
    for line in open(path, encoding="utf8", errors="replace"):
        if '"ev":"anim"' not in line and '"ev":"frame"' not in line and '"ev":"hit"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e["ev"] == "anim":
            hook = (e["lmt"] * 4096 + e["motion"], e["t"])
            continue
        if "anim" not in e:
            continue
        raw = e["anim"][0] * 4096 + e["anim"][1]
        if e["ev"] == "frame":
            state = (raw, e.get("max"))
            if state != last or hook and hook[0] == raw and 0 <= e["t"] - hook[1] <= .02:
                last = state
                direct = bool(hook and hook[0] == raw and 0 <= e["t"] - hook[1] <= .09)
                ls = [x for x in nodes[raw][4:] if x >= 0] if raw < min(4096, len(nodes)) and not direct else []
                ok = e.get("max") is None or any(abs(lengths.get(x, -9) - e["max"]) <= 1.1 for x in ls)
                keys = [divmod(x, 4096) for x in ls] if ls and ok else [divmod(raw, 4096)]
        if e["ev"] in want:
            e["keys"] = keys or [divmod(raw, 4096)]
            yield e


_INPUTS = {}


def recover(em):
    nodes, lengths = inputs(em)
    names = mhw_thk.action_names(mhw_roster.action_table(em))
    checks = collections.Counter()
    result = {}
    for path in sorted((RECORDS/em).glob("session-*.jsonl")):
        segs = []
        for r in runs(path, checks, lengths):
            aid, raw = r["key"]
            if r["t1"]-r["t0"] < .02:
                continue  # one update of the preceding clip at an action change
            r["clip"] = None
            segs.append(r)
            if r["start"] > 2 or r["end"] < 4 or r["end"] > r["max"]+.1:
                continue
            if r["direct"]:
                if lengths.get(raw) == r["max"]:
                    r["clip"] = raw
                continue
            if raw >= len(nodes):
                continue
            index, kind, _, _, *children = nodes[raw]
            if index != raw or kind not in (100, 102, 300, 302):
                continue
            # Neutral sample. For speed-blends the clock follows leaf 0 (300)
            # or 1 (302). Equal-length directional leaves share that clock.
            leaves = [c for c in children if c >= 0]
            if not leaves:
                continue
            pick = leaves[1 if len(leaves) == 3 else 0]
            if lengths.get(pick) != r["max"]:
                checks["rejected_max"] += 1
                continue
            r.update(clip=pick, kind=kind, leaves=leaves)
            checks[f"tree_{kind}_max_matches"] += 1
        for take in TAKES[em]:
            key = str(take[0][0])
            for i in range(len(segs)-len(take)+1):
                chunk = segs[i:i+len(take)]
                if [s["key"] for s in chunk] != take or any(s["clip"] is None for s in chunk):
                    continue
                if any(b["t0"]-a["t1"] > .09 for a,b in zip(chunk,chunk[1:])):
                    continue
                if any(s["end"] < s["max"]-3 for s in chunk) and (em, key) not in {
                        ("em023", "51"), ("em023", "94"), ("em042", "72")}:
                    continue
                seq = []
                for s in chunk:
                    aid, raw = s["key"]
                    seq.append(dict(action=aid, action_name=names[aid], bank=s["clip"] >> 12,
                                    motion=s["clip"] & 4095, motion_frames=s["max"],
                                    frames=[s["start"], s["end"]], speed=sum(s["speed"])/len(s["speed"]),
                                    duration_s=round(s["t1"]-s["t0"], 4), t=s["t0"],
                                    raw=raw, kind=s.get("kind", "hook"), leaves=s.get("leaves", [])))
                result[key] = dict(name=names[int(key)], session=path.name, sequence=seq)
                break
    missing = [names[t[0][0]] for t in TAKES[em] if str(t[0][0]) not in result]
    print(em, len(result), dict(checks), "missing", missing, flush=True)
    if missing or not checks["hook_max_matches"]:
        raise ValueError(em)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT/f"{em}_trees.json").write_text(json.dumps(dict(checks=checks, actions=result), indent=1))


def apply(em, cfg, actions):
    path = OUT / f"{em}_trees.json"
    if em not in TAKES or not path.exists():
        return set()
    recovered = json.loads(path.read_text())["actions"]
    for aid, rec in recovered.items():
        actions[aid] = rec
        cfg["follow"][int(aid)] = tuple(s["action"] for s in rec["sequence"] if s["action"] != int(aid))
        cfg["think"]["alias"].pop(rec["name"], None)
    if em == "em013":
        cfg["think"]["lands"] = [*cfg["think"].get("lands", []), "FLY_SWITCH_L2_ASSAULT_START"]
    return {r["name"] for r in recovered.values()}


if __name__ == "__main__":
    for monster in sys.argv[1:] or TAKES:
        recover(monster)
