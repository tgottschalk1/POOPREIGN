"""MONSTER HUNTER: WORLD monster sounds -> Boss Lab audio pack (mod/audio/<dst>/audio.json + wav), from the owner's own
MHW install (no files are redistributed; extracted/ and mod/ are local).

Route (worked out on Rathalos, which uses Rathian's sound set em001):
  motion timeline (LMT-embedded TIML, tools/mhw/mhw_timl.py) -> per event type: constant "slot" tracks hold MHW sound
  request ids, a trigger track fires them (interp 5: value N = the N-th non-zero slot; interp 6: bit mask over the
  slots) at a frame -> sound/em/<set>.wwev maps request id -> Wwise event id (129-byte entries: u16 request id,
  u16, u32 event at +4) -> sound/wwise/Windows/<set>_se.nbnk / <set>_vo.nbnk (Wwise banks) -> wwiser TXTP ->
  vgmstream wav. The DLL plays them in sync with the clip (src/lab/audio.cpp, as for RoR2 / DS imports).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_audio.py em002 --set em001 --clips 4:1,0:112   # dry run report
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_lmt  # noqa: E402

VGM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
WWISER = ROOT / "tools/vgmstream/wwiser.pyz"
FILES = ROOT / "extracted/mhw/files"
WORK = ROOT / "extracted/mhw/audio"
SRC_FPS = 60.0
# Per-monster gain preserves each bank's internal balance. The owner wants Behemoth louder for its size.
# Offline RMS sampling found the other giant elders comparable to the roster; keep their existing gain.
MONSTER_GAIN = {"em121": 2.0}


def requests(sound_set):
    """{MHW sound request id: Wwise event id} from sound/em/<set>.wwev (+ <set>_v.wwev voices)."""
    out = {}
    for name in (f"{sound_set}.wwev", f"{sound_set}_v.wwev"):
        path = FILES / "sound/em" / name
        if not path.exists():
            continue
        data = path.read_bytes()
        count = struct.unpack_from("<I", data, 8)[0]
        base = data.index(b"\0", data.index(b"wwspl")) + 1 if b"wwspl" in data else 77  # after the three path strings
        for k in range(count):
            o = base + 129 * k
            if o + 7 > len(data):
                break
            rid, ev = struct.unpack_from("<H", data, o)[0], struct.unpack_from("<I", data, o + 4)[0]
            if ev:
                out.setdefault(rid, ev)
    return out


def timeline_sounds(lmt_data, motion):
    """[(frame, request id)] fired by a motion's timeline."""
    off = motion.timl_offset
    if not off:
        return []
    types_off, type_count = struct.unpack_from("<QQ", lmt_data, off)
    fired = []
    for t in range(type_count):
        tracks_off, track_count, _ = struct.unpack_from("<QQI", lmt_data, types_off + 24 * t)
        slots, triggers = [], []
        for k in range(track_count):
            keys_off, key_count, _, _ = struct.unpack_from("<QQII", lmt_data, tracks_off + 24 * k)
            keys = [struct.unpack_from("<IIIfHH", lmt_data, keys_off + 20 * i) for i in range(key_count)]
            if not keys:
                continue
            if keys[0][4] in (5, 6):
                triggers.append((keys[0][4], keys))
            elif len(keys) == 1:
                slots.append(keys[0][0])
        nonzero = [s for s in slots if s]
        for interp, keys in triggers:
            for value, _, _, frame, _, _ in keys:
                if not value:
                    continue
                if interp == 5:
                    if 1 <= value <= len(nonzero):
                        fired.append((frame, nonzero[value - 1]))
                else:
                    fired += [(frame, s) for i, s in enumerate(slots) if s and value >> i & 1]
    return sorted(fired)


def bank_events(sound_set):
    """{Wwise event id: TXTP stem prefix '<bank>-<hirc index>-event'} and the TXTP folder, cached per sound set."""
    work = WORK / sound_set
    txtp = work / "txtp"
    work.mkdir(parents=True, exist_ok=True)
    banks = []
    for kind in ("se", "vo"):
        src = FILES / f"sound/wwise/Windows/{sound_set}_{kind}.nbnk"
        if src.exists():
            dst = work / f"{sound_set}_{kind}.bnk"
            if not dst.exists():
                shutil.copy2(src, dst)
            banks.append(dst.name)
    index = {}
    for bank in banks:
        dump = work / f"{Path(bank).stem}.xml"
        if not dump.exists():
            subprocess.run([sys.executable, str(WWISER), "-d", "xml", "-dn", dump.stem, bank], cwd=work, check=True,
                           capture_output=True, text=True)
        xml = dump.read_text(encoding="utf8", errors="replace")
        for m in re.finditer(r'name="CAkEvent" index="(\d+)">\s*<field[^>]*/>\s*<field[^>]*/>\s*<field [^>]*name="ulID" value="(\d+)"', xml):
            index[int(m.group(2))] = f"{Path(bank).stem}-{int(m.group(1)):04d}-event"
    if not txtp.exists():
        subprocess.run([sys.executable, str(WWISER), "-d", "none", "-g", "-go", txtp.name, *banks], cwd=work, check=True,
                       capture_output=True, text=True)
    return index, txtp


def render(event, index, txtp_dir, cache):
    """wav files for a Wwise event (random containers -> one file per variant), [] if unknown."""
    stem = index.get(event)
    if not stem:
        return []
    files = sorted(txtp_dir.glob(f"{stem}*.txtp"), key=lambda p: len(p.name))
    if not files:
        return []
    txtp = files[0]
    lines = [l.strip() for l in txtp.read_text(errors="replace").splitlines() if l.strip() and not l.startswith("#")]
    sources = [l for l in lines if ".bnk" in l or ".wem" in l]
    groups = [l for l in lines if l.startswith("group")]
    out = []
    if sources and len(sources) > 1 and all("-R" in g for g in groups) and len(groups) <= 1:
        for line in sources:
            m = re.match(r"(\S+\.bnk)\s+#s(\d+)", line)
            if not m:
                continue
            name = f"{Path(m.group(1)).stem}_{m.group(2)}.wav"
            target = cache / name
            if not target.exists():
                subprocess.run([str(VGM), "-s", m.group(2), "-o", str(target), str((txtp.parent / m.group(1)).resolve())],
                               capture_output=True, text=True)
            if target.exists():
                out.append(name)
    if not out:
        name = re.sub(r"[^\w.-]", "_", txtp.stem) + ".wav"
        target = cache / name
        if not target.exists():
            subprocess.run([str(VGM), "-o", str(target), str(txtp)], capture_output=True, text=True)
        if target.exists() and target.stat().st_size > 1000:
            out.append(name)
    return out


def build(em, dst, sound_set, clips, variant="00", install=False, skip_requests=()):
    """clips: {clip id: (bank, motion)} -> audio pack for model dst. Returns a report."""
    req = requests(sound_set)
    index, txtp_dir = bank_events(sound_set)
    cache = WORK / sound_set / "wav"
    cache.mkdir(parents=True, exist_ok=True)
    banks = {}
    out_clips, used, missing = {}, set(), {}
    for cid, (bank, motion) in sorted(clips.items()):
        path = FILES / "em" / em / variant / "mot" / f"{em}_{bank:02d}" / f"{em}_{bank:02d}.lmt"
        if bank not in banks:
            banks[bank] = (path.read_bytes(), mhw_lmt.read(path)[1])
        data, motions = banks[bank]
        if motion not in motions:
            continue
        fired = set()
        for frame, rid in timeline_sounds(data, motions[motion]):
            if rid in skip_requests:
                continue
            ev = req.get(rid)
            if (round(frame), ev) in fired:  # left / right slots of one event (wings, feet) fire together
                continue
            fired.add((round(frame), ev))
            files = render(ev, index, txtp_dir, cache) if ev else []
            if not files:
                missing[rid] = missing.get(rid, 0) + 1
                continue
            used.update(files)
            out_clips.setdefault(str(cid), []).append({"t": round(frame / SRC_FPS, 4), "event": f"mhw req {rid} / wwise {ev}",
                                                       "files": files, "volume": MONSTER_GAIN.get(em, 1.0)})
    pack = {"model": dst, "game": "Monster Hunter: World", "sound_set": sound_set, "clips": out_clips,
            "routing": "MHW motion timelines -> .wwev request -> Wwise event -> wwiser TXTP -> vgmstream (tools/mhw/mhw_audio.py)"}
    report = {"clips_with_sound": len(out_clips), "events": sum(len(v) for v in out_clips.values()), "wav": len(used),
              "unresolved_requests": missing, "monster_gain": MONSTER_GAIN.get(em, 1.0)}
    (WORK / sound_set / f"{dst}_audio.json").write_text(json.dumps(pack, indent=1))
    if install:
        dest = ROOT / "mod/audio" / dst
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for f in used:
            shutil.copy2(cache / f, dest / f)
        (dest / "audio.json").write_text(json.dumps(pack, indent=1))
    return pack, report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em")
    ap.add_argument("--set", required=True, help="sound set, e.g. em001 for Rathalos / Rathian")
    ap.add_argument("--clips", default="4:1")
    a = ap.parse_args()
    import mhw_clips
    wanted = {mhw_clips.clip_id(*map(int, c.split(":"))): tuple(map(int, c.split(":"))) for c in a.clips.split(",")}
    pack, report = build(a.em, "c0000", a.set, wanted)
    print(json.dumps(report, indent=1))
    for cid, evs in pack["clips"].items():
        print(cid, [(e["t"], e["event"], len(e["files"])) for e in evs])
