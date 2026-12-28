"""Put the Chained Ogre's player grab receivers (families 70980 / 70990) back into the INSTALLED player archives.

Owner 2026-12-14: "grab doesn't work, i just phase through him". The installed mod/chr/c0000*.anibnd.dcx carry no
70980/70990 clips or TAE records: build_sekiro_grabs_roster.py rebuilt the shared player package from the native
originals on 2026-10-09 18:30 with only the roster families (71000-71100; the Ogre is not in data/sekiro_roster.json, so
throws() never listed it), and every later importer (DS3 / DS2 / ER) appended onto that. The Ogre's ThrowParam rows
(regulation base) still name defAnimId 70980 / 70990, so the paired throw finds no victim side.

Append-only, like tools/eldenring/build_er_grabs.py: the verified Ogre export (extracted/sekiro/c5020/player_grabs/
export_protocol_v3, unchanged since the in-game verified grab) -> nr-anims -> nr-append-anims onto the installed bank,
nr-receiver-graph / nr-receiver-tae onto the installed graph / TAE with only these two families. Every existing entry
is kept (verified).

    tools/.venv/Scripts/python.exe tools/convert/append_ogre_receivers.py              # stage + verify (no mod/)
    tools/.venv/Scripts/python.exe tools/convert/append_ogre_receivers.py --install W  # game closed; lead only
No regulation change is needed (DLL / regulation untouched).
"""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
EXPORT = ROOT / "extracted/sekiro/c5020/player_grabs/export_protocol_v3"
FAMILIES = [{"family": 70980, "dead_start": 2.4666667, "source": "ogre"},
            {"family": 70990, "dead_start": 1.9666667, "source": "ogre"}]
FILES = ("c0000_a00_hi.anibnd.dcx", "c0000.anibnd.dcx", "c0000.behbnd.dcx")
TAE_ENTRY, GRAPH_ENTRY = 5000000, 7000500


def nrtool(*args, cwd=ROOT):
    p = subprocess.run([str(TOOL), *map(str, args)], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(p.stdout + p.stderr)[-1500:]}")
    return p.stdout


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bank_ids(path):
    os.environ.setdefault("USERPROFILE", str(ROOT / "extracted/stationary_miss_audit/reader_profile"))
    from soulstruct.containers import Binder
    return {e.entry_id for e in Binder.from_path(path).entries}


def tae_ids(anibnd, work, name):
    nrtool("binder-get", anibnd, TAE_ENTRY, work / f"{name}.tae")
    nrtool("tae-dump", work / f"{name}.tae", "NR", "--json", work / f"{name}_tae.json", cwd=ROOT / "tools/smithbox")
    return {a["id"] for a in json.loads((work / f"{name}_tae.json").read_text())}


def stage():
    installed = ROOT / "mod/chr"
    work = ROOT / "extracted/sekiro/build" / datetime.now().strftime("ogre-receivers-%Y%m%d-%H%M%S")
    (work / "player").mkdir(parents=True)
    base = {f: digest(installed / f) for f in FILES}
    before_bank = bank_ids(installed / "c0000_a00_hi.anibnd.dcx")
    before_tae = tae_ids(installed / "c0000.anibnd.dcx", work, "input")
    slots = [f["family"] + k for f in FAMILIES for k in range(5)]
    if any(1000000000 + s in before_bank for s in slots) or any(s in before_tae for s in slots):
        raise SystemExit("Ogre receivers already installed; nothing to do")
    export = work / "export"
    export.mkdir()
    for f in FAMILIES:
        for k in range(3):
            shutil.copy2(EXPORT / f"{f['family'] + k}.json", export / f"{f['family'] + k}.json")
    (work / "families.json").write_text(json.dumps({"families": FAMILIES}, indent=2))
    nrtool("nr-anims", export, "c0000", work / "nr_clips")
    player = work / "player"
    nrtool("nr-append-anims", installed / "c0000_a00_hi.anibnd.dcx", work / "nr_clips", player / "c0000_a00_hi.anibnd.dcx", work / "bank.json")
    nrtool("binder-get", installed / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "input.hkx")
    nrtool("nr-receiver-graph", work / "input.hkx", work / "receiver.hkx", work / "graph.json", work / "families.json")
    nrtool("nr-receiver-tae", work / "input.tae", export, work / "a00.tae", work / "tae.json", work / "families.json")
    for name in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
        shutil.copy2(installed / name, player / name)
    nrtool("binder-replace", player / "c0000.anibnd.dcx", TAE_ENTRY, work / "a00.tae")
    nrtool("binder-replace", player / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "receiver.hkx")
    # verify: the new clips / records are there and nothing existing was dropped
    after_bank = bank_ids(player / "c0000_a00_hi.anibnd.dcx")
    missing = [s for f in FAMILIES for s in range(f["family"], f["family"] + 3) if 1000000000 + s not in after_bank]
    after_tae = tae_ids(player / "c0000.anibnd.dcx", work, "verify")
    absent = [s for s in slots if s not in after_tae]
    graph = json.loads((work / "graph.json").read_text())
    added = {int(s) for s in graph.get("added", [])}
    report = {"base_sha256": base, "bank": [len(before_bank), len(after_bank)], "tae": [len(before_tae), len(after_tae)],
              "missing_clips": missing, "absent_tae": absent, "dropped_bank": len(before_bank - after_bank),
              "dropped_tae": len(before_tae - after_tae), "graph_added": sorted(added & set(slots)),
              "graph_missing": sorted(set(slots) - added) if added else "graph.json lists no 'added' slots"}
    report["status"] = "STAGED" if not (missing or absent or report["dropped_bank"] or report["dropped_tae"]) else "FAILED"
    (work / "report.json").write_text(json.dumps(report, indent=2))
    print(work, json.dumps(report))
    return work


def install(work):
    work = Path(work)
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    if "nightreign.exe" in out.lower():
        raise SystemExit("Nightreign is running; close it first")
    report = json.loads((work / "report.json").read_text())
    if report["status"] != "STAGED":
        raise SystemExit("stage did not verify")
    for f in FILES:
        if digest(ROOT / "mod/chr" / f) != report["base_sha256"][f]:
            raise SystemExit(f"mod/chr/{f} changed since staging; stage again")
    backup = ROOT / "backups" / work.name
    backup.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(ROOT / "mod/chr" / f, backup / f)
        shutil.copy2(work / "player" / f, ROOT / "mod/chr" / f)
    print("installed; backup", backup)


if __name__ == "__main__":
    if "--install" in sys.argv:
        install(sys.argv[sys.argv.index("--install") + 1])
    else:
        stage()
