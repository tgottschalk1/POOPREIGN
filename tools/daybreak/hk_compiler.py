"""Pinned copy (2026-12-22 23:33) of encounters_stream.py for stream `hk`: that file is being rewritten by stream `runs`.
Only its Compiler, tables and helpers are used here; nothing below main() is called.

Stream `encounters` of the Daybreak addon (docs/DAYBREAK_ADDON_CONTRACT.md): night arenas for our bosses.

    tools/.venv/Scripts/python.exe tools/daybreak/encounters_stream.py [--proof]

One arena map per boss, cloned from a Daybreak night arena (its opening wave, boundary region and event contract stay;
its boss is replaced), one SmallBaseMapVariationParam row, and bossId1/bossId2 of the 520 layouts. The fight itself is
compiled by tools/poopreign/native_encounters.py, so our DLL adopts the actors through native_manifest.json.
Writes only extracted/daybreak/encounters/ (--proof: .../encounters/proof/). Never launches the game."""
import argparse, base64, collections, copy, functools, hashlib, json, math, random, shutil, struct, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/weapons"), str(ROOT/"tools/eldenring"), str(ROOT/"tools/poopreign"), str(ROOT/"tools"), str(ROOT/"tools/daybreak")]
import weapon_params as wp  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402
import native_encounters as ne, universal_pools, difficulty, rune_rewards, build_encounters, world_spawns  # noqa: E402

DB = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game")
BASE = ROOT/"extracted/daybreak/encounters"
CACHE = ROOT/"extracted/daybreak/hk/work"
CHR = ROOT/"extracted/daybreak/chr"
NRTOOL = ROOT/"tools/NrTool/bin/out/NrTool.exe"
SEED = 20261222
NIGHT_SPLIT = 7.0            # difficulty rating from which a boss belongs to Night 2 (curated night list goes first)
PROOF = {1: ["ror2.titan"], 2: ["mhw.rathalos"]}
# Daybreak arenas whose map only holds an opening wave, the boss and the boundary region
TEMPLATES = {1: [50, 51, 52, 53, 58, 60, 61, 68, 71, 72, 76, 78, 81, 89], 2: [54, 55, 56, 57, 62, 63, 64, 66, 67, 69, 70, 84]}
BGM = {1: 472003, 2: 620000}  # only checked by 90065900 ("stop it if it plays"); our DLL plays the music
# field boss tiles m46_NN with one boss per variation (left out: 51/62 squads, 60/70/80 evergaols, 78/90 fixed)
TILES = [52, 53, 54, 55, 56, 57, 58, 59, 63, 64, 65, 66, 67, 68, 69, 71, 72, 74, 75, 76, 77, 81, 82, 86, 87, 88, 91, 95]
# camps: site mNN_NN, variation whose places are used, our variation, chief, ordinary troops, stronger troops (one each on the toughest places)
CAMPS = [dict(site=3000, base=1, variation=2, name="Petrichor camp", chief="ror2.titan", common=["ror2.lemurian", "ror2.beetle", "ror2.imp", "ror2.wisp"], heavy=["ror2.beetleguard", "ror2.greaterwisp"]),
         dict(site=3010, base=0, variation=2, name="Illager camp", chief="minecraft.ravager", common=["minecraft.pillager", "minecraft.vindicator"], heavy=["minecraft.evoker"]),
         dict(site=3020, base=0, variation=1, name="Black Forest camp", chief="valheim.elder", common=["valheim.greydwarf", "valheim.skeleton", "valheim.greydwarf_shaman", "valheim.skeleton_archer"], heavy=["valheim.greydwarf_brute", "valheim.troll"]),
         dict(site=3020, base=0, variation=2, name="Undead Burg camp", chief="ds1.capra_demon", common=["ds1.undead_soldier", "ds1.armored_hollow", "ds1.undead_assassin"], heavy=["ds1.balder_knight_sword", "ds1.balder_knight_sword"]),
         dict(site=3200, base=1, variation=2, name="Ashina camp", chief="sekiro.chained_ogre", common=["sekiro.ashina_sword_soldier", "sekiro.ashina_sword_soldier", "sekiro.ashina_gunner"], heavy=["sekiro.taro_hammer", "sekiro.taro_bell"])]
CAMP_SHARE = {1: .2, 2: .15}  # part of a site's lots per new variation, by the number of new ones on the site
PER_TILE = 3                 # at most this many new variations per tile
REWARD = ("itemLotId_enemy", "itemLotId_map", "rewardItemLot_1", "rewardItemLot_2", "chaosMatchingItemLotId")
read, write = ne.read, ne.write


def unpack_binder(raw):
    raw = bytearray(raw); k = raw.find(b"KRAK", 0, 0x60)
    if k >= 0: raw[k+8] = 6
    return Binder.from_bytes(bytes(raw))


class Regulation:
    def __init__(self, folder):
        b = unpack_binder(wp.regulation(folder, "NR"))
        self.raw = {e.stem: e.data for e in b.entries}; self.version = int(b.signature)
    @functools.lru_cache(None)
    def table(self, name):
        t = wp.Table(self.raw[name], wp.schema_for(ROOT, "NR", name, self.version))
        return {i: t.schema.decode(r) for i, r in t.rows.items()}


def fmg(b):
    groups, _ = struct.unpack_from("<ii", b, 0xC); off, = struct.unpack_from("<q", b, 0x18); out = {}
    for g in range(groups):
        idx, a, z, _ = struct.unpack_from("<iiii", b, 0x28+g*16)
        for k in range(z-a+1):
            o, = struct.unpack_from("<q", b, off+8*(idx+k))
            if o:
                e = o
                while b[e:e+2] != b"\0\0": e += 2
                out[a+k] = b[o:e].decode("utf-16le", "replace")
    return out


def npc_names(mod):
    out = {}
    for f in ("item.msgbnd.dcx", "item_dlc01.msgbnd.dcx"):
        p = mod/"msg/engus"/f
        if p.exists():
            for e in unpack_binder(p.read_bytes()).entries:
                if e.name.replace("\\", "/").split("/")[-1].lower().startswith("npcname"): out.update(fmg(e.data))
    return out


def inspect(path):
    """MSB / EMEVD as JSON through NrTool, cached by content."""
    path = Path(path); out = CACHE/"inspect"/f"{path.name}.{hashlib.sha1(path.read_bytes()).hexdigest()[:12]}.json"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(NRTOOL), "poop-native-inspect", str(path), str(out)], check=True, stdout=subprocess.DEVNULL)
    return read(out)


def regions(msb):
    return [r for v in msb["Regions"].values() if isinstance(v, list) for r in v]


class Remap:
    """Character renumbering of stream chr: updated boss.json files plus remap.json. Absent file = current ids."""
    def __init__(self):
        p = CHR/"remap.json"; self.data = read(p) if p.exists() else {}
        self.models = self.data.get("models", {}); self.present = p.exists()
    def apply(self, defs, kept):
        self.changed = {}
        for id_, new in self.data.get("spawn", {}).items():
            old = defs[id_]["spawn"]; defs[id_]["spawn"] = {**old, **{k: v for k, v in new.items() if k in ("model", "npc_param", "think_param", "chara_init_param")}}
            self.changed[id_] = (old, defs[id_]["spawn"])
        left = [i for i in kept if i not in self.changed and defs[i]["spawn"]["model"] in self.models]
        if left: raise SystemExit(f"model renumbered but no new spawn in chr/remap.json: {left}")


class Compiler(ne.Compiler):
    """The night compiler without the workbook / whole-map parts, on Daybreak's tables."""
    def __init__(self, db, ours, name_base=991000000):
        self.seed, self.mode, self.preserved_plan = SEED, "workbook", {}
        self.world_spawns = self.spawn_testing = self.spawn_policy = None
        self.config = read(ROOT/"data/poopreign/config.json"); self.cfg = self.config.get("native_replacement", {})
        self.bc = ne.Bytecode(); self.db, self.ours = db, ours
        self.npcs, self.native_thinks = db.table("NpcParam"), db.table("NpcThinkParam")
        self.defs = universal_pools.definitions(); self.remap = Remap()
        audit = CACHE/"controller_eligibility.json"; audit.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ROOT/"build_hk/RelWithDebInfo/BossControllerTests.exe"), "--export-eligibility", str(ROOT/"bosses"), str(audit)], check=True, stdout=subprocess.DEVNULL)
        self.controllers = read(audit)
        # our 960 / 980 million rows are the standalone package's own clones; the addon's regulation leaves them out
        self.npc_rows = {i for i in ours.table("NpcParam") if i//10**6 not in (960, 980)} | set(self.npcs); self.think_rows = set(ours.table("NpcThinkParam")) | set(self.native_thinks)
        self.ratings = read(difficulty.RATINGS)["entries"]
        self.unrated = {}   # imports newer than the rating list: a later phase / companion takes its fight's rating
        for id_, d in self.defs.items():
            for child in (d.get("successor", {}).get("id"), *[x["id"] for x in d.get("companions", [])]):
                if child and child not in self.ratings and id_ in self.ratings: self.ratings[child] = self.ratings[id_]; self.unrated[child] = id_
        # bosses the rating list lacks: the reviewed night boss rating, else the compiler's own estimate from installed HP
        reviewed = {v["chosen_registry_root"]: v["revised_rating"] for v in read(ROOT/"data/poopreign/night_boss_ratings.json")["entries"].values()}
        for id_, d in self.defs.items():
            if id_ in self.ratings or d.get("spawn_difficulty") or d.get("origin") != "import" or d.get("kind") not in ("boss", "miniboss") or not d.get("spawn"): continue
            hp = ours.table("NpcParam").get(d["spawn"].get("npc_param"), {}).get("hp", 500)
            value = reviewed.get(id_) or round(max(1., min(10., 1+math.log2(max(1, hp)/350+1))), 1)
            basis = "reviewed night boss rating" if id_ in reviewed else "estimate from installed HP"
            self.ratings[id_] = dict(rating=value, role="boss", weight=1, confidence="estimated", source_progression="not rated", basis=basis); self.unrated[id_] = basis
        vanilla = {r["id"]: r["fields"] for r in read(ROOT/"extracted/nightreign/params/NpcParam.json")["rows"]}
        self.rune_rewards = rune_rewards.RuneRewards.calibrate(self.defs, self.controllers, vanilla, self.ratings, self.parts_for, read(rune_rewards.POLICY))
        content = read(ROOT/"data/daybreak/content.json")
        self.kept, self.dropped = {r["id"]: r for r in content["keep"]}, {r["id"] for r in content["drop"]}
        self.pool, self.excluded = universal_pools.build_pools(self.defs, self.controllers)
        why = {}
        self.bosses = {}
        for e in self.pool:
            id_ = e["canonical_registry"]
            if id_ not in self.kept or "boss" not in e["pools"]: continue
            bad = sorted(set(e["members"]) & self.dropped)
            reason = "needs dropped " + ", ".join(bad) if bad else self.eligibility(e)
            if reason: why[id_] = reason
            else: self.bosses[id_] = e
        why.update({x["registry"]: x["reason"] for x in self.excluded if x.get("registry") in self.kept})
        self.held = {i: w for i, w in why.items() if self.kept[i]["kind"] in ("boss", "miniboss")}
        self.remap.apply(self.defs, self.kept)
        self.rows, self.names, self.maps, self.encounters, self.fallbacks = [], {}, [], [], []
        self.name_ids, self.known_names, self.serial, self.name_base = {}, {}, 0, name_base
        base_names, our_names = npc_names(DB), npc_names(ROOT/"mod")
        for i, t in sorted(our_names.items()):
            if 990000000 <= i < 991000000 and i not in base_names: self.known_names.setdefault(t, i)
        self.taken_names = set(base_names) | set(our_names)
        effects = ours.table("SpEffectParam")
        for id_ in (ne.READY_EFFECT, ne.SPAWN_EFFECT, ne.TUNG_HIT_EFFECT, ne.WORLD_ENGAGED_EFFECT):
            if id_ not in effects: raise SystemExit(f"our regulation lost activation effect {id_}")
            self.rows.append(dict(param="SpEffectParam", id=id_, copy_from=id_, **{"from": "ours"}, set={}))
        self.arenas, self.tiles, self.waiting = [], [], set()

    def rating(self, parts, boss=False):
        return 0.0   # rating of a replaced original fight: there is none here

    def text(self, name, identity=None):
        """A name of the standalone package keeps its id (stream chr merges our messages); others get a new one."""
        if name in self.known_names: self.names[self.known_names[name]] = name; return self.known_names[name]
        if name not in self.name_ids:
            id_ = self.name_base+len(self.name_ids)
            if id_ in self.taken_names: raise SystemExit(f"name id {id_} is taken")
            self.name_ids[name] = id_; self.names[id_] = name
        return self.name_ids[name]

    # ---- one arena
    def common(self, event, *params):
        data = b"".join(struct.pack("<f", p) if isinstance(p, float) else struct.pack("<i", p) for p in params)
        return {"bank": 2000, "id": 6, "args": base64.b64encode(struct.pack("<iI", 0, event)+data).decode()}

    def only(self, variation, block, negate=False):
        """Run `block` only in this map variation (or in every other one)."""
        return [self.bc.ins(1012, 1, len(block), 1 if negate else 0, variation), *block]

    def constructor(self, x, night, members, group, name):
        """Daybreak's night arena constructor (m49_50) with our fight between the X0200 start and X0800 done flags."""
        c = self.common; F = lambda n: x+n
        roots = [m for i, m in enumerate(members) if m["root"] == i]; ents = [m["entity"] for m in members]
        out = []
        starts = []
        for day in (1, 2):
            starts += [self.bc.ins(1003, 1, 2, 0, 0, F(day-1)), c(90055000, F(5200), day, F(2200), F(201)), c(90055001, F(5200), day, F(201), F(200))]
        out += self.only(0, starts)
        out += self.only(1, [c(90035000, F(200))])                 # extra boss after the night's own one
        out += self.only(2, [c(90015442, F(2200), F(200))])        # attached to an outlying boss spot
        out += self.only(2, [c(90065900, F(800), night, 0, 0, 1050, BGM[night], name, ents[0])], negate=True)
        out += [c(90015012, m["entity"], m["spawned_flag"]) for m in members]  # co-op health, per body when it appears
        out += [c(90015020, F(200), F(800))]
        v2 = [c(90015443, F(2200), F(800)), c(90015002, 0, F(200), 0, group, 1020, BGM[night], 110320, name, ents[0]),
              c(90015470, F(2200), F(200), F(800), *(ents+[0, 0, 0])[:3], group), c(90015446, group, F(200), F(800), F(2200))]
        v2 += [c(e, F(2200), m) for e in (90015460, 90015475) for m in ents]
        out += self.only(2, v2)
        out += [c(90035001, m["entity"]) for m in roots]
        for slot in (0, 1):
            out += [c(90015070, 1056402600+night+slot, F(0), F(300+slot)), c(90015070, 1028402599+night+slot, F(0), F(300+slot))]
        return out

    def arena(self, number, night, entry, template):
        """number = AABB of mAA_BB_00_00; template = NN of Daybreak's m49_NN."""
        name, x, tx = f"m{number//100}_{number%100:02d}_00_00", number*10000, (4900+template)*10000
        src = DB/f"map/mapstudio/m49_{template:02d}_00_00.msb.dcx"; msb = inspect(src)
        parts = msb["Parts"]["Enemies"]; wave = [p for p in parts if tx+5200 in p["EntityData"]["EntityGroupIDs"]]
        bosses = [p for p in parts if tx+5210 in p["EntityData"]["EntityGroupIDs"]]
        assert wave and bosses and all(p["EntityData"]["Variation"] == 0 for p in wave), name
        assert [r["Common_EntityID"] for r in regions(msb)] == [tx+2200], name
        anchor = copy.deepcopy(max(bosses, key=lambda p: self.npcs[p["NpcParamId"]]["rewardItemLot_2"]))  # the body that pays the night's reward
        anchor["Position"] = dict(X=0., Y=0., Z=0.)
        used = {x+n for n in (*range(0, 400), 800, 850, *range(5000, 5210))}
        out = dict(map=name, prefix=x, used=used, flag_next=x+400, event_next=x+2800, event_limit=x+3000, actors=[], events=[], remove=[],
                   night_region=x+2200)
        count = sum(a["count"] for s in entry["spawn"]["stages"] for a in s["actors"])
        places = []
        for k in range(count):   # several bosses of one fight stand apart, on both sides of the middle
            p = copy.deepcopy(anchor)
            if count > 1: p["Position"]["X"] = (k-(count-1)/2)*12.
            p["Name"] = anchor["Name"]; places.append(p)
        record = self.compile_encounter(out, places, entry, f"{name}/night{night}", night, 5+2*(night-1), 1, x+800, night=True, boss_gate=x+200, arrival_sfx=690047)
        if out["flag_next"] > x+800 or max(out["used"]) >= x+10000: raise SystemExit(name+": flag range X0400-X0799 is full")
        # the night flags are Daybreak's business (90055001 / 90065900): ours would also fire in variation 1 / 2
        strip = {self.bc.ins(2003, 69, 0, f, 1)["args"] for f in (7501, 7502, 7504, 7506, 7507, 7509)}
        for e in out["events"]: e["instructions"] = [i for i in e["instructions"] if not (i["bank"] == 2003 and i["id"] == 69 and i["args"] in strip)]
        # 90065900 plays the defeat sound at the entity with the done flag's number (Daybreak: the boss itself, here none),
        # and 90065911 gives every player effect 509 when the boss falls; both from our own event instead
        b = self.bc.ins
        self.event(out, [b(1003, 2, 0, 1, 0, x+800), b(3, 0, 0, 1, 0, x+800), *[b(2004, 8, 10000+k, 509) for k in range(11)], b(2010, 2, x+2200, 5, 888880000)])
        # Daybreak's scripts never clear wave survivors (its arenas use X5200 only in 90055000 / 90055001): kill them, without runes,
        # when the boss is down; twice, because 90055000 shows the wave again on a reload before the day changes
        self.event(out, [*self.variation_gate(0), b(3, 0, 0, 1, 0, x+800), b(2004, 4, x+5200, 0), b(1001, 0, 3.0), b(2004, 1, x+5200, 0), b(2004, 4, x+5200, 0)])
        group = record["members"][0]["groups"][0]; bar = self.text(entry.get("health_bar") or entry["name"])
        out.update(night=night, template=template, constructor=[self.bc.call(e["id"]) for e in out["events"]]+self.constructor(x, night, record["members"], group, bar), encounter=entry["id"], name=entry["name"],
                   msb=str(src), emevd=str(DB/"event/m49_50_00_00.emevd.dcx"), old_prefix=tx, new_prefix=x, keep=[p["Name"] for p in wave], clear_events=True, constructor_mode="replace")
        self.arenas.append(out); return out

    # ---- field boss tiles
    def common_events(self):
        """The base compiler appends 90015002 from instruction 33 on (the game's numbering); Daybreak's copy is two shorter before that point."""
        if not hasattr(self, "_common"):
            self._common = {e["ID"]: e for e in copy.deepcopy(inspect(DB/"event/common_func.emevd.dcx")["Events"])}
            e = self._common[90015002]; k = next(n for n, i in enumerate(e["Instructions"]) if (i["Bank"], i["ID"]) == (2010, 2)); pad = 33-k
            assert pad >= 0 and len(e["Instructions"])-k == 11, "90015002 changed"
            e["Instructions"] = e["Instructions"][:1]*pad+e["Instructions"]
            for q in e["Parameters"]: q["InstructionIndex"] += pad
        return self._common

    def numbers(self, msb, ev, x):
        """Every number of the map its parts, regions, events or script use."""
        data = [p["EntityData"] for v in msb["Parts"].values() if isinstance(v, list) for p in v if "EntityData" in p]
        used = {d["EntityID"] for d in data} | {g for d in data for g in d["EntityGroupIDs"]} | {r["Common_EntityID"] for r in regions(msb)} | {e["ID"] for e in ev["Events"]}
        for e in ev["Events"]:   # every number of this map its script mentions
            for i in e["Instructions"]:
                raw = base64.b64decode(i["ArgData"]); used |= {w for o in range(0, len(raw)-3, 4) for w in struct.unpack_from("<I", raw, o) if x <= w < x+10000}
        return used

    def tile(self, number, picks):
        """Add one boss per entry as a new variation of Daybreak's tile m46_NN; everything of the tile stays."""
        name, x = f"m46_{number:02d}_00_00", (4600+number)*10000; src, evs = DB/f"map/mapstudio/{name}.msb.dcx", DB/f"event/{name}.emevd.dcx"
        msb, ev = inspect(src), inspect(evs); parts = msb["Parts"]["Enemies"]
        used = self.numbers(msb, ev, x)
        assert {x+500, x+1500} <= used, name
        lots = self.db.table("LotResultSmallBaseAndSpot"); busy = {r["variationId"] for r in lots.values() if r["smallBaseMapId"] == 4600+number} | {p["EntityData"]["Variation"] for p in parts}
        free = [v for v in range(1, 11) if v not in busy]; bosses = [p for p in parts if p["ModelName"] != "c1000" and self.npcs[p["NpcParamId"]]["rewardItemLot_2"] > 0]
        assert len(free) >= len(picks) and bosses, name
        out = dict(map=name, prefix=x, used=used, flag_next=x+8000, actors=[], events=[], remove=[], site=4600+number, new=[], clones=[], share=None)
        calls = []
        for k, (variation, entry) in enumerate(zip(free, picks)):
            anchor = copy.deepcopy(bosses[k % len(bosses)]); done = next(x+n for n in range(800, 900, 10) if not used & set(range(x+n, x+n+10)))
            used |= set(range(done, done+10)); anchor["EntityData"].update(Variation=variation, EntityID=0, EntityGroupIDs=[0]*8); anchor["Position"] = dict(X=0., Y=anchor["Position"]["Y"], Z=0.)
            bar = self.text(entry.get("health_bar") or entry["name"])
            record = self.compile_encounter(out, [anchor], entry, f"{name}/field{variation}", 0, 5, 1, done, native_args=(0, 0, done, done, 1020, 0, 11290, bar, done))
            ent = record["members"][0]["entity"]; c = self.common
            block = [c(9005810, done, x+500, x+1500, 5.0), c(90015005, x+1500, x+2800, done), c(90015015, ent), c(90015016, ent), c(90015199, ent)]
            calls += self.only(variation, block); out["new"].append(dict(variation=variation, encounter=entry["id"], name=entry["name"], rating=entry["difficulty"], done=done, ent=ent))
        used |= {x+2800}
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append",
                   constructor=[self.bc.call(e["id"]) for e in out["events"]]+calls)
        self.tiles.append(out); return out

    # ---- camps
    def camp(self, site, camps):
        """New camp variations. Completion in Daybreak's camps: 90015002 pays the reward and sets the flag XX0800 / XX0810 when the
        chief (a body or a group) is dead; that flag opens the grace (90015006, 90015005), counts the camp (90015050, 90015051 inside
        IsMapVariation) and the mission (90085700, variation as argument). Every such call is repeated here for our own flag."""
        name, x = f"m{site//100}_{site%100:02d}_00_00", site*10000; src, evs = DB/f"map/mapstudio/{name}.msb.dcx", DB/f"event/{name}.emevd.dcx"
        msb, ev = inspect(src), inspect(evs); used = self.numbers(msb, ev, x); out = dict(map=name, prefix=x, used=used, flag_next=x+8000, actors=[], events=[], remove=[], site=site, new=[], clones=[], camps=camps,
            share=CAMP_SHARE[len(camps)]); calls, c = [], self.common; raids = {x+5490, x+5491}
        everything = [p for k, v in msb["Parts"].items() if isinstance(v, list) for p in v if "EntityData" in p]
        busy = {p["EntityData"]["Variation"] for p in everything} | {r["variationId"] for r in self.db.table("LotResultSmallBaseAndSpot").values() if r["smallBaseMapId"] == site}
        for spec in camps:
            base, var = spec["base"], spec["variation"]; assert var not in busy, (name, var)
            old = x+800+10*base; k = next(n for n in range(1, 10) if not any(x+h+10*n in used for h in (500, 800, 1500, 2800)))
            new = {old: x+800+10*k, x+500+10*base: x+500+10*k, x+1500+10*base: x+1500+10*k, x+2800+10*base: x+2800+10*k}; done = new[old]; used |= set(new.values())
            # the base camp's own things: assets and the grace character (its people are replaced below)
            here = [p for p in everything if p["EntityData"]["Variation"] == base]; folk = [p for p in here if p in msb["Parts"]["Enemies"]]
            for p in msb["Parts"]["Assets"]+folk:
                if p["EntityData"]["Variation"] != base or p in folk and p["ModelName"] != "c1000": continue
                ident = p["EntityData"]["EntityID"]; assert not ident or ident in new, (name, p["Name"], ident)
                out["clones"].append(dict(source=p["Name"], part=f"{p['ModelName']}_{70000+len(out['clones'])}", entity=new.get(ident, 0), variation=var, instance=70000+len(out["clones"])))
            assert {d["entity"] for d in out["clones"]} >= {new[x+500+10*base], new[x+1500+10*base]}, (name, "grace")
            hp = lambda p: self.npcs[p["NpcParamId"]]["hp"]; people = sorted((p for p in folk if p["ModelName"] != "c1000"), key=lambda p: (-hp(p), p["Name"]))
            boss = next(p for p in people if p["EntityData"]["EntityID"] == old); people.remove(boss); assert self.npcs[boss["NpcParamId"]]["rewardItemLot_2"] > 0, name
            def place(p):
                q = copy.deepcopy(p); q["EntityData"].update(Variation=var, EntityID=0, EntityGroupIDs=([g for g in p["EntityData"]["EntityGroupIDs"] if g in raids]+[0]*8)[:8]); return q
            chief = dict(self.entry(spec["chief"])); chief["health_bar"] = chief.get("health_bar") or chief["name"]; bar = self.text(chief["health_bar"]); at = place(boss)
            record = self.compile_encounter(out, [at], chief, f"{name}/camp{var}/chief", 0, 5, 1, done, native_args=(0, 0, done, done, 1030, 0, 11200, bar, done))
            for m in record["members"]:   # raid events address the camp's people by these groups
                mine = [g for g in at["EntityData"]["EntityGroupIDs"] if g]; m["groups"] = ([g for g in m["groups"] if g]+mine+[0]*8)[:8]
            order = spec["heavy"]+[spec["common"][n % len(spec["common"])] for n in range(max(0, len(people)-len(spec["heavy"])))]
            for n, (p, id_) in enumerate(zip(people, order)):
                e = dict(self.entry(id_)); e["health_bar"] = ""
                self.compile_encounter(out, [place(p)], e, f"{name}/camp{var}/{n}", 0, 5, 1, inplace=True)
            block = []
            for i in ev["Events"][0]["Instructions"]:
                raw = base64.b64decode(i["ArgData"])
                if i["Bank"] != 2000 or i["ID"] != 6: continue
                w = list(struct.unpack(f"<{len(raw)//4}I", raw))[1:]
                if w[0] in (90015005, 90015006, 90015050, 90015051) and old in w or w[0] == 90085700 and w[4] == old:
                    w = [new.get(v, v) for v in w]
                    if w[0] == 90085700: w[3] = var
                    block.append({"bank": 2000, "id": 6, "args": base64.b64encode(struct.pack(f"<i{len(w)}I", 0, *w)).decode()})
            assert sorted(struct.unpack_from("<I", base64.b64decode(b["args"]), 4)[0] for b in block) == [90015005, 90015006, 90015050, 90015051, 90085700], name
            calls += self.only(var, block)
            out["new"].append(dict(variation=var, name=spec["name"], encounter=chief["id"], rating=chief["difficulty"], done=done, ent=record["members"][0]["entity"], chief=chief["name"], troops=collections.Counter(order[:len(people)])))
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append", constructor=[self.bc.call(e["id"]) for e in out["events"]]+calls)
        self.tiles.append(out); return out

    def entry(self, id_):
        e = next(e for e in self.pool if e["canonical_registry"] == id_); why = self.eligibility(e)
        if why and id_ not in self.remap.changed or id_ not in self.kept: raise SystemExit(f"camp member {id_}: {why or 'not kept'}")
        e["difficulty"] = difficulty.profile(self.defs[id_], self.ratings)["rating"]; return e

    # ---- tables
    def helpers(self):
        """Reward-free NpcParam rows for everything the packed controllers can summon."""
        todo, seen = [m["registry"] for e in self.encounters for m in e["members"]], set()
        while todo:
            c = self.controllers.get(todo.pop(), {})
            for child in (*c.get("dependencies", []), *c.get("reinforcements", [])):
                if child not in seen: seen.add(child); todo.append(child)
        out = {}
        for n, id_ in enumerate(sorted(seen)):
            d = self.defs.get(id_, {}); source = d.get("spawn", {}).get("npc_param")
            if source not in self.npc_rows and id_ not in self.remap.changed: continue
            npc = 980000000+n
            self.rows.append(dict(param="NpcParam", id=npc, copy_from=source, set={"getSoul": 0, "isSoulGetByBoss": 0, "teamType": ne.ENEMY_TEAM,
                **{k: -1 for k in (*REWARD, "sleepCollectorItemLotId_enemy", "sleepCollectorItemLotId_map")}})); out[id_] = npc
        return out

    def finish_rows(self):
        moved = {new["npc_param"] for _, new in self.remap.changed.values()}; ours = self.ours.table("NpcParam")
        for r in self.rows:
            r.pop("name", None)
            if "from" not in r:   # renumbered rows only exist after stream chr was merged
                r["from"] = "ours" if r["copy_from"] in ours and r["copy_from"] not in moved else "daybreak"


def free_numbers(db, areas=(47, 48)):
    maps = {p.name[:6] for d in (DB/"map/mapstudio", ROOT/"extracted/nightreign/native_encounters/map/mapstudio") for p in d.glob("*.msb.dcx")}
    rows = db.table("SmallBaseMapVariationParam")
    return [a*100+n for a in areas for n in range(100) if f"m{a}_{n:02d}" not in maps and a*100+n not in rows and 20000+a*100+n not in rows]


def spread(layouts, night, bosses, rng, extras):
    """Give every boss the same number of layouts (+-1), evenly over the Nightlords' blocks, never next to itself as extra boss."""
    order, out, left = sorted(layouts), {}, []
    for i in order:
        if not left: left = bosses[:]; rng.shuffle(left)
        pick = next((b for b in reversed(left) if b != extras.get(i)), None)
        if pick is None:   # only the layout's own extra boss is left: trade with an earlier layout
            pick = left[-1]; j = next(j for j in reversed(order[:order.index(i)]) if out[j] != extras.get(i) and extras.get(j) != pick)
            out[i], out[j] = out[j], pick; left.remove(pick); continue
        left.remove(pick); out[i] = pick
    return out


def layouts(db, arenas, proof):
    rows = db.table("LotResultPlayAreaParam"); edit, shares = [], {}
    picks = {}
    for night in (1, 2):
        mine = [a["prefix"]//10000 for a in arenas if a["night"] == night]
        theirs = sorted({r[f"bossId{night}"] for r in rows.values()})
        extras = {i: r[f"extraBossId{night}"] for i, r in rows.items() if r[f"extraBossId{night}"] > 0}
        pool = mine if proof else theirs+mine
        picks[night] = {i: mine[k % len(mine)] for k, i in enumerate(sorted(rows))} if proof else spread(rows, night, pool, random.Random(SEED+night), extras)
        shares[night] = collections.Counter(picks[night].values()); missing = set(theirs)-set(shares[night])
        if missing and not proof: raise SystemExit(f"Night {night}: bosses without layouts {missing}")
    for i, r in sorted(rows.items()):
        change = {f"bossId{n}": picks[n][i] for n in (1, 2) if picks[n][i] != r[f"bossId{n}"]}
        if change: edit.append(dict(param="LotResultPlayAreaParam", id=i, set=change))
    return edit, shares


def field(c):
    """The bosses the owner's review allows as field bosses, split by the standalone's rule: castle / elite tiles get ratings from
    elite_field_min_rating up, other tiles the ones below. Inside a group weaker tiles (Daybreak's runes and HP) get weaker bosses."""
    policy = read(world_spawns.POLICY); roles = {}
    for row in read(world_spawns.REVIEW)["review"]["resolved_choices"].values():
        if not row.get("selection_alias_of"):
            for i in row["source_registry_ids"]: roles.setdefault(i, set()).update(row["roles"])
    for i in list(roles):
        if c.defs.get(i, {}).get("equivalent_to"): roles.setdefault(c.defs[i]["equivalent_to"], set()).update(roles[i])
    allowed = {i: e for i, e in c.bosses.items() if "field_boss" in roles.get(i, ())}; c.field_held = sorted(set(c.bosses)-set(allowed)); c.field_unreviewed = [i for i in c.field_held if i not in roles]
    def strength(n):
        ps = [c.npcs[p["NpcParamId"]] for p in inspect(DB/f"map/mapstudio/m46_{n}_00_00.msb.dcx")["Parts"]["Enemies"] if p["ModelName"] != "c1000"]
        return sum(p["getSoul"]+p["hp"] for p in ps)/len(ps)
    low, high, top = policy["normal_field_min_rating"], policy["elite_field_min_rating"], policy["elite_field_max_rating"]; c.field_left = []
    large = {i for i, d in c.defs.items() if d.get("open_arena")} | set(policy["open_arena_registry_ids"]) | {"valheim.moder", "minecraft.ender_dragon", "ror2.voidraidcrab", "ror2.magmaworm", "ror2.vagrant", "ror2.grandparent"}
    big_models = {d["spawn"]["model"] for i, d in c.defs.items() if i.startswith("native.c") and d.get("open_arena") and d.get("spawn")}
    roomy = {n for n in TILES if any(p["ModelName"] in big_models for p in inspect(DB/f"map/mapstudio/m46_{n}_00_00.msb.dcx")["Parts"]["Enemies"])}; c.roomy = sorted(roomy)
    for elite in (False, True):
        tiles = sorted((n for n in TILES if (4600+n in policy["castle_boss_piece_ids"]) == elite), key=lambda n: (strength(n), n))
        chosen = sorted((e for e in allowed.values() if (high <= e["difficulty"] <= top if elite else low <= e["difficulty"] < high)), key=lambda e: (e["difficulty"], e["id"]))
        put = {n: [] for n in tiles}
        for need in (True, False):   # large bodies first, on tiles where Daybreak itself has a dragon / giant of the open-arena list
            here = [n for n in tiles if not need or n in roomy]; group = [e for e in chosen if bool(set(e["members"]) & large) == need]
            for e in group[:]:
                if all(len(put[n]) >= PER_TILE for n in here): c.field_left.append(e["id"]); group.remove(e)
                else: put[min(here, key=lambda n: (len(put[n]) >= PER_TILE, len(put[n])))].append(e)
            spots = [n for n in here for e in put[n] if e in group]   # same places, weaker tile first
            for n in here: put[n] = [e for e in put[n] if e not in group]
            for n, e in zip(spots, group): put[n].append(e)
        for n in tiles:
            if put[n]: c.tile(n, put[n])


def tile_lots(c):
    """Give each new variation the same share of its tile's lots as Daybreak's variations have on average; one lot per pattern
    (a tile can stand several times in a pattern with the same entity numbers) and never the last lot of an original variation."""
    lots, edit, shares = c.db.table("LotResultSmallBaseAndSpot"), [], {}
    for t in c.tiles:
        mine = [i for i, r in sorted(lots.items()) if r["smallBaseMapId"] == t["site"]]; rng = random.Random(SEED+t["site"]); order = mine[:]; rng.shuffle(order)
        now = {i: lots[i]["variationId"] for i in mine}; count = collections.Counter(now.values()); share = int(len(mine)*t["share"]) if t["share"] else len(mine)//(len(count)+len(t["new"])); before = len(count)
        for n in t["new"]:
            seen = set()
            for _ in range(share):   # always take from the variation that has the most lots left
                take = [i for i in order if now[i] in count and i not in {e["id"] for e in edit} and lots[i]["patternId"] not in seen and count[now[i]] > 1]
                if not take: break
                i = max(take, key=lambda i: count[now[i]]); count[now[i]] -= 1; now[i] = n["variation"]; seen.add(lots[i]["patternId"])
                edit.append(dict(param="LotResultSmallBaseAndSpot", id=i, set=dict(variationId=n["variation"])))
        shares[t["site"]] = collections.Counter(now.values())
        assert len(shares[t["site"]]) == before+len(t["new"]) and all(v > 0 for v in shares[t["site"]].values()), t["map"]
    return edit, shares


def common_ids():
    return {e["ID"] for e in inspect(DB/"event/common_func.emevd.dcx")["Events"]}
