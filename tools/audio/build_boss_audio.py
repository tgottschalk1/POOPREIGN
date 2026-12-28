"""Build DS1 sound playback data for an imported boss from the user's own DARK SOULS REMASTERED install.

    tools/.venv/Scripts/python.exe tools/audio/build_boss_audio.py bosses/DarkSouls1/Gwyn

Reads the source character's TAE sound events (128/129), resolves each to an FMOD event in the
character's bank (frpg_/fdlc_<chr>) or the shared banks (frpg_main, fdlc_main), extracts the
referenced MP3 samples from the FSB4 banks and stages audio.json + samples under extracted/.
The Boss Lab DLL plays them at the boss's position in sync with its current animation
(Nightreign's Wwise banks are per-model and cannot hold DS1 FMOD sounds).
Native FMOD renders preserve event layers/gains and verify random-wave coverage.
Installation is a separate coordinator action (tools/audio/install_ds_audio.py).
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds1_fev
import ds1_fsb4
from ds_source_mix import source_mix, staged

ROOT = Path(__file__).resolve().parents[2]
DSR = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
TYPE_PREFIX = {0: 'a', 1: 'c', 5: 's', 8: 'c'}   # 8 = floor-material footstep: stone variant in frpg_main
# TAE placeholders the engine substitutes per character: 999999999 = the character's damage voice.
SPECIAL = {999999999: lambda chr4: f'c{chr4}99999'}


def read_json(path):
    return json.loads(re.sub(r'^\s*//.*$', '', Path(path).read_text(encoding='utf-8'), flags=re.M))


def banks_for(chr_id):
    names = [f'frpg_{chr_id}', f'fdlc_{chr_id}', 'frpg_main', 'fdlc_main']
    return [n for n in names if (DSR / 'sound' / f'{n}.fev').exists() and (DSR / 'sound' / f'{n}.fsb').exists()]


def main(folder, out=None):
    folder = Path(folder).resolve()
    boss = read_json(folder / 'boss.json')
    src, model = boss['source']['chr'], boss['spawn']['model']
    chr4 = src[1:]
    out = staged(out or ROOT / 'extracted/ds1/audio' / model)
    tae_json = ROOT / 'extracted/audio' / f'{src}_tae.json'
    if not tae_json.exists():
        tae_json.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(TOOL), 'tae-dump', str(DSR / 'chr' / f'{src}.anibnd.dcx'), 'DS1', '--json', str(tae_json)],
                       check=True, capture_output=True)
    converted = {a['id'] for a in read_json(folder / 'animations.json')['animations'] if a.get('converted', True)}
    banks = {b: ds1_fev.parse(DSR / 'sound' / f'{b}.fev') for b in banks_for(src)}
    samples = {}   # (bank, wave) -> mp3 file name
    clips, unresolved = {}, {}

    def resolve(kind, sid):
        name = SPECIAL[sid](chr4) if sid in SPECIAL else (f'{TYPE_PREFIX[kind]}{sid:09d}' if kind in TYPE_PREFIX else None)
        if not name:
            return None, []
        for bank, fev in banks.items():
            waves = fev['events'].get(name)
            if waves:
                return name, [tuple(w.split('/', 1)) for w in waves]
        return name, []

    for anim in json.loads(tae_json.read_text(encoding='utf-8')):
        if anim['id'] not in converted:
            continue
        for e in anim['events']:
            if e['type'] not in (128, 129):
                continue
            kind = int(re.match(r'-?\d+', e['params'].get('Sound Type', '-1'))[0])
            sid = int(e['params'].get('Sound ID', '-1'))
            name, waves = resolve(kind, sid)
            if not waves:
                unresolved[f'{kind}:{sid}'] = unresolved.get(f'{kind}:{sid}', 0) + 1
                continue
            files = []
            for bank, wave in waves:
                key = (bank, wave)
                if key not in samples:
                    samples[key] = f'{bank}__{Path(wave).stem}.mp3'
                files.append(samples[key])
            clips.setdefault(str(anim['id']), []).append({'t': round(e['start'], 4), 'event': name, 'files': files,
                                                         'volume': 0.55 if kind == 8 or name.endswith(('01001', '02001')) else 1.0})
    # Extract only the referenced samples, one bank at a time.
    for bank in {b for b, _ in samples}:
        if not (DSR / 'sound' / f'{bank}.fsb').exists():
            continue
        wanted = {w: f for (b, w), f in samples.items() if b == bank}
        for s in ds1_fsb4.samples(DSR / 'sound' / f'{bank}.fsb'):
            if s['name'] in wanted:
                (out / wanted[s['name']]).write_bytes(ds1_fsb4.unpad_mp3(s['bytes']))
    missing = [f for f in samples.values() if not (out / f).exists()]
    if missing:
        raise RuntimeError(f'Referenced samples not found in banks: {missing[:5]}')
    for clip in clips.values():
        clip.sort(key=lambda x: x['t'])
    report = {'source': src, 'model': model, 'banks': list(banks), 'clips': clips,
              'unresolved': dict(sorted(unresolved.items(), key=lambda kv: -kv[1]))}
    source_mix(report, out, [DSR / 'sound' / (b + '.fev') for b in banks],
               {p.stem: p for p in (DSR / 'sound').glob('*.fsb')})
    (out / 'audio.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f"{boss['id']}: {sum(len(v) for v in clips.values())} sound events in {len(clips)} clips, "
          f"{len(samples)} samples, unresolved {sum(unresolved.values())} -> {out}")
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    main(args.folder, args.out)
