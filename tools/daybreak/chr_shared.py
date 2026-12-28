"""chr stream, part 3: files both mods replace. Daybreak's file + only what we added to the original game's file.

Daybreak's version wins whenever both ship the same entry; every case is counted in the report."""
import json, re, subprocess
from chr_common import *  # noqa: F401,F403
import fx_bank_ids
from binder_layout import aligned_bytes
from soulstruct.containers import BinderEntry
from soulstruct.containers.tpf import TPF
TOOL = ROOT/"tools/NrTool/bin/out/NrTool.exe"
FILES, WORK = OUT/"files", OUT/"work"
STREAMS = ROOT/"extracted/daybreak"
MSG, MAT = "msg/engus/item_dlc01.msgbnd.dcx", "material/allmaterial.matbinbnd.dcx"
FX, FX_BASE = "sfx/sfxbnd_commoneffects_dlc01.ffxbnd.dcx", "sfx/sfxbnd_commoneffects.ffxbnd.dcx"
DAMNATION = 91250000                                # Greatsword of Damnation: packaged only if stream weapons keeps it
SKIP_ATLAS = ("sb_itemicon_erw_0.layout",)          # dropped Elden Ring weapons; Daybreak has their icons in 21_common_dlc01
res = {}


def out(rel):
    p = FILES/rel; p.parent.mkdir(parents=True, exist_ok=True); return p


def fmg(b):
    groups, _ = struct.unpack_from("<ii", b, 0xC); off, = struct.unpack_from("<q", b, 0x18); r = {}
    for g in range(groups):
        idx, a, z, _ = struct.unpack_from("<iiii", b, 0x28+g*16)
        for k in range(z-a+1):
            o, = struct.unpack_from("<q", b, off+8*(idx+k))
            if not o: continue
            e = o
            while b[e:e+2] != b"\0\0": e += 2
            r[a+k] = b[o:e].decode("utf-16le", "surrogatepass")
    return r


def texts(p): return {e.name.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".fmg"): fmg(bytes(e.data)) for e in open_binder(p).entries}


def weapon_rows():
    f = STREAMS/"weapons/rows.json"
    return {r["id"] for r in json.loads(f.read_text(encoding="utf8"))["rows"] if r["param"] == "EquipParamWeapon"} if f.exists() else set()


def msg():
    v, o, d = texts(original(MSG)), texts(OURS/MSG), texts(DB/MSG)
    extra = json.loads((ROOT/"data/msg_extra/engus.json").read_text(encoding="utf8"))["sources"]
    er = {int(i) for i in extra["er_weapons"]["WeaponName"] if int(i) < 92000000}-{91020000}     # 91020000 = MHW Buster Sword
    keep_damnation = DAMNATION in weapon_rows()
    if keep_damnation: er.discard(DAMNATION)
    add, clash, skipped = {}, [], collections.Counter()
    for name, rows in o.items():
        for i, t in rows.items():
            if v[name].get(i) == t: continue
            if name.startswith("Weapon") and i in er: skipped["dropped ER weapon"] += 1; continue
            if name.startswith("Arts") and not (keep_damnation and i == 5220): skipped["ER skill text"] += 1; continue
            if i in d[name] and d[name][i] != t:
                if d[name][i].strip(): clash.append((name, i, d[name][i][:40], t[:40])); continue
            if d[name].get(i) != t: add.setdefault(name, {})[str(i)] = t
    want_names, taken = {}, {}                         # the encounters stream's names, both sets, read on every run
    for s in ("encounters/proof", "encounters", "hk", "weapons", "../nightwatch/data", "../block/data"):       # the final set wins where both use an id
        f = STREAMS/s/"names.json"
        if not f.exists(): continue
        doc = json.loads(f.read_text(encoding="utf8")); taken[s] = {k: len(x) for k, x in doc.items()}
        for name, rows in doc.items():
            for i, t in rows.items():
                old = want_names.get((name, i))
                if old is not None and old != t: clash.append((name, i, "proof set: "+old[:40], t[:40]))
                want_names[name, i] = t
    for (name, i), t in want_names.items():
        cur = d[name].get(int(i))
        if cur and cur.strip() and cur != t: clash.append((name, i, cur[:40], t[:40])); continue
        add.setdefault(name, {})[i] = t
    res["encounter names"] = taken
    WORK.mkdir(parents=True, exist_ok=True); base, spec = WORK/"db_item.msgbnd.dcx", WORK/"msg.json"
    base.write_bytes(fix_krak((DB/MSG).read_bytes())); spec.write_text(json.dumps(add, ensure_ascii=False), encoding="utf8")
    r = subprocess.run([str(TOOL), "msg-set", str(base), str(out(MSG)), str(spec)], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stdout+r.stderr)
    n = texts(FILES/MSG); bad = []
    if n.keys() != d.keys(): bad.append("msg: FMG list")
    for name, rows in d.items():
        want = {**rows, **{int(i): t for i, t in add.get(name, {}).items()}}
        if n[name] != want: bad.append(f"msg {name}: {len(set(n[name].items()) ^ set(want.items()))} differences")
    mhw = weapon_rows()
    for i in sorted(mhw):
        for name in ("WeaponName", "WeaponCaption"):
            if not n[name].get(i, "").strip(): bad.append(f"msg {name} {i}: missing")
    for (name, i), t in want_names.items():
        if n[name].get(int(i)) != t: bad.append(f"msg {name} {i}: {n[name].get(int(i))!r} instead of {t!r}")
    res["msg"] = dict(weapons_checked=len(mhw), added={k: len(x) for k, x in add.items()}, clashes=clash, skipped=dict(skipped), damnation=keep_damnation)
    return bad


def material():
    v, o, d = open_binder(original(MAT)), open_binder(OURS/MAT), open_binder(DB/MAT)
    pv, before = {e.path.lower(): bytes(e.data) for e in v.entries}, {e.path.lower(): (e.entry_id, bytes(e.data)) for e in d.entries}
    names, dropped = {leaf(e.path) for e in d.entries}, set(CONTENT["drop_models"])
    n, clash, skip = max(e.entry_id for e in d.entries)+1, [], 0
    add = {}; glow = {k: v for k, v in json.loads((ROOT/"data/daybreak/arena_glow.json").read_text(encoding="utf8")).items() if k != "_"}
    for e in o.entries:
        if e.path.lower() in pv: continue
        m = re.match(r"c\[(c\d{4})\]", leaf(e.path))
        if m and m[1] in dropped: skip += 1; continue
        if e.path.lower() in before or leaf(e.path) in names:
            clash.append(e.path); continue
        data = bytes(e.data); m = re.match(r"c\[hk_(c\d{4})\]", leaf(e.path))
        if m and m[1] in glow:   # emission colour of a Hollow Knight room (tools/NrTool/ArenaMaterial.cs)
            old = struct.pack("<5f", .3, .3, .3, 1, 1)
            if data.count(old) != 1: raise SystemExit(f"glow of {m[1]} not found")
            g = glow.pop(m[1]); data = data.replace(old, struct.pack("<5f", g, g, g, 1, 1))
        d.entries.append(BinderEntry(data, n, e.path, e.flags)); add[e.path.lower()] = (n, data); n += 1
    if glow: raise SystemExit(f"no material for {list(glow)}")
    changed = [e.path for e in o.entries if e.path.lower() in pv and pv[e.path.lower()] != bytes(e.data)]
    if changed: raise SystemExit(f"we changed original materials: {changed[:5]}")
    out(MAT).write_bytes(aligned_bytes(d))
    got = {e.path.lower(): (e.entry_id, bytes(e.data)) for e in open_binder(FILES/MAT).entries}
    bad = [] if got == {**before, **add} else ["material: re-read differs"]
    if clash: bad.append(f"material clashes {clash}")
    # materials of dropped models must not be named by a kept model
    used = set()
    kept = {e["model"] for e in CONTENT["keep"]}
    for m in sorted(k for k in kept if k[1:3] in ("87", "88", "89")):
        for e in open_binder(OURS/f"chr/{m}.chrbnd.dcx").entries:
            if e.name.endswith(".flver"): used |= {x.lower() for x in re.findall(r"C\[(c\d{4})\]", bytes(e.data).decode("utf-16le", "ignore")+bytes(e.data)[1:].decode("utf-16le", "ignore"))}
    if used & dropped: bad.append(f"kept models use materials of dropped ones: {used & dropped}")
    res["material"] = dict(daybreak=len(before), added=len(add), skipped_dropped_models=skip, clashes=clash)
    return bad


def effects():
    """Both of us added Elden Ring's shared effects under their own ids; Daybreak re-saved/edited some. Its version stays."""
    bad = []; g = lambda b: {leaf(e.name): e for e in b.entries}
    d, o, v = open_binder(DB/FX), open_binder(OURS/FX), g(open_binder(original(FX)))
    c0 = {n: bytes(e.data) for n, e in g(open_binder(DB/"sfx/sfxbnd_c0000.ffxbnd.dcx")).items()}
    before = {n: (e.entry_id, bytes(e.data)) for n, e in g(d).items()}
    gone = {n for n in v if n not in before}
    add, both = [], collections.Counter()
    folder = d.entries[0].path.replace("/", "\\").rsplit("\\", 2)[0]
    for n, e in g(o).items():
        if n in v:
            if bytes(v[n].data) != bytes(e.data): raise SystemExit(f"we changed the original effect {n}")
            continue
        if n in before: both["same" if before[n][1] == bytes(e.data) else "different, Daybreak's kept"] += 1; continue
        if n in c0 and c0[n] != bytes(e.data): both["different in its sfxbnd_c0000, Daybreak's kept"] += 1; continue
        add.append(BinderEntry(bytes(e.data), 0, e.path, e.flags))
    fx_bank_ids.append(d, add); out(FX).write_bytes(aligned_bytes(d))
    chk = open_binder(FILES/FX); got = {n: (e.entry_id, bytes(e.data)) for n, e in g(chk).items()}
    if {n: got.get(n) for n in before} != before: bad.append("dlc01 effects: a Daybreak entry changed")
    if {n: got[n][1] for n in got if n not in before} != {leaf(e.path): bytes(e.data) for e in add}: bad.append("dlc01 effects: additions differ")
    if len({e.entry_id for e in chk.entries}) != len(chk.entries) or any(not fx_bank_ids.in_range(e) for e in chk.entries): bad.append("dlc01 effects: entry ids")
    res["commoneffects_dlc01"] = dict(daybreak=len(before), added=len(add), both=dict(both), original_entries_daybreak_removed=sorted(gone))
    # Daybreak has no sfxbnd_commoneffects: ours replaces the game's. Entries Daybreak supplies differently are left out.
    b, vb = open_binder(OURS/FX_BASE), g(open_binder(original(FX_BASE)))
    theirs = {**c0, **{n: x for n, (_, x) in before.items()}}
    lose = [e for e in b.entries if leaf(e.name) not in vb and leaf(e.name) in theirs and theirs[leaf(e.name)] != bytes(e.data)]
    ids = {id(e) for e in lose}; total = len(b.entries); keep = {leaf(e.name): (e.entry_id, bytes(e.data)) for e in b.entries if id(e) not in ids}
    b.entries[:] = [e for e in b.entries if id(e) not in ids]; out(FX_BASE).write_bytes(aligned_bytes(b))
    got = {leaf(e.name): (e.entry_id, bytes(e.data)) for e in open_binder(FILES/FX_BASE).entries}
    if got != keep or any(got.get(n, (0, b""))[1] != bytes(e.data) for n, e in vb.items()): bad.append("base effects: re-read differs")
    res["commoneffects"] = dict(ours=total, left_to_daybreak=len(lose), kept=len(got))
    return bad


def menu():
    """_h: Daybreak's + our icon strips. _l and 00_solo: Daybreak has none, ours stand (checked against its icon ids)."""
    bad = []; keep_damnation = DAMNATION in weapon_rows(); text = lambda e: bytes(e.data).decode("utf8")
    subs = lambda s: set(re.findall(r'<SubTexture name="([^"]+)"', s))
    for q in ("h", "l"):
        L, T = f"menu/01_common_{q}.sblytbnd.dcx", f"menu/01_common_{q}.tpf.dcx"
        base = DB if (DB/L).exists() else None
        d, t = open_binder(base/L if base else original(L)), TPF.from_bytes(raw_dcx(base/T if base else original(T)))
        o, ot, v = open_binder(OURS/L), {x.stem.lower(): x for x in TPF.from_bytes(raw_dcx(OURS/T)).textures}, {leaf(e.name): bytes(e.data) for e in open_binder(original(L)).entries}
        before, tb = {leaf(e.name): (e.entry_id, bytes(e.data)) for e in d.entries}, [(x.stem, bytes(x.data)) for x in t.textures]
        have = set().union(*[subs(text(e)) for e in d.entries]); added, icons = [], []
        if base: have |= set().union(*[subs(text(e)) for e in open_binder(DB/"menu/21_common_dlc01_h.sblytbnd.dcx").entries])
        for e in o.entries:
            n = leaf(e.name)
            if n in v:
                if v[n] != bytes(e.data): raise SystemExit(f"we changed the original layout {n}")
                continue
            if n in SKIP_ATLAS or (n == "sb_itemicon_erw_1.layout" and not keep_damnation): continue
            s = text(e)
            if n == "sb_itemicon_erw_1.layout": s = "\n".join(x for x in s.split("\n") if "<SubTexture" not in x or "MENU_ItemIcon_12207." in x)
            if subs(s) & have: bad.append(f"icon ids used by Daybreak: {subs(s) & have}")
            d.entries.append(BinderEntry(s.encode("utf8"), max(x.entry_id for x in d.entries)+1, e.path, e.flags))
            tex = re.search(r'imagePath="([^"]+)"', s)[1].replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
            if tex in {x.lower() for x, _ in tb}: bad.append(f"texture {tex} exists")
            t.textures.append(ot[tex]); added.append(n); icons += sorted(subs(s))
        out(L).write_bytes(aligned_bytes(d)); write_tpf(t, base/T if base else original(T), out(T))
        got = {leaf(e.name): (e.entry_id, bytes(e.data)) for e in open_binder(FILES/L).entries}
        tg = [(x.stem, bytes(x.data)) for x in TPF.from_bytes(raw_dcx(FILES/T)).textures]
        if {n: got.get(n) for n in before} != before or len(got) != len(before)+len(added): bad.append(f"{L}: re-read differs")
        if tg[:len(tb)] != tb or len(tg) != len(tb)+len(added): bad.append(f"{T}: re-read differs")
        final = collections.Counter(x for e in open_binder(FILES/L).entries for x in subs(text(e)))
        if any(final[f"MENU_ItemIcon_{i}.png"] != 1 for i in range(29100, 29111)): bad.append(f"{L}: MHW icons 29100-29110")
        res[f"menu 01_common_{q}"] = dict(base="Daybreak" if base else "original game", layouts=added, icons=len(icons), textures=len(tg))
    names = lambda p: set(re.findall(rb"MENU_Knowledge_(\d{5})", Path(p).read_bytes().replace(b"\0", b"")))
    for q in ("h", "l"):
        a, b = names(original(f"menu/00_solo_{q}.tpfbhd")), names(OURS/f"menu/00_solo_{q}.tpfbhd")
        if not a <= b: bad.append(f"00_solo_{q}: original icons missing")
        for ext in ("tpfbhd", "tpfbdt"):
            import chr_files; chr_files.link(OURS/f"menu/00_solo_{q}.{ext}", out(f"menu/00_solo_{q}.{ext}"))
        res[f"menu 00_solo_{q}"] = dict(original=len(a), added=sorted(int(x) for x in b-a))
    import bowgun_icons
    return bad + bowgun_icons.add(FILES, WORK)   # after the checks above: they count our own additions only


def raw_dcx(p):
    from soulstruct.dcx import decompress
    return decompress(fix_krak(Path(p).read_bytes()))[0]


def write_tpf(t, like, dst):
    from soulstruct.dcx import compress, decompress
    kind = decompress(fix_krak(Path(like).read_bytes()))[1]; t.dcx_type = type(kind).Null
    dst.write_bytes(compress(bytes(t), kind))


def names():
    """action/eventnameid.txt + statenameid.txt: written by stream weapons together with the graph they describe; checked here."""
    bad = []; rd = lambda b: re.findall(rb'^\s*(\d+)\s*= "([^"]*)"', b, re.M)
    for f in ("eventnameid.txt", "statenameid.txt"):
        p = STREAMS/"weapons/files/action"/f
        if not p.exists(): bad.append(f"{f}: stream weapons has not written it yet"); continue
        v, o, d, g = (rd(Path(x).read_bytes()) for x in (original("action/"+f), OURS/"action"/f, DB/"action"/f, p))
        n = lambda x: {b for _, b in x}
        ours = {re.sub(rb"(?<!\d)71(0\d\d|10\d)(?!\d)", lambda m: b"79"+m[1], x) for x in n(o)-n(v)}
        lost = ours-n(g)
        if g[:len(d)] != d: bad.append(f"{f}: Daybreak's list changed")
        if len({i for i, _ in g}) != len(g) or len(n(g)) != len(n(d))+len(g)-len(d): bad.append(f"{f}: duplicates")
        if lost: bad.append(f"{f}: {len(lost)} of our names missing")
        res[f] = dict(daybreak=len(d), total=len(g), our_names=len(ours), our_names_not_in_file=sorted(x.decode() for x in lost))
    return bad


def part(name):
    import time; s = time.time(); res.clear(); bad = globals()[name](); print(f"{name}: {time.time()-s:.0f} s", flush=True)
    return bad, dict(res)


def build():
    """The five merges write different files and share only their inputs: one process each."""
    from concurrent.futures import ProcessPoolExecutor
    bad, all_ = [], {}
    with ProcessPoolExecutor(5) as pool:
        for b, r in pool.map(part, ("msg", "material", "effects", "menu", "names")): bad += b; all_.update(r)
    res.clear(); res.update(all_); return bad, res
