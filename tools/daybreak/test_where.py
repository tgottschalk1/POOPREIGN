"""Agent test helper: where is the player on the map? Votes over census enemies whose native map placement is known.
Prints the hop (tprel dx dz) to the night circles: test_where.py [--tiles 43_38 44_39 ...]"""
import collections, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import encounters_stream as es
T = Path("C:/GameMashups/PoopreignTest")
def parts(tiles):
    cache = es.ROOT/"extracted/daybreak/test_parts.json"; have = json.loads(cache.read_text()) if cache.exists() else {}
    for f in sorted((es.NATIVE/"map/mapstudio").glob("m60_4*_00.msb.dcx")):
        t = f.name[4:9]
        if t not in tiles or t in have: continue
        gx, gz = map(int, t.split("_"))
        have[t] = [(p["NpcParamId"], gx*256+p["Position"]["X"], p["Position"]["Y"], gz*256+p["Position"]["Z"]) for p in es.inspect(f)["Parts"]["Enemies"]]
    cache.write_text(json.dumps(have)); return [p for t in tiles if t in have for p in have[t]]
def where(tiles):
    chars = json.loads((T/"logs/poopreign_census.json").read_text())["chars"]; me = next(c for c in chars if c.get("main_player"))["pos"]
    by = collections.defaultdict(list); vote = collections.Counter()
    for n, x, y, z in parts(tiles): by[n].append((x, z))
    for c in chars:
        spots = by.get(c["npc"], [])
        if c["npc"] and 0 < len(spots) <= 30:
            for x, z in {(round(x-(c["pos"][0]-me[0])), round(z-(c["pos"][2]-me[2]))) for x, z in spots}: vote[x, z] += 1
    return vote.most_common(4)
if __name__ == "__main__": print(where(sys.argv[1:] or ["43_38", "44_38", "44_39", "44_40", "43_39", "45_39"]))
