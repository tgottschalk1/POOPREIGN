"""Stream `runs`: can every import we keep appear in a run, and how often? Called by encounters_stream.py; a gap fails the build."""
import collections
import encounters_stream as es
import runs_themes as themes, runs_great_hollow as hollow
# reasons why an import needs no place of its own; anything else that has none is an error
FINE = ("registry status is not available for combat", "alias of ", "Owner 2026-11-09: only Looking Glass Knight")
VISITS = dict(camp=4, field=4, world=4)   # assumption for "met": what one run gets round to, the rest of the map is not reached


def invaders():
    """Import -> the invasions that can send it at some point of a run (cards and transports of data/poopreign/invasions_run.json)."""
    out = collections.defaultdict(list)
    for v in es.read(es.ROOT/"data/poopreign/invasions_run.json")["invasions"]:
        if not v["enabled"]: continue
        for id_ in [u["id"] for u in v["units"]]+[t["id"] for t in v["arrival"].get("transports", [])]: out[id_].append(v["name"])
    return out


def closure(c, ids):
    """Members plus phases, companions and everything their controllers can call in."""
    todo, seen = list(ids), set(ids)
    while todo:
        i = todo.pop(); d, k = c.defs.get(i, {}), c.controllers.get(i, {})
        for child in (d.get("successor", {}).get("id"), *[x["id"] for x in d.get("companions", [])], *(k.get("dependencies") or []), *(k.get("reinforcements") or [])):
            if child and child not in seen: seen.add(child); todo.append(child)
    return seen


def check(c, rows, shares):
    lots = {i: dict(r) for i, r in c.db.table("LotResultSmallBaseAndSpot").items()}; plays = {i: dict(r) for i, r in c.db.table("LotResultPlayAreaParam").items()}
    gh = hollow.patterns(c.db)   # runs are counted on Limveld only
    for e in rows["edit"]:
        for name, t in (("LotResultSmallBaseAndSpot", lots), ("LotResultPlayAreaParam", plays)):
            if e["param"] == name: t[e["id"]].update(e["set"])
    lots, plays = ({i: r for i, r in t.items() if r["patternId"] not in gh} for t in (lots, plays))
    here = collections.defaultdict(list)   # (map, variation) -> encounters
    for e in c.encounters: here[(e["map"], e["members"][0]["variation"])].append(e)
    arena = {a["prefix"]//10000: a for a in c.arenas}; sites = {t["site"]: t for t in c.tiles if not t.get("world")}
    world = [t for t in c.tiles if t.get("world")]; default = [t for t in world if t["map"].endswith("_00")]
    where, runs = collections.defaultdict(set), []; chance = collections.Counter(); by_pattern = collections.defaultdict(list)
    for r in lots.values(): by_pattern[r["patternId"]].append(r)
    kinds = {i: r["kind"] for i, r in c.kept.items()}; troop = lambda ids: sum(kinds.get(i) == "enemy" for i in ids)
    for number, play in plays.items():
        run = collections.Counter(); seen = set(); poi, tiles = [], []
        for night in (1, 2):
            a = arena.get(play[f"bossId{night}"])
            if not a: continue
            ids = [m["registry"] for e in c.encounters if e["map"] == a["map"] for m in e["members"]]; wave = [i for i, n in a["wave"]["troops"] for _ in range(n)]
            seen |= set(ids); run["night bosses"] += 1; run["wave"] += len(wave); [where[i].add(f"night {night}") for i in ids]
        for r in by_pattern[play["patternId"]]:
            t = sites.get(r["smallBaseMapId"]); ours = t and next((n for n in t["new"] if n["variation"] == r["variationId"]), None)
            camp = r["smallBaseMapId"]//100 in (30, 32, 34, 38); field = r["smallBaseMapId"]//100 == 46 and r["smallBaseMapId"] >= 4650
            ids = [m["registry"] for e in here[(t["map"], ours["variation"])] for m in e["members"]] if ours else []
            if camp: poi.append(len(ids))
            elif field: tiles.append(bool(ours))
            seen |= set(ids); [where[i].add("camp" if camp else "field") for i in ids]
        run["camps on the map"], run["imported camps on the map"] = len(poi), sum(map(bool, poi)); run["field bosses on the map"], run["imported field bosses on the map"] = len(tiles), sum(tiles)
        groups = [n["troops"] for t in default for n in t["new"]]
        # met: an average share of each kind of place, both nights always
        run["met camp troops"] = sum(poi)*min(1, VISITS["camp"]/max(1, len(poi))); run["met field bosses"] = sum(tiles)*min(1, VISITS["field"]/max(1, len(tiles)))
        half = .5*min(1, VISITS["world"]*2/max(1, 2*len(groups)))
        run["met world troops"] = sum(map(len, groups))*half
        miss = 1.
        n, k = len(poi), sum(map(bool, poi))
        for j in range(min(VISITS["camp"], n)): miss *= max(0, n-k-j)/(n-j)
        run["camp or wave chance"] = 1. if run["wave"] else 1-miss; run["camp chance"] = 1-miss
        for i in seen: chance[i] += 1
        runs.append(run)
    for t in world:
        for n in t["new"]:
            for i in n["troops"]: where[i].add("open world")
    raids = {i: v for i, v in invaders().items() if i in c.kept}
    for i, names in raids.items(): where[i] |= {f"invasion: {n}" for n in names}
    outside = sorted(i for i in where if i.startswith(themes.INVASION_ONLY) and any(not w.startswith("invasion") for w in where[i]))
    if outside: raise SystemExit(f"invasion-only units inside a normal run: {outside}")
    placed = set(where); reach = closure(c, placed); excluded = {x["registry"]: x["reason"] for x in c.excluded if x.get("registry")}
    missing, reasons, support = {}, collections.defaultdict(list), []
    for i in sorted(c.kept):
        if i in placed: continue
        why = "" if i in c.usable else c.approved.get(i) or excluded.get(i) or c.held.get(i) or ""
        if i in reach: support.append(i)
        elif any(why.startswith(f) for f in FINE): reasons[why.split(" of ")[0]].append(i)
        else: missing[i] = why or "combat-ready but placed nowhere"
    if missing: raise SystemExit("COVERAGE FAILED, no way to appear:\n"+"\n".join(f"  {i}: {w}" for i, w in missing.items()))
    n = len(runs); mean = lambda k: sum(r[k] for r in runs)/n
    hk = {a["map"] for a in es.hk_arenas()}; hk_nights = sum(play[f"bossId{k}"] in hk for play in plays.values() for k in (1, 2))/n
    text = ["## Coverage", "", f"{len(c.kept)} kept imports: {len(placed)} placed directly, {len(support)} come with their fight (phase, companion, summon), {sum(map(len, reasons.values()))} have no place, for the reasons below. No combat-ready import is without a place.", ""]
    text += [f"- {why}: {', '.join(ids)}" for why, ids in sorted(reasons.items())]
    text += ["", f"## What a run holds (all {n} Limveld layouts; the Great Hollow's {len(gh)} hold nothing of ours)", "",
             f"- Night bosses of ours per run: {mean('night bosses'):.2f} of 2, plus Hollow Knight {hk_nights:.2f}. Imported troops in the opening waves: {mean('wave'):.1f} per run.",
             f"- Camps / ruins / churches / forts on the map: {mean('camps on the map'):.1f}, imported {mean('imported camps on the map'):.1f}. Field boss places: {mean('field bosses on the map'):.1f}, imported {mean('imported field bosses on the map'):.1f}.",
             f"- Open world: {sum(len(t['new']) for t in world)} group places in {len(world)} tile files; {sum(len(t['new']) for t in default)} on the normal map, about half of them imported in a run.",
             f"- Estimate of what is really met, if a run clears {VISITS['camp']} such sites, {VISITS['field']} field places and passes {VISITS['world']} of the shared groups: {mean('wave')+mean('met camp troops')+mean('met world troops'):.0f} imported ordinary enemies "
             f"({mean('wave'):.1f} waves, {mean('met camp troops'):.1f} camps, {mean('met world troops'):.1f} open world), {mean('met field bosses')+mean('night bosses'):.1f} imported bosses.",
             f"- Chance to visit at least one imported camp: {mean('camp chance'):.0%}; at least one imported camp or wave: {mean('camp or wave chance'):.0%}.", "",
             f"Rarest imports (runs of {n} that hold it on the map, without the open world): " + ", ".join(f"{i} {k}" for i, k in sorted(((i, chance[i]) for i in placed if i in chance), key=lambda v: (v[1], v[0]))[:20]), "",
             f"Only by invasion ({sum(all(w.startswith('invasion') for w in where[i]) for i in placed)}): " + ", ".join(sorted(i for i in placed if all(w.startswith("invasion") for w in where[i]))), "",
             "Only in the open world: " + (", ".join(sorted(i for i in placed if where[i] == {"open world"})) or "none"), "",
             f"| Import | Ways to appear | Runs of {n} |", "|---|---|---|"]
    text += [f"| {i} | {', '.join(sorted(where[i]))} | {chance[i] or ('invasion only' if all(w.startswith('invasion') for w in where[i]) else 'open world only')} |" for i in sorted(placed)]
    print("\n".join(text[2:4]+text[text.index(next(t for t in text if t.startswith('## What'))):][:12])); return text
