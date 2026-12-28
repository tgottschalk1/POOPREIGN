"""Stream `runs`: imported groups in the open world (m60). Called by encounters_stream.py.

Daybreak adds single roaming bosses to these tiles with RandomAppearParam 600-605: disjoint masks over 100 slots, so one drawn slot decides
who stands there. Same mechanism here: a plain native group (no entity id, no groups, not named by any map event) gets one half of a
complementary pair, our group stands on the same places with the other half. Nothing else of the tile changes."""
import copy, hashlib, json, math
import encounters_stream as es
import runs_themes as themes, runs_great_hollow as hollow
RADIUS, SMALLEST, LARGEST, BODIES = 14., 3, 9, 5


def files():
    folders = [es.NATIVE/"map/mapstudio", es.DB/"map/mapstudio"]
    for f in sorted((es.NATIVE/"map/mapstudio").glob("m60_4*_*0.msb.dcx")):
        if hollow.own_tile(f.name, folders): continue   # the Great Hollow keeps Daybreak's own enemies
        msb = es.DB/"map/mapstudio"/f.name; name = f.name.replace(".msb", ".emevd"); ev = es.DB/"event"/name
        ev = ev if ev.exists() else es.NATIVE/"event"/name
        if ev.exists(): yield f.name[:12], msb if msb.exists() else f, ev


def clusters(c, msb):
    named = json.dumps(msb["Events"], ensure_ascii=False); at = lambda p: [p["Position"][k] for k in "XYZ"]
    left = [p for p in msb["Parts"]["Enemies"] if not p["EntityData"]["EntityID"] and not any(p["EntityData"]["EntityGroupIDs"]) and p["EntityData"]["RandomAppearParamID"] == 0
            and p["EntityData"]["Variation"] == -1 and '"'+p["Name"]+'"' not in named and c.npcs.get(p["NpcParamId"], {}).get("getSoul", 0) >= 20 and p["ModelName"] not in ("c1000", "c0100", "c0000")]
    while left:
        group = [left.pop(0)]
        for a in group:
            near = [b for b in left if math.dist(at(a), at(b)) < RADIUS]
            group += near; left = [b for b in left if b not in near]
        if SMALLEST <= len(group) <= LARGEST: yield group


def build(c):
    known, count = {}, [0]*len(themes.WORLD); pairs = {}
    for name, src, evs in files():
        msb, ev = es.inspect(src), es.inspect(evs); x = es.ne.map_prefix(name, msb["Parts"]); found = []
        for g in clusters(c, msb):   # the same group stands in several versions of a tile (shifting earth): same key, same guests
            p = min(g, key=lambda p: p["Name"]); key = (name[:9], p["ModelName"], len(g), *(round(p["Position"][k]/8) for k in "XZ"))
            found.append((hashlib.sha1(repr((es.SEED, key)).encode()).hexdigest(), key, g))
        found = sorted(found, key=lambda f: f[0])[:themes.WORLD_PER_MAP]
        if not found: continue
        out = dict(map=name, prefix=x, used=c.numbers(msb, ev, x), flag_next=x+8000, actors=[], events=[], remove=[], new=[], clones=[], world=True, random_appear={}, site=None)
        for n, (_, key, group) in enumerate(found):
            if key not in known:
                allowed = [i for i, t in enumerate(themes.WORLD) if all(id_ in c.usable for id_ in t)]
                k = min(allowed, key=lambda i: (count[i], i)); count[k] += 1; known[key] = k; pairs[key] = themes.MASKS[len(known) % len(themes.MASKS)]
            theirs, ours = pairs[key]; team = themes.WORLD[known[key]]; made = []
            for p in group: out["random_appear"][p["Name"]] = theirs
            for m, p in enumerate(sorted(group, key=lambda p: (-c.npcs[p["NpcParamId"]]["hp"], p["Name"]))[:BODIES]):
                id_ = team[::-1][m % len(team)]   # the last of a team is its strongest
                e = dict(c.entry(id_)); e["health_bar"] = ""
                r = c.compile_encounter(out, [copy.deepcopy(p)], e, f"{name}/world{n}/{m}", 0, 5, 1, inplace=True); r["run_role"] = "world"
                for a in r["members"]: a["random_appear"] = ours
                made.append(id_)
            out["new"].append(dict(troops=made, instead_of=sorted({p["ModelName"] for p in group}), masks=(theirs, ours)))
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append", constructor=[c.bc.call(e["id"]) for e in out["events"]])
        c.tiles.append(out)
    c.world_count = dict(places=len(known), themes={"/".join(t): n for t, n in zip(themes.WORLD, count)})
