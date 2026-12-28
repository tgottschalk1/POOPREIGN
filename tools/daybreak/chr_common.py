"""Shared readers for the Daybreak addon's chr stream."""
import collections, json, struct, sys, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/weapons"), str(ROOT/"tools/mhw"), str(ROOT/"tools/eldenring"), str(ROOT/"tools")]
import weapon_params as wp  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402
DB = Path(r"C:\GameMashups\Daybreak\Daybreak 2.1.9 Hotfix-1\mod")
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game")
OURS = ROOT/"mod"
OUT = ROOT/"extracted/daybreak/chr"
CONTENT = json.loads((ROOT/"data/daybreak/content.json").read_text(encoding="utf8"))


def fix_krak(raw):
    """soulstruct writes/reads DCX KRAK level 6 only; the payload is the same codec."""
    raw = bytearray(raw); i = raw.find(b"KRAK", 0, 0x60)
    if i > 0: raw[i+8] = 6
    return bytes(raw)


class Reg:
    def __init__(self, folder):
        b = Binder.from_bytes(fix_krak(wp.regulation(folder, "NR")))
        self.version = int(b.signature); self.data = {e.stem: e.data for e in b.entries}; self._raw = {}; self._t = {}

    def raw(self, n):
        """id -> [row bytes] without needing a schema."""
        if n not in self._raw:
            d = self.data[n]; num = struct.unpack_from("<H", d, 10)[0]
            off = [struct.unpack_from("<iiq", d, 0x40+i*24) for i in range(num)]
            st = sorted({o[2] for o in off}); sz = min((b-a for a, b in zip(st, st[1:])), default=0)
            if not sz: sz = max(0, struct.unpack_from("<I", d, 0)[0]-st[0]) if st else 0
            r = collections.defaultdict(list)
            for i, _, o in off: r[i].append(bytes(d[o:o+sz]))
            self._raw[n] = dict(r)
        return self._raw[n]

    def table(self, n):
        if n not in self._t: self._t[n] = wp.Table(self.data[n], wp.schema_for(ROOT, "NR", n, self.version))
        return self._t[n]

    def row(self, n, i):
        t = self.table(n); return t.schema.decode(t.rows[i])


def regs(): return Reg(DB), Reg(OURS), Reg(GAME)


def clashes(db, ours, van):
    """New ids both mods added with different bytes: {param: [ids]}."""
    out = {}
    for n in ours.data:
        if n not in db.data or n not in van.data: continue
        d, o, v = db.raw(n), ours.raw(n), van.raw(n)
        c = sorted(i for i in o.keys() & d.keys() if i not in v and o[i] != d[i])
        if c: out[n] = c
    return out


def open_binder(path):
    """Binder of any file, whatever DCX flavour it uses (KRAK 6/9, any zlib header)."""
    raw = Path(path).read_bytes()
    if raw[:4] == b"DCX\0" and raw[0x28:0x2C] == b"DFLT":
        i = raw.index(b"DCA\0"); raw = zlib.decompress(raw[i+struct.unpack_from(">I", raw, i+4)[0]:])
    return Binder.from_bytes(fix_krak(raw))


def leaf(name): return name.replace("\\", "/").rsplit("/", 1)[-1].lower()


def original(rel):
    """A file of the untouched game, extracted read-only once."""
    import er_weapons
    return er_weapons.Sources().get("NR", "/"+rel)
