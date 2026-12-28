"""Does the public package hold anything of another game?

    tools/.venv/Scripts/python.exe tools/public/no_foreign_assets.py [package folder] [--selftest]

A file passes only if ORIGIN.json names it, its hash fits, its path is on the allow-list below, and its contents pass:
 edited Nightreign   every part of a binder is the untouched game's or one of ours; regulation rows are the game's or stand in our streams
 generated / own     not the same bytes as any imported file in mod/ or extracted/ (looked up by size, then hash)
 data                enemies use models and rows of the untouched game; no origin "import"; no names of other games
Exit code 1 on any finding. Notes (strings inside the program) are printed but do not fail."""
import collections, hashlib, json, os, re, shutil, sys, tempfile, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/public"), str(ROOT/"tools/streams"), str(ROOT/"tools/weapons"), str(ROOT/"tools/eldenring"), str(ROOT/"tools")]
import build_public as B  # noqa: E402
import regulation as R  # noqa: E402
from chr_common import open_binder, leaf  # noqa: E402
from chr_shared import texts  # noqa: E402

ALLOW = [(r"mod/(regulation\.bin|chr/c0000(_a00_hi)?\.anibnd\.dcx|chr/c0000\.behbnd\.dcx|action/(event|state)nameid\.txt|msg/engus/item_dlc01\.msgbnd\.dcx|menu/21_common_dlc01_[hl]\.(tpf|sblytbnd)\.dcx)", "edited Nightreign"),
         (r"mod/parts/wp_a_9(16[1-4]|23\d|240)(_l)?\.partsbnd\.dcx", "generated"), (r"mod/audio/nightwatch/[a-z0-9_]+\.wav", "generated"), (r"mod/menu/bosslab/items\.etdi", "generated"),
         (r"data/nightwatch/(glow|puff|ring|streak)\.etdi", "generated"), (r"data/codex/(title_poop|pics/weapons/(nw|ar|st)_[a-z]+)\.etdi", "generated"),
         (r"bin/NightreignBossLab\.dll", "own"), (r"data/(enemies|layout|nightwatch_(ids|callins|fx|points|bodies|release)|codex/entries|weapons/(nw|ar)_[a-z]+)\.json", "own"),
         (r"data/poopreign/(config|finales|items|items_sources|npc_roles|params|roguelike|loop_tables)\.json", "own"), (r"profiles/poopreign\.me3|Play POOPREIGN\.bat|(README|LICENSE|CREDITS|ADD YOUR OWN GAMES)\.txt", "own"),
         (r"licenses/[a-z-]+\.txt", "licence")]
# names that only other games use (Elden Ring's own bosses are part of Nightreign and are checked by row and model instead)
WORDS = ("rathalos|nergigante|barioth|jyuratodus|monster hunter|hollow knight|silksong|hornet|pure vessel|terraria|cthulhu|minecraft|creeper|enderman|iron golem|valheim|greydwarf|helldiver|bile titan|automaton|"
         "risk of rain|lemurian|beetle queen|stone titan|granny|tung tung|sahur|sekiro|guardian ape|bloodborne|pontiff|sulyvahn|the pursuer|ornstein|smough|artorias|manus|lords of the fallen|destiny|last word|kingsfall|"
         "call of duty|colt|glock|kalashnikov|remington|winchester|beretta|heckler|browning|base")
WORD = re.compile(rf"\b({WORDS})s?\b", re.I)
sha = lambda b: hashlib.sha256(b).hexdigest()


def foreign_sizes(want):
    """size -> files that came from imports, only for the sizes in want. Our own work folders are left out."""
    own = {"nightwatch", "items", "public", "tooling", "codex", "build", "nightreign", "nr", "native_encounters"}; out = collections.defaultdict(list); n = 0
    todo = [str(ROOT/"mod"), *(str(p) for p in (ROOT/"extracted").iterdir() if p.is_dir() and p.name not in own)]
    while todo:
        top = todo.pop()
        if top.replace("\\", "/").endswith(("audio/nightwatch", "menu/bosslab")): continue       # installed copies of our own sounds and item pictures
        try: entries = list(os.scandir(top))
        except OSError: continue
        for e in entries:
            if e.is_dir(follow_symlinks=False): todo.append(e.path)
            else:
                n += 1; size = e.stat(follow_symlinks=False).st_size          # Windows has it from the folder: no extra call per file
                if size in want: out[size].append(e.path)
                elif e.name.endswith(".wav") and 2000 < size < 300000 and not out.get(-1): out[-1].append(e.path)      # one example for the self-test
    return out, n


def lost(src, got, at=""):
    """values of the source JSON that the shipped one does not have; only sentences (developer notes) may be missing"""
    if isinstance(src, dict):
        if not isinstance(got, dict): return [at]
        out = [f"{at}/{k}" for k in got if k not in src]
        for k, v in src.items():
            if k in got: out += lost(v, got[k], f"{at}/{k}")
            elif not (isinstance(v, str) and (k in ("comment", "_comment") or " " in v.strip())): out.append(f"{at}/{k}")
        return out
    if isinstance(src, list): return [at] if not isinstance(got, list) or len(src) != len(got) else [x for i, (a, b) in enumerate(zip(src, got)) for x in lost(a, b, f"{at}[{i}]")]
    return [] if type(src) is type(got) and src == got else [at]


def sources(pkg):
    """shipped JSON -> the file it was made from (derived lists such as codex, enemies, finales, npc_roles have their own checks)"""
    d = B.SHADOW/"data"; e = B.SHADOW/"extracted/streams"; out = {f"data/{f}.json": d/f"{f}.json" for f in ("nightwatch_ids", "nightwatch_callins", "nightwatch_fx", "nightwatch_points")}
    out |= {f"data/weapons/{p.name}": d/"weapons"/p.name for g in ("nw_*.json", "ar_*.json") for p in (d/"weapons").glob(g)}
    out |= {f"data/poopreign/{f}.json": e/"loop/root/data/poopreign"/f"{f}.json" for f in ("roguelike", "params", "loop_tables")}
    out |= {f"data/poopreign/{f}.json": e/"items/root/data/poopreign"/f"{f}.json" for f in ("items", "items_sources")}; out["data/layout.json"] = ROOT/"data/layout.json"
    return out


def data_check(pkg, effects=None):
    """nothing but notes was dropped, and every shipped strike has its marker effect (what callins.cpp reads as effects.<strike>.use)"""
    bad = []
    for rel, src in sources(pkg).items():
        if not (pkg/rel).exists(): bad.append((rel, "missing")); continue
        if x := lost(B.read(src), B.read(pkg/rel)): bad.append((rel, f"{len(x)} values lost or changed: {x[:4]}"))
    ids = B.read(pkg/"data/nightwatch_ids.json"); strikes = [k for k in ids["goods"] if k not in ids.get("retired_goods", [])]
    if len(strikes) != 8: bad.append(("strikes", f"{len(strikes)} instead of 8"))
    if effects is None: effects = set(R.Raw(R.tables(pkg/"mod")[0]["SpEffectParam"]).by_id)
    for k in strikes:
        e = ids.get("effects", {}).get(k); use = e.get("use") if isinstance(e, dict) else e
        if not isinstance(use, int) or use <= 0: bad.append((k, "strike without a marker effect: it would do nothing"))
        elif use not in effects: bad.append((k, f"marker effect {use} is not in the shipped regulation"))
    return bad, len(strikes)


def check(pkg, sizes, quick=False):
    bad, notes = [], []; origin = B.read(pkg/"ORIGIN.json")["files"]; found = {p.relative_to(pkg).as_posix(): p for p in pkg.rglob("*") if p.is_file()}; found.pop("ORIGIN.json")
    for rel in sorted(set(found)-set(origin)): bad.append((rel, "not in ORIGIN.json"))
    for rel in sorted(set(origin)-set(found)): bad.append((rel, "missing"))
    foreign = {}
    for rel, p in found.items():
        kind = next((k for rx, k in ALLOW if re.fullmatch(rx, rel)), None); b = p.read_bytes(); h = sha(b)
        if kind is None: bad.append((rel, "path is not on the allow-list")); continue
        if rel in origin and (origin[rel]["origin"] != kind or origin[rel]["sha256"] != h): bad.append((rel, "origin or hash differs from ORIGIN.json"))
        if kind in ("generated", "own"):
            for q in sizes.get(len(b), []):
                if q not in foreign: foreign[q] = sha(Path(q).read_bytes())
                # mod/parts and mod/data hold installed copies of our own guns
                if foreign[q] == h and not re.search(r"wp_a_9(16[1-4]|23\d|240)", q): bad.append((rel, "same bytes as the imported "+q))
        if rel.endswith((".json", ".txt", ".me3", ".bat")) and kind != "licence":
            text = b.decode("utf-8", "replace")
            if rel.endswith("loop_tables.json"):       # the program compares two fixed lists of switch labels; they hold game names, nothing else may
                j = json.loads(text); labels = j["codex"].pop("enemies")+j["codex"].pop("weapons"); text = json.dumps(j)
                if len(labels) != 24 or max(map(len, labels)) > 12: bad.append((rel, "unknown switch labels"))
            hits = {m[0].lower() for m in WORD.finditer(text)}
            if hits: bad.append((rel, f"names of other games or makers: {sorted(hits)}"))
        if rel.endswith(".dll"): notes.append((rel, "names inside the program: "+", ".join(sorted({m[0].decode().lower() for m in re.finditer(WORDS.encode(), b, re.I)}))))
    if quick: return bad, notes
    more, n = data_check(pkg); bad += more; print(f"  data: {len(sources(pkg))} files compared with their sources, {n} strikes with marker effects in the regulation" if not more else "  data: see below")
    # binders of the game: every entry is the game's or ours
    ours = {"mod/chr/c0000.anibnd.dcx": ({"a00.tae"}, 0), "mod/chr/c0000.behbnd.dcx": (None, 1), "mod/chr/c0000_a00_hi.anibnd.dcx": (None, None), "mod/msg/engus/item_dlc01.msgbnd.dcx": (set(B.read(B.SHADOW/"extracted/streams/guns/names.json")), 0)}
    clips = {p.name.lower(): sha(p.read_bytes()) for p in (B.WORK/"motions/clips_a00_hi").glob("*.hkx")}
    for rel in [r for r in found if re.search(r"(anibnd|behbnd|msgbnd|sblytbnd)\.dcx$", r)]:
        old = {(e.entry_id, leaf(e.name)): sha(bytes(e.data)) for e in open_binder(B.vanilla(rel[4:])).entries}; new = {(e.entry_id, leaf(e.name)): sha(bytes(e.data)) for e in open_binder(found[rel]).entries}
        gone = set(old)-set(new); add = set(new)-set(old); diff = {k for k in set(old) & set(new) if old[k] != new[k]}
        if gone: bad.append((rel, f"entries of the game are gone: {sorted(gone)[:3]}"))
        if rel.endswith("a00_hi.anibnd.dcx"): add = {k for k in add if clips.get(k[1]) != new[k] and not k[1].startswith("a000_0")}; limit = 2
        elif "sblytbnd" in rel: add = {k for k in add if k[1] != "sb_itemicon_poopreign.layout"}; limit = 0
        else: limit = {"mod/chr/c0000.anibnd.dcx": 1, "mod/chr/c0000.behbnd.dcx": 1}.get(rel, 5)
        if add: bad.append((rel, f"entries that are not ours: {sorted(add)[:5]}"))
        if len(diff) > limit: bad.append((rel, f"{len(diff)} changed entries: {sorted(diff)[:5]}"))
        print(f"  {rel}: {len(old)} entries of the game, {len(new)-len(old)} added, {len(diff)} edited {sorted(k[1] for k in diff)[:5]}")
    rel = "mod/msg/engus/item_dlc01.msgbnd.dcx"; old, new = texts(B.vanilla(rel[4:])), texts(found[rel]); mine = [t for f in new for i, t in new[f].items() if t and old[f].get(i) != t]
    hits = {m[0] for t in mine for m in WORD.finditer(t)}
    if hits: bad.append((rel, f"names in our texts: {hits}"))
    # regulation: every row is the game's or comes from our streams
    d, _ = R.tables(pkg/"mod"); v, version = R.tables(R.GAME); want = collections.defaultdict(set); schema = {}
    for s in B.STREAMS:
        j = B.read(B.SHADOW/f"extracted/streams/{s}/rows.json")
        for r in j["rows"]+j["edit"]: want[r["param"]].add(r["id"])
    n = collections.Counter()
    for name in d:
        a, b = ({i: r[2] for i, r in R.Raw(x[name]).by_id.items()} for x in (v, d)) if d[name] != v[name] else ({}, {})
        for i, row in b.items():
            if i not in a: n["new"] += 1; ok = i in want[name] or name == "ItemTableParam"
            elif a[i] != row: n["edited"] += 1; ok = i in want[name] or name == "ItemTableParam"
            else: continue
            if not ok: bad.append((f"regulation {name} {i}", "not from our streams"))
        if set(a)-set(b): bad.append((f"regulation {name}", "rows of the game are gone"))
        if name == "NpcParam": npc = set(R.Raw(d[name]).by_id) & set(R.Raw(v[name]).by_id)
    print("  regulation:", dict(n), "rows; all others are the game's")
    roles = {int(i) for x in B.read(found["data/poopreign/npc_roles.json"]).values() for i in x}
    if roles-npc: bad.append(("data/poopreign/npc_roles.json", f"rows the game does not have: {sorted(roles-npc)[:5]}"))
    # enemies: the game's own
    B._has("x"); game = B._vfs; names = {e["id"] for e in B.read(found["data/enemies.json"])["entries"]}
    for e in B.read(found["data/enemies.json"])["entries"]:
        s = e["spawn"]
        if e.get("origin") != "existing" or s["npc_param"] not in npc or not game.has("NR", f"/chr/{s['model']}.chrbnd.dcx") or not re.fullmatch(r"c[2-7]\d{3}", s["model"]): bad.append((e["id"], "not an enemy of the game", s))
    for f in B.read(found["data/poopreign/finales.json"])["entries"]:
        for s in f["graph"]["segments"]:
            for a in s["actors"]:
                if a["id"] not in names: bad.append((f["id"], "unknown body "+a["id"]))
    waves = [p for r, p in found.items() if r.endswith(".wav")]; rate = collections.Counter(wave.open(str(p)).getparams()[:3] for p in waves); print("  sounds:", len(waves), dict(rate)); return bad, notes


def selftest(pkg, sizes):
    """five planted faults must be found"""
    tmp = Path(tempfile.mkdtemp(dir=B.WORK, prefix="selftest_")); t = tmp/"p"
    try:
        shutil.copytree(pkg, t, copy_function=os.link); alien = Path(sizes[-1][0]); sizes = {**sizes, alien.stat().st_size: [str(alien)]}
        o = B.read(t/"ORIGIN.json"); (t/"ORIGIN.json").unlink()
        def plant(rel, b, listed=True):
            p = t/rel; p.parent.mkdir(parents=True, exist_ok=True); p.unlink(missing_ok=True); p.write_bytes(b)
            if listed: o["files"][rel] = dict(origin=next((k for rx, k in ALLOW if re.fullmatch(rx, rel)), "own"), sha256=sha(b))
        plant("mod/audio/nightwatch/alien.wav", alien.read_bytes()); plant("mod/chr/c9812.chrbnd.dcx", b"x"); plant("extra.txt", b"x", False)
        plant("README.txt", b"Fight Rathalos"); (t/"data/layout.json").unlink(); B.write(t/"ORIGIN.json", o); bad, _ = check(t, sizes, quick=True); hit = {b[0] for b in bad}
        want = {"mod/audio/nightwatch/alien.wav", "mod/chr/c9812.chrbnd.dcx", "extra.txt", "README.txt", "data/layout.json"}
        print("selftest:", "ok, all 5 planted faults found" if hit == want else f"FAILED: {hit ^ want}"); good = hit == want
        rows = R.Raw(R.tables(pkg/"mod")[0]["SpEffectParam"]).by_id; absent = next(i for i in range(92660000, 92700000) if i not in rows)
        shutil.copyfile(pkg/"data/layout.json", t/"data/layout.json"); f = t/"data/nightwatch_ids.json"; j = B.read(f); del j["effects"]["st_titan"]["use"]; j["effects"]["st_talon"]["use"] = absent; f.unlink(); B.write(f, j)
        hit = {b[0] for b in data_check(t)[0]}; want = {"data/nightwatch_ids.json", "st_titan", "st_talon"}
        print("selftest data:", "ok, dropped marker, wrong marker and lost value found" if hit == want else f"FAILED: {hit ^ want}"); return good and hit == want
    finally: shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    pkg = Path(next((a for a in sys.argv[1:] if a[0] != "-"), B.DST)); sizes, n = foreign_sizes({p.stat().st_size for p in pkg.rglob("*") if p.is_file()}); print(f"{pkg}: compared with {n} imported files", flush=True)
    bad, notes = check(pkg, sizes)
    for n in notes: print("  note:", *n)
    for b in bad[:40]: print("  FAIL:", *b)
    ok = selftest(pkg, sizes) if "--selftest" in sys.argv else True
    print("no_foreign_assets:", "OK" if not bad else f"{len(bad)} findings"); sys.exit(bool(bad) or not ok)
