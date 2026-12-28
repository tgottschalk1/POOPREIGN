"""Bisect variants of the merged player files -> extracted/daybreak/weapons/variants_test/<name>/{chr,action}."""
import json
import shutil

import weapons_tool
from weapons_common import DB, OUT, WORK, binder, entries, fix, tool

V = OUT / "variants_test"
F = OUT / "files"


def beh(name, graph):
    p = V / name / "chr/c0000.behbnd.dcx"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(fix((DB / "chr/c0000.behbnd.dcx").read_bytes()))
    tool("binder-replace", p, 7000500, graph)


def copy(name, *rels):
    for r in rels:
        (V / name / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(F / r, V / name / r)


if __name__ == "__main__":
    shutil.rmtree(V, ignore_errors=True)
    db = WORK / "in/db_graph.hkx"
    NAMES = ("action/eventnameid.txt", "action/statenameid.txt")
    tool("hk-roundtrip", db, WORK / "v_rt.hkx")
    print("round trip byte-identical:", db.read_bytes() == (WORK / "v_rt.hkx").read_bytes())
    beh("beh_roundtrip", WORK / "v_rt.hkx")
    tool("graph-event-add", db, "Event60492", WORK / "events.json", WORK / "v_events.hkx")
    beh("beh_events_only", WORK / "v_events.hkx")
    copy("beh_events_only", *NAMES)
    beh("beh_grabs_only", WORK / "graph_recv.hkx")
    copy("tae_only", "chr/c0000.anibnd.dcx")
    copy("clips_only", "chr/c0000_a00_hi.anibnd.dcx")
    copy("names_only", *NAMES)
    # Daybreak's a00.tae written back with nothing added
    (WORK / "v_none.json").write_text(json.dumps({"anims": []}))
    tool("tae-add-anims", WORK / "in/db_a00.tae", WORK / "v_none.json", WORK / "v_a00.tae")
    a, b = (WORK / "in/db_a00.tae").read_bytes(), (WORK / "v_a00.tae").read_bytes()
    print("a00.tae round trip:", len(a), len(b), a == b)
    p = V / "tae_roundtrip/chr/c0000.anibnd.dcx"
    p.parent.mkdir(parents=True)
    p.write_bytes(fix((DB / "chr/c0000.anibnd.dcx").read_bytes()))
    tool("binder-replace", p, 5000000, WORK / "v_a00.tae")
    for f in sorted(V.rglob("*.*")):
        if f.suffix == ".dcx":
            entries(f)
        print(f.relative_to(V), f.stat().st_size)
