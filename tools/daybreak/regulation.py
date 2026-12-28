"""Daybreak's regulation + our kept rows -> extracted/daybreak/lead/regulation.bin (docs/DAYBREAK_ADDON_CONTRACT.md).

Raw row bytes are copied, so our installed (already scaled) values arrive unchanged. Daybreak's rows are never replaced;
only the explicit `edit` lists of the streams touch them (layouts)."""
import collections, json, struct, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/weapons"), str(ROOT/"tools/eldenring"), str(ROOT/"tools")]
import weapon_params as wp  # noqa: E402
from param_codec import schema_for  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

DB = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game")
OUT = ROOT/"extracted/daybreak/lead"
STREAMS = ("chr", "weapons", "lotf", "encounters", "mhw", "hk", "balance", "invasions", "loop", "items", "terraria", "../nightwatch/data", "../block/data")   # lotf first: encounters clone its rows
WEAPON_SPECS = {"cWeapons", "cMhwVariants", "cMhwGuard"}   # owned by stream weapons
SKIP_TABLES = {"HeroStatusParam", "ItemLotParam_map", "MapPatternSet"}  # our level cap / weapon lots / run tables: later


def tables(folder):
    raw = bytearray(wp.regulation(folder, "NR"))
    k = raw.find(b"KRAK", 0, 0x60)
    if k >= 0: raw[k+8] = 6  # soulstruct refuses level 9
    b = Binder.from_bytes(bytes(raw))
    return {e.stem: bytes(e.data) for e in b.entries}, int(b.signature)


class Raw:
    """A PARAM image as raw rows (duplicate ids kept, in file order)."""
    def __init__(self, data):
        self.data = data
        n = struct.unpack_from("<H", data, 10)[0]
        idx = [struct.unpack_from("<iiqq", data, 0x40+i*24) for i in range(n)]
        self.start = struct.unpack_from("<q", data, 0x30)[0]
        self.type_at = struct.unpack_from("<q", data, 0x10)[0]
        offs = sorted({r[2] for r in idx})
        if n > 1 and len(offs) > 1: self.size = min(b-a for a, b in zip(offs, offs[1:]))
        else: self.size = self.type_at - self.start
        self.rows = [[i, u, data[o:o+self.size], self._name(nm)] for i, u, o, nm in idx]
        self.by_id = {}
        for r in self.rows: self.by_id.setdefault(r[0], r)
    def _name(self, at):
        if not at: return b""
        e = at
        while self.data[e:e+2] != b"\0\0": e += 2
        return self.data[at:e+2]
    def pack(self):
        rows = sorted(self.rows, key=lambda r: r[0]); n = len(rows)
        if n > 65535: raise ValueError("too many rows")
        end = self.data.index(b"\0", self.type_at); typ = self.data[self.type_at:end+1]
        base = 0x40+n*24; base += -base % 16
        body = base+n*self.size; body += -body % 4
        names = bytearray(typ + b"\0"*(-(len(typ)) % 2)); index = bytearray(); blob = bytearray()
        for k, (i, u, b, nm) in enumerate(rows):
            at = 0
            if nm: at = body+len(names); names += nm
            index += struct.pack("<iiqq", i, u, base+k*self.size, at); blob += b
        head = bytearray(self.data[:0x40])
        struct.pack_into("<I", head, 0, body); struct.pack_into("<H", head, 10, n)
        struct.pack_into("<q", head, 0x10, body); struct.pack_into("<q", head, 0x30, base)
        out = head+index; out += bytes(base-len(out)); out += blob; out += bytes(body-len(out)); return bytes(out+names)


def specs():
    src = collections.defaultdict(set)
    for p in (ROOT/"extracted/sekiro/roster_specs").glob("*.json"):
        for r in json.loads(p.read_text(encoding="utf8")).get("rows", []): src[r.get("param"), r.get("id")].add(p.stem)
    return src


def main(streams=STREAMS, encounters="encounters", OUT=OUT):
    d, version = tables(DB); o, ov = tables(ROOT/"mod"); v, _ = tables(GAME)
    if version != ov: raise SystemExit(f"regulation versions differ: Daybreak {version}, ours {ov}")
    drop_models = set(json.loads((ROOT/"data/daybreak/content.json").read_text(encoding="utf8"))["drop_models"])
    src = specs(); D = {k: Raw(x) for k, x in d.items()}; O = {k: Raw(o[k]) for k in o}; V = {k: Raw(v[k]) for k in v}
    before = {k: {i: r[2] for i, r in t.by_id.items()} for k, t in D.items()}
    added, clash, skipped = collections.Counter(), collections.defaultdict(list), collections.Counter()
    for name, t in O.items():
        if name in SKIP_TABLES: continue
        for i, row in t.by_id.items():
            if i in V[name].by_id: continue
            s = src.get((name, i), set())
            if s and s <= WEAPON_SPECS: skipped["weapons"] += 1; continue
            if s and s <= drop_models: skipped["dropped"] += 1; continue
            if name == "NpcParam" and i//10**6 in (960, 980): skipped["old encounter clones"] += 1; continue
            have = D[name].by_id.get(i)
            if have is not None:
                if have[2] != row[2]: clash[name].append((i, sorted(s)))
                continue
            new = list(row); D[name].rows.append(new); D[name].by_id[i] = new; added[name] += 1
    schemas = {}
    def schema(n):
        if n not in schemas: schemas[n] = schema_for(ROOT, "NR", n, version)
        return schemas[n]
    log = []
    for s in streams:
        folder = ROOT/"extracted/daybreak"/(encounters if s == "encounters" else s); f = folder/"rows.json"
        if not f.exists(): log.append(f"{s}: no rows.json"); continue
        j = json.loads(f.read_text(encoding="utf8")); c = collections.Counter()
        for r in j.get("rows", []):
            n, i = r["param"], r["id"]; frm = (O if r.get("from") == "ours" else D)[n].by_id[r["copy_from"]]
            body = schema(n).encode(r.get("set", {}), frm[2])
            old = D[n].by_id.get(i)
            if old is not None:
                if old[2] == body: c["same"] += 1; continue
                if i in before[n]: raise SystemExit(f"{s}: {n} {i} already belongs to Daybreak")
                old[2] = body; c["replaced ours"] += 1; continue
            new = [i, frm[1], body, frm[3]]; D[n].rows.append(new); D[n].by_id[i] = new; c["new"] += 1
        for r in j.get("edit", []):
            if "prepend" in r:   # weighted loot tables repeat their id
                import loot_merge
                c["loot"] += loot_merge.prepend(D, schema, r); continue
            t = D[r["param"]].by_id[r["id"]]; t[2] = schema(r["param"]).encode(r["set"], t[2]); c["edited"] += 1
        for r in j.get("drop", []):
            t = D[r["param"]]; i = r["id"]
            if i in before[r["param"]]: raise SystemExit(f"{s}: may not drop Daybreak row {r}")
            if i in t.by_id: t.rows.remove(t.by_id.pop(i)); c["dropped"] += 1
        log.append(f"{s}: {dict(c)}")
    # our weapon award lots were copied from a chest lot whose other entries stayed: 240 of 1240 draws gave something else
    lots, single = D["ItemLotParam_map"], 0
    rest = {f"lotItem{f}0{k}": 0 for f in ("Id", "Category", "BasePoint", "Num") for k in range(2, 9)}
    for i, r in lots.by_id.items():
        if i in before["ItemLotParam_map"]: continue
        f = schema("ItemLotParam_map").decode(r[2])
        if f["lotItemId01"] == i and f["lotItemCategory01"] == 2 and any(f[k] for k in rest):
            r[2] = schema("ItemLotParam_map").encode(rest, r[2]); single += 1
    log.append(f"award lots reduced to their weapon: {single}")
    import loot_imports   # where imported weapons and call-ins turn up: data/daybreak/loot.json
    log.append(f"imported loot: {loot_imports.apply(D, schema)}")
    # our Sekiro grab animations moved 71xxx -> 79xxx on the player (Daybreak owns 71000-71102); its own rows stay
    tf = ROOT/"extracted/daybreak/weapons/throw_anims.json"
    if "weapons" in streams and tf.exists():
        moved = 0
        for i, anim in json.loads(tf.read_text(encoding="utf8"))["our_ThrowParam_rows"].items():
            r = D["ThrowParam"].by_id.get(int(i))
            if r is None or int(i) in before["ThrowParam"]: continue
            r[2] = schema("ThrowParam").encode({"defAnimId": anim}, r[2]); moved += 1
        log.append(f"grab animations moved: {moved}")
    work = OUT/"tables"; work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("*.param"): f.unlink()
    n = 0
    for name, t in D.items():
        now = {i: r[2] for i, r in t.by_id.items()}
        if now == before[name]: continue
        packed = t.pack(); again = Raw(packed)
        assert [(r[0], r[2], r[3]) for r in again.rows] == [(r[0], r[2], r[3]) for r in sorted(t.rows, key=lambda r: r[0])], name
        (work/f"{name}.param").write_bytes(packed); n += 1
    subprocess.run([str(ROOT/"tools/NrTool/bin/out/NrTool.exe"), "regulation-replace-params", str(DB/"regulation.bin"), str(work), str(OUT/"regulation.bin")], check=True)
    res = OUT/"check"; res.mkdir(exist_ok=True); (res/"regulation.bin").write_bytes((OUT/"regulation.bin").read_bytes())
    back, _ = tables(res)
    for name, t in D.items():
        assert {i: r[2] for i, r in Raw(back[name]).by_id.items()} == {i: r[2] for i, r in t.by_id.items()}, name
    changed = {k: sum(1 for i, b in before[k].items() if D[k].by_id[i][2] != b) for k in D}
    report = dict(added=dict(added), skipped=dict(skipped), streams=log, daybreak_rows_edited={k: x for k, x in changed.items() if x},
                  clashes={k: [[i, s] for i, s in x] for k, x in clash.items()})
    (OUT/"regulation_report.json").write_text(json.dumps(report, indent=1), encoding="utf8")
    print("added", dict(added)); print("skipped", dict(skipped)); print("streams", log); print("Daybreak rows edited", report["daybreak_rows_edited"])
    for k, x in clash.items(): print("kept Daybreak's", k, len(x), collections.Counter("+".join(s) or "?" for _, s in x).most_common(8))
    return report


if __name__ == "__main__":
    # regulation.py [encounters folder] [--out folder]: --out builds somewhere else, for checks
    a = sys.argv[1:]; out = OUT
    if "--out" in a: k = a.index("--out"); out = Path(a[k+1]); del a[k:k+2]; out.mkdir(parents=True, exist_ok=True)
    main(encounters=a[0] if a else "encounters", OUT=out)
