"""Boss Lab sound pack for a Bloodborne boss: the source TAE sound cues (events 128 / 129 / 131) resolved to the character's own
FMOD Ex banks (sound/sprj_<chr>.fev/.fsb), samples decoded to WAV, written as the audio.json the DLL plays
(src/lab/audio.cpp; same format as tools/audio/build_boss_audio.py for DS1).

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_audio.py <key> <out dir> [--roster FILE] [--fixture]

FEV1 banks (DS1 layout) are read with tools/audio/ds1_fev.py. RIFF banks (FMOD Ex 4.4x: DARK SOULS III, and the same
era as Bloodborne) keep the event records in an LGCY chunk with names in a string table; their wave files follow the
FromSoftware naming rule <event>[a-z].wav (random variations), which is what is resolved here, and the coverage of the
TAE's sound ids is reported (unresolved ids are counted, never substituted). Samples are decoded with the bundled
vgmstream-cli (any FSB codec: MP3, Vorbis, ATRAC9 on PS4).
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import ds1_fev  # noqa: E402
from bb_common import OUT, ROOT, model, read_json, write_json  # noqa: E402

VGMSTREAM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
TYPE_PREFIX = {0: "a", 1: "c", 5: "s", 8: "c"}
# TAE sound cues: 128 general, 129 by state info, 131 at a dummy poly (DS3: most character sounds); same Sound Type / ID
SOUND_EVENTS = (128, 129, 131)  # FromSoftware sound types: environment, character, SFX, footstep


def fev_events(path):
    """event name -> [wave stem, ...] for one bank."""
    data = Path(path).read_bytes()
    if data[:4] == b"FEV1":
        return {e: [Path(w).stem for w in waves] for e, waves in ds1_fev.parse(path)["events"].items()}, "FEV1"
    if data[:4] != b"RIFF" or data[8:12] != b"FEV ":
        raise ValueError(f"{path}: not an FMOD Ex event bank")
    waves = sorted({m.decode() for m in re.findall(rb"bank/\w+/([\w\-]+)\.wav", data, re.I)})
    events = sorted({m.decode() for m in re.findall(rb"(?<![\w])([a-z]\d{9})(?![\w])", data)})
    out = {}
    for e in events:
        rx = re.compile(rf"^{e}[a-z]?$", re.I)
        out[e] = [w for w in waves if rx.match(w)]
    return out, "RIFF"


def decode_bank(fsb, out_dir):
    """Every subsong of an FSB as <stream name>.wav (vgmstream names them by the FSB's stream names)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([str(VGMSTREAM), "-S", "0", "-o", str(out_dir / "?n.wav"), str(fsb)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"vgmstream failed on {fsb}: {result.stderr.strip()[-300:]}")
    return {p.stem.lower(): p for p in out_dir.glob("*.wav")}


def build(key, out, roster_path=None, fixture=False):
    m = model(key, roster_path)
    base = OUT / ("fixture" if fixture else "")
    src = base / "src" / m["source"]["chr"]
    chr4 = m["source"]["chr"][1:]
    tae = read_json(src / "tae.json")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    fev = src / "files" / f"sprj_{m['source']['chr']}.fev"
    fsb = src / "files" / f"sprj_{m['source']['chr']}.fsb"
    if not fev.exists() or not fsb.exists():
        raise FileNotFoundError(f"{key}: character sound banks missing in {src / 'files'}")
    events, layout = fev_events(fev)
    decoded = decode_bank(fsb, out / "_decoded")
    clips, unresolved, used = {}, Counter(), {}
    for anim in tae:
        for e in anim["events"]:
            if e["type"] not in SOUND_EVENTS:
                continue
            try:
                kind = int(str(e["params"].get("Sound Type", "-1")).split("(")[0])
                sid = int(str(e["params"].get("Sound ID", "-1")).split("(")[0])
            except ValueError:
                continue
            if sid == 999999999:
                sid = int(f"{chr4}99999") if len(chr4) == 4 else sid  # the character's own damage voice placeholder
            name = f"{TYPE_PREFIX[kind]}{sid:09d}" if kind in TYPE_PREFIX and sid >= 0 else None
            stems = [s for s in events.get(name, []) if s.lower() in decoded] if name else []
            if not stems:
                unresolved[f"{kind}:{sid}"] += 1
                continue
            files = []
            for s in stems:
                target = f"{m['source']['chr']}__{s}.wav"
                used[target] = decoded[s.lower()]
                files.append(target)
            clips.setdefault(str(anim["id"]), []).append({"t": round(e["start"], 4), "event": name, "files": files,
                                                          "volume": 0.55 if kind == 8 else 1.0})
    for target, path in used.items():
        shutil.copyfile(path, out / target)
    shutil.rmtree(out / "_decoded")
    for cues in clips.values():
        cues.sort(key=lambda c: c["t"])
    total = sum(len(v) for v in clips.values())
    report = {"source": m["source"]["chr"], "model": m["dst"], "banks": [fev.stem], "fev_layout": layout,
              "clips": clips, "unresolved": dict(unresolved.most_common()),
              "coverage": round(total / max(1, total + sum(unresolved.values())), 3)}
    write_json(out / "audio.json", report)
    print(f"{key}: {total} sound cues in {len(clips)} clips, {len(used)} samples ({layout} bank), "
          f"{sum(unresolved.values())} cues unresolved, coverage {report['coverage']:.0%} -> {out}")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("out")
    p.add_argument("--roster")
    p.add_argument("--fixture", action="store_true")
    a = p.parse_args()
    build(a.key, a.out, a.roster, a.fixture)


if __name__ == "__main__":
    main()
