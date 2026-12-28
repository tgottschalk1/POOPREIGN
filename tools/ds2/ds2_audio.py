"""Boss Lab sound pack for a DARK SOULS II character: the TAE sound cues (_snd.tae event 201: sound ID + dummy) resolved to
the streams of the character's FSB5 bank (/sound/frpg2_<chr>.bnd), decoded to WAV with vgmstream and written as the
audio.json the DLL plays (src/lab/audio.cpp, same format as tools/ds3/ds3_audio.py). Unresolved ids are counted, never
substituted.

DS2's FMOD event layer controls gain, layering and random choices. Streams are often named c<chr><n:05d> or random
variants c<chr><n:05d>a / b / c ... (Pursuer: 6000 -> c318006000a / b). Ids the character's bank lacks come from the
shared bank /sound/frpg2_main.bnd as c0000<n:05d>.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_audio.py <chr> <dst> <out dir>
"""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'audio'))
from ds_source_mix import source_mix, staged  # noqa: E402
from ds2_common import ROOT, SRC, fetch, params, read_json, write_json  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

VGMSTREAM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
LOCOMOTION = lambda anim: anim < 200000 and (anim % 100000 // 10000 in (0, 1, 3, 4, 6, 7))  # idle / walk / jog / side walk


FEV_INDEX = ROOT / "extracted/ds2/sound_fev/events_v3.json"


def fev_events():
    """{event: [[bank, wave stem], ...]} of every DS2 FMOD event bank in /sound/frpg2.fevbnd.dcx (frpg2_c1 ... c9, the DLC
    frpg2_c6_dlc, ...; FMOD 4.44 RIFF, tools/audio/fev44.py). Base-game banks name streams c<chr><id>, but the DLC bosses'
    banks use designer names (Burnt Ivory King 5000 -> armore04/05/06.wav) and some characters own no bank (Giant Lord):
    only the event says which bank and waves a sound id plays."""
    if FEV_INDEX.exists():
        return read_json(FEV_INDEX)
    sys.path.insert(0, str(ROOT / "tools/audio"))
    import fev44
    out = {}
    FEV_INDEX.parent.mkdir(parents=True, exist_ok=True)
    for e in Binder.from_path(fetch("/sound/frpg2.fevbnd.dcx")).entries:
        if not e.name.lower().endswith(".fev"):
            continue
        path = FEV_INDEX.parent / e.name
        path.write_bytes(e.data)
        try:
            parsed = fev44.parse(path)
        except ValueError:
            continue
        for name, files in parsed["events"].items():
            for f in files:
                parts = f.replace("\\", "/").split("/")
                # Waves can be grouped inside their bank: bank/frpg2_main/
                # player_m/c000005102_*.wav. The parent folder is not the bank.
                bank = parts[parts.index("bank") + 1] if "bank" in parts else parts[-2]
                out.setdefault(name, []).append([bank, Path(parts[-1]).stem])
    write_json(FEV_INDEX, out)
    return out


def fsb_of(bnd, out):
    """The FSB5 inside a DS2 sound binder, written next to the pack's work files."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        out.write_bytes(Binder.from_path(bnd).entries[0].data)
    return out


def streams(fsb):
    """{stream name: 1-based index} of an FSB5 bank."""
    first = subprocess.run([str(VGMSTREAM), "-m", str(fsb)], capture_output=True, text=True).stdout
    found = re.search(r"stream count: (\d+)", first)
    if not found:
        return {}  # empty / stub bank (the halberd mirror phantom's frpg2_c7310 is 334 bytes)
    count = int(found.group(1))
    names = {}
    for i in range(1, count + 1):
        text = first if i == 1 else subprocess.run([str(VGMSTREAM), "-m", "-s", str(i), str(fsb)], capture_output=True, text=True).stdout
        m = re.search(r"stream name: (.+)", text)
        if m:
            names[m.group(1).strip().lower()] = i
    return names


def variants(index, stem):
    """Streams of one sound: the exact name or its lettered random variants."""
    if stem in index:
        return [stem]
    return sorted(n for n in index if len(n) == len(stem) + 1 and n.startswith(stem) and n[-1].isalpha())


def build(chr_id, dst, out):
    src = SRC / chr_id
    out = staged(out)
    # every character bank the extraction fetched: its own, its animation character's (Charred Loyce -> c6880, the halberd
    # phantom -> c7300) or a family bank (roster sound_chr: frpg2_c5060 holds the Darklurker's c5061xxxxx streams);
    # streams carry the character's own id first, else the bank owner's
    paths = sorted((src / "files").glob("frpg2_c*.bnd"), key=lambda q: q.stem != f"frpg2_{chr_id}")
    banks = []
    for bank in paths:
        owner = bank.stem.split("_")[1]
        fsb = fsb_of(bank, src / "sound" / f"{bank.stem}.fsb")
        index = streams(fsb)
        if index:
            banks += [(fsb, index, chr_id[1:]), *([(fsb, index, owner[1:])] if owner != chr_id else [])]
    main = fsb_of(fetch("/sound/frpg2_main.bnd"), src / "sound" / "frpg2_main.fsb")
    banks.append((main, streams(main), "0000"))
    events, by_bank = fev_events(), {}

    def bank_streams(bank):  # (fsb, {stream: index}) of a bank an event names, fetched on first use
        if bank not in by_bank:
            try:
                by_bank[bank] = (fsb := fsb_of(fetch(f"/sound/{bank}.bnd"), src / "sound" / f"{bank}.fsb"), streams(fsb))
            except Exception:
                by_bank[bank] = (None, {})
        return by_bank[bank]
    prefixes = list(dict.fromkeys([chr_id[1:]] + [b.stem.split("_")[1][1:] for b in paths] + ["0000"]))
    clips, unresolved, wanted = {}, Counter(), {}
    for anim in read_json(src / "tae.json"):
        for e in anim["events"]:
            if e.get("part") != "snd" or e["type"] != 201:
                continue
            try:
                sid = int(str(e["params"].get("ID", "-1")).split("(")[0])
            except ValueError:
                continue
            files = []
            resolved_event = f'c{chr_id[1:]}{sid:05d}'
            for fsb, index, prefix in banks:
                names = variants(index, f"c{prefix}{sid:05d}")
                if names:
                    resolved_event = f'c{prefix}{sid:05d}'
                    for n in names:
                        target = f"{chr_id}__{n}.wav"
                        wanted[target] = (fsb, index[n])
                        files.append(target)
                    break
            for prefix in prefixes if not files else []:  # the FMOD event (DLC banks, bank-less characters)
                for bank, stem in events.get(f"c{prefix}{sid:05d}", []):
                    fsb, index = bank_streams(bank)
                    if stem in index:
                        target = f"{chr_id}__{bank}_{stem}.wav"
                        wanted[target] = (fsb, index[stem])
                        files.append(target)
                if files:
                    resolved_event = f'c{prefix}{sid:05d}'
                    break
            if not files:
                unresolved[sid] += 1
                continue
            cue = {"t": round(e["start"], 4), "event": resolved_event, "files": files, "volume": 1.0}
            # voices (8xxx) in a walk / jog / idle cycle fire every loop; play one crossing in four at half volume
            # (the same rule as DS3: "she keeps moaning at me", owner 2026-10-26)
            if 8000 <= sid < 9000 and LOCOMOTION(anim["id"]):
                cue.update(volume=0.5, chance=0.25)
            clips.setdefault(str(anim["id"]), []).append(cue)
    # sounds the source plays through its effects (FFX 75 actions -> FMOD event s<id:09d>): the TAE _sfx effects at
    # their event start and each shot's flight effect at its release (Demon of Song's bubbles, Mytha's magic loop)
    import dlse
    bullet_fx = {}
    for anim in read_json(src / "tae_ds3.json"):
        for e in anim["events"]:
            b = (e.get("ds2") or {}).get("bullet")
            if e["type"] == 2 and b:
                row = params("EnemyBulletParam").get(b, {})
                if row.get("bulletSfxId", 0) > 0:
                    bullet_fx.setdefault(anim["id"], []).append((e["start"], row["bulletSfxId"]))
    effect_cues = 0
    for anim in read_json(src / "tae.json"):
        fx = [(e["start"], int(e["params"].get("f1", 0))) for e in anim["events"]
              if e.get("part") == "sfx" and e["type"] == 2104 and int(e["params"].get("f1", 0)) > 0]
        for t, effect in fx + bullet_fx.get(anim["id"], []):
            for sid in dlse.effect_sounds(effect):
                files = []
                for bank, stem in events.get(f"s{sid:09d}", []):
                    fsb, index = bank_streams(bank) if bank != "frpg2_main" else (main, streams(main))
                    name = next((n for n in index if n.lower() == stem.lower()), None)  # event wave names vary in case
                    if name:
                        target = f"{chr_id}__{bank}_{name}.wav"
                        wanted[target] = (fsb, index[name])
                        files.append(target)
                if files:
                    clips.setdefault(str(anim["id"]), []).append({"t": round(t, 4), "event": f"s{sid:09d}", "files": files, "volume": 1.0})
                    effect_cues += 1
                else:
                    unresolved[f"s{sid}"] += 1
    for target, (fsb, stream) in sorted(wanted.items()):
        if not (out / target).exists():
            subprocess.run([str(VGMSTREAM), "-i", "-s", str(stream), "-o", str(out / target), str(fsb)], capture_output=True, check=True)
    for cues in clips.values():
        cues.sort(key=lambda c: c["t"])
    total = sum(len(v) for v in clips.values())
    report = {"source": chr_id, "model": dst, "banks": [p.stem for p in paths] + [main.stem], "layout": "DS2 FSB5, stream c<chr><id:05d>[variant], else the FMOD event's waves",
              "clips": clips, "effect_cues": effect_cues, "unresolved": {str(k): v for k, v in unresolved.most_common()},
              "coverage": round(total / max(1, total + sum(unresolved.values())), 3)}
    # The event layer exists for DS2 too: it carries quieter body/footstep layers
    # and combines waves which cannot be recovered by stream-name matching alone.
    fsbs = {p.stem: p for p in (src / 'sound').glob('*.fsb')}
    for bank, _ in {tuple(pair) for cue in (e for cues in clips.values() for e in cues)
                    for pair in events.get(cue['event'], [])}:
        fsb, _ = bank_streams(bank)
        if fsb:
            fsbs[bank] = fsb
    source_mix(report, out, sorted(FEV_INDEX.parent.glob('*.fev')), fsbs)
    write_json(out / "audio.json", report)
    print(f"{chr_id}: {total} sound cues in {len(clips)} clips, {len(wanted)} samples, {sum(unresolved.values())} unresolved, "
          f"coverage {report['coverage']:.0%}")
    return report


if __name__ == "__main__":
    build(*sys.argv[1:4])
