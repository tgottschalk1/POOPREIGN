"""MHW's shared weapon-part sound bank (pl_wp_par_op_event_structure): which wav sources a swing event plays for one
weapon model. The events are switch containers (by weapon part); the media sits in wp_<cls>_op_NN_m / wp_<cls>_bs_001."""
import pickle
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "extracted/mhw/audio/par"
WIN = ROOT / "extracted/mhw/files/sound/wwise/Windows"


def objects():
    cache = WORK / "objects.pkl"
    if not cache.exists():
        x = (WORK / "par.xml").read_text(encoding="utf8", errors="replace")
        out = {}
        for o in re.split(r'(?=<object name="CAk(?:Sound|RanSeqCntr|SwitchCntr|Event|Action[A-Za-z]*|ActorMixer|Attenuation|LayerCntr)" index)', x):
            m, k = re.search(r'name="ulID"[^>]*value="(\d+)"', o), re.match(r'<object name="(\w+)', o)
            if m and k:
                f = lambda n: [int(v) for v in re.findall(rf'name="{n}"[^>]*value="(\d+)"', o)]  # noqa: E731
                cases = [(int(p[0]), [int(v) for v in re.findall(r'name="NodeID"[^>]*value="(\d+)"', p[1])])
                         for p in re.findall(r'name="ulSwitchID"[^>]*value="(\d+)"(.*?)(?=name="ulSwitchID"|$)', o, re.S)]
                out[int(m[1])] = (k[1], f("ulActionID"), f("idExt"), f("ulChildID"), f("sourceID"), cases)
        cache.write_bytes(pickle.dumps(out))
    return pickle.loads(cache.read_bytes())


def media_index(path):
    d, o = path.read_bytes(), 0
    while o + 8 < len(d):
        tag, n = d[o:o + 4], struct.unpack_from("<I", d, o + 4)[0]
        if tag == b"DIDX":
            return [struct.unpack_from("<I", d, o + 8 + 12 * k)[0] for k in range(n // 12)]
        o += 8 + n
    return []


BS_001 = 2808127241   # the switch value whose media sit in every wp_<cls>_bs_001 bank (the Iron / base weapons)
_CACHE = {}


def sources(event, switch=BS_001):
    """wav source ids an event plays for one weapon-part switch value."""
    objs = _CACHE.setdefault("o", None) or _CACHE.update(o=objects()) or _CACHE["o"]

    def walk(i, seen):
        if i in seen or i not in objs:
            return []
        seen.add(i)
        _, _, _, children, src, cases = objs[i]
        if cases:
            children = next((nodes for sid, nodes in cases if sid == switch), [])
        out = list(src)
        for c in children:
            out += walk(c, seen)
        return out
    if event not in objs:
        return []
    found = []
    for action in objs[event][1]:
        for target in objs.get(action, (0, 0, [], 0, 0, 0))[2]:
            found += walk(target, set())
    return list(dict.fromkeys(found))
