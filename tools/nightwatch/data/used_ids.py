"""Every row id in use: game, the base build, our installed regulation, all staged rows.json (proof folders too)."""
import collections, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools/streams"))
import regulation as R  # noqa: E402

def used(built=(), *streams):
    """built: more folders with a regulation.bin; streams: more folders with rows.json"""
    out = collections.defaultdict(lambda: collections.defaultdict(set))
    for tag, folder in (("streams", R.DB), ("ours", ROOT/"mod"), ("game", R.GAME), *(("built", b) for b in built)):
        data, _ = R.tables(folder)
        for name, raw in data.items():
            for i in R.Raw(raw).by_id: out[name][i].add(tag)
    for f in (f for s in (ROOT/"extracted/streams", *streams) for f in s.rglob("rows*.json")):
        if "probe" in f.parts: continue
        try: doc = json.loads(f.read_text(encoding="utf-8-sig"))
        except ValueError: continue
        if not isinstance(doc, dict): continue
        for sec in ("rows", "edit", "drop"):
            for r in doc.get(sec, []):
                if isinstance(r, dict) and "param" in r: out[r["param"]][r["id"]].add(f.relative_to(ROOT/"extracted").as_posix())
    return out
