"""Bodies whose death clip never says "Death State": the engine then never finishes the death, and nobody is paid (owner, 2026-12-27:
the Wandering Vagrant gave no runes). Adds that event (type 0, jump table 12) as hk_host.py does. Safe to run again; build_addon.py calls it."""
import json, shutil, subprocess
from pathlib import Path
import hk_host as h
ROOT = h.ROOT; X = ROOT/"extracted/daybreak"
# model, death clip, source, the addon's own copy
BODIES = [("c6917", 3030, X/"chr/files/chr", X/"chr/files/chr"), ("c8390", 3017, ROOT/"mod/chr", X/"ror2/files/chr"), ("c8230", 3001, ROOT/"mod/chr", X/"ror2/files/chr")]


def marks(path, clip):
    r = subprocess.run([str(h.TOOL), "tae-event-bytes", str(path), str(clip), "0"], capture_output=True, text=True, check=True)
    return sum(1 for l in r.stdout.split("\n") if l.strip().rsplit(" ", 1)[-1].startswith("0C000000"))


def main():
    for model, clip, source, target in BODIES:
        work = X/"death_marks"/model; work.mkdir(parents=True, exist_ok=True); name = f"{model}.anibnd.dcx"; dst = target/name
        if not dst.exists() or source != target: target.mkdir(parents=True, exist_ok=True); dst.unlink(missing_ok=True); shutil.copy2(source/name, dst)
        id_, old = h.tae(dst); (work/"old.tae").write_bytes(old)
        if marks(work/"old.tae", clip): print("death mark there:", model); continue
        (work/"donor.tae").write_bytes(h.tae(ROOT/"mod"/h.DONOR)[1])
        (work/"spec.json").write_text(json.dumps({"anims": [{"id": clip, "extend": True, "events": [
            {"donor_tae": str(work/"donor.tae"), "donor_anim": 10000, "donor_type": 0, "start": .1, "end": .2}]}]}))
        subprocess.run([str(h.TOOL), "tae-add-anims", str(work/"old.tae"), str(work/"spec.json"), str(work/"new.tae")], check=True, capture_output=True)
        fresh = work/name; shutil.copy2(dst, fresh); subprocess.run([str(h.TOOL), "binder-replace", str(fresh), str(id_), str(work/"new.tae")], check=True, capture_output=True)
        (work/"back.tae").write_bytes(h.tae(fresh)[1])
        if marks(work/"back.tae", clip) != 1: raise SystemExit(f"{model}: death mark not written")
        dst.unlink(); shutil.copy2(fresh, dst); print("death mark added:", model, clip)


if __name__ == "__main__": main()
