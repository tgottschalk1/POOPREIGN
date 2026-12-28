"""Stream `lotf` of the Daybreak addon: the Lords of the Fallen creatures built by tools/lotf/build_lotf_enemy.py.

    tools/.venv/Scripts/python.exe tools/daybreak/lotf_stream.py [key ...]        (default: every roster entry with a staged build)

Takes the newest STAGED build of each creature and writes only extracted/daybreak/lotf/: files/chr, root/bosses, rows.json, catalog.json.
Never touches mod/, data/enemies.json or an installed copy; regulation.py and build_addon.py merge it."""
import json, os, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT/"tools/daybreak")]
import encounters_stream as es
OUT = ROOT/"extracted/daybreak/lotf"; BUILD = ROOT/"extracted/lotf/build"
read = lambda p: json.loads(Path(p).read_text(encoding="utf8"))
def write(p, j): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(j, indent=1, ensure_ascii=False)+"\n", encoding="utf8")

def newest(dst):
    for w in sorted(BUILD.glob(f"{dst}-*"), reverse=True):
        if (w/"build_report.json").exists() and read(w/"build_report.json")["status"] == "staged" and (w/"definition.json").exists(): return w

def main(keys):
    roster = read(ROOT/"data/lotf_roster.json")["units"]; keys = keys or [k for k in roster if newest(roster[k]["dst"])]
    out = OUT.parent/"lotf_next"; shutil.rmtree(out, ignore_errors=True)
    theirs, ours, game = es.Regulation(es.DB), es.Regulation(ROOT/"mod"), es.Regulation(es.GAME); rows, seen, catalog = [], {}, []
    for k in keys:
        cfg = roster[k]; dst = cfg["dst"]; w = newest(dst)
        if not w: raise SystemExit(f"{k}: no staged build")
        if any((es.DB/"chr").glob(f"{dst}*")) or any((ROOT/"mod/chr").glob(f"{dst}*")): raise SystemExit(f"{dst} is taken")
        files = sorted((w/"package/chr").glob(f"{dst}*")); need = {f"{dst}{s}.dcx" for s in (".chrbnd", ".anibnd", ".behbnd", "_h.texbnd", "_l.texbnd")}
        if need-{p.name for p in files}: raise SystemExit(f"{k}: missing {need-{p.name for p in files}}")
        (out/"files/chr").mkdir(parents=True, exist_ok=True)
        for p in files: shutil.copy2(p, out/"files/chr"/p.name)
        sound = ROOT/"extracted/lotf/audio"/k   # tools/lotf/lotf_audio.py
        if (sound/"audio.json").exists(): shutil.copytree(sound, out/"files/audio"/dst)
        else: print(f"  {k}: no sounds")
        d = read(w/"definition.json"); boss = d["boss"]; folder = "".join(c for c in cfg["name"].title() if c.isalnum())
        base = out/"root/bosses/LordsOfTheFallen"/folder; write(base/"boss.json", boss); write(base/boss["controller"]["config"], d["controller"]); write(base/"animations.json", {"animations": d["animations"]})
        for r in read(w/"spec.json")["rows"]:
            r = dict(r); r.pop("name", None); r["from"] = "ours"; key = (r["param"], r["id"])
            if key in seen:
                if seen[key] != r: raise SystemExit(f"{k}: {key} differs between creatures")
                continue
            seen[key] = r
            for who, t in (("Daybreak", theirs), ("the game", game)):
                if r["id"] in t.table(r["param"]): raise SystemExit(f"{k}: {key} belongs to {who}")
            if r["id"] in ours.table(r["param"]) and not k_shared(key): raise SystemExit(f"{k}: {key} is one of our other rows")
            if r["copy_from"] not in ours.table(r["param"]): raise SystemExit(f"{k}: {key} copies the missing row {r['copy_from']}")
            if not k_shared(key) or key[1] not in ours.table(r["param"]): rows.append(r)
        catalog.append(dict(id=boss["id"], display_name=boss["display_name"], source_game=boss["source_game"], model=dst, kind=boss["kind"], origin="import", status=boss["status"], spawnable=True,
                            definition=(base/"boss.json").relative_to(out/"root").as_posix(), source_chr=cfg["mesh"].split("/")[-1], identity_review="reviewed", evidence=[f"Built by build_lotf_enemy.py ({w.name})"], notes=boss["notes"]))
    write(out/"rows.json", dict(rows=rows, edit=[], drop=[])); write(out/"catalog.json", dict(entries=catalog))
    old = OUT.parent/"lotf_old"; shutil.rmtree(old, ignore_errors=True)
    if OUT.exists(): os.rename(OUT, old)
    os.rename(out, OUT); shutil.rmtree(old, ignore_errors=True)
    print("lotf staged:", len(catalog), "creatures,", len(rows), "rows,", sum(1 for _ in (OUT/"files/chr").iterdir()), "files:", ", ".join(c["display_name"] for c in catalog))

def k_shared(key): return key == ("NpcThinkParam", 69990101)    # the bullet search row every import shares

if __name__ == "__main__": main(sys.argv[1:])
