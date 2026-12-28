"""Test copy only: rows files for test_regulation.py that put the four Lords of the Fallen camps on fixed places of EVERY map
pattern test_regulation.py leaves active, so the position does not depend on which pattern the game draws.
    test_camps_rows.py      -> test_rows/camp_<site>.json (one camp), camps_all.json (all four), camps.json (places, for test_camps.py)
Reads extracted/daybreak/lead/regulation.bin and the encounters stream; run again after a rebuild of the streams."""
import collections, json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import encounters_stream as es, regulation as r, runs_themes as themes, runs_great_hollow as hollow
OUT = Path(__file__).parent/"test_rows"
PLACE = {3010: 2108, 3230: 2101, 3420: 2106, 3830: 2100}   # attach points that all 240 active patterns fill
NAMES = {3010: "Rhogar incursion", 3230: "Shuja hunting ground", 3420: "Umbral rift", 3830: "Hallowed Sentinels"}
FIELDS = ("smallBaseMapId", "mapIndex", "variationId", "modifier")
raw, version = r.tables(r.OUT)


class Db:
    def table(self, n):
        s = r.schema_for(r.ROOT, "NR", n, version); return {i: s.decode(x[2]) for i, x in r.Raw(raw[n]).by_id.items()}


def lots(rows, active, sites, var):
    now = {i: dict(q) for i, q in rows.items() if q["patternId"] in active}; by = collections.defaultdict(list)
    for i in sorted(now): by[now[i]["patternId"]].append(i)
    for p, ids in by.items():
        for site in sites:
            at = [i for i in ids if now[i]["attachId"] == PLACE[site]]; assert len(at) == 1, (p, site, at)
            t = now[at[0]]; rest = [now[i] for i in ids if i != at[0]]
            if t["smallBaseMapId"] != site:
                mine = [q for q in rest if q["smallBaseMapId"] == site]
                if mine:   # the camp stands elsewhere in this pattern: the two places change over
                    q = min(mine, key=lambda q: q["mapIndex"]); keep = {f: t[f] for f in FIELDS}; t.update({f: q[f] for f in FIELDS}); q.update(keep)
                else:   # a new camp: number 0; the copies of the map it replaces stay numbered without a gap
                    old = [q for q in rest if q["smallBaseMapId"] == t["smallBaseMapId"]]; last = max(old, key=lambda q: q["mapIndex"], default=None)
                    if last and last["mapIndex"] > t["mapIndex"]: last["mapIndex"] = t["mapIndex"]
                    t.update(smallBaseMapId=site, mapIndex=0, modifier=0)
            t["variationId"] = var[site]
            for q in rest:   # one variation of ours at most once per pattern (same entity numbers)
                if q["smallBaseMapId"] == site and q["variationId"] == var[site]: q["variationId"] = 0
        for site in sites:
            q = [now[i] for i in ids if now[i]["smallBaseMapId"] == site]
            assert sum(x["variationId"] == var[site] for x in q) == 1 and len({x["mapIndex"] for x in q}) == len(q), (p, site)
            assert next(x for x in q if x["variationId"] == var[site])["attachId"] == PLACE[site], (p, site)
    return [dict(param="LotResultSmallBaseAndSpot", id=i, set={f: q[f] for f in FIELDS if q[f] != rows[i][f]}) for i, q in now.items() if any(q[f] != rows[i][f] for f in FIELDS)]


def main():
    db = Db(); rows = db.table("LotResultSmallBaseAndSpot"); gh = hollow.patterns(db)
    active = {q["patternId"] for q in db.table("LotResultMapPatternFlag").values() if q["patternSetId"] % 10 == 0} - gh
    points = db.table("SmallBaseAndSpotAttachPoint"); var, camps = {}, []
    manifest = json.loads((es.ROOT/"extracted/daybreak/encounters/root/data/poopreign/native_manifest.json").read_text(encoding="utf8"))["encounters"]
    for site, attach in PLACE.items():
        m = f"m{site//100}_{site%100:02d}_00_00"; chief = next(k["chief"] for k in themes.CAMPS if k["name"] == NAMES[site])
        slot, = [e["slot"] for e in manifest if e["slot"].startswith(m+"/camp") and e["slot"].endswith("/chief") and e["members"][0]["registry"] == chief]
        var[site] = int(slot.split("/")[1][4:]); assert all(q["variation"] == var[site] for e in manifest if e["slot"] == slot for q in e["members"])
        a = points[attach]; ax, az = a["gridXNo"]*256+a["posX"], a["gridZNo"]*256+a["posZ"]; t = math.radians(a["unknown_17"]); c, s = math.cos(t), math.sin(t)
        who = [dict(id=q["registry"], slot=e["slot"], x=round(ax+q["position"][0]*c+q["position"][2]*s, 1), y=round(a["posY"]+q["position"][1], 1),
                    z=round(az-q["position"][0]*s+q["position"][2]*c, 1)) for e in manifest if e["slot"].startswith(f"{m}/camp{var[site]}/") for q in e["members"]]
        assert who, m
        camps.append(dict(site=site, name=NAMES[site], prefix=f"{m}/camp{var[site]}/", attach=attach, x=ax, y=a["posY"], z=az, creatures=who))
    OUT.mkdir(exist_ok=True); write = lambda n, j: (OUT/n).write_text(json.dumps(j, indent=1)+"\n", encoding="utf8")
    for name, sites in [(f"camp_{s}.json", [s]) for s in PLACE]+[("camps_all.json", list(PLACE))]:
        e = lots(rows, active, sites, var); write(name, dict(edit=e)); print(name, len(e), "edits in", len(active), "patterns")
    write("camps.json", camps)
    for k in camps: print(k["site"], k["name"], k["prefix"], "attach", k["attach"], "centre", (k["x"], k["y"], k["z"]), "chief", k["creatures"][0])


if __name__ == "__main__": main()
