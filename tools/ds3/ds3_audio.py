"""Boss Lab sound pack for a DARK SOULS III character: the source TAE sound cues (events 128 / 129 / 131) resolved
through the character's FMOD Designer 4.44 bank (fdp_<chr>.fev: event -> sound definition -> waves, read by
tools/audio/fev44.py) to the streams of fdp_<chr>.fsb (FSB5, matched by stream name), decoded to WAV with vgmstream and
written as the audio.json the DLL plays (src/lab/audio.cpp). Unresolved cue ids are counted, never substituted.

    tools/.venv/Scripts/python.exe tools/ds3/ds3_audio.py <chr> <dst> <out dir>
"""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import fev44  # noqa: E402
from ds_source_mix import source_mix, staged  # noqa: E402
from ds3_common import ROOT, SRC, read_json, write_json  # noqa: E402

VGMSTREAM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
TYPE_PREFIX = {0: "a", 1: "c", 5: "s", 8: "c"}
SOUND_EVENTS = (128, 129, 131)


def streams(fsb):
    """{stream stem: 1-based index} of an FSB (names are 'bank/fdp_c5110/x.wav' or a bare stem, depending on the bank)."""
    first = subprocess.run([str(VGMSTREAM), "-m", str(fsb)], capture_output=True, text=True, check=True).stdout
    count = int(re.search(r"stream count: (\d+)", first).group(1))
    out = {}
    for i in range(1, count + 1):
        text = first if i == 1 else subprocess.run([str(VGMSTREAM), "-m", "-s", str(i), str(fsb)], capture_output=True, text=True, check=True).stdout
        out[Path(re.search(r"stream name: (.+)", text).group(1).strip()).stem.lower()] = i
    return out


def build(chr_id, dst, out):
    src = SRC / chr_id
    tae = read_json(src / "tae.json")
    out = staged(out)
    fev, fsb = src / "files" / f"fdp_{chr_id}.fev", src / "files" / f"fdp_{chr_id}.fsb"
    if not fev.exists() or not fsb.exists():
        raise FileNotFoundError(f"{chr_id}: no fdp_{chr_id} sound banks")
    bank = fev44.parse(fev)
    index = streams(fsb)
    chr4 = chr_id[1:]
    clips, unresolved, wanted = {}, Counter(), {}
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
                sid = int(f"{chr4}99999")  # the character's own damage voice placeholder
            name = f"{TYPE_PREFIX[kind]}{sid:09d}" if kind in TYPE_PREFIX and sid >= 0 else None
            waves = [w for w in bank["events"].get(name, []) if Path(w).stem.lower() in index] if name else []
            if not waves:
                unresolved[f"{kind}:{sid}"] += 1
                continue
            files = []
            for w in waves:
                target = f"{chr_id}__{Path(w).stem}.wav"
                wanted[target] = index[Path(w).stem.lower()]
                files.append(target)
            cue = {"t": round(e["start"], 4), "event": name, "files": files, "volume": 0.55 if kind == 8 else 1.0}
            # DS3 character sound ids: ...001xxx steps, 005xxx armour / cloth, 008xxx voice. A voice in a walk / run /
            # turn / idle clip fired every cycle ("she keeps moaning at me", owner 2026-10-26 on Friede's 008000):
            # FMOD played those sparsely; here one crossing in four at half volume. Attack shouts stay.
            local = anim["id"] % 1000000
            if kind == 1 and (sid // 1000) % 1000 == 8 and (local in (0, 20) or 2000 <= local < 2200 or 5000 <= local < 5100):
                cue.update(volume=round(cue["volume"] * 0.5, 3), chance=0.25)
            clips.setdefault(str(anim["id"]), []).append(cue)
    for target, stream in sorted(wanted.items()):
        if not (out / target).exists():
            subprocess.run([str(VGMSTREAM), "-i", "-s", str(stream), "-o", str(out / target), str(fsb)], capture_output=True, check=True)
    for cues in clips.values():
        cues.sort(key=lambda c: c["t"])
    total = sum(len(v) for v in clips.values())
    report = {"source": chr_id, "model": dst, "banks": [fev.stem], "fev_layout": "FMOD 4.44 RIFF (tools/audio/fev44.py)",
              "clips": clips, "unresolved": dict(unresolved.most_common()),
              "coverage": round(total / max(1, total + sum(unresolved.values())), 3)}
    from ds3_common import DS3
    fsbs = {p.stem: p for p in (DS3 / 'sound').glob('*.fsb')}
    fsbs[fsb.stem] = fsb
    source_mix(report, out, [fev], fsbs)
    write_json(out / "audio.json", report)
    print(f"{chr_id}: {total} sound cues in {len(clips)} clips, {len(wanted)} samples, {sum(unresolved.values())} unresolved, "
          f"coverage {report['coverage']:.0%}")
    return report


if __name__ == "__main__":
    build(*sys.argv[1:4])
