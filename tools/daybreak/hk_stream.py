"""Stream `hk` of the Daybreak addon: Hollow Knight / Silksong fights as night bosses and evergaols.

    tools/.venv/Scripts/python.exe tools/daybreak/hk_stream.py [--only pure_vessel,lost_kin]

One Daybreak night arena per night fight (m48_50...), new variations of the evergaol tiles m46_60 / 70 / 80. Every map piece
gets its own sky deck (tools/daybreak/hk_tool) DECK metres above its origin and one invisible host actor that owns the health
bar, the reward and the completion. The DLL (src/lab/hk_run.*) finds the host through root/data/poopreign/hk_manifest.json,
plays the 2D fight on the deck and ends the host. Handshake: effects on the host.
    CLAIM   the DLL is there (without it the map ends the host itself after UNCLAIMED seconds: the run can never hang)
    KILL    the fight is won: the map lifts the host's immortality and ends it
    MULTI   set by the map when more than one player is in the session: the DLL does not enter 2D
Writes only extracted/daybreak/hk/ and "ready" in data/daybreak/hk_arenas.json. Never launches the game."""
import argparse, base64, collections, copy, json, shutil, statistics, struct, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hk_compiler as es  # noqa: E402  (pinned copy: the original is being rewritten by stream runs)
import hk_arenas  # noqa: E402
from native_encounters import ENEMY_TEAM, READY_EFFECT, SPAWN_EFFECT  # noqa: E402

ROOT = es.ROOT
BASE = ROOT/"extracted/daybreak/hk"
VANILLA = ROOT/"extracted/nightreign/native_encounters"
TOOL = ROOT/"tools/daybreak/hk_tool/bin/out/hk_tool.exe"
DECK = 500.0                # metres above the map piece's origin (the lab's sky plane is 500 m above its ground too)
REF = 509.31                # that lab plane: the arena configs' heights are relative to it
CLAIM, KILL, MULTI = 99991010, 99991011, 99991012
# While the 2D fight runs, the claimed host only carries its health: homing glintblades once took it to 0 for a moment and
# the night paid out in the middle of the fight (2026-12-24), so nothing native may damage it.
UNTOUCHABLE = {f"{k}DamageCutRate": 0 for k in ("slash", "blow", "thrust", "neutral", "magic", "fire", "thunder", "dark")}
UNCLAIMED = 45.0
HOST = dict(model="c8451", npc_param=68440024, think_param=68421500)   # Lost Kin's invisible weapon receiver: no AI, no attacks
SERIAL = 900000             # host rows 960900000+: clear of stream encounters, which counts from 960000000
NAMES = 991950000
SKY_OFF = 66990299          # player effect that removes the main deck (Radiance)


class Runes:
    """The host pays what the replaced boss paid."""
    souls = 0
    def allocate(self, members, defs):
        return [self.souls]+[0]*(len(members)-1), dict(basis="replaced boss")


class Compiler(es.Compiler):
    def __init__(self, db, ours):
        super().__init__(db, ours, NAMES)
        self.serial, self.rune_rewards = SERIAL, Runes()
        self.rows = [r for r in self.rows if r["param"] != "SpEffectParam"]   # stream encounters ships the shared effects
        for i in (CLAIM, KILL, MULTI):
            assert i not in ours.table("SpEffectParam") and i not in db.table("SpEffectParam"), i
            self.rows.append(dict(param="SpEffectParam", id=i, copy_from=READY_EFFECT, **{"from": "ours"}, set=UNTOUCHABLE if i == CLAIM else {}))
        self.hosts = []

    def entry(self, key, name):
        id_ = "hk."+key
        self.defs[id_] = dict(spawn=dict(HOST), display_name=name, health_bar_name=name, controller={}, folder=None, native_ai=True)
        return dict(id=id_, enabled=True, status="IMPLEMENTED", weight=1, name=name, difficulty=0.0, health_bar=name, members=[id_], pools=[],
                    spawn=dict(stages=[dict(phase="main", trigger="start", actors=[dict(id=id_, count=1, required=True)])]))

    def add(self, out, instructions):
        id_ = self.event(out, instructions); out["constructor"].insert(0, self.bc.call(id_)); return id_

    def host_events(self, out, ent, active, done, gate):
        b = self.bc.ins; start = [*gate, b(1003, 2, 0, 1, 0, done), b(3, 0, 0, 1, 0, active)]
        # hold: exactly at the map origin (the DLL measures from it), untouchable, never dead before KILL; again after every reload
        self.add(out, [*start, b(4, 7, 0, ent, 1, 0, 1.), b(2004, 10, ent, 0), b(2004, 39, ent, 0), b(2004, 12, ent, 1), b(2004, 30, ent, 0),
                       b(4, 5, -1, ent, KILL, 1, 0, 1.), b(4, 7, -1, ent, 0, 0, 1.), b(0, 0, 0, 1, -1),
                       b(1004, 0, 1, ent, KILL, 1, 0, 1), b(1000, 4, 1),
                       b(2004, 12, ent, 0), b(1001, 0, 3.), b(1003, 2, 0, 1, 0, done), b(2004, 4, ent, 1)])
        self.add(out, [*start, b(4, 5, -1, ent, CLAIM, 1, 0, 1.), b(1, 0, -1, UNCLAIMED), b(0, 0, 0, 1, -1), b(1004, 2, 0, ent, CLAIM, 1, 0, 1),
                       b(2004, 12, ent, 0), b(1001, 0, .5), b(2004, 4, ent, 1)])
        self.add(out, [b(1003, 257, 0, 1), *start, b(2004, 8, ent, MULTI)])

    def deck(self, out, key):
        """[(id, position, half size, entity, effect, effect removes it)] in the map piece's own frame, plus its switching events."""
        a = hk_arenas.arena(key); s, number = a["source_world_scale"], out["prefix"]//10000; up = lambda y: DECK+y-REF
        floor, pit = a["floor_height"], a.get("pit_floor_height", a["floor_height"]); spans, solid = a.get("ground_spans", []), a.get("disable_sky_floor", False)
        assert a["plane_yaw_degrees"] == 0
        wide = a["half_width"]+3.; surface = lambda p: ((p["source_center_x"]-a["source_center_x"])*s, floor+(p["source_top_y"]-a["source_floor_y"])*s, max(.25, p["source_width"]*s/2))
        # a square main deck holds the fight's plane whatever way the open world turns the map piece
        rows = [(0., pit if spans else floor, wide, .5, max(14., wide), SKY_OFF if solid else 0, True)]
        rows += [((l+r)/2*s-a["source_center_x"]*s, floor, (r-l)*s/2, .25, 6., 0, False) for l, r in spans]
        if solid: rows.append((0., pit, 30., .5, 6., 0, False))
        for n, p in enumerate(a.get("platforms", [])): x, y, w = surface(p); rows.append((x, y, w, .25, 6., 66990200+n, False))
        for p in a.get("dynamic_surfaces", []): x, y, w = surface(p); rows.append((x, y, w, .25, 6., p["effect"], False))
        b, deck = self.bc.ins, []
        for n, (x, y, hx, hy, hz, effect, inverted) in enumerate(rows):
            ent = 0
            if effect:
                ent = next(out["prefix"]+k for k in range(2600, 2800) if out["prefix"]+k not in out["used"]); out["used"].add(ent)
                on = 1 if inverted else 0
                self.switch(out, [b(2003, 6, ent, on), b(4, 5, 0, 10000, effect, 1, 0, 1.), b(2003, 6, ent, 1-on), b(4, 5, 0, 10000, effect, 0, 0, 1.), b(1000, 4, 1)])
            deck.append(dict(id=f"{number:04d}{n:02d}", position=[round(x, 5), round(up(y), 5), 0.], half=[round(hx, 5), hy, hz], entity=ent, effect=effect))
        return deck

    def switch(self, out, instructions):
        id_ = next(out["prefix"]+k for k in range(6000, 6100) if out["prefix"]+k not in out["used"]); out["used"].add(id_)
        out["events"].append(dict(id=id_, rest=1, instructions=instructions)); out["constructor"].insert(0, self.bc.call(id_))

    def landing(self, key):
        """Where the player is dropped, in the map piece's frame: on the arena's floor, clear of every platform."""
        a = hk_arenas.arena(key); s, spans, up = a["source_world_scale"], a.get("ground_spans", []), lambda y: DECK+y-REF
        blocks = [((p["source_center_x"]-a["source_center_x"])*s, p["source_width"]*s/2) for p in a.get("platforms", [])+a.get("dynamic_surfaces", [])]
        lanes = [((l-a["source_center_x"])*s, (r-a["source_center_x"])*s) for l, r in spans] or [(-a["half_width"], a["half_width"])]
        free = [x/4 for x in range(-160, 161) if any(l+1.5 <= x/4 <= r-1.5 for l, r in lanes) and abs(x/4) < a["half_width"]-1 and all(abs(x/4-c) > w+1 for c, w in blocks)]
        return dict(floor_y=up(a["floor_height"]), land_x=min(free, key=abs), land_y=up(a["floor_height"])) if free else \
            dict(floor_y=up(a["floor_height"]), land_x=min((x/4 for x in range(-80, 81) if all(abs(x/4-c) > w+1 for c, w in blocks)), key=abs), land_y=up(a.get("pit_floor_height", a["floor_height"])))

    def host(self, out, m, key, kind, done, **more):
        row = next(r for r in reversed(self.rows) if r["param"] == "NpcParam" and r["id"] == m["npc"]); hp = fight_hp(key)
        row["set"].update(hp=hp, lockDist=0)   # the 2D fight is the target, not its host
        self.hosts.append(dict(npc=m["npc"], boss=key, arena=hk_arenas.file(key), name=m["name"], map=out["map"], kind=kind, entity=m["entity"], done_flag=done, hp=hp, **self.landing(key), **more))
        if hk_arenas.terraria(key):
            night = more["night"]; self.hosts[-1].update(terraria=key[len("terraria_"):], fallback=hk_arenas.file(hk_arenas.FALLBACK[night]), fight_hp=hp, fight_hit=night_budget(night)["typical_hit"])
        out.setdefault("host_parts", []).append(m["part"])

    def night(self, number, night, key, name, template):
        src = es.DB/f"map/mapstudio/m49_{template:02d}_00_00.msb.dcx"; tx = (4900+template)*10000
        bosses = [p for p in es.inspect(src)["Parts"]["Enemies"] if tx+5210 in p["EntityData"]["EntityGroupIDs"]]
        self.rune_rewards.souls = sum(self.npcs[p["NpcParamId"]]["getSoul"] for p in bosses)
        out = self.arena(number, night, self.entry(key, name), template); m = dict(out["actors"][0], name=name); x = out["prefix"]
        assert len(out["actors"]) == 1
        self.host_events(out, m["entity"], m["active_flag"], x+800, [])
        out["deck"] = self.deck(out, key); self.host(out, m, key, "night", x+800, night=night, variation=-1); return out

    def evergaol(self, number, picks):
        name, x = f"m46_{number:02d}_00_00", (4600+number)*10000; d = es.DB if (es.DB/f"event/{name}.emevd.dcx").exists() else VANILLA
        src, evs = d/f"map/mapstudio/{name}.msb.dcx", d/f"event/{name}.emevd.dcx"; msb, ev = es.inspect(src), es.inspect(evs); parts = msb["Parts"]["Enemies"]
        used = self.numbers(msb, ev, x) | {x+n for n in (200, 201, 202, 290, 291, 292, 800)}; assert {x+950, x+1200, x+1210, x+1950} <= used, name
        lots = self.db.table("LotResultSmallBaseAndSpot"); busy = {r["variationId"] for r in lots.values() if r["smallBaseMapId"] == 4600+number} | {p["EntityData"]["Variation"] for p in parts}
        free = [v for v in range(max(busy)+1, 11)]; paying = [p for p in parts if p["ModelName"] != "c1000" and self.npcs[p["NpcParamId"]]["rewardItemLot_2"] > 0]
        out = dict(map=name, prefix=x, used=used, flag_next=x+8000, event_next=x+7000, event_limit=x+8000, actors=[], events=[], remove=[], site=4600+number, new=[], clones=[], share=None, constructor=[])
        b, c, calls = self.bc.ins, self.common, []
        for k, (v, (key, title)) in enumerate(zip(free, picks, strict=False)):
            old = paying[k % len(paying)]; pay = self.npcs[old["NpcParamId"]]; bar = self.text(title); gate = self.variation_gate(v)
            ent, active, dead, own = x+800+10*v, self.flag(out), self.flag(out), self.flag(out)
            assert ent not in used, (name, ent); used.add(ent); group = self.group(out); npc = 960000000+self.serial; serial = self.serial; self.serial += 1
            assert npc not in self.npc_rows
            self.rows.append(dict(param="NpcParam", id=npc, copy_from=HOST["npc_param"], **{"from": "ours"}, set=dict(nameId=bar, teamType=ENEMY_TEAM, getSoul=pay["getSoul"], isSoulGetByBoss=0,
                             **{f: pay[f] for f in es.REWARD}, sleepCollectorItemLotId_enemy=-1, sleepCollectorItemLotId_map=-1)))
            m = dict(entity=ent, npc=npc, think=HOST["think_param"], model=HOST["model"], chara_init=-1, part=f"poop_{serial:06d}", instance=20000+serial % 100000, template=old["Name"],
                     groups=[group]+[0]*7, variation=v, position=[0., 0., 0.], active_flag=active, dead_flag=dead, arena_fight=True, name=title)
            out["actors"].append(m)
            # the tile's own evergaol contract (seal, stone, walls, completion), without its AI-driven bar and music events
            calls += [c(90045006, x+200, x+201, x+202, v), c(90045000, x+200, x+1200, v, bar), c(90045001, x+800, x+201, v, ent, x+1210, 1),
                      c(90045002, x+800, v, ent, own, 1020, 11241, bar, ent), c(90045004, x+200, x+202, x+800, x+290, x+291, x+292, v, ent),
                      c(90045005, x+201, x+202, x+800, x+1210, v, x+290, x+291), c(90015009, x+201, x+1200, v, 2)]
            self.add(out, [*gate, b(1003, 2, 0, 1, 0, x+800), b(3, 0, 0, 1, 0, x+201), b(1001, 0, 2.), b(4, 7, 1, ent, 1, 0, 1.), b(4, 14, 1, ent, 2, 0, 0, 1.), b(0, 0, 0, 1, 1),
                           b(2004, 8, ent, SPAWN_EFFECT), b(2004, 8, ent, READY_EFFECT), b(2003, 69, 0, active, 1), b(4, 7, -1, ent, 0, 0, 1.), b(4, 14, -1, ent, 5, 0, 0, 1.), b(0, 0, 0, 1, -1),
                           b(2003, 69, 0, active, 0), b(1000, 4, 1)])
            before = len(out["events"]); self.boss_bar(out, [m], group, x+800, bar)
            for e in out["events"][before:]: out["constructor"].insert(0, self.bc.call(e["id"]))
            self.host_events(out, ent, active, x+800, gate)
            if k == 0: out["deck"] = []
            deck = self.deck(out, key); assert not any(p["effect"] for p in deck) or key == "winged_nosk", key
            out["deck"].append((key, deck)); self.host(out, m, key, "evergaol", x+800, night=0, variation=v)
            out["new"].append(dict(variation=v, encounter="hk."+key, name=title))
        out["deck"] = one_deck(name, out["deck"])
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append", constructor=out["constructor"]+calls)
        self.tiles.append(out); return out


def one_deck(name, decks):
    """An evergaol tile holds both fights' decks at once, so they must not meet: the second one stands 80 m higher."""
    out = []
    for n, (key, deck) in enumerate(decks):
        for p in deck: out.append({**p, "id": f"{p['id'][:4]}{len(out):02d}", "position": [p["position"][0], p["position"][1]+n*80., 0.], "boss": key})
    return out


def night_budget(night):
    """Terraria hosts share the Hollow Knight fights' budget of their night (balance_stream.py owns those numbers)."""
    rows = [t for k, t in es.read(ROOT/"data/daybreak/balance_targets.json")["targets"].items() if k.startswith("hk.") and t["role"] == f"night{night}"]
    return {f: statistics.median(t[f] for t in rows) for f in ("fight_hp", "typical_hit")}


def fight_hp(key):
    if hk_arenas.terraria(key): return int(round(night_budget(next(n for n, ks in hk_arenas.TERRARIA.items() if key[len("terraria_"):] in ks))["fight_hp"]))
    p = ROOT/"data/daybreak/balance_targets.json"; t = es.read(p)["targets"].get("hk."+key) if p.exists() else None
    if t: return int(round(t["fight_hp"]))
    return int(round(es.read(ROOT/"data/scaling_runtime.json")["matchups"]["hk."+key]["formula"]["new_hp"]))


def words(ins):
    raw = base64.b64decode(ins["args"] if "args" in ins else ins["ArgData"]); return [struct.unpack_from("<I", raw, o)[0] for o in range(0, len(raw)-3, 4)]


def verify(c, out, rows, lots):
    """Re-read every written file."""
    checks, funcs = collections.Counter(), es.common_ids(); hosts = {h["npc"]: h for h in c.hosts}; ids = {(r["param"], r["id"]) for r in rows["rows"]}
    assert len(ids) == len(rows["rows"]) and len(hosts) == len(c.hosts)
    report = subprocess.run([str(TOOL), "report", str(out/"decks.json")], check=True, capture_output=True, text=True).stdout.splitlines()
    bodies = collections.defaultdict(dict)
    for line in report: r = json.loads(line); bodies[r["map"]][r["part"]] = r
    for a in c.arenas+c.tiles:
        name, x = a["map"], a["prefix"]; msb, ev = es.inspect(out/f"files/map/mapstudio/{name}.msb.dcx"), es.inspect(out/f"files/event/{name}.emevd.dcx")
        assert len(bodies[name]) == len(a["deck"]), name
        for d in a["deck"]:
            r = bodies[name]["h"+d["id"]]; p, h = d["position"], d["half"]; want = [p[0]-h[0], p[1]-2*h[1], p[2]-h[2], p[0]+h[0], p[1], p[2]+h[2]]
            assert r["model"] and r["filter"] == 8 and r["entity"] == d["entity"] and r["high"] == r["low"] and all(abs(q-w) < .01 for q, w in zip(r["high"], want)), (name, r, want)
            checks["deck bodies"] += 1
        enemies = msb["Parts"]["Enemies"]; mine = [p for p in enemies if p["NpcParamId"] in hosts]; assert len(mine) == sum(h["map"] == name for h in c.hosts), name
        for p in mine:
            h = hosts[p["NpcParamId"]]; assert p["EntityData"]["EntityID"] == h["entity"] and p["EntityData"]["Variation"] == h["variation"] and ("NpcParam", h["npc"]) in ids, h
            assert all(abs(v) < 1e-6 for q in (p["Position"], p["Rotation"]) for v in q.values()), (name, "host is not at the map origin"); checks["hosts"] += 1
        everything = [p["EntityData"]["EntityID"] for v in msb["Parts"].values() if isinstance(v, list) for p in v if p.get("EntityData", {}).get("EntityID")]+[r["Common_EntityID"] for r in es.regions(msb) if r["Common_EntityID"]]
        assert len(everything) == len(set(everything)), (name, "entity id twice")
        known = a["used"] | set(everything)   # ids reserved by the compiler, or really placed in the written map
        local = {e["ID"] for e in ev["Events"]}; assert len(local) == len(ev["Events"]); started = collections.Counter(); own = {e["id"] for e in a["events"]}
        for e in ev["Events"]:
            for i in e["Instructions"]:
                w = words(i)
                if i["Bank"] == 2000 and i["ID"] in (0, 6):
                    assert w[1] in (local if i["ID"] == 0 else funcs), (name, w[:2]); started[w[1]] += i["ID"] == 0; checks["event calls"] += 1
                if e["ID"] in own:
                    for v in w: assert not x <= v < x+10000 or v in known, (name, e["ID"], v); checks["own instructions"] += 1
        assert all(started[i] == 1 for i in own), (name, "own events must start once")
        if a in c.tiles:   # nothing of the original tile may change
            old, oev = es.inspect(a["msb"]), es.inspect(a["emevd"]); plain = lambda q: json.dumps(q, sort_keys=True); names = {m["part"] for m in a["actors"]}
            assert sorted(plain(p) for p in enemies if p["Name"] not in names) == sorted(map(plain, old["Parts"]["Enemies"])) and plain(old["Parts"]["Assets"]) == plain(msb["Parts"]["Assets"]), name
            n = {e["ID"]: e for e in ev["Events"]}; assert all(plain(n[e["ID"]]) == plain(e) for e in oev["Events"] if e["ID"]), name
            k = len(oev["Events"][0]["Instructions"]); assert n[0]["Instructions"][:k] == oev["Events"][0]["Instructions"] and n[0]["Parameters"] == oev["Events"][0]["Parameters"], name
            assert all(lots[a["site"]][v["variation"]] for v in a["new"]) and all(v > 0 for v in lots[a["site"]].values()), name; checks["original tiles unchanged"] += 1
        else:
            wave = [p for p in enemies if x+5200 in p["EntityData"]["EntityGroupIDs"]]; assert wave and len(wave)+1 == len(enemies), name; checks["wave actors"] += len(wave)
    for h in c.hosts:   # the landing spot really is a deck, with nothing in the way of the fall
        tops = [b["high"][4] for b in bodies[h["map"]].values() if b["high"][0]+1 <= h["land_x"] <= b["high"][3]-1 and b["high"][2] < 0 < b["high"][5] and h["land_y"]-3 < b["high"][4] < h["land_y"]+3]
        assert tops and abs(max(tops)-h["land_y"]) < .02, (h["boss"], h["land_x"], h["land_y"], tops); checks["landing spots"] += 1
        if "terraria" in h:
            assert h["kind"] == "night" and h["fight_hp"] > 0 and h["fight_hit"] > 0 and (h["terraria"] != "moon_lord" or h["night"] == 2), h
            spare = h["fallback"][len("hollow_knight_"):]; low = hk_arenas.arena(spare)   # the stand-in must fit the deck at the same height
            assert low["floor_height"] == hk_arenas.arena(h["boss"])["floor_height"] and low["half_width"] < hk_arenas.arena(h["boss"])["half_width"] and abs(h["land_x"]) < low["half_width"]-1, h
            checks["terraria hosts"] += 1
        else: spare = h["boss"]
        assert (ROOT/f"mod/hollow_knight/{spare}/world/world.json").exists() and (ROOT/f"mod/chr/{hk_arenas.arena(h['boss'])['scenery_model']}.chrbnd.dcx").exists(), h["boss"]
    return checks


def main(only=None):
    want = hk_arenas.add_terraria(hk_arenas.load()); night = [e for e in want["night"] if not only or e["boss"] in only]; gaol = [e for e in want["evergaol"] if not only or e["boss"] in only]
    out = BASE/"new"
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True); c = Compiler(es.Regulation(es.DB), es.Regulation(ROOT/"mod"))
    turn = collections.Counter()
    for e in night:   # Daybreak templates in turn, with their own opening wave
        t = es.TEMPLATES[e["night"]]; c.night(e["map"], e["night"], e["boss"], e["name"], t[turn[e["night"]] % len(t)]); turn[e["night"]] += 1
    for site in dict.fromkeys(e["map"] for e in gaol): c.evergaol(site-4600, [(e["boss"], e["name"]) for e in gaol if e["map"] == site])
    c.finish_rows()
    for a in c.tiles:
        for n, h in enumerate(h for h in c.hosts if h["map"] == a["map"]): h["floor_y"] += n*80.; h["land_y"] += n*80.
    for a in c.arenas: c.rows.append({"param": "SmallBaseMapVariationParam", "id": a["prefix"]//10000, "copy_from": 4950, "from": "daybreak", "set": {}})
    moved, lots = es.tile_lots(c) if c.tiles else ([], {})
    values = [dict(param="SmallBaseMapVariationParam", id=t["site"], set={f"variationValue_{n['variation']+1}": 10 for n in t["new"]}) for t in c.tiles]
    rows = dict(rows=c.rows, edit=moved+values, drop=[]); es.write(out/"rows.json", rows)
    es.write(out/"names.json", {"NpcName": {str(k): v for k, v in sorted(c.names.items())}})
    spec = [{**{k: a[k] for k in ("map", "msb", "emevd", "old_prefix", "new_prefix", "keep", "clear_events", "constructor_mode", "constructor", "actors", "events")}, "clones": []} for a in c.arenas+c.tiles]
    es.write(out/"plan.json", dict(maps=spec)); subprocess.run([str(es.NRTOOL), "daybreak-arenas", str(out/"plan.json"), str(out/"files")], check=True)
    native = native_files(); es.write(out/"decks.json", dict(**native, out=str(out/"files"), maps=[dict(map=a["map"], msb=str(out/f"files/map/mapstudio/{a['map']}.msb.dcx"), hosts=a["host_parts"], deck=a["deck"]) for a in c.arenas+c.tiles]))
    subprocess.run([str(TOOL), "decks", str(out/"decks.json")], check=True)
    import hk_host; hk_host.build(out/"files", BASE/"work/host")   # its death must finish, or nobody is paid
    es.write(out/"root/data/poopreign/hk_manifest.json", dict(schema=1, effects=dict(ready=READY_EFFECT, claim=CLAIM, kill=KILL, multiplayer=MULTI), hosts=c.hosts))
    checks = verify(c, out, rows, lots); proof(c, out); report(c, out, rows, lots, checks)
    for d in ("files", "root"):   # only now replace the previous complete output
        if (BASE/d).exists(): shutil.rmtree(BASE/d)
        shutil.move(str(out/d), str(BASE/d))
    for f in out.glob("*.*"): shutil.move(str(f), str(BASE/f.name)) if not (BASE/f.name).exists() else f.replace(BASE/f.name)
    shutil.rmtree(out); built = {(int(h["map"][1:3]+h["map"][4:6]), h["boss"]) for h in c.hosts}
    for kind in ("night", "evergaol"):
        for e in want[kind]: e["ready"] = (e["map"], e["boss"]) in built
    hk_arenas.save(want); print(dict(checks)); print("ready:", len(built))


def native_files():
    """m48_20's part and collision binder (the game's own night arena with a collision), extracted once."""
    d = BASE/"work/m48_20"; d.mkdir(parents=True, exist_ok=True)
    for f in ("h48_20_00_00.hkxbhd", "h48_20_00_00.hkxbdt", "l48_20_00_00.hkxbhd", "l48_20_00_00.hkxbdt"):
        if not (d/f).exists(): subprocess.run([str(es.NRTOOL), "extract", "/map/m48/m48_20_00_00/"+f, str(d)], check=True, stdout=subprocess.DEVNULL)
    return dict(native_msb=str(VANILLA/"map/mapstudio/m48_20_00_00.msb.dcx"), native_dir=str(d), hub_dir=str(ROOT/"mod/map/m10/m10_00_00_00"))


def proof(c, out):
    """proof_rows.json: test only. Every layout gets the first night fight of each night, every evergaol lot the first new variation."""
    edit, table = [], c.db.table("LotResultPlayAreaParam"); first = {n: next((a["prefix"]//10000 for a in c.arenas if a["night"] == n), None) for n in (1, 2)}
    for i in sorted(table): edit.append(dict(param="LotResultPlayAreaParam", id=i, set={f"bossId{n}": v for n, v in first.items() if v}))
    for i, r in sorted(c.db.table("LotResultSmallBaseAndSpot").items()):
        t = next((t for t in c.tiles if t["site"] == r["smallBaseMapId"]), None)
        if t: edit.append(dict(param="LotResultSmallBaseAndSpot", id=i, set=dict(variationId=t["new"][0]["variation"])))
    es.write(out/"proof_rows.json", dict(rows=[], edit=[e for e in edit if e["set"]], drop=[]))


def report(c, out, rows, lots, checks):
    t = ["# Stream hk", "", "Built by `tools/daybreak/hk_stream.py`; every check below ran on the re-read files.", f"Checks: {dict(checks)}", f"Rows: {dict(collections.Counter(r['param'] for r in rows['rows']))}, edited: {dict(collections.Counter(r['param'] for r in rows['edit']))}.", "",
         "| Map | Kind | Variation | Fight | Host row | HP | Deck bodies | Lots |", "|---|---|---|---|---|---|---|---|"]
    for h in c.hosts:
        a = next(a for a in c.arenas+c.tiles if a["map"] == h["map"]); n = sum(p.get("boss", h["boss"]) == h["boss"] for p in a["deck"])
        t.append(f"| {h['map']} | {'Night '+str(h['night']) if h['night'] else 'evergaol'} | {h['variation']} | {h['name']} | {h['npc']} | {h['hp']} | {n} | {lots[a['site']][h['variation']] if h['kind'] == 'evergaol' else 'runs'} |")
    (out/"REPORT.md").write_text("\n".join(t)+"\n", encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("--only", help="comma separated fight keys")
    a = p.parse_args(); main(set(a.only.split(",")) if a.only else None)
