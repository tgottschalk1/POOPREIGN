"""MONSTER HUNTER: WORLD battle music -> wav (for tools/poopreign/build_music.py, catalog source "mhw").

Route (2026-11-06): sound/wwise/Windows/bgm_ingame_cmn.nbnk holds the music hierarchy (one Play event whose music
switch containers follow Wwise STATES); wwiser renders it to TXTP per state combination. The state groups are named
after the game's sound/bgm/wwst/*.wwst files (FNV-1 32 of the lower-case name): bgm_em_GrA..GrE hold the monsters'
own themes (state values "em043_battle" ...), bgm_st_boss the five base-game areas' large-monster battle themes,
bgm_st_midboss the areas' smaller-monster themes. The audio itself is streamed from AKPK packages (.npck):
header "AKPK", u32 header size, u32 version, u32 sizes of the language map / bank LUT / stream LUT / external LUT;
LUT = u32 count + 20-byte entries (u32 id, u32 block size, u32 size, u32 start block, u32 language).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_music.py list            # monster themes and area themes found
    tools/.venv/Scripts/python.exe tools/mhw/mhw_music.py render <state> <out.wav>
"""
from functools import lru_cache
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WIN = ROOT / "extracted/mhw/files/sound/wwise/Windows"
WWST = ROOT / "extracted/mhw/files/sound/bgm/wwst"
WORK = ROOT / "extracted/mhw/audio/bgm"
VGM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
WWISER = ROOT / "tools/vgmstream/wwiser.pyz"
BANKS = ("bgm_ingame.nbnk", "bgm_ingame_cmn.nbnk")


def fnv(name):
    h = 2166136261
    for c in name.lower().encode():
        h = (h * 16777619) & 0xFFFFFFFF
        h ^= c
    return h


def wwst(name):
    """state values of sound/bgm/wwst/<name>.wwst in index order (index 0 = the group's own hash)."""
    d = (WWST / f"{name}.wwst").read_bytes()
    count = struct.unpack_from("<I", d, 8)[0]
    return [struct.unpack_from("<I", d, 24 + 8 * i)[0] for i in range(count)]


def txtp_dir():
    out = WORK / "txtp"
    if not out.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        for b in BANKS:
            (WORK / b.replace(".nbnk", ".bnk")).write_bytes((WIN / b).read_bytes())
        subprocess.run([sys.executable, str(WWISER), "-d", "none", "-g", "-go", "txtp",
                        *[b.replace(".nbnk", ".bnk") for b in BANKS]], cwd=WORK, check=True, capture_output=True)
    return out


def group_hash(group):
    """a state group's hash: the first value of its .wwst (bgm_st_boss's is not the hash of the file name)"""
    return wwst(group)[0] if (WWST / f"{group}.wwst").exists() else fnv(group)


@lru_cache(None)
def _gamesyncs():
    """txtp -> [(group, state)] from its "# * gamesyncs:" header (file names are trimmed past ~200 characters)."""
    out = {}
    for p in txtp_dir().glob("*.txtp"):
        head = p.read_text(errors="replace")[:4000]
        m = re.search(r"# \* gamesyncs: (.*)", head)
        out[p] = re.findall(r"\((\d+)=(\d+)\)", m.group(1) if m else p.name)
    return out


def candidates(group, value):
    """TXTPs where `group` (state group, .wwst name) is set to `value` (hash), simplest (fewest other states) first."""
    g, v = group_hash(group), value
    out = []
    for p, states in _gamesyncs().items():
        if (str(g), str(v)) in states:
            out.append((len(states), "{s}" in p.name, len(p.name), p))
    return [p for *_, p in sorted(out)]


@lru_cache(None)
def streams():
    """wem id -> (package path, offset, size) over every music AKPK package."""
    out = {}
    for pck in sorted(WIN.glob("bgm_*.npck")) + sorted((ROOT / "extracted/mhw/files/sound/bgm").glob("*.wwpk")):
        with open(pck, "rb") as f:
            head = f.read(28)
            if head[:4] != b"AKPK":
                continue
            _, _, lang, banks, strm, ext = struct.unpack_from("<6I", head, 4)
            body = f.read(lang + banks + strm + ext)
        for off_, size_ in ((lang, banks), (lang + banks, strm)):
            lut = body[off_:off_ + size_]
            if len(lut) < 4:
                continue
            n = struct.unpack_from("<I", lut, 0)[0]
            for i in range(n):
                fid, block, size, start, _ = struct.unpack_from("<5I", lut, 4 + 20 * i)
                out.setdefault(fid, (pck, start * block, size))
    return out


def render(group, value, target, tries=8, avoid=(), txtp=None):
    """Decode the music of (group = value) to `target` (wav): of the first `tries` TXTPs setting that state, the longest
    non-silent decode whose streams are not in `avoid` (another state's). Returns the identity record."""
    import wave
    import numpy as np
    if txtp and txtp.startswith("wem:"):  # a music stream decoded directly (its TXTP renders silent)
        wem = int(txtp[4:])
        pck, off, size = streams()[wem]
        with open(pck, "rb") as f:
            f.seek(off)
            data = f.read(size)
        src = Path(str(target) + ".wem")
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(data)
        r = subprocess.run([str(VGM), "-i", "-o", str(target), str(src)], capture_output=True, text=True)
        src.unlink(missing_ok=True)
        if r.returncode or not Path(target).exists():
            raise RuntimeError(f"vgmstream failed on wem {wem}: {r.stderr[-300:]}")
        stereo(target)
        import wave
        import numpy as np
        with wave.open(str(target), "rb") as w:  # raw stems are quiet (peak ~7000): lift to a 22000 peak like the other themes
            rate, secs = w.getframerate(), w.getnframes() / w.getframerate()
            a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32)
        a *= min(4.0, 22000.0 / max(1.0, float(np.abs(a).max())))
        with wave.open(str(target), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(np.clip(a, -32768, 32767).astype("<i2").tobytes())
        return {"txtp": txtp, "state_group": group, "state": value, "banks": [pck.name], "streams": [str(wem)],
                "seconds": round(secs, 1)}
    cands = [txtp_dir() / txtp] if txtp else candidates(group, value)
    if not cands:
        raise ValueError(f"no TXTP sets {group} = {value}")
    best, tmp = None, Path(str(target) + ".try.wav")
    for txtp in cands[:tries]:
        wems = set(re.findall(r"wem/(\d+)\.wem", txtp.read_text(errors="replace")))
        if wems & set(avoid):
            continue
        try:
            _render_one(txtp, tmp)
        except (FileNotFoundError, RuntimeError):
            continue
        with wave.open(str(tmp), "rb") as w:
            secs = w.getnframes() / w.getframerate()
            a = np.frombuffer(w.readframes(w.getnframes()), "<i2")
        if a.size and np.abs(a).max() > 300 and (best is None or secs > best[0]):
            best = (secs, txtp, wems)
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            tmp.replace(target)
    tmp.unlink(missing_ok=True)
    if best is None:
        raise RuntimeError(f"no audible TXTP for {group} = {value}")
    return {"txtp": best[1].name, "state_group": group, "state": value, "banks": list(BANKS), "streams": sorted(best[2]),
            "seconds": round(best[0], 1)}


def _render_one(txtp, target):
    text = txtp.read_text(errors="replace")
    wem_dir = txtp.parent / "wem"
    wem_dir.mkdir(exist_ok=True)
    table = streams()
    for name in set(re.findall(r"wem/(\d+)\.wem", text)):
        dest = wem_dir / f"{name}.wem"
        if dest.exists():
            continue
        if int(name) not in table:
            raise FileNotFoundError(f"stream {name} not in any bgm_*.npck")
        pck, off, size = table[int(name)]
        with open(pck, "rb") as f:
            f.seek(off)
            dest.write_bytes(f.read(size))
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(VGM), "-i", "-o", str(target), str(txtp)], capture_output=True, text=True)
    if r.returncode or not Path(target).exists():
        raise RuntimeError(f"vgmstream failed on {txtp.name}: {r.stderr[-300:]}")
    stereo(target)


def stereo(path):
    """Wwise music layers come out as 4 / 6 channels: fold them to stereo (even channels left, odd right)."""
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as w:
        ch, rate, width, n = w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes()
        if ch <= 2 or width != 2:
            return
        a = np.frombuffer(w.readframes(n), "<i2").reshape(-1, ch).astype(np.float32)
    mix = np.stack([a[:, 0::2].sum(1), a[:, 1::2].sum(1)], 1)
    peak = float(np.abs(mix).max()) or 1.0
    mix *= min(1.0, 32000.0 / peak)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(mix.astype("<i2").tobytes())


def monster_themes():
    """{em: (group, state value)} for every emXXX_battle state in bgm_em_GrA..GrE."""
    out = {}
    for gr in "ABCDE":
        group = f"bgm_em_Gr{gr}"
        values = set(wwst(group)[1:])
        for i in range(0, 200):
            v = fnv(f"em{i:03d}_battle")
            if v in values:
                out[f"em{i:03d}"] = (group, v)
    none = fnv("none")
    for path in WWST.glob("bgm_em[0-9][0-9][0-9].wwst"):  # own groups (Xeno'jiiva, Behemoth): their first state
        values = [v for v in wwst(path.stem)[1:] if v != none and candidates(path.stem, v)]
        if values:
            out.setdefault(path.stem[4:], (path.stem, values[0]))
    return out


if __name__ == "__main__":
    if sys.argv[1] == "list":
        for em, (g, v) in sorted(monster_themes().items()):
            print(em, g, v, [p.name[:90] for p in candidates(g, v)[:2]])
        for g in ("bgm_st_boss", "bgm_st_midboss"):
            for i, v in enumerate(wwst(g)[2:], 2):
                print(g, i, v, [p.name[:90] for p in candidates(g, v)[:1]])
    elif sys.argv[1] == "render":
        group, value = sys.argv[2].split("=")
        print(render(group, int(value), sys.argv[3]))
