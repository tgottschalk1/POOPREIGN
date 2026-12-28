"""Nightwatch: puts the guns' models, motions and sounds into the weapon stream (extracted/streams/weapons/files). Run after bowgun_stage.py and
motions/stage.py; may be repeated: works from its own clean copies. Rows, texts and icons come from data/stage_rows.py and draw_icons.py.
  tools/.venv/Scripts/python.exe tools/nightwatch/stage.py [--undo] [--v2] [--guns-only]
--v2 (docs/GUNS_V2.md): ids, effects, motions, sounds and the new guns' models from their v2 places, before those are copied over the live ones."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = ROOT/"extracted/nightwatch"; FILES = ROOT/"extracted/streams/weapons/files"
V2 = "--v2" in sys.argv; DATA = ROOT/("data/guns_v2" if V2 else "data"); SND = ROOT/("assets/nightwatch/audio_v2" if V2 else "assets/nightwatch/audio")
BASE, WORK, MO, TOOL = OUT/"base", OUT/"stage_work", OUT/("motions_v2" if V2 else "motions"), ROOT/"tools/NrTool/bin/out/NrTool.exe"
A00, GRAPH = 5000000, 7000500
ONLY = "--guns-only" in sys.argv       # on the untouched game's player files, without the imported weapons -> extracted/nightwatch/guns_only/files
if ONLY: FILES, BASE, WORK, OUT_OPEN = OUT/"guns_only/files", OUT/"guns_only/base", OUT/"guns_only/work", OUT/"guns_only"
else: OUT_OPEN = OUT
PART = re.compile(r"wp_a_(916[1-4]|923[1-9]|9240)(_l)?\.partsbnd\.dcx")   # the guns: 28 files, 8 of them the first four guns
ANI, BEH, HI = "chr/c0000.anibnd.dcx", "chr/c0000.behbnd.dcx", "chr/c0000_a00_hi.anibnd.dcx"
LISTS = (("action/eventnameid.txt", "W_Event"), ("action/statenameid.txt", "Event"))
TOUCHED = (ANI, BEH, HI, *(f for f, _ in LISTS))

def tool(*a):
    r = subprocess.run([str(TOOL), *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise SystemExit(f"{a[0]} failed: {(r.stdout + r.stderr)[-600:]}")
    return r.stdout

def put(a, b):
    """replaces b as a new file: the stream's files can be hard links into somebody's backup, writing into them would change that too"""
    b.parent.mkdir(parents=True, exist_ok=True); t = b.with_name(b.name + ".nwtmp"); shutil.copy2(a, t); os.replace(t, b)

def main():
    every = json.loads((DATA/"nightwatch_ids.json").read_text(encoding="utf-8")); ids = sorted({*every["clips"].values(), *(i for x in every["gun_clips"].values() for i in x.values())})  # guns of one family share ids
    if ONLY:
        sys.path.insert(0, str(ROOT/"tools/streams")); from weapons_common import original
        for rel in TOUCHED: put(Path(original(rel)), FILES/rel)      # the game's own file, from its archive if need be
        (FILES/"parts").mkdir(exist_ok=True)
    ours = b"W_Event%d\"" % ids[0] in (FILES/LISTS[0][0]).read_bytes()
    # OPEN is there from before the first change until all is done: a run that stopped half way goes back to the base. If the weapon stream
    # was rebuilt after such a stop, its files are clean and newer: run once with --fresh
    OPEN = OUT_OPEN/"stage_open"; ours = (ours or OPEN.exists()) and "--fresh" not in sys.argv
    if not ours:
        OPEN.unlink(missing_ok=True)
        for rel in TOUCHED: put(FILES/rel, BASE/rel)
    OPEN.write_text("nightwatch/stage.py is changing the weapon stream")
    for rel in TOUCHED: put(BASE/rel, FILES/rel)
    print("base:", "own copies restored" if ours else "new copies taken")
    for p in list(FILES.glob("parts/wp_a_*")):
        if PART.fullmatch(p.name): p.unlink()
    shutil.rmtree(FILES/"audio/nightwatch", ignore_errors=True)
    if "--undo" in sys.argv: OPEN.unlink(); print("undone"); return
    WORK.mkdir(parents=True, exist_ok=True)
    spec, graph = json.loads((MO/"tae_spec.json").read_text())["anims"], json.loads((MO/"graph_events.json").read_text())
    clips = sorted(p.stem for p in (MO/"clips_a00_hi").glob("*.hkx"))
    assert sorted(a["id"] for a in spec) == sorted(g["id"] for g in graph) == ids and clips == [f"a000_{i:06d}" for i in ids], "motions and ids differ: run motions/make.py and stage.py"
    tool("binder-get", BASE/ANI, A00, WORK/"a00.tae"); tool("tae-add-anims", WORK/"a00.tae", MO/"tae_spec.json", WORK/"a00_out.tae")
    tool("binder-replace", FILES/ANI, A00, WORK/"a00_out.tae")
    tool("nr-append-anims", BASE/HI, MO/"clips_a00_hi", FILES/HI, WORK/"append.json")
    tool("binder-get", BASE/BEH, GRAPH, WORK/"graph_in.hkx"); tool("graph-event-add", WORK/"graph_in.hkx", "Event60492", MO/"graph_events.json", WORK/"graph.hkx")
    tool("binder-replace", FILES/BEH, GRAPH, WORK/"graph.hkx")
    for f, prefix in LISTS:
        data = (BASE/f).read_bytes().rstrip(b"\0"); got = re.findall(rb'(?m)^(\d+)\s*=\s*"([^"]*)"', data)
        assert got, f
        num, seen = max(int(i) for i, _ in got), {n for _, n in got}; lines = []
        for i in ids:
            n = f"{prefix}{i}".encode(); assert n not in seen, n
            num += 1; lines.append(b'%-4d = "%s"\r\n' % (num, n))
        data = re.sub(rb"(?m)^Num(\s*)= \d+", lambda m: b"Num" + m[1] + b"= %d" % num, data, count=1).rstrip(b"\r\n") + b"\r\n" + b"".join(lines)
        (FILES/f).write_bytes(data + b"\0" * (-len(data) % 16))
    models = sorted(int(w["model"]) for w in every["weapons"].values()); place = {p.name: p for d in (("models", "models_v2") if V2 else ("models",)) for p in (OUT/d).glob("wp_a_*") if PART.fullmatch(p.name)}  # v2 wins
    parts = [p for n, p in sorted(place.items()) if int(PART.fullmatch(n)[1]) in models]; assert len(parts) == 2 * len(models), f"{len(parts)} part files for {len(models)} guns"
    for p in parts: shutil.copy2(p, FILES/"parts"/p.name)
    snd = FILES/"audio/nightwatch"; shutil.copytree(SND, snd)
    # read back
    tool("binder-get", FILES/ANI, A00, WORK/"check.tae"); tool("binder-get", FILES/BEH, GRAPH, WORK/"check.hkx")
    assert (WORK/"check.tae").read_bytes() == (WORK/"a00_out.tae").read_bytes() and (WORK/"check.hkx").read_bytes() == (WORK/"graph.hkx").read_bytes()
    for f, prefix in LISTS: assert all((FILES/f).read_bytes().count(f'"{prefix}{i}"'.encode()) == 1 for i in ids), f
    fx = json.loads((DATA/"nightwatch_fx.json").read_text(encoding="utf-8")); want = set(re.findall(r'"([^"]*nightwatch/[^"]*\.wav)"', json.dumps(fx)))
    missing = [w for w in want if not (FILES/w).exists()]; assert want and not missing, missing[:5]
    OPEN.unlink()
    print(f"staged: {len(ids)} motions, {len(parts)} part files, {len(list(snd.glob('*.wav')))} sounds ({len(want)} named by the data)")

if __name__ == "__main__": main()
