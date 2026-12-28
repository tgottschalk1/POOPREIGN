"""Daybreak's player archives + our additions (MHW hunter animations, grab receivers of the imported bosses).

Our installed c0000 files (mod/chr) = the original game's + additions only (weapons_common / REPORT.md):
  a00.tae            +697 entries: grab receivers (71xxx Sekiro, 76xxx DS3, 77xxx ER, 78xxx DS2) and MHW (70xxxx-80xxxx)
  c0000_a00_hi       their clips
  behaviour graph    5 receiver slots per grab family, one Event<id> state per MHW clip
  aXX.tae, a5x, a6x, a9x, 15 body dummies: ELDEN RING weapons only -> dropped, Daybreak's stay
Daybreak uses a000_071000-071102 for its own receivers, so our Sekiro families move by SHIFT (71xxx -> 79xxx).
"""
import json
import re
import shutil

import weapons_tool
from weapons_common import DB, MOD, OUT, TOOL, WORK, binder, entries, fix, leaf, original, tool

SHIFT = 8000
A00, GRAPH = 5000000, 7000500
DIVISIONS = ["a00_hi", "a00_md", "a00_lo", "a0x", "a1x", "a2x", "a3x", "a4x", "a5x", "a6x", "a9x", "dlc01"]


def moved(i):
    return i + SHIFT if 71000 <= i <= 71104 else i


def names(data):
    return re.findall(rb'^\s*(\d+)\s*= "([^"]*)"', data, re.M)


def moved_name(n):
    """a000_071000.hkx -> a000_079000.hkx"""
    return re.sub(r"^a000_(0710\d\d|07110[0-4])", lambda m: f"a000_{int(m[1]) + SHIFT:06d}", n)


def dump_tae(path):
    out = path.with_suffix(".json")
    tool("tae-dump", path, "NR", "--json", out)
    return {a["id"]: a for a in json.loads(out.read_text(encoding="utf-8-sig"))}


def split(tag, base):
    """a00.tae and the graph of one side"""
    d = WORK / "in"
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for part, eid, fname in (("anibnd", A00, "a00.tae"), ("behbnd", GRAPH, "graph.hkx")):
        name = f"chr/c0000.{part}.dcx"
        p = d / f"{tag}_{fname}"
        p.write_bytes(next(bytes(e.data) for e in binder(original(name) if base is None else base / name).entries if e.entry_id == eid))
        out[fname] = p
    return out


def cmsg_clips(graph):
    """{CMSG name: [(anim id, clip, start, speed, mode)]} from hk-dump"""
    text = tool("hk-dump", graph, "^(CustomManualSelectorGenerator|hkbClipGenerator)$")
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
    # Daybreak repeats some names: name, name#1, ... in a stable order
    return {f"{k}#{i}" if i else k: v for k, vs in out.items() for i, v in enumerate(sorted(vs))}


def build():
    files = OUT / "files"
    (files / "chr").mkdir(parents=True, exist_ok=True)
    (files / "action").mkdir(parents=True, exist_ok=True)
    side = {"orig": split("orig", None), "ours": split("ours", MOD), "db": split("db", DB)}
    tae = {k: dump_tae(v["a00.tae"]) for k, v in side.items()}
    add = sorted(set(tae["ours"]) - set(tae["orig"]))
    clash = [i for i in add if moved(i) in tae["db"] or moved(i) in tae["orig"]]
    if clash:
        raise SystemExit(f"animation ids used by Daybreak: {clash}")

    # 1. TAE entries
    spec = [{"id": moved(i), "file": moved_name(tae["ours"][i]["file"]), "loop": "loop True" in tae["ours"][i]["header"],
             "copy_events_from": {"tae": str(side["ours"]["a00.tae"]), "anim": i}} for i in add]
    (WORK / "tae_add.json").write_text(json.dumps({"anims": spec}))
    tool("tae-add-anims", side["db"]["a00.tae"], WORK / "tae_add.json", WORK / "a00.tae")
    ani = files / "chr/c0000.anibnd.dcx"
    ani.write_bytes(fix((DB / "chr/c0000.anibnd.dcx").read_bytes()))
    tool("binder-replace", ani, A00, WORK / "a00.tae")

    # 2. clips: Daybreak leaves c0000_a00_hi alone, so the base is the original game's
    base = original("chr/c0000_a00_hi.anibnd.dcx")
    have = {n for _, n in entries(base)}
    clips = WORK / "clips"
    shutil.rmtree(clips, ignore_errors=True)
    clips.mkdir()
    for (_, n), data in entries(MOD / "chr/c0000_a00_hi.anibnd.dcx").items():
        if n not in have:
            (clips / moved_name(n)).write_bytes(data)
    mine = {p.name for p in clips.iterdir()}
    for div in DIVISIONS:
        for p in (original(f"chr/c0000_{div}.anibnd.dcx"), DB / f"chr/c0000_{div}.anibnd.dcx"):
            if p.exists() and mine & {n for _, n in entries(p)}:
                raise SystemExit(f"clip names used in {p}")
    tool("nr-append-anims", base, clips, files / "chr/c0000_a00_hi.anibnd.dcx", WORK / "append.json")

    # 3. graph
    ours, orig = cmsg_clips(side["ours"]["graph.hkx"]), cmsg_clips(side["orig"]["graph.hkx"])
    new = {k: v for k, v in ours.items() if k not in orig}
    fam = {int(m[1]): v[1][0][1] for k, v in new.items() if (m := re.fullmatch(r"ThrowDeathIdle(\d+)_CMSG", k))}
    (WORK / "families.json").write_text(json.dumps({"families": [{"family": moved(f), "dead_start": s} for f, s in sorted(fam.items())]}))
    events = [{"id": v[0], "loop": v[1][0][3] == "MODE_LOOPING", "clip": v[1][0][0]} for k, v in new.items() if re.fullmatch(r"Event\d+_CMSG", k)]
    if len(new) != 5 * len(fam) + len(events):
        raise SystemExit("graph additions of an unknown kind")
    (WORK / "events.json").write_text(json.dumps(sorted(events, key=lambda e: e["id"])))
    tool("nr-receiver-graph", side["db"]["graph.hkx"], WORK / "graph_recv.hkx", WORK / "graph_recv.json", WORK / "families.json", exe=weapons_tool.exe())
    tool("graph-event-add", WORK / "graph_recv.hkx", "Event60492", WORK / "events.json", WORK / "graph.hkx")
    beh = files / "chr/c0000.behbnd.dcx"
    beh.write_bytes(fix((DB / "chr/c0000.behbnd.dcx").read_bytes()))
    tool("binder-replace", beh, GRAPH, WORK / "graph.hkx")

    # 4. action name lists
    for fname, prefix in (("eventnameid.txt", "W_Event"), ("statenameid.txt", "Event")):
        data = (DB / "action" / fname).read_bytes().rstrip(b"\0")
        got = names(data)
        num, seen = max(int(i) for i, _ in got), {n for _, n in got}
        lines = []
        for e in sorted(events, key=lambda e: e["id"]):
            n = f"{prefix}{e['id']}".encode()
            if n in seen:
                raise SystemExit(f"{fname}: {n} exists")
            num += 1
            lines.append(b'%-4d = "%s"\r\n' % (num, n))
        data = re.sub(rb"(?m)^Num(\s*)= \d+", lambda m: b"Num" + m[1] + b"= %d" % num, data, count=1)
        data = data.rstrip(b"\r\n") + b"\r\n" + b"".join(lines)
        (files / "action" / fname).write_bytes(data + b"\0" * (-len(data) % 16))

    (OUT / "throw_anims.json").write_text(json.dumps(
        {"comment": "ThrowParam.defAnimId of our rows: old -> new receiver family (Daybreak uses 71000-71102)",
         "defAnimId": {str(f): moved(f) for f in sorted(fam) if moved(f) != f}}, indent=1) + "\n")
    print(f"player: +{len(add)} TAE entries, +{len(mine)} clips, +{len(fam)} receiver families, +{len(events)} event states")
    return tae, side, ours


def verify(tae, side, ours):
    """re-read the staged files"""
    files = OUT / "files"
    res = []

    def check(name, ok, info=""):
        res.append((name, bool(ok), info))
        print("ok  " if ok else "FAIL", name, info)
    got, want = entries(files / "chr/c0000.anibnd.dcx"), entries(DB / "chr/c0000.anibnd.dcx")
    check("anibnd: every Daybreak entry except a00.tae byte-identical", got.keys() == want.keys() and
          all(got[k] == want[k] for k in want if k[0] != A00), f"{len(want)} entries")
    p = WORK / "check_a00.tae"
    p.write_bytes(got[(A00, "a00.tae")])
    t = dump_tae(p)
    check("a00.tae: every Daybreak animation unchanged", all(t.get(i) == a for i, a in tae["db"].items()), f"{len(tae['db'])}")
    add = sorted(set(tae["ours"]) - set(tae["orig"]))
    norm = lambda a: (sorted(json.dumps(e, sort_keys=True) for e in a["events"]), a["header"])
    check("a00.tae: our animations present once with our events", len(t) == len(tae["db"]) + len(add) and
          all(norm(t[moved(i)]) == norm(tae["ours"][i]) for i in add), f"{len(add)}")
    clips, src = entries(files / "chr/c0000_a00_hi.anibnd.dcx"), entries(MOD / "chr/c0000_a00_hi.anibnd.dcx")
    byname = {n: d for (_, n), d in clips.items()}
    check("a00_hi: same clips as our installed file (Sekiro receivers renamed)", len(byname) == len(clips) == len(src) and
          all(byname[moved_name(n)] == d for (_, n), d in src.items()), f"{len(clips)}")
    everywhere = set(byname)
    for div in DIVISIONS:
        for q in ([DB / f"chr/c0000_{div}.anibnd.dcx"] if (DB / f"chr/c0000_{div}.anibnd.dcx").exists() else [original(f"chr/c0000_{div}.anibnd.dcx")] if div != "a00_hi" else []):
            everywhere |= {n for _, n in entries(q)}
    lost = [i for i in add if i % 10 not in (3, 4) or i >= 700000 if t[moved(i)]["file"].replace(".hkt", ".hkx") not in everywhere]
    check("every clip our TAE entries name exists", not lost, str(lost[:10]))
    b, w = entries(files / "chr/c0000.behbnd.dcx"), entries(DB / "chr/c0000.behbnd.dcx")
    check("behbnd: Daybreak's other entries byte-identical", b.keys() == w.keys() and all(b[k] == w[k] for k in w if k[0] != GRAPH))
    g = WORK / "check_graph.hkx"
    g.write_bytes(next(d for k, d in b.items() if k[0] == GRAPH))
    G, D, O = cmsg_clips(g), cmsg_clips(side["db"]["graph.hkx"]), cmsg_clips(side["orig"]["graph.hkx"])
    check("graph: Daybreak's selectors and clips unchanged", all(G.get(k) == v for k, v in D.items()), f"{len(D)}")
    mine = {re.sub(r"(Throw\w*?)(71\d{3})(?=_CMSG)", lambda m: m[1] + str(moved(int(m[2]))), k):
            (moved(v[0]), [(moved_name(c[0]), *c[1:]) for c in v[1]]) for k, v in ours.items() if k not in O}
    diff = [k for k, v in mine.items() if G.get(k) != v]
    check("graph: our selectors identical to our installed graph", not diff and len(G) == len(D) + len(mine), f"{len(mine)} {diff[:5]}")
    def sm(path):  # Event_SM wildcard transitions by event name
        return set(re.findall(r"\* --\[(\w+)\]--> \d+:(\w+)", tool("graph-sm-dump", path, "^Event_SM$", exe=weapons_tool.exe())))
    def all_sm(path):
        return tool("graph-sm-dump", path, ".", exe=weapons_tool.exe()).splitlines()
    ge, de = sm(g), sm(side["db"]["graph.hkx"])
    evs = {int(k[5:-5]) for k in mine if k.startswith("Event")}
    check("graph: W_Event<id> -> Event<id> for every MHW animation", ge - de == {(f"W_Event{i}", f"Event{i}") for i in evs} and de <= ge, f"{len(evs)}")
    gl, dl = all_sm(g), all_sm(side["db"]["graph.hkx"])
    left = set(dl) - set(gl)
    check("graph: all Daybreak states and transitions kept", all(re.match(r"graph events|SM Event_SM", x) for x in left), str(sorted(left)))
    for fname, prefix in (("eventnameid.txt", "W_Event"), ("statenameid.txt", "Event")):
        d, o = names((files / "action" / fname).read_bytes()), names((DB / "action" / fname).read_bytes())
        num = int(re.search(rb"(?m)^Num\s*= (\d+)", (files / "action" / fname).read_bytes())[1])
        check(f"{fname}: Daybreak's list first, ours appended once", d[:len(o)] == o and len({n for _, n in d}) == len({n for _, n in o}) + len(evs)
              and num == len(d) and {n.decode() for _, n in d[len(o):]} == {f"{prefix}{i}" for i in evs}, f"{len(o)} + {len(d) - len(o)}")
    return res


if __name__ == "__main__":
    verify(*build())
