"""Player archives of the standalone: the game's own c0000 files + our additions, as installed in our main package (mod/).

mod/chr's c0000 files were built from the untouched game by tools/weapons/er_weapons.py and the grab importers, additions only:
  c0000.anibnd     a00.tae: grab receivers (71xxx Sekiro, 76xxx DS3, 77xxx ER, 78xxx DS2) and Monster Hunter clips (70xxxx-80xxxx);
                   26 new sections: the ELDEN RING weapon classes 53-62 and skills 861-965
  c0000_a00_hi     clips of the receivers and Monster Hunter; a5x, a6x, a9x: clips of the ELDEN RING classes and skills
  c0000.behbnd     clip generators of those sections, receiver slots, one Event<id> state per Monster Hunter clip
  c0000.chrbnd     15 body dummies the paired ELDEN RING weapons hang on
Nothing here moves an id: 71000-71104 are free in the game (they were moved to 79xxx only where another mod owned them).
build() copies the files, verify() proves that nothing of the game was changed or lost and that every addition is complete."""
import json
import re
import shutil

import weapons_tool
from weapons_common import DB, MOD, OUT, WORK, binder, entries, original, tool
import er_weapons  # noqa: E402  (weapons_common sets its path)

A00, GRAPH = 5000000, 7000500
DIVISIONS = ["a00_hi", "a00_md", "a00_lo", "a0x", "a1x", "a2x", "a3x", "a4x", "a5x", "a6x", "a9x", "dlc01"]
CHR = ["c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000.chrbnd.dcx", "c0000_a00_hi.anibnd.dcx", "c0000_a5x.anibnd.dcx", "c0000_a6x.anibnd.dcx", "c0000_a9x.anibnd.dcx"]
LISTS = (("eventnameid.txt", "W_Event"), ("statenameid.txt", "Event"))


def names(data):
    return re.findall(rb'^\s*(\d+)\s*= "([^"]*)"', data, re.M)


def dump_tae(path):
    out = path.with_suffix(".json")
    tool("tae-dump", path, "NR", "--json", out)
    return {a["id"]: a for a in json.loads(out.read_text(encoding="utf-8-sig"))}


def split(tag, folder):
    """a00.tae and the graph of one side"""
    d = WORK / "in"
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for part, eid, fname in (("anibnd", A00, "a00.tae"), ("behbnd", GRAPH, "graph.hkx")):
        p = d / f"{tag}_{fname}"
        p.write_bytes(next(bytes(e.data) for e in binder(folder / f"chr/c0000.{part}.dcx").entries if e.entry_id == eid))
        out[fname] = p
    return out


def cmsg_clips(graph):
    """{CMSG name: [(anim id, clip, start, speed, mode)]} from hk-dump"""
    text = tool("hk-dump", graph, "^(CustomManualSelectorGenerator|hkbClipGenerator)$", exe=weapons_tool.exe())
    objs = {}
    for block in re.split(r"(?m)^#", text)[1:]:
        head, _, body = block.partition("\n")
        objs[head.split()[0]] = (head.split()[1], dict(re.findall(r"(?m)^    (\w+) = (.*)$", body.replace("\r", ""))))
    out = {}
    for kind, f in objs.values():
        if kind != "CustomManualSelectorGenerator":
            continue
        clips = []
        for ref in re.findall(r"#(\d+) hkbClipGenerator", f["m_generators"]):
            c = objs[ref][1]
            clips.append((c["m_animationName"].strip("'"), round(float(c["m_startTime"]), 4), c["m_playbackSpeed"], c["m_mode"]))
        out.setdefault(f["m_name"].strip("'"), []).append((int(f["m_animId"]), clips))
    return {f"{k}#{i}" if i else k: v for k, vs in out.items() for i, v in enumerate(sorted(vs))}


def put(src, dst):
    """a new file: the old one could be a hard link"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.unlink(missing_ok=True)
    shutil.copyfile(src, dst)


def build():
    files = OUT / "files"
    for old in (files / "chr").glob("c0000*"):
        old.unlink()
    for n in CHR:
        put(MOD / "chr" / n, files / "chr" / n)
    for n, _ in LISTS:
        put(MOD / "action" / n, files / "action" / n)
    side = {"db": split("db", DB), "ours": split("ours", MOD)}
    tae = {k: dump_tae(v["a00.tae"]) for k, v in side.items()}
    ours, orig = cmsg_clips(side["ours"]["graph.hkx"]), cmsg_clips(side["db"]["graph.hkx"])
    new = {k: v for k, v in ours.items() if k not in orig}
    fam = sorted({int(m[1]) for k in new if (m := re.fullmatch(r"ThrowDeathIdle(\d+)_CMSG", k))})
    events = sorted((int(m[1]), v[1][0][3] == "MODE_LOOPING", v[1][0][0]) for k, v in new.items() if (m := re.fullmatch(r"Event(\d+)_CMSG", k)))
    if len(new) != 5 * len(fam) + len(events):
        raise SystemExit("graph additions of an unknown kind")
    (WORK / "events.json").write_text(json.dumps([{"id": i, "loop": loop, "clip": c} for i, loop, c in events]))
    # chr_rows.py and regulation.py read this: every receiver family stays where it is
    (OUT / "throw_anims.json").write_text(json.dumps(
        {"comment": "ThrowParam.defAnimId of our rows: receiver family -> receiver family (standalone: unmoved)",
         "defAnimId": {str(f): f for f in fam}, "our_ThrowParam_rows": {}}, indent=1) + "\n")
    print(f"player: +{len(set(tae['ours']) - set(tae['db']))} a00 entries, +{len(fam)} receiver families, +{len(events)} event states")
    return tae, ours, orig


def verify(tae, ours, orig):
    """re-read the staged files against the game's"""
    files, res = OUT / "files", []

    def check(name, ok, info=""):
        res.append((name, bool(ok), info))
        print("ok  " if ok else "FAIL", name, info)
    clips = set()
    for n in CHR:
        got, want = entries(files / "chr" / n), entries(DB / "chr" / n if (DB / "chr" / n).exists() else original("chr/" + n))
        merged = {"c0000.anibnd.dcx": A00, "c0000.behbnd.dcx": GRAPH, "c0000.chrbnd.dcx": 200}.get(n)
        bad = [k for k, d in want.items() if k not in got or (k[0] != merged and got[k] != d)]
        check(f"{n}: every entry of the game byte-identical" + (f" (merged: {merged})" if merged else ""), not bad and len({k[0] for k in got}) == len(got), f"{len(want)} + {len(got) - len(want)} {bad[:3]}")
        if n == "c0000.anibnd.dcx":
            sections = {k[0] - A00: d for k, d in got.items() if A00 < k[0] < A00 + 1000 and k not in want}
    for div in DIVISIONS:
        name = f"chr/c0000_{div}.anibnd.dcx"
        for p in ([files / name] if (files / name).exists() else [DB / name] if (DB / name).exists() else [original(name)]):
            clips |= {n.lower() for _, n in entries(p)}
    a, b = tae["db"], tae["ours"]
    check("a00.tae: every animation of the game unchanged", all(b.get(i) == x for i, x in a.items()), f"{len(a)}")
    add = sorted(set(b) - set(a))
    lost = [i for i in add if (i % 10 not in (3, 4) or i >= 700000) and b[i]["file"].replace(".hkt", ".hkx").lower() not in clips]
    check("a00.tae: every added animation has its clip", not lost, f"{len(add)} {lost[:5]}")
    gone, n = {}, 0
    for sec, data in sorted(sections.items()):
        p = WORK / f"sec_a{sec}.tae"
        p.write_bytes(data)
        for x in dump_tae(p).values():
            f = (x.get("file") or "").replace(".hkt", ".hkx").lower()
            n += 1
            if f and f not in clips:
                gone.setdefault(sec, []).append(f)
    known = {"a030_030610.hkx"}     # dangling in ELDEN RING itself (docs/WEAPON_IMPORT.md)
    bad = {s: [f for f in v if f not in known] for s, v in gone.items() if set(v) - known}
    check(f"{len(sections)} ELDEN RING sections: every animation has its clip", not bad, f"{n} animations, dangling in the source: {sum(map(len, gone.values()))} {bad}")
    lost = [k for k, v in orig.items() if k not in ours or not {c for c in v[1]} <= {c for c in ours[k][1]} or v[0] != ours[k][0]]
    check("graph: every selector of the game keeps its clips", not lost, f"{len(orig)} + {len(ours) - len(orig)} {lost[:5]}")
    more = {k: [c for c in ours[k][1] if c not in v[1]] for k, v in orig.items()}
    have = {int(c[0][1:4]) for v in more.values() for c in v}
    check("graph: every ELDEN RING section has clip generators", set(sections) <= have, f"{sum(map(len, more.values()))} generators, sections without: {sorted(set(sections) - have)}")
    # generators without a clip exist in both games (3829 of the game's own 11534): only a clip ELDEN RING does have would be a loss
    miss = {f"{c[0].lower()}.hkx" for v in more.values() for c in v} - clips
    src, theirs = er_weapons.Sources(), set()
    for div in er_weapons.ER_DIVISIONS:
        if src.has("ER", f"/chr/{div}.anibnd.dcx"):
            theirs |= {n.lower() for _, n in entries(src.get("ER", f"/chr/{div}.anibnd.dcx"))}
    check("graph: no clip those generators name was left behind in ELDEN RING", not miss & theirs, f"{len(miss)} have none there either {sorted(miss & theirs)[:5]}")
    evs = {int(k[5:-5]) for k in ours if k not in orig and k.startswith("Event")}

    def sm(path):  # Event_SM wildcard transitions by event name
        return set(re.findall(r"\* --\[(\w+)\]--> \d+:(\w+)", tool("graph-sm-dump", path, "^Event_SM$", exe=weapons_tool.exe())))
    ge, de = sm(WORK / "in/ours_graph.hkx"), sm(WORK / "in/db_graph.hkx")
    check("graph: W_Event<id> -> Event<id> for every Monster Hunter animation", ge - de == {(f"W_Event{i}", f"Event{i}") for i in evs} and de <= ge, f"{len(evs)}")
    for fname, prefix in LISTS:
        raw = (files / "action" / fname).read_bytes()
        d, o = names(raw), names((DB / "action" / fname).read_bytes())
        num, extra = int(re.search(rb"(?m)^Num\s*= (\d+)", raw)[1]), {n.decode() for _, n in d} - {n.decode() for _, n in o}
        check(f"{fname}: the game's list kept, every state registered once", dict(o).items() <= dict(d).items() and {f"{prefix}{i}" for i in evs} <= extra
              and num == len(d) == len({i for i, _ in d}) == len({n for _, n in d}), f"{len(o)} + {len(d) - len(o)}")
    return res


if __name__ == "__main__":
    raise SystemExit(not all(r[1] for r in verify(*build())))
