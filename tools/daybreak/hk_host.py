"""The hidden host of a Hollow Knight fight (c8451) must finish its death, or the game pays no runes and drops no reward.

Its death clip is 20001 (graph roles 10000/10001 -> 20001) and had no "Death State" event (type 0, jump table 12), which every paying
body has (Daybreak's c4720, our c8420: clip 10000 at 0.833 s). Writes the addon's own copy of c8451.anibnd.dcx; mod/ stays unchanged."""
import json, shutil, subprocess
import encounters_stream as es
from chr_common import open_binder
ROOT = es.ROOT
TOOL = next(p for p in (ROOT/"tools/NrTool/bin/next/NrTool.exe", ROOT/"tools/NrTool/bin/out/NrTool.exe") if p.exists())
REL, DONOR, CLIP = "chr/c8451.anibnd.dcx", "chr/c8420.anibnd.dcx", 20001


def tae(path):
    e = next(e for e in open_binder(path).entries if e.name.lower().endswith(".tae")); return e.id if hasattr(e, "id") else e.entry_id, bytes(e.data)


def deaths(path):
    r = subprocess.run([str(TOOL), "tae-event-bytes", str(path), str(CLIP), "0"], capture_output=True, text=True, check=True)
    return sum(1 for l in r.stdout.split("\n") if l.strip().rsplit(" ", 1)[-1].startswith("0C000000")), len(r.stdout.strip().split("\n"))


def build(files, work):
    work.mkdir(parents=True, exist_ok=True); id_, old = tae(ROOT/"mod"/REL)
    (work/"host.tae").write_bytes(old); (work/"donor.tae").write_bytes(tae(ROOT/"mod"/DONOR)[1])
    (work/"spec.json").write_text(json.dumps({"anims": [{"id": CLIP, "extend": True, "events": [
        {"donor_tae": str(work/"donor.tae"), "donor_anim": 10000, "donor_type": 0, "start": .1, "end": .2}]}]}))
    subprocess.run([str(TOOL), "tae-add-anims", str(work/"host.tae"), str(work/"spec.json"), str(work/"new.tae")], check=True)
    dst = files/REL; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(ROOT/"mod"/REL, dst)
    subprocess.run([str(TOOL), "binder-replace", str(dst), str(id_), str(work/"new.tae")], check=True)
    (work/"back.tae").write_bytes(tae(dst)[1]); a, b = deaths(work/"host.tae"), deaths(work/"back.tae")
    if a != (0, 2) or b != (1, 3): raise SystemExit(f"c8451 death event: before {a}, after {b}")
    print("host death event added:", a, "->", b)


if __name__ == "__main__": build(ROOT/"extracted/daybreak/hk/files", ROOT/"extracted/daybreak/hk/work/host")
