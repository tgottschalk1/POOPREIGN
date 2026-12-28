"""The public download: C:/GameMashups/PoopreignPublic + .zip. Only this project's own work plus the few edited Nightreign files it needs.

    tools/.venv/Scripts/python.exe tools/public/build_public.py [step ...]     steps, in order: base stage guns menu regulation looptables text finales pack zip

Nothing is taken from mod/, bosses/ or extracted/streams (they hold imports). Everything is built in extracted/public/:
  shadow/  a small copy of the source tree with only our own data and the untouched game's tables; the streams run against it
  files/   edited game files and our own files (becomes mod/)
ORIGIN records where every packaged file comes from; no_foreign_assets.py checks the package against it."""
import collections, hashlib, json, os, re, shutil, struct, subprocess, sys, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools"/p) for p in ("public", "streams", "nightwatch/data", "nightwatch/strikes", "nightwatch/models", "weapons", "eldenring", "poopreign", "")]
PUB = ROOT/"extracted/public"; SHADOW, FILES, WORK = PUB/"shadow", PUB/"files", PUB/"work"
DST = Path(os.environ.get("POOPREIGN_PUBLIC", "C:/GameMashups/PoopreignPublic"))
BASE = PUB/"base"                                          # files of the untouched game, taken from its archives by step "base"
OWN = ROOT/"assets/public"                                 # our own generated parts: gun models, motions, item pictures (step_export_assets writes them)
EFFECTS = "sfx/sfxbnd_commoneffects.ffxbnd.dcx"
TOOL = ROOT/"tools/NrTool/bin/out/NrTool.exe"
VERSION = "1.0"
# putting a gun away plays the game's own equip clip: a state of ours (event number) that shows clip a000_<number>; "carry" = weapon classes (id / 1e6)
RELEASE = dict(anims=dict(back=[700920, 29020], waist=[700921, 29021], shoulder=[700922, 29022], spear=[700923, 29023]),
               carry=dict(waist=[1, 2, 5, 7, 9, 13, 20, 21, 22, 24, 30, 31, 60, 61, 62, 63, 64, 65], back=[3, 4, 6, 8, 10, 11, 12, 14, 15, 23, 32, 40, 41, 42, 66, 67, 68, 69],
                          spear=[16, 17, 18, 19], shoulder=[33, 34, 43, 44]), default="waist")
STREAMS = ("loop", "items", "guns", "pairs")
LEAF = 101                  # ItemTableParam: a plain entry "one weapon" of the untouched game, the pattern for ours
# two gun names are also names of guns or places in another game: the public version has its own
NAMES = {"ar_lastword": ("Closing Argument", "Closing Argument"), "ar_kingsfall": ("Crownbreaker", "Crownbreaker")}
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8-sig"))


def write(p, j, **k):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(j if isinstance(j, str) else json.dumps(j, **{"indent": 1, "ensure_ascii": False, **k})+"\n", encoding="utf8", newline="\n")


def tool(*a):
    r = subprocess.run([str(TOOL), *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise SystemExit(f"NrTool {a[0]}: {(r.stdout+r.stderr)[-900:]}")
    return r.stdout


class Game:
    """read-only access to the archives of the installed Nightreign (no other game is needed)"""
    def __init__(self):
        from archive import Archive
        import er_weapons
        self.nr, self.cache = Archive(er_weapons.STEAM/"ELDEN RING NIGHTREIGN/Game", "nightreign.exe", PUB/"archive_index"), PUB/"game_files"
    def has(self, game, path): return game == "NR" and self.nr.has(path)
    def get(self, game, path):
        p = self.cache/path.lstrip("/")
        if not p.exists(): self.nr.extract(path, self.cache)
        return p


_vfs = None
def vanilla(rel):
    """a file of the untouched game, read from its archives"""
    global _vfs
    if _vfs is None: _vfs = Game()
    if not _vfs.has("NR", "/"+rel): raise SystemExit(f"not in the game: {rel}")
    return Path(_vfs.get("NR", "/"+rel))


def step_base():
    """what the later steps compare with: tables, maps, English texts and the list of common effects of the untouched game"""
    import regulation as R
    from chr_common import open_binder, leaf
    BASE.mkdir(parents=True, exist_ok=True); shutil.copyfile(R.GAME/"regulation.bin", BASE/"regulation.bin"); maps = read(ROOT/"tools/public/maps.json")
    for rel in [f"map/mapstudio/{m}.msb.dcx" for m in maps]+[f"event/{m}.emevd.dcx" for m in maps if _has(f"event/{m}.emevd.dcx")]+["msg/engus/item_dlc01.msgbnd.dcx"]:
        q = BASE/rel; q.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(vanilla(rel), q)
    names = sorted({leaf(e.name) for e in open_binder(vanilla(EFFECTS)).entries if leaf(e.name).endswith(".fxr")}); d = BASE/"effects"; shutil.rmtree(d, ignore_errors=True); d.mkdir()
    for n in names: (d/n).touch()          # only the names count: which effects exist
    print("base:", len(maps), "maps,", len(names), "effects of the game")


def _has(rel):
    vanilla("msg/engus/item_dlc01.msgbnd.dcx"); return _vfs.has("NR", "/"+rel)


def put(rel, src=None):
    """a private, writable copy in files/"""
    p = FILES/rel; p.parent.mkdir(parents=True, exist_ok=True); p.unlink(missing_ok=True); shutil.copyfile(src or vanilla(rel), p); return p


# ------------------------------------------------------------------ modules of the source tree, pointed at the shadow tree
def modules():
    """The streams with every path set to the shadow tree. The game's own regulation stands in for all three they compare."""
    import regulation as R
    schema = R.schema_for
    fixed = lambda _root, game, table, version=None: schema(ROOT, game, table, version)
    R.schema_for = fixed; R.ROOT = SHADOW; R.DB = BASE
    if (BASE/"regulation.bin").read_bytes() != (R.GAME/"regulation.bin").read_bytes(): raise SystemExit("the base folder is not the untouched game: run step base")
    if "--data" not in sys.argv: sys.argv += ["--data", "data"]     # place.py reads its mode from the command line
    import importlib.util
    f = ROOT/"tools/streams/items_stage.py"; text = f.read_text(encoding="utf8")       # one check there names a value of another build's table
    text = text.replace('assert spe[7000800]["characterSkillCooldownReduction"] < 1 < spe[7000900]["ultimateArtGaugeChargeRate"]', 'assert spe[7000800]["characterSkillCooldownReduction"] < 1 and "ultimateArtGaugeChargeRate" in spe[7000900]')
    home = os.environ.get("USERPROFILE"); items_stage = importlib.util.module_from_spec(importlib.util.spec_from_loader("items_stage", None)); items_stage.__file__ = str(f); (ROOT/"extracted/streams/items").mkdir(parents=True, exist_ok=True)
    exec(compile(text, str(f), "exec"), items_stage.__dict__); os.environ["USERPROFILE"] = home
    import er_weapons; vanilla("msg/engus/item_dlc01.msgbnd.dcx"); er_weapons.Sources = lambda: _vfs
    import loot_imports, loop_stream, place, make_native, stage_rows
    place.DATA = SHADOW/"data"; place.LOOT = SHADOW/"data/streams/loot.json"; place.ROWS = SHADOW/"extracted/streams/guns"
    for m in (loot_imports, loop_stream, items_stage, make_native, stage_rows):
        m.ROOT = SHADOW
        if hasattr(m, "schema_for"): m.schema_for = fixed
    loot_imports.DATA, loot_imports.CFG = SHADOW/"data", SHADOW/"data/streams/loot.json"
    loop_stream.OUT, items_stage.OUT = SHADOW/"extracted/streams/loop", SHADOW/"extracted/streams/items"
    make_native.DATA, stage_rows.OUT = SHADOW/"data", place.ROWS
    stage_rows.IDS = read(SHADOW/"data/nightwatch_ids.json")
    stage_rows.STRIKES = {k: v for k, v in read(SHADOW/"data/nightwatch_callins.json")["callins"].items() if k not in stage_rows.RETIRED}
    return R, loot_imports, loop_stream, items_stage, make_native, stage_rows


PROBE = """
using SoulsFormats;
foreach (string f in Directory.GetFiles(args[0],"m*.msb.dcx")) { var m = MSB_NR.Read(f); string n = Path.GetFileName(f);
  foreach (var g in m.Events.Treasures.Where(t => t.ItemLotID > 0).GroupBy(t => (t.ItemLotID, t.InChest))) Console.WriteLine($"T {n} {g.Key.ItemLotID} {g.Key.InChest} {g.Count()}");
  foreach (var g in m.Parts.Enemies.GroupBy(e => e.NpcParamId)) Console.WriteLine($"E {n} {g.Key} 0 {g.Count()}");
  var chests = m.Events.Treasures.Where(t => t.InChest == 1 && t.ItemLotID > 0).Select(t => t.TreasurePartName).ToHashSet();
  foreach (var a in m.Events.ObjActs) if (a.EventFlagID > 0 && a.EventFlagID < 2147483647 && chests.Contains(a.ObjActPartName)) Console.WriteLine($"F {n} {a.EventFlagID} 0 1"); }
"""


def probe():
    """chests, treasures and enemies on the untouched game's own maps"""
    out = WORK/"maps.txt"
    if out.exists(): return out.read_text().splitlines()
    p = WORK/"probe"; p.mkdir(parents=True, exist_ok=True); nr = ROOT/"tools/NrTool/bin/out"; (p/"Program.cs").write_text(PROBE)
    (p/"probe.csproj").write_text(f"""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup>
<ItemGroup><Reference Include="Andre.SoulsFormats"><HintPath>{nr}/Andre.SoulsFormats.dll</HintPath></Reference></ItemGroup></Project>""")
    subprocess.run(["dotnet", "build", "-o", "out", "-v:q"], cwd=p, check=True, env=dict(os.environ, DOTNET_CLI_HOME=str(p)))
    for dll in nr.glob("oo2core*win64.dll"): shutil.copy2(dll, p/"out")
    maps = BASE/"map/mapstudio"
    text = subprocess.run(["dotnet", "probe.dll", str(maps)], cwd=p/"out", check=True, capture_output=True, text=True).stdout
    out.write_text(text); return text.splitlines()


# ------------------------------------------------------------------ steps
def step_own():
    """only in the workshop: copy our generated parts to assets/public, so that a clone can build without generating them again"""
    shutil.rmtree(OWN, ignore_errors=True); nw = ROOT/"extracted/nightwatch"; m = OWN/"motions"; m.mkdir(parents=True); (OWN/"parts").mkdir(); (OWN/"items").mkdir()
    shutil.copytree(nw/"motions/clips_a00_hi", m/"clips_a00_hi"); shutil.copyfile(nw/"motions/graph_events.json", m/"graph_events.json"); spec = read(nw/"motions/tae_spec.json")
    for a in spec["anims"]:
        for e in a["events"]: e["donor_tae"] = Path(e["donor_tae"]).name
    write(m/"tae_spec.json", spec, indent=None); ids = read(ROOT/"data/nightwatch_ids.json")
    for w in ids["weapons"].values():
        for x in ("", "_l"):
            n = f"wp_a_{w['model']}{x}.partsbnd.dcx"; shutil.copyfile(next(q for q in (nw/"models_v2"/n, nw/"models"/n) if q.exists()), OWN/"parts"/n)
    for i in read(ROOT/"data/poopreign/items.json")["items"]: shutil.copyfile(ROOT/"extracted/items/art"/(i["id"]+".png"), OWN/"items"/(i["id"]+".png"))
    print("own parts:", sum(1 for p in OWN.rglob("*") if p.is_file()), "files,", sum(p.stat().st_size for p in OWN.rglob("*") if p.is_file())>>20, "MB")


def step_stage():
    """the shadow tree: our own data only"""
    shutil.rmtree(SHADOW, ignore_errors=True); d = SHADOW/"data"
    import regulation as R
    (SHADOW/"mod").mkdir(parents=True); shutil.copyfile(R.GAME/"regulation.bin", SHADOW/"mod/regulation.bin")
    for f in ("nightwatch_ids.json", "nightwatch_callins.json", "nightwatch_fx.json", "nightwatch_points.json", "poopreign/roguelike.json", "poopreign/items.json", "poopreign/params.json",
              "streams/loot.json", "streams/native_share.json", "streams/content.json"):
        (d/f).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(ROOT/"data"/f, d/f)
    write(d/"streams/content.json", dict(drop=[], drop_models=[], keep=[]))
    guns = sorted(p for g in ("nw_*.json", "ar_*.json") for p in (ROOT/"data/weapons").glob(g))
    for p in guns:
        j = read(p)
        if p.stem in NAMES:
            old, new = NAMES[p.stem]; assert j["name"] in (old, new), (p.name, j["name"])
            j["name"] = new; j["weapon"]["name"] = new
        write(d/"weapons"/p.name, j)
    write(d/"weapons/variants.json", dict(weapons=[])); write(d/"weapons/er_weapons.json", dict(weapons=[]))      # no weapons of other games: empty lists
    cfg = read(d/"poopreign/roguelike.json"); cfg["loop"].pop("comment", None); write(d/"poopreign/roguelike.json", cfg)
    write(SHADOW/"extracted/streams/weapons/rows.json", dict(rows=[], edit=[], drop=[]))
    print("shadow tree:", len(guns), "guns,", len(read(d/"poopreign/items.json")["items"]), "items,", sum(1 for x in probe() if x[0] == "F"), "chest flags on the game's maps")


def step_guns():
    """player motions (our clips joined to the game's own player files), gun models, sounds"""
    src = OWN/"motions"; mo = WORK/"motions"; shutil.rmtree(mo, ignore_errors=True); shutil.copytree(src/"clips_a00_hi", mo/"clips_a00_hi")
    ani, beh, hi = "chr/c0000.anibnd.dcx", "chr/c0000.behbnd.dcx", "chr/c0000_a00_hi.anibnd.dcx"
    for rel in (ani, beh, hi, "action/eventnameid.txt", "action/statenameid.txt"): put(rel)
    a00, a23 = WORK/"a00.tae", WORK/"nr_a23.tae"
    tool("binder-get", FILES/ani, 5000000, a00); tool("binder-get", FILES/ani, 5000023, a23)
    spec = read(src/"tae_spec.json"); donors = collections.Counter()
    for a in spec["anims"]:
        for e in a["events"]:
            name = Path(e["donor_tae"]).name; donors[name] += 1
            e["donor_tae"] = str({"orig_a00.tae": a00, "nr_a23.tae": a23}[name])
    away = sorted(RELEASE["anims"].values()); states = [a["id"] for a in spec["anims"]]
    spec["anims"] += [dict(id=i, file=f"a000_{n:06d}.hkt", copy_events_from=dict(tae=str(a00), anim=n)) for i, n in away]
    write(mo/"tae_spec.json", spec); write(mo/"graph_events.json", read(src/"graph_events.json")+[dict(id=i, loop=False, clip=f"a000_{n:06d}") for i, n in away])
    ids = read(SHADOW/"data/nightwatch_ids.json"); want = sorted({*ids["clips"].values(), *(i for x in ids["gun_clips"].values() for i in x.values())})
    clips = sorted(p.stem for p in (mo/"clips_a00_hi").glob("*.hkx"))
    assert clips == [f"a000_{i:06d}" for i in want] and sorted(states) == want, "motions and ids differ: run tools/nightwatch/motions/make.py and stage.py"
    tool("tae-add-anims", a00, mo/"tae_spec.json", WORK/"a00_out.tae"); tool("binder-replace", FILES/ani, 5000000, WORK/"a00_out.tae")
    tool("nr-append-anims", vanilla(hi), mo/"clips_a00_hi", FILES/hi, WORK/"append.json")
    tool("binder-get", FILES/beh, 7000500, WORK/"graph_in.hkx"); tool("graph-event-add", WORK/"graph_in.hkx", "Event60492", mo/"graph_events.json", WORK/"graph.hkx"); tool("binder-replace", FILES/beh, 7000500, WORK/"graph.hkx")
    for f, prefix in (("action/eventnameid.txt", "W_Event"), ("action/statenameid.txt", "Event")):
        data = (FILES/f).read_bytes().rstrip(b"\0"); got = re.findall(rb'(?m)^(\d+)\s*=\s*"([^"]*)"', data); num, seen, lines = max(int(i) for i, _ in got), {n for _, n in got}, []
        for i in [*want, *(i for i, _ in away)]:
            n = f"{prefix}{i}".encode(); assert n not in seen, n
            num += 1; lines.append(b'%-4d = "%s"\r\n' % (num, n))
        data = re.sub(rb"(?m)^Num(\s*)= \d+", lambda m: b"Num"+m[1]+b"= %d" % num, data, count=1).rstrip(b"\r\n")+b"\r\n"+b"".join(lines); (FILES/f).write_bytes(data+b"\0"*(-len(data) % 16))
    tool("binder-get", FILES/ani, 5000000, WORK/"check.tae"); tool("binder-get", FILES/beh, 7000500, WORK/"check.hkx")
    assert (WORK/"check.tae").read_bytes() == (WORK/"a00_out.tae").read_bytes() and (WORK/"check.hkx").read_bytes() == (WORK/"graph.hkx").read_bytes()
    shutil.rmtree(FILES/"parts", ignore_errors=True); n = 0
    for w in ids["weapons"].values():
        for s in ("", "_l"):
            name = f"wp_a_{w['model']}{s}.partsbnd.dcx"; p = OWN/"parts"/name; put("parts/"+name, p); n += 1
    shutil.rmtree(FILES/"audio", ignore_errors=True); fx = read(SHADOW/"data/nightwatch_fx.json"); sounds = sorted(set(re.findall(r'"([^"]*nightwatch/[^"]*\.wav)"', json.dumps(fx)))); snd = ROOT/"assets/nightwatch/audio"
    for s in sounds: put(s, snd/Path(s).name)
    print(f"{len(want)} motions (event donors, all from the game: {dict(donors)}), {n} gun files, {len(sounds)} sounds")


def step_menu():
    """small menu pictures of guns and strikes, in the game's DLC icon sheet (7 MB; the main sheets would be 120 MB and the big pictures 600 MB)"""
    from PIL import Image
    import weapon_mhw
    from weapons_common import binder, leaf
    ids = read(SHADOW/"data/nightwatch_ids.json"); pics = {w["icon"]: k for k, w in ids["weapons"].items()} | {v: k for k, v in ids["goods_icons"].items()}; icons = sorted(pics)
    strip = Image.new("RGBA", (160*len(icons), 160))
    for k, i in enumerate(icons):
        p = next(q for q in (ROOT/f"assets/nightwatch/{d}/{pics[i]}.png" for d in ("icons_v2", "icons")) if q.exists()); strip.paste(Image.open(p).convert("RGBA").resize((160, 160), Image.LANCZOS), (160*k, 0))
    w = WORK/"menu"; w.mkdir(parents=True, exist_ok=True); weapon_mhw.bc7_dds(strip, w/"strip.dds", mips=False); name = "SB_ItemIcon_POOPREIGN"
    tool("tpf-from-dds", w/"strip.dds", name+"_source", w/"source.tpf.dcx"); spec = w/"spec.json"
    write(spec, [dict(name=f"MENU_ItemIcon_{i:05d}", x=160*k, y=0, w=160, h=160) for k, i in enumerate(icons)])
    for q in ("h", "l"):
        lyt, tpf, layout = put(f"menu/21_common_dlc01_{q}.sblytbnd.dcx"), put(f"menu/21_common_dlc01_{q}.tpf.dcx"), w/f"{q}.layout"
        old = {leaf(e.name): bytes(e.data) for e in binder(lyt).entries}; like = re.search(r'imagePath="([^"]*[\\/])[^\\/"]+"', next(iter(old.values())).decode("utf8"))[1]
        tool("icon-atlas", w/"source.tpf.dcx", name+"_source", spec, tpf, w/f"{q}.tpf.dcx", name, layout)
        t = re.sub(r'imagePath="[^"]*[\\/]', lambda _: f'imagePath="{like}', layout.read_text(encoding="utf-8")); layout.write_text(t, encoding="utf-8")
        tool("binder-set", lyt, max(e.entry_id for e in binder(lyt).entries)+1, name+".layout", layout); shutil.copyfile(w/f"{q}.tpf.dcx", tpf)
        new = {leaf(e.name): bytes(e.data) for e in binder(lyt).entries}; text = b"".join(new.values())
        if any(new.get(n) != d for n, d in old.items()) or any(text.count(b"MENU_ItemIcon_%05d.png" % i) != 1 for i in icons): raise SystemExit(f"menu {q}: read back differs")
        print(f"menu {q}: {len(icons)} icons beside {len(old)} sheets of the game, {tpf.stat().st_size>>20} MB")


def step_rows():
    for x in STREAMS: shutil.rmtree(SHADOW/"extracted/streams"/x, ignore_errors=True)       # the streams look at each other's rows: never at those of an older run
    R, _, loop_stream, items_stage, make_native, stage_rows = modules()
    lines = probe(); maps = {k: [x.split() for x in lines if x[0] == k] for k in "TEF"}
    # which lots belong only to chests / only to strong enemies: from the game's own maps (tools/nightwatch/data/loot_sources.py)
    t = stage_rows.Tables(); chest, loose, count = collections.Counter(), set(), collections.Counter()
    for _, _, i, c, n in maps["T"]:
        if c == "1": chest[int(i)] += int(n)
        else: loose.add(int(i))
    for _, _, i, _, n in maps["E"]: count[int(i)] += int(n)
    src = dict(chest={str(i): n for i, n in sorted(chest.items()) if i not in loose}); npc = {i: t.row("NpcParam", i) for i in t["NpcParam"].by_id}
    for key in ("itemLotId_enemy", "itemLotId_map"):
        strong, other = collections.Counter(), set()
        for i, r in npc.items():
            if r[key] > 0: (strong.update({r[key]: count[i]}) if r["teamType"] in (7, 33) else other.add(r[key]))
        src["strong_"+key[10:]] = {str(i): n for i, n in sorted(strong.items()) if i not in other}
    stage_rows.SOURCES = src
    # strikes: the effects are the game's; a donor bullet that the untouched game lacks is replaced by the flash of another strike, same effect number
    have = t["Bullet"].by_id; E = make_native.E; swapped = []
    for n, x in list(E.items()):
        if x[1] and x[1] not in have:
            like = next((v[1] for k, v in E.items() if k != n and v[1] in have and k.split("_")[0] == n.split("_")[0]), None); swapped.append((n, x[1], like)); E[n] = (x[0], like, *x[2:])
    ids, calls = read(SHADOW/"data/nightwatch_ids.json"), read(SHADOW/"data/nightwatch_callins.json"); rows, plan = make_native.build(ids, calls["callins"])
    make_native.BANK = BASE/"effects"
    skip = {n for n, _, _ in swapped}; bad = [b for b in make_native.check(rows) if not (b[0] in skip and b[2] == "not the effect of")]
    if bad: raise SystemExit("strikes: "+str(bad[:10]))
    fx = read(SHADOW/"data/nightwatch_fx.json"); fx["native"] = dict(effects={n: dict(id=v[0], bullet=v[1], radius=v[3], sound=v[4]) for n, v in E.items()}, strikes=plan); fx.pop("comment", None); write(SHADOW/"data/nightwatch_fx.json", fx)
    doc, names, lots, rate = stage_rows.build(t)
    for r in doc["rows"]:
        if r["param"] == "ItemTableParam" and r["copy_from"] == 450000000: r["copy_from"] = LEAF     # that donor is not in the untouched game
    doc["rows"] += rows; bad, n = stage_rows.check(t, doc, names)
    bad = [b for b in bad if not (b[0] == "loot never reaches" and all(k == 6 for k, _ in b[1]))]      # the guns get their loot tables from loot_imports.py below
    if bad: raise SystemExit("guns: "+str(bad[:10]))
    out = SHADOW/"extracted/streams/guns"; write(out/"rows.json", doc, indent=0); write(out/"names.json", names)
    print("guns and strikes:", dict(n), "| donors swapped:", swapped, "| lots", lots, rate)
    # items: chest flags from the game's own maps
    items_stage.chest_flags = lambda: sorted({int(x[2]) for x in maps["F"]}); items_stage.OUT.mkdir(parents=True, exist_ok=True); items_stage.stage()
    # endless loop. The game's table has no row names: Shifting Earth number 4 is the Great Hollow
    init = loop_stream.Table.__init__
    def named(self, name, data, version):
        init(self, name, data, version)
        if name == "MapPatternSet":
            for r in self.raw.rows: r[3] = ("The Great Hollow" if r[0] >= 1000 and r[0] % 10 == 4 else "").encode("utf-16le")
    loop_stream.Table.__init__ = named; loop_stream.main(); loop_stream.Table.__init__ = init


def pairs(t):
    """The game itself puts one boss under two names on both nights of some Limveld layouts. The loop shuffles all layouts and must never do that:
    such a layout trades its second night with one that has neither."""
    import runs_great_hollow as hollow
    apart = {tuple(p) for p in read(ROOT/"tools/public/loop_rare.json")["nights"]["apart_native"]}; gh = hollow.patterns(t); names = ("bossId1", "extraBossId1", "bossId2", "extraBossId2")
    rows = {i: {k: r[k] for k in names} for i, r in sorted(t.table("LotResultPlayAreaParam").items()) if r["patternId"] not in gh}; old = {i: r["bossId2"] for i, r in rows.items()}
    ok = lambda r: not any(a in (r["bossId1"], r["extraBossId1"]) and b in (r["bossId2"], r["extraBossId2"]) for a, b in apart) and len({x for x in r.values() if x > 0}) == sum(x > 0 for x in r.values())
    for i, r in rows.items():
        if any(a in (r["bossId1"], r["extraBossId1"]) and b in (r["bossId2"], r["extraBossId2"]) for a, b in apart):
            j = next((j for j, q in rows.items() if j != i and ok({**r, "bossId2": q["bossId2"]}) and ok({**q, "bossId2": r["bossId2"]})), None)
            if j is None: raise SystemExit(f"layout {i}: no layout to trade with")
            r["bossId2"], rows[j]["bossId2"] = rows[j]["bossId2"], r["bossId2"]
    edit = [dict(param="LotResultPlayAreaParam", id=i, set=dict(bossId2=r["bossId2"])) for i, r in rows.items() if r["bossId2"] != old[i]]
    write(SHADOW/"extracted/streams/pairs/rows.json", dict(rows=[], edit=edit, drop=[])); print("layouts that traded their second night:", len(edit))


def step_regulation():
    (FILES/"regulation.bin").unlink(missing_ok=True)            # a failed run must not leave an older table to be packed
    step_rows()
    R, loot_imports, *_ = modules()
    import loot_check
    pairs(loot_check.Tables(R.GAME))
    d, version = R.tables(R.GAME); D = {k: R.Raw(x) for k, x in d.items()}; before = {k: {i: r[2] for i, r in t.by_id.items()} for k, t in D.items()}; cache = {}; log = {}
    schema = lambda n: cache.setdefault(n, None) or cache.__setitem__(n, R.schema_for(ROOT, "NR", n, version)) or cache[n]
    for s in STREAMS:
        j = read(SHADOW/f"extracted/streams/{s}/rows.json"); c = collections.Counter()
        for r in j.get("rows", []):
            t = D[r["param"]]; src = t.by_id[r["copy_from"]]
            if r["id"] in t.by_id: raise SystemExit(f"{s}: {r['param']} {r['id']} is taken")
            new = [r["id"], src[1], schema(r["param"]).encode(r["set"], src[2]), b""]; t.rows.append(new); t.by_id[r["id"]] = new; c["new"] += 1
        for r in j.get("edit", []):
            if "prepend" in r:
                import loot_merge
                c["loot"] += loot_merge.prepend(D, schema, r); continue
            t = D[r["param"]].by_id[r["id"]]; t[2] = schema(r["param"]).encode(r["set"], t[2]); c["edited"] += 1
        log[s] = dict(c)
    table = D["ItemTableParam"]; assert 450000000 not in table.by_id
    class Leaf(dict):                       # loot_imports copies row 450000000, which only exists in another build
        def __getitem__(self, k): return dict.__getitem__(self, LEAF if k == 450000000 else k)
    table.by_id = Leaf(table.by_id); log["loot"] = loot_imports.apply(D, schema); table.by_id = dict(table.by_id)
    # every gun can be found: from the general weapon tables down to its own row
    T = collections.defaultdict(list)
    for r in D["ItemTableParam"].rows: T[r[0]].append(schema("ItemTableParam").decode(r[2]))
    ids = read(SHADOW/"data/nightwatch_ids.json"); lost = {w["custom"] for w in ids["weapons"].values()}-{f["itemId"] for g, rs in T.items() if g//100 == loot_imports.json.loads(loot_imports.CFG.read_text())["tables"]//100 for f in rs if f["itemCategory"] == 6}
    if lost: raise SystemExit(f"guns without loot: {lost}")
    work = WORK/"tables"; shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True); changed = {}
    for name, t in D.items():
        rows = {i: r[2] for i, r in t.by_id.items()}
        if rows == before[name] and len(t.rows) == len(R.Raw(d[name]).rows): continue
        (work/f"{name}.param").write_bytes(t.pack()); changed[name] = dict(new=len(set(rows)-set(before[name])), edited=sum(before[name][i] != rows[i] for i in before[name]))
        gone = set(before[name])-set(rows)
        if gone: raise SystemExit(f"{name}: rows of the game are gone: {sorted(gone)[:5]}")
    (FILES).mkdir(parents=True, exist_ok=True); tool("regulation-replace-params", R.GAME/"regulation.bin", work, FILES/"regulation.bin")
    back, _ = R.tables(FILES)
    for name, t in D.items():
        if {i: r[2] for i, r in R.Raw(back[name]).by_id.items()} != {i: r[2] for i, r in t.by_id.items()}: raise SystemExit(f"{name}: read back differs")
    write(WORK/"regulation_report.json", dict(version=version, tables=changed, streams=log)); print("regulation:", json.dumps(changed)); print("streams:", log)


def step_looptables():
    """what gets more frequent with every loop: strong night bosses of the game, better loot, strikes at merchants (tools/streams/loop_tables.py on our finished table)"""
    R, loot_imports, *_ = modules()
    import loop_tables as T, loot_check
    empty = WORK/"hk_empty.json"; write(empty, dict(hosts=[])); T.HK = empty; load = T.read       # no fights of other games: empty lists
    T.read = lambda p: dict(night=[]) if Path(p).name == "hk_arenas.json" else load(p); T.ROOT = SHADOW
    cfg = load(ROOT/"tools/public/loop_rare.json"); t = loot_check.Tables(FILES)
    night, _, _, _ = T.nights(t, cfg["nights"], []); site = dict(upgrade=cfg["sites"]["upgrade"], list=[]); swaps, stock = T.shops(t, cfg["shops"])
    data = SHADOW/"extracted/streams/loop/root/data/poopreign"; p = read(data/"params.json"); p["params"].update(T.params(t))
    doc = dict(nights=night, sites=site, loot=T.loot(t, cfg["loot"]), shops=swaps, coop=T.coop(t, night, site), codex=T.groups(t, [], night, site))
    native = loot_check.Tables(R.GAME); maps = {r[f"bossId{n}"] for r in native.table("LotResultPlayAreaParam").values() for n in (1, 2)}
    used = {m for l in night["layouts"] for m in l[1:3]}; assert used <= maps, f"night maps the game does not have: {used-maps}"
    write(data/"loop_tables.json", doc, indent=None); write(data/"params.json", p); top = max(r[2] for x in doc["loot"]["weights"].values() for r in x); assert top < 30000
    print(f"loop tables: {len(night['layouts'])} layouts, rare night bosses {night['rare']}, loot rows {({k: len(v) for k, v in doc['loot']['weights'].items()})}, shop swaps {len(swaps)}")


def step_text():
    """English names and descriptions of guns and strikes"""
    from chr_shared import texts
    rel = "msg/engus/item_dlc01.msgbnd.dcx"; names = read(SHADOW/"extracted/streams/guns/names.json"); spec = WORK/"msg.json"; write(spec, names); base = WORK/"base.msgbnd.dcx"; shutil.copyfile(vanilla(rel), base)
    old = texts(base); taken = [(f, i) for f, x in names.items() for i in x if (old[f].get(int(i)) or "").strip()]
    if taken: raise SystemExit(f"texts of the game would be replaced: {taken[:5]}")
    (FILES/rel).parent.mkdir(parents=True, exist_ok=True); tool("msg-set", base, FILES/rel, spec); new = texts(FILES/rel)
    for f in old:
        if new[f] != {**old[f], **{int(i): t for i, t in names.get(f, {}).items()}}: raise SystemExit(f"text table {f}: read back differs")
    print("texts:", {k: len(v) for k, v in names.items()})


def step_finales():
    import finales
    write(PUB/"finales.json", (r := finales.build(SHADOW, FILES, ROOT))[0]); write(PUB/"enemies.json", r[1])


LAUNCHER = r"""@echo off
rem POOPREIGN: starts Nightreign offline, without Easy Anti-Cheat, with its own save file (POOPREIGN.sl2).
setlocal
title POOPREIGN
set "ROOT=%~dp0"
if not exist "%ROOT%mod\regulation.bin" (echo Unpack the whole zip first, then start this file from the unpacked folder. & pause & exit /b 1)
"%SystemRoot%\System32\tasklist.exe" | "%SystemRoot%\System32\find.exe" /i "nightreign.exe" >nul && (echo Nightreign is already running. Close it first. & pause & exit /b 1)
set "ME3=%ROOT%me3\bin\me3.exe"
if not exist "%ME3%" set "ME3=%LOCALAPPDATA%\Programs\garyttierney\me3\bin\me3.exe"
if not exist "%ME3%" for %%I in (me3.exe) do set "ME3=%%~$PATH:I"
if not exist "%ME3%" goto nome3
rem me3 before 0.13 crashes Nightreign when the save file does not exist yet
set "VER="
for /f "tokens=2" %%V in ('""%ME3%" --version"') do set "VER=%%V"
for /f "tokens=1,2 delims=." %%A in ("%VER%") do if %%A==0 if %%B LSS 13 goto oldme3
"%SystemRoot%\System32\findstr.exe" /b /c:"start_online = false" "%ROOT%profiles\poopreign.me3" >nul || (echo NOT STARTED: profiles\poopreign.me3 is missing or was changed. This mod is offline only. & pause & exit /b 1)
"%ME3%" --profile-dir "%ROOT%profiles" launch -g nightreign -p "%ROOT%profiles\poopreign.me3"
if errorlevel 1 pause
exit /b
:oldme3
echo Your Mod Engine 3 is version %VER%. That is too old: Nightreign crashes with it. POOPREIGN needs 0.13.0 or newer.
echo Get the new version from https://github.com/garyttierney/me3/releases, or unpack its
echo portable version into the folder "me3" next to this file, then start this file again.
pause
exit /b 1
:nome3
echo Mod Engine 3 (me3) was not found.
echo Install it from https://github.com/garyttierney/me3/releases and start this file again,
echo or unpack its portable version into the folder "me3" next to this file.
pause
exit /b 1
"""
PROFILE = """# POOPREIGN. Offline only, own save file: your normal save is not touched. Do not set start_online to true.
profileVersion = "v1"
savefile = "POOPREIGN.sl2"
start_online = false
disable_arxan = true

[[supports]]
game = "nightreign"

[[natives]]
path = '..\\bin\\NightreignBossLab.dll'

[[packages]]
id = "poopreign"
path = '..\\mod'
"""


def etdi(png, dst, px=None):
    from PIL import Image
    im = Image.open(png).convert("RGBA")
    if px: im.thumbnail((px, px), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True); dst.write_bytes(b"ETDI"+struct.pack("<II", *im.size)+im.tobytes())


def step_pack():
    if "nightreign.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower() and (DST/"logs/bosslab.log").exists(): raise SystemExit("the game runs: not touching the package")
    dll = Path(os.environ.get("POOPREIGN_DLL", ROOT/"build_hk/RelWithDebInfo/NightreignBossLab.dll"))
    if not dll.exists(): raise SystemExit(f"no DLL yet: {dll} (lane 4 builds it)")
    if DST.exists():
        if not (DST/"ORIGIN.json").exists() and any(DST.iterdir()): raise SystemExit(f"{DST} is not a package of ours")
        shutil.rmtree(DST)
    origin = {}
    def add(rel, src, kind, why):
        p = DST/rel; p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_text(src, encoding="utf8", newline="\n") if isinstance(src, str) else shutil.copyfile(src, p)); origin[rel] = dict(origin=kind, why=why)
    def data(rel, j, why): add(rel, json.dumps(j, indent=1, ensure_ascii=False)+"\n", "own", why)
    edited = {"regulation.bin": "the game's tables + our rows (guns, strikes, items, loop)", "chr/c0000.anibnd.dcx": "events of our gun motions", "chr/c0000.behbnd.dcx": "our gun motions can be started",
              "chr/c0000_a00_hi.anibnd.dcx": "our gun motions", "action/eventnameid.txt": "names of our motions", "action/statenameid.txt": "names of our motions", "msg/engus/item_dlc01.msgbnd.dcx": "names of guns and strikes",
              **{f"menu/21_common_dlc01_{q}.{x}.dcx": "menu pictures of guns and strikes" for q in "hl" for x in ("tpf", "sblytbnd")}}
    for p in sorted(FILES.rglob("*")):
        if not p.is_file(): continue
        rel = p.relative_to(FILES).as_posix()
        if rel in edited: add("mod/"+rel, p, "edited Nightreign", edited[rel])
        elif rel.startswith("parts/wp_a_"): add("mod/"+rel, p, "generated", "gun model: tools/nightwatch/models (skeleton of a Nightreign weapon part)")
        elif rel.startswith("audio/nightwatch/"): add("mod/"+rel, p, "generated", "tools/nightwatch/audio, strikes/synth_strikes.py")
        else: raise SystemExit(f"no reason to pack {rel}")
    missing = [r for r in edited if "mod/"+r not in origin]
    if missing: raise SystemExit(f"missing: {missing}")
    atlas = PUB/"items.etdi"; import item_art; item_art.OUT = atlas; item_art.ART = OWN/"items"; item_art.main(); add("mod/menu/bosslab/items.etdi", atlas, "generated", "item pictures (AI-made)")
    add("bin/NightreignBossLab.dll", dll, "own", "src/"); s = SHADOW/"data"
    for f in ("nightwatch_ids.json", "nightwatch_callins.json", "nightwatch_fx.json", "nightwatch_points.json"): data("data/"+f, scrub(read(s/f)), "guns and strikes")
    for p in sorted((s/"weapons").glob("[na][wr]_*.json")): data("data/weapons/"+p.name, scrub(read(p)), "a gun's numbers")
    data("data/nightwatch_release.json", dict(switch_away=RELEASE), "clips of the game for putting a gun away")
    for p in sorted((ROOT/"data/nightwatch").glob("*.etdi")): add("data/nightwatch/"+p.name, p, "generated", "tools/nightwatch/fx/make_textures.py")
    for f in ("roguelike.json", "params.json", "loop_tables.json"): data("data/poopreign/"+f, scrub(read(SHADOW/"extracted/streams/loop/root/data/poopreign"/f)), "endless loop")
    for f in ("items.json", "items_sources.json"): data("data/poopreign/"+f, read(SHADOW/"extracted/streams/items/root/data/poopreign"/f), "passive items")
    data("data/poopreign/config.json", dict(enabled=False, native_tracking=True, leveling=dict(attribute_cap=127)), "settings")
    roles = read(ROOT/"data/poopreign/npc_roles.json"); data("data/poopreign/npc_roles.json", {k: {i: k for i in roles[k]} for k in ("field_boss", "night_boss", "nightlord", "roundtable", "poi_enemy")}, "row numbers of the game's bosses")
    data("data/poopreign/finales.json", read(PUB/"finales.json"), "jumbled fights"); data("data/enemies.json", read(PUB/"enemies.json"), "the game's own enemies used in them"); data("data/layout.json", scrub(read(ROOT/"data/layout.json")), "settings")
    data("data/nightwatch_bodies.json", bodies(), "sizes of the game's own enemies")
    # codex menu: only what is in here
    book = read(ROOT/"data/codex/entries.json"); keep = ("nightreign", "nightwatch", "strikes"); used = {e["id"] for e in read(PUB/"enemies.json")["entries"]}
    rename = {k: n[1] for k, n in NAMES.items()}; enemies = [e for e in book["enemies"] if e["group"] == "nightreign" and e["id"].startswith("nr.")]
    for e in enemies: e["spawn"] = None; e.pop("also", None)
    weapons = [{**w, "name": rename.get(w["id"], w["name"])} for w in book["weapons"] if w["group"] in keep and not w["id"].startswith("ci_")]
    data("data/codex/entries.json", dict(schema=book["schema"], groups=[g for g in book["groups"] if g["key"] in keep], enemies=enemies, weapons=weapons), "codex menu")
    for w in weapons:
        pic = next((q for q in (ROOT/f"assets/nightwatch/{d}/{w['id']}.png" for d in ("icons_v2", "icons")) if q.exists()), None)
        if pic is None: raise SystemExit(f"codex: no picture of {w['id']}")
        t = PUB/"pics"/(w["id"]+".etdi"); etdi(pic, t, 512); add(f"data/codex/pics/weapons/{w['id']}.etdi", t, "generated", "tools/nightwatch/models/make_icons.py")
    add("data/codex/title_poop.etdi", ROOT/"data/codex/title_poop.etdi", "generated", "tools/codex/title_poop.py")
    add("profiles/poopreign.me3", PROFILE, "own", "me3 profile"); add("Play POOPREIGN.bat", LAUNCHER.replace("\n", "\r\n"), "own", "launcher")
    (DST/"Play POOPREIGN.bat").write_bytes(LAUNCHER.replace("\n", "\r\n").encode("ascii"))
    for f in ("README.txt", "LICENSE.txt", "CREDITS.txt", "ADD YOUR OWN GAMES.txt"): add(f, (ROOT/"tools/public/text"/f).read_text(encoding="utf8").replace("{VERSION}", VERSION), "own", "text")
    for p in sorted((ROOT/"tools/public/text/licenses").glob("*.txt")): add("licenses/"+p.name, p, "licence", "licence of a library inside the DLL")
    for rel, o in origin.items(): b = (DST/rel).read_bytes(); o["bytes"] = len(b); o["sha256"] = hashlib.sha256(b).hexdigest()
    write(DST/"ORIGIN.json", dict(comment="Where every file of this download comes from. 'edited Nightreign' = the game's own file with our additions.", version=VERSION, files=dict(sorted(origin.items()))))
    print("package:", len(origin)+1, "files,", sum(o["bytes"] for o in origin.values())>>20, "MB", dict(collections.Counter(o["origin"] for o in origin.values())))


NOTES = ("comment", "help", "source", "notes", "use")
def prose(k, v):
    """a note for developers: a field with one of these names that holds a sentence. Numbers, objects, lists and single words are data and stay."""
    return (k in NOTES or k.endswith(("_help", "_comment")) or k.startswith("_")) and isinstance(v, str) and (k in ("comment", "_comment") or " " in v.strip())


def scrub(j):
    """notes for developers do not belong in the download"""
    if isinstance(j, dict): return {k: scrub(v) for k, v in j.items() if not prose(k, v)}
    return [scrub(x) for x in j] if isinstance(j, list) else j


def bodies():
    """height and radius of every enemy row of the untouched game (as tools/nightwatch/data/make_bodies.py)"""
    import regulation as R
    data, version = R.tables(R.GAME); codec = R.schema_for(ROOT, "NR", "NpcParam", version); out = {}
    for i, _, blob, _ in R.Raw(data["NpcParam"]).rows:
        r = codec.decode(blob); h, w = float(r["hitHeight"]), float(r["hitRadius"])
        if h > 0 and w > 0: out[str(i)] = [round(h, 2), round(w, 2)]
    return out


def step_zip():
    z = DST.with_name(DST.name+".zip"); z.unlink(missing_ok=True); files = sorted(p for p in DST.rglob("*") if p.is_file() and p.relative_to(DST).parts[0] not in ("logs", "state", "feedback"))
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as f:
        for p in files: f.write(p, "POOPREIGN/"+p.relative_to(DST).as_posix())
    with zipfile.ZipFile(z) as f: assert f.testzip() is None and len(f.namelist()) == len(files)
    print(z, len(files), "files,", round(z.stat().st_size/2**20, 1), "MB")


STEPS = dict(base=step_base, stage=step_stage, guns=step_guns, menu=step_menu, regulation=step_regulation, looptables=step_looptables, text=step_text, finales=step_finales, pack=step_pack, zip=step_zip, own=step_own)
if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a in STEPS]; bad = [a for a in sys.argv[1:] if a not in STEPS]
    if bad: raise SystemExit(f"unknown step: {bad}\n{__doc__}")
    for d in (PUB, FILES, WORK): d.mkdir(parents=True, exist_ok=True)
    for s in args or [x for x in STEPS if x != "own"]: print("==", s, flush=True); STEPS[s]()
