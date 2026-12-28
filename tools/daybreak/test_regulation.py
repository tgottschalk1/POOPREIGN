"""Test copy only: the assembled addon's regulation + forced rows -> C:/GameMashups/PoopreignTest/mod/regulation.bin.

    test_regulation.py [rows.json ...] [--night1 4851] [--night2 4869]"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import regulation as r
SRC, DST = r.OUT, Path("C:/GameMashups/PoopreignTest/mod")   # the last assembled regulation; never the output itself
a = argparse.ArgumentParser(); a.add_argument("rows", nargs="*"); a.add_argument("--night1", type=int); a.add_argument("--night2", type=int); a = a.parse_args()
raw, version = r.tables(SRC); T = {}
def table(n):
    if n not in T: T[n] = r.Raw(raw[n])
    return T[n]
edits = [e for f in a.rows for e in json.loads(Path(f).read_text(encoding="utf8"))["edit"]]
for i in table("LotResultPlayAreaParam").by_id:
    s = {k: v for k, v in (("bossId1", a.night1), ("bossId2", a.night2)) if v}
    if s: edits.append(dict(param="LotResultPlayAreaParam", id=i, set=s))
# Limveld only: no Great Hollow pattern (rows 1004..1094 step 10), and no shifting earth either, so that every test sees the same map
for i in table("MapPatternSet").by_id:
    if i % 10: edits.append(dict(param="MapPatternSet", id=i, set=dict(weight=0, chaosMatchWeight=0)))
for e in edits:
    row = table(e["param"]).by_id[e["id"]]; row[2] = r.schema_for(r.ROOT, "NR", e["param"], version).encode(e["set"], row[2])
work = r.OUT/"test_tables"; shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
for n, t in T.items(): (work/f"{n}.param").write_bytes(t.pack())
out = DST/"regulation.bin"; out.unlink(missing_ok=True)   # a hard link to the real addon: never write through it
subprocess.run([str(r.ROOT/"tools/NrTool/bin/out/NrTool.exe"), "regulation-replace-params", str(SRC/"regulation.bin"), str(work), str(out)], check=True)
print("test regulation:", len(edits), "edits", {k: len(t.rows) for k, t in T.items()})
# the loop refuses tables that differ from its fingerprints: give the test copy the values this script changed
f = Path("extracted/daybreak/loop/root/data/poopreign/params.json"); f = r.ROOT/f; j = json.loads(f.read_text(encoding="utf8"))
new = {}
for e in edits: new.setdefault((e["param"], e["id"]), {}).update(e["set"])
for name, q in j["params"].items():
    for c in q["checks"]: c["value"] = new.get((name, c["row"]), {}).get(c["field"], c["value"])
dst = DST.parent/"data/poopreign/params.json"; dst.unlink(missing_ok=True); dst.write_text(json.dumps(j, indent=1)+"\n", encoding="utf8")
# loop_tables.json writes bosses, camps and drops at run time: with forced rows it would undo them, so that test copy goes without
rare = DST.parent/"data/poopreign/loop_tables.json"; rare.unlink(missing_ok=True)
source = f.parent/"loop_tables.json"
if not (a.rows or a.night1 or a.night2) and source.exists(): shutil.copy2(source, rare)
print("rare things per loop:", "on" if rare.exists() else "off in this test copy")
