"""Stream `encounters` of the Daybreak addon (docs/DAYBREAK_ADDON_CONTRACT.md): night arenas for our bosses.

    tools/.venv/Scripts/python.exe tools/daybreak/encounters_stream.py [--proof]

One arena map per boss, cloned from a Daybreak night arena (its opening wave, boundary region and event contract stay;
its boss is replaced), one SmallBaseMapVariationParam row, and bossId1/bossId2 of the 520 layouts. The fight itself is
compiled by tools/poopreign/native_encounters.py, so our DLL adopts the actors through native_manifest.json.
Writes only extracted/daybreak/encounters/ (--proof: .../encounters/proof/). Never launches the game."""
import argparse, base64, collections, copy, functools, hashlib, json, math, os, random, shutil, struct, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/weapons"), str(ROOT/"tools/eldenring"), str(ROOT/"tools/poopreign"), str(ROOT/"tools"), str(ROOT/"tools/daybreak"), str(ROOT/"tools/lab")]
import weapon_params as wp  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402
import native_encounters as ne, universal_pools, difficulty, rune_rewards, build_encounters, world_spawns  # noqa: E402
import runs_themes as themes, runs_great_hollow as hollow, lotf_overlay  # noqa: E402
import install_lab_warps as lab  # noqa: E402

DB = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game")
BASE = ROOT/"extracted/daybreak/encounters"
CACHE = BASE/"work"
CHR = ROOT/"extracted/daybreak/chr"
NRTOOL = ROOT/"tools/NrTool/bin/out_runs/NrTool.exe"   # own build of tools/NrTool (NrDaybreakArena.cs), see build_tool(); it finds tools/smithbox from there
NATIVE = ROOT/"extracted/nightreign/native_encounters"
SEED = 20261222
NIGHT_SPLIT = 7.0            # difficulty rating from which a boss belongs to Night 2 (curated night list goes first)
PROOF = {1: ["ror2.titan"], 2: ["mhw.rathalos"]}
# Daybreak arenas whose map only holds an opening wave, the boss and the boundary region
TEMPLATES = {1: [50, 51, 52, 53, 58, 60, 61, 68, 71, 72, 76, 78, 81, 89], 2: [54, 55, 56, 57, 62, 63, 64, 66, 67, 69, 70, 84]}
BGM = {1: 472003, 2: 620000}  # only checked by 90065900 ("stop it if it plays"); our DLL plays the music
# field boss tiles m46_NN with one boss per variation (left out: 51/62 squads, 60/70/80 evergaols, 78/90 fixed)
TILES = [52, 53, 54, 55, 56, 57, 58, 59, 63, 64, 65, 66, 67, 68, 69, 71, 72, 74, 75, 76, 77, 81, 82, 86, 87, 88, 91, 95]
PER_TILE = 3                 # at most this many new variations per tile
REWARD = ("itemLotId_enemy", "itemLotId_map", "rewardItemLot_1", "rewardItemLot_2", "chaosMatchingItemLotId")
read, write = ne.read, ne.write


def build_tool():
    """Build NrTool beside our output: tools/NrTool/bin/out is shared with other running streams."""
    source = [p for g in ("*.cs", "*.csproj") for p in (ROOT/"tools/NrTool").glob(g)]; src = CACHE/"nrtool_src"
    if NRTOOL.exists() and NRTOOL.stat().st_mtime >= max((ROOT/"tools/NrTool"/f).stat().st_mtime for f in ("NrDaybreakArena.cs", "NrLabWarp.cs")): return
    if src.exists(): shutil.rmtree(src)
    src.mkdir(parents=True)
    for p in source: shutil.copy2(p, src/p.name)
    subprocess.run(["dotnet", "publish", "-c", "Release", "-r", "win-x64", "--self-contained", "true", f"-p:SmithboxDir={ROOT/'tools/smithbox'}\\", "-o", str(NRTOOL.parent)], cwd=src, check=True, stdout=subprocess.DEVNULL)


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
        self.defs = {**universal_pools.definitions(), **lotf_overlay.definitions()}; self.remap = Remap(); lotf_overlay.add_rows(ours)
        raids = ROOT/"extracted/daybreak/ror2/raids.json"
        self.raids = read(raids) if raids.exists() else {}
        for id_, raid in self.raids.items(): self.defs[id_]["status"] = raid["status"]
        ready = read(ROOT/"data/daybreak/ready_overrides.json")   # still PARTIAL in the registry, used by the addon all the same
        for id_ in ready["ids"]: self.defs[id_]["status"] = ready["status"]
        audit = CACHE/"controller_eligibility.json"; audit.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ROOT/"build_hk/RelWithDebInfo/BossControllerTests.exe"), "--export-eligibility", str(ROOT/"bosses"), str(audit)], check=True, stdout=subprocess.DEVNULL)
        self.controllers = {**read(audit), **lotf_overlay.controllers(ROOT/"build_hk/RelWithDebInfo/BossControllerTests.exe", CACHE/"controller_eligibility_lotf.json")}
        # our 960 / 980 million rows are the standalone package's own clones; the addon's regulation leaves them out
        self.npc_rows = {i for i in ours.table("NpcParam") if i//10**6 not in (960, 980)} | set(self.npcs); self.think_rows = set(ours.table("NpcThinkParam")) | set(self.native_thinks)
        self.ratings = {**read(difficulty.RATINGS)["entries"], **lotf_overlay.ratings()}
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
        self.kept, self.dropped = {r["id"]: r for r in (*content["keep"], *lotf_overlay.kept())}, {r["id"] for r in content["drop"]}
        self.pool, self.excluded = universal_pools.build_pools(self.defs, self.controllers)
        for id_ in sorted(i for i in self.kept if i in themes.OWN): self.pool.append(self.own(id_))
        self.approved = {e["canonical_registry"]: self.eligibility(e) for e in self.pool}   # before the renumbering: on the installed files
        why = {}
        self.bosses = {}
        self.usable = {i for i, why_ in self.approved.items() if not why_ and i in self.kept and not i.startswith(themes.INVASION_ONLY)}
        for e in self.pool:
            id_ = e["canonical_registry"]
            if id_ not in self.kept or "boss" not in e["pools"] or id_.startswith(themes.INVASION_ONLY): continue
            bad = sorted(set(e["members"]) & self.dropped)
            reason = "needs dropped " + ", ".join(bad) if bad else self.eligibility(e)
            if reason: why[id_] = reason
            else: self.bosses[id_] = e
        why.update({x["registry"]: x["reason"] for x in self.excluded if x.get("registry") in self.kept})
        self.held = {i: w for i, w in why.items() if i not in self.usable}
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
        assert ne.HIDE_EFFECT not in effects
        self.rows.append(dict(param="SpEffectParam", id=ne.HIDE_EFFECT, copy_from=ne.READY_EFFECT, **{"from": "ours"}, set={}))   # codex menu: hides a placed enemy
        self.arenas, self.tiles, self.waiting = [], [], set()

    def own(self, id_):
        """Pool entry of an import the standalone keeps for invasions / pre-night waves (same shape as universal_pools)."""
        d = self.defs[id_]; boss = d.get("kind") in ("boss", "miniboss"); child = [x["id"] for x in d.get("companions", [])]
        return dict(id="universal."+id_, name=d.get("display_name", id_), difficulty=1., rating_basis="runs stream", weight=1, enabled=True, status="IMPLEMENTED",
                    pools=["boss", "night1", "night2"] if id_ in themes.NIGHT_EXTRA else ["enemy"], health_bar=d.get("health_bar_name", d.get("display_name", id_)) if boss else "",
                    canonical_registry=id_, members=sorted([id_, *child]), spawn=dict(stages=[dict(phase="main", trigger="start", actors=[dict(id=id_, count=1, required=True)])]))

    def eligibility(self, e, *args, **kw):
        """After the renumbering our installed files still carry the old numbers: check the original spawn."""
        changed = getattr(getattr(self, "remap", None), "changed", {})
        for id_, (old, _) in changed.items(): self.defs[id_]["spawn"] = old
        try: return super().eligibility(e, *args, **kw)
        finally:
            for id_, (_, new) in changed.items(): self.defs[id_]["spawn"] = new

    def group_entry(self, id_, name, troops):
        """One encounter out of several troops [(id, count)], no health bar."""
        parts = [self.entry(i) for i, _ in troops]
        return dict(id=id_, name=name, enabled=True, status="IMPLEMENTED", weight=1, difficulty=max(p["difficulty"] for p in parts), health_bar="", pools=["enemy"],
                    members=sorted({m for p in parts for m in p["members"]}), spawn=dict(stages=[dict(phase="main", trigger="start", actors=[dict(id=i, count=n, required=True) for i, n in troops])]))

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

    def wave(self, out, entry, night, spots, tx):
        """Our troops as the opening wave. Daybreak's 90055000 shows and hides the group X5200 and 90055001 opens the boss gate when
        it is dead or after 120 s; ours belong to that group, and our own start event only wakes them after the night was claimed."""
        x, b = out["prefix"], self.bc.ins; id_ = entry["wave_of"]; troops, basis = wave_of(self, entry)
        gate = self.flag(out)
        for day in (1, 2):
            claimed, over = (7501, 7505) if day == 1 else (7506, 7510)
            self.event(out, [*self.variation_gate(0), b(1003, 2, 0, 1, 0, x+800), b(3, 0, 0, 1, 0, x+day-1), b(1003, 2, 0, 1, 0, over),
                             b(3, 0, 0, 1, 0, claimed), b(1001, 0, 2.0), b(2003, 69, 0, gate, 1)])
        need = sum(n for _, n in troops); places = [copy.deepcopy(spots[k % len(spots)]) for k in range(need)]
        for k, p in enumerate(places):
            p["EntityData"].update(EntityID=0, EntityGroupIDs=[0]*8, Variation=0); p["Position"]["X"] += 2.5*(k//len(spots))
        e = self.group_entry(f"wave.{id_}", f"Opening wave: {entry['name']}", troops)
        r = self.compile_encounter(out, places, e, f"{out['map']}/night{night}/wave", night, 5, 1, start_gate=gate)
        for m in r["members"]: m["groups"] = [g for g in m["groups"] if g][:7]+[x+5200]; m["groups"] += [0]*(8-len(m["groups"]))
        r.update(category="night_wave", run_role="wave"); out["wave"] = dict(troops=troops, basis=basis, bodies=len(r["members"])); return r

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
        self.wave(out, entry, night, wave, tx)
        places = []
        for k in range(count):   # several bosses of one fight stand apart, on both sides of the middle
            p = copy.deepcopy(anchor)
            if count > 1: p["Position"]["X"] = (k-(count-1)/2)*12.
            p["Name"] = anchor["Name"]; places.append(p)
        record = self.compile_encounter(out, places, entry, f"{name}/night{night}", night, 5+2*(night-1), 1, x+800, night=True, boss_gate=x+200, arrival_sfx=690047); record["run_role"] = f"night{night}"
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
                   msb=str(src), emevd=str(DB/"event/m49_50_00_00.emevd.dcx"), old_prefix=tx, new_prefix=x, keep=[], clear_events=True, constructor_mode="replace")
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
            record = self.compile_encounter(out, [anchor], entry, f"{name}/field{variation}", 0, 5, 1, done, native_args=(0, 0, done, done, 1020, 0, 11290, bar, done)); record["run_role"] = "field"
            ent = record["members"][0]["entity"]; c = self.common
            block = [c(9005810, done, x+500, x+1500, 5.0), c(90015005, x+1500, x+2800, done), c(90015015, ent), c(90015016, ent), c(90015199, ent)]
            calls += self.only(variation, block); out["new"].append(dict(variation=variation, encounter=entry["id"], name=entry["name"], rating=entry["difficulty"], done=done, ent=ent))
        used |= {x+2800}
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append",
                   constructor=[self.bc.call(e["id"]) for e in out["events"]]+calls)
        self.tiles.append(out); return out

    # ---- camps
    def camp(self, site, camps):
        """New camp variations. Completion in Daybreak's camps: 90015002 pays the reward and sets the flag XX08n0 when the
        chief is dead; that flag opens the grace (90015006, 90015005), counts the camp (90015050, 90015051 inside
        IsMapVariation) and the mission (90085700, variation as argument). Every such call is repeated here for our own flag.
        The raid checks 90035280 / 90035281 take up to five "camp cleared" flags: ours go into the empty places."""
        name, x = f"m{site//100}_{site%100:02d}_00_00", site*10000; src, evs = DB/f"map/mapstudio/{name}.msb.dcx", DB/f"event/{name}.emevd.dcx"
        msb, ev = inspect(src), inspect(evs); used = self.numbers(msb, ev, x); out = dict(map=name, prefix=x, used=used, flag_next=x+8000, actors=[], events=[], remove=[], site=site, new=[], clones=[], camps=camps,
            share=themes.CAMP_SHARE/len(camps)); calls, c = [], self.common; raids = {x+5490, x+5491}
        everything = [p for k, v in msb["Parts"].items() if isinstance(v, list) for p in v if "EntityData" in p]
        lots = self.db.table("LotResultSmallBaseAndSpot"); busy = {p["EntityData"]["Variation"] for p in everything} | {r["variationId"] for r in lots.values() if r["smallBaseMapId"] == site}
        free = [v for v in range(1, 10) if v not in busy]; assert len(free) >= len(camps), name
        for spec, var in zip(camps, free):
            base = spec["base"]; here = [p for p in everything if p["EntityData"]["Variation"] == base]; folk = [p for p in here if p in msb["Parts"]["Enemies"]]
            hp = lambda p: self.npcs[p["NpcParamId"]]["hp"]; people = sorted((p for p in folk if p["ModelName"] not in ("c1000", "c0100")), key=lambda p: (-hp(p), p["Name"]))
            boss = [p for p in people if x+800 <= p["EntityData"]["EntityID"] < x+900 and self.npcs[p["NpcParamId"]]["rewardItemLot_2"] > 0]; assert len(boss) == 1, (name, base, "no single chief")
            boss = boss[0]; people.remove(boss); old = boss["EntityData"]["EntityID"]; off = old-800   # old = x+800+10*n
            tens = lambda h: next(x+h+n for n in (*range(10, 100, 10), *range(1, 100)) if x+h+n not in used)   # a free number of the same hundred
            new = {off+h: tens(h) for h in (800, 500, 1500, 2800)}; done = new[old]; used |= set(new.values())
            # the base camp's own things: assets (chests keep their treasure, NrTool) and the grace character
            for p in msb["Parts"]["Assets"]+folk:
                if p["EntityData"]["Variation"] != base or p in folk and p["ModelName"] != "c1000": continue
                ident = p["EntityData"]["EntityID"]; assert not ident or ident in new, (name, p["Name"], ident)
                out["clones"].append(dict(source=p["Name"], part=f"{p['ModelName']}_{70000+len(out['clones'])}", entity=new.get(ident, 0), variation=var, instance=70000+len(out["clones"])))
            assert {d["entity"] for d in out["clones"]} >= {new[off+500], new[off+1500]}, (name, "grace")
            def place(p):
                q = copy.deepcopy(p); q["EntityData"].update(Variation=var, EntityID=0, EntityGroupIDs=([g for g in p["EntityData"]["EntityGroupIDs"] if g in raids]+[0]*8)[:8]); return q
            chief = dict(self.entry(spec["chief"])); chief["health_bar"] = chief.get("health_bar") or chief["name"]; bar = self.text(chief["health_bar"]); at = place(boss)
            seats = [at]; members = self.parts_for(chief)
            if len(members) == 1 and self.rune_rewards.allocate(members, self.defs)[1][0]["role"] == "enemy":   # a pack, each on a place of its own next to the chief's
                size = 3 if spec["chief"] in themes.PACK_OF_THREE else 2; dist = lambda p: sum((p["Position"][k]-boss["Position"][k])**2 for k in "XYZ")**.5
                near = sorted((p for p in people if abs(p["Position"]["Y"]-boss["Position"]["Y"]) < 3 and 1.5 < dist(p) < 14), key=dist)[:size-1]
                for p in near: people.remove(p); seats.append(place(p))   # its own loot, not a second chief's
                chief["spawn"] = copy.deepcopy(chief["spawn"]); actor, = chief["spawn"]["stages"][0]["actors"]; one = {k: v for k, v in actor.items() if k != "count"}
                turns = [[0, 0]]*len(seats)+[[2.6, .8], [-2.6, .8]][:size-len(seats)]   # no free place near: beside the chief
                chief["spawn"]["stages"][0]["actors"] = [dict(one, count=1, offset=o) for o in turns]
                print(f"  pack: {name} {spec['name']}: {size}x {chief['id']}, places at", [round(dist(p), 1) for p in near])
            record = self.compile_encounter(out, seats, chief, f"{name}/camp{var}/chief", 0, 5, 1, done, native_args=(0, 0, done, done, 1030, 0, 11200, bar, done)); record["run_role"] = "camp_chief"
            if len(record["members"]) > 1 and all(r["role"] == "enemy" for r in record["rune_rewards"]):   # together they pay what a boss of their rating pays
                each = round(chief["difficulty"]*462.76/len(record["members"])); ids = {m["npc"] for m in record["members"]}
                for r in self.rows:
                    if r["param"] == "NpcParam" and r["id"] in ids: r["set"]["getSoul"] = each
                for r in record["rune_rewards"]: r["base_runes"] = each
                record["reward_budget"] = record["reward_allocated"] = each*len(ids)
            for m in record["members"]:   # raid events address the camp's people by these groups
                mine = [g for g in at["EntityData"]["EntityGroupIDs"] if g]; m["groups"] = ([g for g in m["groups"] if g]+mine+[0]*8)[:8]
            heavy, common = [[i for i in spec[k_] if i in self.usable] for k_ in ("heavy", "common")]; assert common, spec["name"]
            strong, rest = people[:len(heavy)], people[len(heavy):]; want = min(len(rest), max(0, spec["size"]-len(heavy)))
            rest = [rest[n*len(rest)//want] for n in range(want)]   # evenly over the camp's own order: weak and strong places
            order = heavy[:len(strong)]+[common[n % len(common)] for n in range(want)]
            for n, (p, id_) in enumerate(zip(strong+rest, order)):
                e = dict(self.entry(id_)); e["health_bar"] = ""
                self.compile_encounter(out, [place(p)], e, f"{name}/camp{var}/{n}", 0, 5, 1, inplace=True)["run_role"] = "camp"
            block = []
            for i in ev["Events"][0]["Instructions"]:
                raw = base64.b64decode(i["ArgData"])
                if i["Bank"] != 2000 or i["ID"] != 6: continue
                w = list(struct.unpack(f"<{len(raw)//4}I", raw))[1:]
                if w[0] in (90015005, 90015006) and w[1] != off+1500: continue   # m32_10, m32_20: spare graces that are not in the map
                if w[0] in (90015005, 90015006, 90015050, 90015051) and old in w or w[0] == 90085700 and w[4] == old:
                    w = [new.get(v, v) for v in w]
                    if w[0] == 90085700: w[3] = var
                    block.append({"bank": 2000, "id": 6, "args": base64.b64encode(struct.pack(f"<i{len(w)}I", 0, *w)).decode()})
            assert sorted(struct.unpack_from("<I", base64.b64decode(b["args"]), 4)[0] for b in block) == [90015005, 90015006, 90015050, 90015051, 90085700], name
            calls += self.only(var, block)
            out["new"].append(dict(variation=var, name=spec["name"], encounter=chief["id"], rating=chief["difficulty"], done=done, ent=record["members"][0]["entity"], chief=chief["name"], troops=collections.Counter(order)))
        out["patch_constructor"], raid = {}, 0
        for n, i in enumerate(ev["Events"][0]["Instructions"]):
            raw = base64.b64decode(i["ArgData"])
            if (i["Bank"], i["ID"]) != (2000, 6) or struct.unpack_from("<I", raw, 4)[0] not in (90035280, 90035281): continue
            w = list(struct.unpack(f"<{len(raw)//4}I", raw)); empty = [k for k in range(len(w)-5, len(w)) if w[k] == 0]; assert len(empty) >= len(out["new"]), (name, "raid check is full")
            for k, d in zip(empty, out["new"]): w[k] = d["done"]
            out["patch_constructor"][str(n)] = base64.b64encode(struct.pack(f"<{len(w)}I", *w)).decode(); raid += 1
        assert raid == 4, (name, "raid checks", raid)
        out.update(msb=str(src), emevd=str(evs), old_prefix=x, new_prefix=x, keep=None, clear_events=False, constructor_mode="append", constructor=[self.bc.call(e["id"]) for e in out["events"]]+calls)
        self.tiles.append(out); return out

    def entry(self, id_):
        if id_ not in self.usable: raise SystemExit(f"{id_}: {self.approved.get(id_, 'not in the pool')} / kept: {id_ in self.kept}")
        e = next(e for e in self.pool if e["canonical_registry"] == id_); e["difficulty"] = difficulty.profile(self.defs[id_], self.ratings)["rating"]; return e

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
        moved = {new["npc_param"] for _, new in self.remap.changed.values()} | {r["npc"] for r in lotf_overlay.kept()}; ours = self.ours.table("NpcParam")
        for r in self.rows:
            r.pop("name", None)
            if "from" not in r:   # renumbered rows only exist after stream chr was merged
                r["from"] = "ours" if r["copy_from"] in ours and r["copy_from"] not in moved else "daybreak"


def free_numbers(db, areas=(47, 48)):
    maps = {p.name[:6] for d in (DB/"map/mapstudio", ROOT/"extracted/nightreign/native_encounters/map/mapstudio") for p in d.glob("*.msb.dcx")}
    rows = db.table("SmallBaseMapVariationParam")
    return [a*100+n for a in areas for n in range(100) if f"m{a}_{n:02d}" not in maps and a*100+n not in rows and 20000+a*100+n not in rows and a*100+n not in themes.HK_MAPS]


def wave_of(c, entry):
    """Troops before this night boss: the owner's reviewed proposal, else our table, without members we do not have."""
    seen, basis = [], ""
    for q in read(ROOT/"data/poopreign/night_approach_proposals.json")["proposals"]:
        if q["encounter_id"] == entry["id"] or q["encounter_id"] == entry.get("curated"): seen, basis = [(a["id"], a["count"]) for a in q["actors"]], "reviewed proposal"
    if not seen or any(i not in c.usable for i, _ in seen):
        ids = [i for i in entry["wave_from"] if i in themes.WAVES]
        if not ids: raise SystemExit(f"no opening wave for {entry['id']} ({entry['wave_from']})")
        seen, basis = [w for i in ids[:2] for w in themes.WAVES[i]], "own table"
        if len(ids) > 1: seen = [(i, (n+1)//2) for i, n in seen]
    out = collections.Counter()
    for i, n in seen:
        if i in c.usable: out[i] += n
    if not out: raise SystemExit(f"opening wave of {entry['id']} has no usable member")
    return list(out.items()), basis


def hk_arenas():
    p = ROOT/"data/daybreak/hk_arenas.json"
    return [a for a in read(p).get("night", []) if a.get("ready", True)] if p.exists() else []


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
    gh = hollow.patterns(db); rows = {i: r for i, r in db.table("LotResultPlayAreaParam").items() if r["patternId"] not in gh}; edit, shares = [], {}   # Limveld only
    picks = {}
    for night in (1, 2):
        mine = [a["prefix"]//10000 for a in arenas if a["night"] == night]+([] if proof else [a["map"] for a in hk_arenas() if a["night"] == night])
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
    allowed = {i: e for i, e in c.bosses.items() if "field_boss" in roles.get(i, ()) or i in themes.FIELD_EXTRA}; c.field_held = sorted(set(c.bosses)-set(allowed)); c.field_unreviewed = [i for i in c.field_held if i not in roles]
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
    gh = hollow.patterns(c.db); lots, edit, shares = {i: r for i, r in c.db.table("LotResultSmallBaseAndSpot").items() if r["patternId"] not in gh}, [], {}   # Limveld only
    for t in c.tiles:
        if t.get("world"): continue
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


def night_of(c, id_, curated):
    if id_ in curated: return curated[id_]
    return 2 if difficulty.profile(c.defs[id_], c.ratings)["rating"] >= NIGHT_SPLIT else 1


def select(c, proof):
    """[(night, entry)]: curated duos first, then every other real boss (registry kind `boss`) alone."""
    for id_, e in list(c.bosses.items()):
        try: e["difficulty"] = difficulty.profile(c.defs[id_], c.ratings)["rating"]
        except ValueError as why: c.held[id_] = str(why); c.usable.discard(id_); del c.bosses[id_]
        e.update(wave_of=id_, wave_from=[id_])
    night = {i: e for i, e in c.bosses.items() if c.kept[i]["kind"] == "boss" and i not in themes.NIGHT_OUT}; c.not_night = sorted(set(c.bosses)-set(night))
    if proof: return [(n, c.bosses[i]) for n, ids in PROOF.items() for i in ids]
    curated, out, inside = dict(themes.NIGHT_EXTRA), [], set()
    for q in read(ROOT/"data/poopreign/night_encounters.json")["encounters"]:
        actors = [a for s in q["stages"] if s["phase"] == "boss" for a in s["actors"]]
        if len(actors) == 1 and actors[0]["count"] == 1:
            curated[actors[0]["id"]] = q["night"]
            if actors[0]["id"] in night: night[actors[0]["id"]]["curated"] = q["id"]
            continue
        if q["blockers"] or any(a["id"] not in night for a in actors): continue
        e = dict(id=q["id"], enabled=True, status="IMPLEMENTED", weight=1, name=q["name"], difficulty=q["difficulty"], health_bar=q["name"], pools=["boss", "night1", "night2"], members=sorted({m for a in actors for m in c.bosses[a["id"]]["members"]}),
                 wave_of=q["id"], wave_from=list(dict.fromkeys(a["id"] for a in actors)), spawn=dict(stages=[dict(phase="main", trigger="start", actors=[dict(id=a["id"], count=a["count"], required=True) for a in actors])]))
        why = c.eligibility(e)
        if why: c.held[q["id"]] = why; continue
        out.append((q["night"], e)); inside |= {a["id"] for a in actors}
    curated.update({i: r["night"] for i, r in c.raids.items()})
    for id_, e in sorted(night.items()):
        if id_ in inside: continue
        out.append((night_of(c, id_, curated), e))
    return out


def award_events(out):
    """Daybreak's common.emevd + our weapon / call-in award events (trigger effect -> item lot) + the Boss Lab's arena warps."""
    want = {*range(9990581, 9990591), 9990599, *(w["award_event"] for w in read(ROOT/"data/weapons/variants.json")["weapons"])}
    source = DB/"event/common.emevd.dcx"; ours = {e["ID"]: e for e in inspect(ROOT/"mod/event/common.emevd.dcx")["Events"]}
    base = {e["ID"]: e for e in inspect(source)["Events"]}
    if want-set(ours): raise SystemExit(f"award events missing in our common.emevd: {sorted(want-set(ours))}")
    # bowguns (tools/daybreak/bowgun_stage.py) are addon-only: their events come from their data files, not from our common.emevd
    guns = [x for w in map(read, sorted((ROOT/"data/weapons").glob("mhw_*.json"))) if w.get("runner") == "gun" for x in (w["weapon"], *w.get("variants", []))]
    guns += [read(p)["weapon"] for g in ("nw_*.json", "ar_*.json", "mc_*.json", "vh_*.json") for p in sorted((ROOT/"data/weapons").glob(g))]
    if (nw := ROOT/"data/nightwatch_ids.json").exists():  # the call-in items, for lab tests
        nw = read(nw); guns += [dict(id=nw["goods_lots"][k], **a) for k, a in nw.get("goods_awards", {}).items()]
    warps, clears = lab.WARPS, lab.CLEARS
    # Limveld only (owner, 2026-12-27): no Shifting Earth. 6070-6074 = the active one (6074 Great Hollow), kept off in the Hold; its layouts have weight 0 (loop_stream.py)
    keep_off = [dict(event=9990841+n, area=10, block=0, flag=6070+n) for n in range(5)]; warp_ids = {w["event"] for w in warps+clears+keep_off}
    gun_ids = {w["award_event"] for w in guns} | warp_ids
    if len(gun_ids) != len(guns)+len(warp_ids): raise SystemExit("two items share an award event id")
    if (want | gun_ids) & (set(base) | common_ids()) or want & gun_ids: raise SystemExit(f"gun award event ids in use: {sorted(gun_ids)}")
    if want & (set(base) | common_ids()): raise SystemExit(f"award event ids used by Daybreak: {sorted(want & (set(base) | common_ids()))}")
    awards = []
    for i in sorted(want):
        ins = ours[i]["Instructions"]; assert [(x["Bank"], x["ID"]) for x in ins] == [(4, 5), (2003, 4), (1001, 0), (1000, 4)] and not ours[i]["Parameters"], i
        awards.append(dict(event=i, speffect=struct.unpack_from("<i", base64.b64decode(ins[0]["ArgData"]), 8)[0], lot=struct.unpack("<i", base64.b64decode(ins[1]["ArgData"]))[0]))
    awards += [dict(event=w["award_event"], speffect=w["trigger"], lot=w["id"]) for w in guns]
    target = out/"files/event/common.emevd.dcx"; target.parent.mkdir(parents=True, exist_ok=True); write(CACHE/"awards.json", dict(warps=warps, clears=clears, keep_off=keep_off, awards=awards))
    if target.exists(): target.unlink()
    subprocess.run([str(NRTOOL), "nr-lab-warp", str(source), str(CACHE/"awards.json"), str(target)], check=True)
    # re-read: Daybreak's events byte for byte, the constructor only has our starts in front, ours equal the standalone ones
    key = lambda e: (e["RestBehavior"], [(i["Bank"], i["ID"], i["ArgData"]) for i in e["Instructions"]], e["Parameters"])
    done = {e["ID"]: e for e in inspect(target)["Events"]}; n = len(awards)+len(warp_ids)
    assert set(done) == set(base) | want | gun_ids and all(key(done[i]) == key(base[i]) for i in base if i) and all(key(done[i]) == key(ours[i]) for i in want | {w["event"] for w in warps}), "common.emevd changed"
    assert key(done[0])[1][n:] == key(base[0])[1] and [{**p, "InstructionIndex": p["InstructionIndex"]+n} for p in base[0]["Parameters"]] == done[0]["Parameters"], "constructor changed"
    assert {struct.unpack("<3I", base64.b64decode(i[2]))[1] for i in key(done[0])[1][:n]} == want | gun_ids
    # what the Boss Lab's Weapons page may offer: exactly the items this common.emevd hands out
    write(out/"root/data/weapons/awards.json", dict(comment="Written by tools/daybreak/encounters_stream.py: the trigger effects that hand out an item in this build.", triggers=sorted(a["speffect"] for a in awards)))
    quiet_arenas(out)
    return dict(events=n, daybreak_events_unchanged=len(base), awards=awards)


def quiet_arenas(out):
    """The Boss Lab arena maps: their fight music stays off while the lab flag is on (nr-lab-quiet), everything else as it was."""
    for name, base in lab.QUIET:
        source = next(p for p in (DB/"event"/f"{name}.emevd.dcx", NATIVE/"event"/f"{name}.emevd.dcx") if p.exists())
        target = out/"files/event"/source.name; target.unlink(missing_ok=True)
        subprocess.run([str(NRTOOL), "nr-lab-quiet", str(source), str(DB/"event/common_func.emevd.dcx"), str(lab.LAB_FLAG), str(base), str(target)], check=True)
        old, new = ({e["ID"]: e for e in inspect(p)["Events"]} for p in (source, target)); size = lambda e: len(e["Instructions"])
        assert set(old) <= set(new) and size(old[0]) == size(new[0]) and all(size(new[i])-size(e) in (0, 1) for i, e in old.items()), name


def common_ids():
    return {e["ID"] for e in inspect(DB/"event/common_func.emevd.dcx")["Events"]}


def verify(c, out, rows, shares, manifest, proof):
    """Re-read every written file and check it against the contract."""
    funcs, checks = common_ids(), collections.Counter(); regs = c.db.table("SmallBaseMapVariationParam")
    new_rows = {(r["param"], r["id"]) for r in rows["rows"]}; assert len(new_rows) == len(rows["rows"]), "duplicate row ids"
    ours = c.ours.table("NpcParam")
    for r in rows["rows"]:
        if r["param"] == "NpcParam":
            assert r["id"] not in c.npcs, r; checks["npc rows"] += 1
            if r["from"] == "ours": assert r["copy_from"] in ours, r
    vanilla_maps = {p.name for p in (ROOT/"extracted/nightreign/native_encounters/map/mapstudio").glob("*")} | {p.name for p in (DB/"map/mapstudio").glob("*")}
    chr_dirs = [ROOT/"mod/chr", CHR/"files/chr", lotf_overlay.BASE/"files/chr"]; everywhere = collections.Counter()
    bind = {m["npc"]: m for e in manifest["encounters"] for m in e["members"]}
    assert len(bind) == sum(len(e["members"]) for e in manifest["encounters"]), "npc identity used twice"
    for a in c.arenas:
        name, x = a["map"], a["prefix"]; f = out/"files/map/mapstudio"/f"{name}.msb.dcx"; assert f.name not in vanilla_maps, name
        msb, ev = inspect(f), inspect(out/"files/event"/f"{name}.emevd.dcx")
        enemies = msb["Parts"]["Enemies"]; ids = [p["EntityData"]["EntityID"] for p in enemies if p["EntityData"]["EntityID"]]+[r["Common_EntityID"] for r in regions(msb)]
        assert len(ids) == len(set(ids)) and all(x <= i < x+10000 for i in ids), name; everywhere.update(ids)
        groups = {g for p in enemies for g in p["EntityData"]["EntityGroupIDs"] if g}; assert all(x <= g < x+10000 for g in groups) and not groups & set(ids), name
        assert len({p["Name"] for p in enemies}) == len(enemies) and x+5200 in groups and x+2200 in ids, name
        models = {m["Name"] for m in msb["Models"]["Enemies"]}; assert {p["ModelName"] for p in enemies} == models, name
        for p in enemies:
            if p["NpcParamId"] in bind:
                m = bind[p["NpcParamId"]]
                assert (p["ModelName"], p["NpcThinkParamId"], p["EntityData"]["EntityID"]) == (m["model"], m["think"], m["entity"]), name
                if not any((d/f"{m['model']}.chrbnd.dcx").exists() for d in chr_dirs):
                    assert m["model"] in c.remap.models.values(), (name, m["model"]); c.waiting.add(m["model"])
                checks["members"] += 1
                assert ("NpcParam", p["NpcParamId"]) in new_rows, name
            else: raise AssertionError((name, "foreign actor", p["Name"]))
        waves = [p for p in enemies if x+5200 in p["EntityData"]["EntityGroupIDs"]]; checks["wave actors"] += len(waves)
        assert len(waves) == a["wave"]["bodies"] and all(p["EntityData"]["Variation"] == 0 for p in waves), (name, "wave")
        flags = {x+n for n in (0, 1, 200, 201, 300, 301, 800)} | {v for m in a["actors"] for v in (m["active_flag"], m["dead_flag"], m["controller_flag"], m["spawned_flag"])}
        local = {e["ID"] for e in ev["Events"]}; assert len(local) == len(ev["Events"]) and len(ev["Events"]) == len(a["events"])+1, name
        spec = {e["id"]: e["instructions"] for e in a["events"]} | {0: None}
        started = set(); known = set(ids) | groups | flags | {f for f in a["used"] if f >= x+400}
        for e in ev["Events"]:
            for k, i in enumerate(e["Instructions"]):
                raw = base64.b64decode(i["ArgData"])
                if i["Bank"] == 2000 and i["ID"] in (0, 6):
                    target = struct.unpack_from("<I", raw, 4)[0]
                    assert target in (funcs if i["ID"] == 6 else local), (name, target); checks["event calls"] += 1
                    if i["ID"] == 0: started.add(target)
                    words = struct.unpack(f"<{len(raw)//4}I", raw)[2:]
                    if i["ID"] == 6:
                        bad = [w for w in words if x <= w < x+10000 and w not in known]; assert not bad, (name, target, bad)
                elif len(raw) >= 4:
                    for o in range(0, len(raw)-3, 4):
                        w = struct.unpack_from("<I", raw, o)[0]
                        if x <= w < x+10000: assert w in known, (name, e["ID"], w); checks["local references"] += 1
        assert started == local-{0}, (name, "events never started"); number = x//10000
        assert ("SmallBaseMapVariationParam", number) in new_rows and number not in regs, name
        assert shares[a["night"]][number] > 0, (name, "no layout"); checks["arenas"] += 1
    assert max(everywhere.values()) == 1, "entity id in two maps"
    all_maps = set(regs) | {a["prefix"]//10000 for a in c.arenas} | {a["map"] for a in hk_arenas()}
    for e in rows["edit"]: assert e["param"] != "LotResultPlayAreaParam" or all(v in all_maps for v in e["set"].values()), e
    limveld = 520-len(hollow.patterns(c.db))
    for night in (1, 2): assert sum(shares[night].values()) == limveld
    if not proof:
        for night in (1, 2): assert max(shares[night].values())-min(shares[night].values()) <= 1, shares[night]
    return checks


def verify_tiles(c, out, rows, shares, manifest, checks):
    """The tile keeps everything Daybreak put there; our additions only refer to numbers that exist in the map."""
    funcs, bind = common_ids(), {m["npc"]: m for e in manifest["encounters"] for m in e["members"]}; have = {(r["param"], r["id"]) for r in rows["rows"]}
    plain = lambda p: json.dumps(p, sort_keys=True)
    for a in c.tiles:
        x, name = a["prefix"], a["map"]; old, new = inspect(a["msb"]), inspect(out/"files/map/mapstudio"/f"{name}.msb.dcx"); oe, ne_ = inspect(a["emevd"]), inspect(out/"files/event"/f"{name}.emevd.dcx")
        for p in old["Parts"]["Enemies"]: p["EntityData"]["RandomAppearParamID"] = a.get("random_appear", {}).get(p["Name"], p["EntityData"]["RandomAppearParamID"])
        for n, data in a.get("patch_constructor", {}).items(): oe["Events"][0]["Instructions"][int(n)]["ArgData"] = data; checks["raid checks patched"] += 1
        clones = {k["part"]: k for k in a["clones"]}; mine = {m["part"] for m in a["actors"]} | set(clones); enemies = new["Parts"]["Enemies"]
        assert sorted(plain(p) for p in enemies if p["Name"] not in mine) == sorted(map(plain, old["Parts"]["Enemies"])), name+": original parts changed"
        assert plain(old["Regions"]) == plain(new["Regions"]), name
        for kind, v in new["Events"].items():
            if not isinstance(v, list): assert plain(v) == plain(old["Events"][kind]), (name, kind); continue
            assert list(map(plain, old["Events"][kind])) == [plain(e) for e in v if " poop" not in (e.get("Name") or "")], (name, kind)
            extra = [e for e in v if " poop" in (e.get("Name") or "")]; assert all((e.get("TreasurePartName") or e.get("ObjActPartName")) in clones for e in extra), (name, kind); checks["copied "+kind.lower()] += len(extra)
        def rest(m):   # part indices move when parts are added: compare the part they mean
            order = [p["Name"] for v in m["Parts"].values() if isinstance(v, list) for p in v]
            named = lambda p: {k: order[v] if k.startswith("PartIndex") and isinstance(v, int) and v >= 0 else v for k, v in p.items()}
            return {k: [named(p) for p in v if p["Name"] not in clones] if isinstance(v, list) else v for k, v in m["Parts"].items() if k != "Enemies"}
        assert plain(rest(old)) == plain(rest(new)), name
        every = {p["Name"]: p for m in (old, new) for v in m["Parts"].values() if isinstance(v, list) for p in v if "EntityData" in p}
        for k in clones.values():
            p, q = every[k["part"]], every[k["source"]]; assert p["Position"] == q["Position"] and p["ModelName"] == q["ModelName"] and (p["EntityData"]["EntityID"], p["EntityData"]["Variation"]) == (k["entity"], k["variation"]), (name, k); checks["cloned parts"] += 1
        numbers = [p["EntityData"]["EntityID"] for v in new["Parts"].values() if isinstance(v, list) for p in v if p.get("EntityData", {}).get("EntityID") and p["Name"] in mine and p["Name"] not in clones]+sorted({k["entity"] for k in clones.values() if k["entity"]})
        assert len(numbers) == len(set(numbers)) and not set(numbers) & {p["EntityData"]["EntityID"] for v in old["Parts"].values() if isinstance(v, list) for p in v if "EntityData" in p}, (name, "entity ids")
        added = [p for p in enemies if p["Name"] in mine and p["Name"] not in clones]; assert len(added) == len(a["actors"]) and len({p["Name"] for p in enemies}) == len(enemies), name
        lack = lambda m: {p["ModelName"] for p in m["Parts"]["Enemies"]}-{k["Name"] for k in m["Models"]["Enemies"]}; assert lack(new) <= lack(old), (name, lack(new))   # one tile lacks a model entry already
        theirs = {p["EntityData"]["Variation"] for p in old["Parts"]["Enemies"]}; ids = [p["EntityData"]["EntityID"] for p in added]; oldids = {p["EntityData"]["EntityID"] for p in old["Parts"]["Enemies"]}
        assert len(ids) == len(set(ids)) and not set(ids) & oldids, name
        for p in added:
            m = bind[p["NpcParamId"]]; v = p["EntityData"]["Variation"]
            assert (p["ModelName"], p["NpcThinkParamId"], p["EntityData"]["EntityID"]) == (m["model"], m["think"], m["entity"]) and ("NpcParam", p["NpcParamId"]) in have, name
            if a.get("world"): assert v == -1 and p["EntityData"]["RandomAppearParamID"] == m["random_appear"], name
            else: assert v not in theirs and v in {n["variation"] for n in a["new"]}, name
            if not any((d/f"{m['model']}.chrbnd.dcx").exists() for d in (ROOT/"mod/chr", CHR/"files/chr", lotf_overlay.BASE/"files/chr")): assert m["model"] in c.remap.models.values(), m["model"]; c.waiting.add(m["model"])
            checks["field members"] += 1
        O, N = {e["ID"]: e for e in oe["Events"]}, {e["ID"]: e for e in ne_["Events"]}
        assert all(plain(O[i]) == plain(N[i]) for i in O if i) and N[0]["Instructions"][:len(O[0]["Instructions"])] == O[0]["Instructions"] and N[0]["Parameters"] == O[0]["Parameters"], name+": original script changed"
        assert set(N)-set(O) == {e["id"] for e in a["events"]}, name
        started = set()
        for i, e in N.items():
            if i in O and i: continue
            for ins in e["Instructions"][len(O[0]["Instructions"]) if i == 0 else 0:]:
                raw = base64.b64decode(ins["ArgData"])
                if ins["Bank"] == 2000 and ins["ID"] in (0, 6):
                    target = struct.unpack_from("<I", raw, 4)[0]; assert target in (funcs if ins["ID"] == 6 else N), (name, target); checks["field event calls"] += 1
                    if ins["ID"] == 0: started.add(target)
                for o in range(0, len(raw)-3, 4):
                    w = struct.unpack_from("<I", raw, o)[0]
                    if x <= w < x+10000: assert w in a["used"], (name, i, w); checks["field references"] += 1
        assert started == set(N)-set(O), (name, "events never started")
        if a.get("world"): checks["world maps"] += 1; checks["world groups"] += len(a["new"]); continue
        lots = c.db.table("LotResultSmallBaseAndSpot"); placed = collections.Counter((lots[e["id"]]["patternId"], e["set"]["variationId"]) for e in rows["edit"] if e["param"] == "LotResultSmallBaseAndSpot" and lots[e["id"]]["smallBaseMapId"] == a["site"])
        assert max(placed.values()) == 1 and all(shares[a["site"]][n["variation"]] for n in a["new"]), (name, "lots"); kind = "camp" if a.get("camps") else "field"; checks[kind+" maps"] += 1; checks[kind+" variations"] += len(a["new"])


def swap_in(out, final):
    """Renames only (same disk): the output is never half written, because the lead may be assembling a build from it."""
    final.mkdir(parents=True, exist_ok=True); old = CACHE/f"old_{out.name}"
    if old.exists(): shutil.rmtree(old)
    old.mkdir(parents=True); done = []
    try:
        for p in sorted(out.iterdir()):
            t = final/p.name
            if t.exists(): os.rename(t, old/p.name)
            done.append(p.name); os.rename(p, t)
    except OSError:   # a file is in use: put everything back
        for n in reversed(done):
            if (final/n).exists(): os.rename(final/n, out/n)
            if (old/n).exists(): os.rename(old/n, final/n)
        raise
    out.rmdir(); shutil.rmtree(old, ignore_errors=True)


def main(proof=False):
    build_tool(); final = BASE/"proof" if proof else BASE; out = CACHE/("next_proof" if proof else "next")   # swapped in when every check passed
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)
    db, ours = Regulation(DB), Regulation(ROOT/"mod"); c = Compiler(db, ours, 991900000 if proof else 991000000)   # both sets are merged into one msg
    chosen = select(c, proof); numbers = free_numbers(db); turn = collections.Counter()
    assert len(chosen) <= len(numbers), "not enough free map numbers"
    for number, (night, entry) in zip(numbers, chosen):
        c.arena(number, night, entry, TEMPLATES[night][turn[night] % len(TEMPLATES[night])]); turn[night] += 1
    if not proof:
        field(c)
        for site in dict.fromkeys(k["site"] for k in themes.CAMPS): c.camp(site, [k for k in themes.CAMPS if k["site"] == site])
        import runs_world; runs_world.build(c)
    helpers = c.helpers(); c.finish_rows()
    for a in c.arenas: c.rows.append({"param": "SmallBaseMapVariationParam", "id": a["prefix"]//10000, "copy_from": 4950, "from": "daybreak", "set": {}})
    edit, shares = layouts(db, c.arenas, proof); moved, field_shares = tile_lots(c)
    values = [dict(param="SmallBaseMapVariationParam", id=t["site"], set={f"variationValue_{n['variation']+1}": 10 for n in t["new"]}) for t in c.tiles if t.get("camps")]
    rows = dict(rows=c.rows, edit=edit+moved+values, drop=[]); write(out/"rows.json", rows)
    write(out/"names.json", {"NpcName": {str(k): v for k, v in sorted(c.names.items())}})
    spec = [dict(map=a["map"], msb=a["msb"], emevd=a["emevd"], old_prefix=a["old_prefix"], new_prefix=a["new_prefix"], keep=a["keep"], clear_events=a["clear_events"],
                 constructor_mode=a["constructor_mode"], constructor=a["constructor"], actors=a["actors"], events=a["events"], clones=a.get("clones", []), night=a.get("night", 0),
                 random_appear=a.get("random_appear", {}), patch_constructor=a.get("patch_constructor", {})) for a in c.arenas+c.tiles]
    write(out/"plan.json", dict(maps=spec))
    subprocess.run([str(NRTOOL), "daybreak-arenas", str(out/"plan.json"), str(out/"files")], check=True)
    first = {n: next(a["encounter"] for a in c.arenas if a["night"] == n) if proof else "" for n in (1, 2)}
    manifest = dict(schema=2, mode="daybreak_addon", installed=True, seed=SEED, night={str(n): v for n, v in first.items()}, custom_nightlord=None, world_spawns=None,
                    encounters=c.encounters, helper_npcs=helpers, helper_npcs_by_team={str(ne.ENEMY_TEAM): helpers})
    write(out/"root/data/poopreign/native_manifest.json", manifest)
    checks = verify(c, out, rows, shares, manifest, proof)
    if c.tiles: verify_tiles(c, out, rows, field_shares, manifest, checks)
    award = award_events(out); checks["award events"] = award["events"]; checks["common.emevd events unchanged"] = award["daybreak_events_unchanged"]
    checks["edits and tiles outside the Great Hollow"] = hollow.check(db, rows["edit"], [t["map"] for t in c.tiles], [NATIVE/"map/mapstudio", DB/"map/mapstudio"])
    coverage = None
    if not proof: import runs_coverage; coverage = runs_coverage.check(c, rows, shares)
    report(c, out, rows, shares, checks, helpers, proof, field_shares, coverage)
    swap_in(out, final); print("complete:", final)


def report(c, out, rows, shares, checks, helpers, proof, field_shares, coverage=None):
    proof_done = (BASE/"proof/rows.json").exists()
    t = ["# Stream encounters" + (" - proof set" if proof else ""), "",
         "**PROOF SET READY: `extracted/daybreak/encounters/proof/` is complete on disk (files, root, rows.json, names.json).**" if proof or proof_done else "", "",
         f"Built by `tools/daybreak/encounters_stream.py{' --proof' if proof else ''}`, seed {SEED}. chr remap: {'used, ' + str(len(c.remap.changed)) + ' definitions moved' if c.remap.present else 'not there yet, current ids'}.",
         f"Checks after re-reading every file: {dict(checks)}", f"Rows: {dict(collections.Counter(r['param'] for r in rows['rows']))}, rows edited: {dict(collections.Counter(r['param'] for r in rows['edit']))}, summon helpers: {len(helpers)}.",
         "`names.json`: NpcName entries this build uses; new ids are 991xxxxxx, 990xxxxxx come from our existing item_dlc01 messages. They must end up in the merged msg (stream chr).", "",
         "| Night | Map | Boss | Rating | Layouts | Places from | Opening wave |", "|---|---|---|---|---|---|---|"]
    for a in sorted(c.arenas, key=lambda a: (a["night"], a["map"])):
        e = next(e for e in c.encounters if e["map"] == a["map"] and e["category"] == "night_boss")
        t.append(f"| {a['night']} | {a['map']} | {a['name']} ({', '.join(dict.fromkeys(m['registry'] for m in e['members']))}) | {round(e['difficulty'], 1)} | {shares[a['night']][a['prefix']//10000]} | m49_{a['template']} | {', '.join(f'{n}x {i}' for i, n in a['wave']['troops'])} ({a['wave']['basis']}) |")
    if c.tiles:
        t += ["", "## Field bosses: new variations of Daybreak's tiles", "", "| Tile | Variation | Boss | Rating | Lots | Daybreak's variations (lots) |", "|---|---|---|---|---|---|"]
        for a in sorted((a for a in c.tiles if not a.get("camps") and not a.get("world")), key=lambda a: a["site"]):
            s, mine = field_shares[a["site"]], {n["variation"] for n in a["new"]}
            t += [f"| {a['map']} | {n['variation']} | {n['name']} | {round(n['rating'], 1)} | {s[n['variation']]} | {', '.join(f'{v}: {k}' for v, k in sorted(s.items()) if v not in mine)} |" for n in a["new"]]
        t += ["", "## Camps: new variations of Daybreak's camps", "", "| Site | Variation | Camp | Chief | Troops | Lots | Daybreak's variations (lots) |", "|---|---|---|---|---|---|---|"]
        for a in (a for a in c.tiles if a.get("camps")):
            s, mine = field_shares[a["site"]], {n["variation"] for n in a["new"]}
            t += [f"| {a['map']} | {n['variation']} | {n['name']} | {n['chief']} | {', '.join(f'{k}x {i}' for i, k in n['troops'].items())} | {s[n['variation']]} | {', '.join(f'{v}: {k}' for v, k in sorted(s.items()) if v not in mine)} |" for n in a["new"]]
        t += ["", "Never a field boss by the owner's review: " + ", ".join(i for i in c.field_held if i not in c.field_unreviewed), "",
              "Not in the review list, so not used as field boss: " + (", ".join(c.field_unreviewed) or "none"), "", f"Tiles with room for large bodies (Daybreak has one of its own dragons / giants there): {c.roomy}", "", "Allowed, but no room (cap per tile): " + (", ".join(c.field_left) or "none")]
    if coverage: t += ["", *coverage]
    if c.waiting: t += ["", f"STILL WAITING for model files of stream chr: {sorted(c.waiting)}"]
    if not proof:
        t += ["", "Daybreak's bosses: " + "; ".join(f"Night {n}: " + ", ".join(f"{k}={v}" for k, v in sorted(shares[n].items()) if k in c.db.table('SmallBaseMapVariationParam')) for n in (1, 2)),
              "", "Ratings not in difficulty_ratings.json: " + ", ".join(f"{k} {c.ratings[k]['rating']} ({v})" for k, v in sorted(c.unrated.items()) if k in c.kept),
              "", "## Not used, with the reason", ""] + [f"- {k}: {v}" for k, v in sorted(c.held.items())]
    notes = BASE/"NOTES.md"
    if notes.exists() and not proof: t += ["", notes.read_text(encoding="utf8")]
    (out/"REPORT.md").write_text("\n".join(t)+"\n", encoding="utf8"); print("\n".join(t[:9])); print({n: (len(shares[n]), min(shares[n].values()), max(shares[n].values())) for n in shares})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("--proof", action="store_true")
    p.add_argument("--common-only", action="store_true", help="only (re)write files/event/common.emevd.dcx in both outputs")
    a = p.parse_args()
    if a.common_only:
        build_tool()
        for folder in (BASE/"proof", BASE): r = award_events(folder); print(folder, r["events"], "award events;", r["daybreak_events_unchanged"], "Daybreak events unchanged")
    else: main(a.proof)
