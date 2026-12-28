"""tools/nightwatch/data/loot_sources.json: which item lots belong ONLY to chests, and which ONLY to strong enemies.
    python loot_sources.py <maps.txt>   # output of loot_probe.cs.txt over the map folders in overlay order
T lines: map, treasure lot, 1 = in a chest, count. E lines: map, NpcParam, 0, count."""
import collections, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT/"tools/streams"))
import regulation as R  # noqa: E402
from param_codec import schema_for  # noqa: E402


def main(path):
    d, v = R.tables(R.DB); s = schema_for(ROOT, "NR", "NpcParam", v); raw = R.Raw(d["NpcParam"]).by_id
    npc = {i: s.decode(r[2]) for i, r in raw.items()}
    staged = {}
    for r in json.loads((ROOT/"extracted/streams/encounters/rows.json").read_text(encoding="utf-8-sig"))["rows"]:
        if r["param"] == "NpcParam": staged[r["id"]] = {**npc.get(r["copy_from"], {}), **r["set"]}
    chest, loose, count = collections.Counter(), set(), collections.Counter()
    for line in Path(path).read_text().splitlines():
        kind, _, i, c, n = line.split()
        if kind == "E": count[int(i)] += int(n)
        elif c == "1": chest[int(i)] += int(n)
        else: loose.add(int(i))
    if len(chest) < 50 or not count: raise SystemExit(f"{path}: {len(chest)} chest lots, {len(count)} enemies: the probe did not run")
    out = {"comment": "written by loot_sources.py; number = placements over all Limveld map variants", "chest": {str(i): n for i, n in sorted(chest.items()) if i not in loose}}
    for key in ("itemLotId_enemy", "itemLotId_map"):
        strong, other = collections.Counter(), set()
        for i, r in [*npc.items(), *staged.items()]:
            lot = r.get(key, -1)
            if lot <= 0: continue
            if r["teamType"] in (7, 33): strong[lot] += count[i]
            else: other.add(lot)
        out["strong_"+key[10:]] = {str(i): n for i, n in sorted(strong.items()) if i not in other}
    (Path(__file__).parent/"loot_sources.json").write_text(json.dumps(out, indent=0)+"\n")
    print({k: (len(x), sum(x.values())) for k, x in out.items() if k != "comment"})


if __name__ == "__main__": main(sys.argv[1])
