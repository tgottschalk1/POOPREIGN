"""Offline levels/exposure audit of DS packs (including MP3), without normalization."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[2]
VGM = ROOT / 'tools/vgmstream/vgmstream-cli.exe'


def db(x):
    return round(20 * math.log10(max(float(x), 1e-12)), 4)


def measure(path):
    path = Path(path)
    if path.suffix.lower() == '.wav':
        rate, data = wavfile.read(path)
    else:
        with tempfile.TemporaryDirectory(dir=ROOT / 'extracted/ds_audio') as scratch:
            decoded = Path(scratch) / 'decoded.wav'
            subprocess.run([str(VGM), '-i', '-o', str(decoded), str(path)], capture_output=True, check=True)
            rate, data = wavfile.read(decoded)
    if data.dtype.kind in 'iu':
        data = data.astype(np.float64) / (2 ** (data.dtype.itemsize * 8 - 1))
    if not data.size or not np.all(np.isfinite(data)):
        raise ValueError('Invalid PCM: ' + str(path))
    return dict(rms_dbfs=db(np.sqrt(np.mean(data * data))), peak_dbfs=db(np.max(np.abs(data))),
                seconds=round(len(data) / rate, 5), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def stats(pack, directory, cache=None, game=None):
    uses, expected, events = Counter(), Counter(), defaultdict(list)
    for clip, cues in pack['clips'].items():
        for cue in cues:
            uses.update(set(cue['files']))
            for name in cue['files']:
                expected[name] += cue.get('chance', 1) / len(cue['files'])
            events[cue['event']].append((clip, cue))
    names = sorted(uses)
    if cache is None:
        with ThreadPoolExecutor(max_workers=6) as pool:
            cache = dict(zip(names, pool.map(measure, [directory / n for n in names])))
    rows = {}
    for name, cues in events.items():
        levels = [cache[f]['rms_dbfs'] + db(e.get('volume', 1)) for _, e in cues for f in e['files']]
        rows[name] = dict(slots=len(cues), files=len({f for _, e in cues for f in e['files']}),
                          max_slots_per_clip=max(Counter(c for c, _ in cues).values()),
                          rms_dbfs=db(math.sqrt(float(np.mean([10 ** (level / 10) for level in levels])))),
                          max_peak_dbfs=max(cache[f]['peak_dbfs'] + db(e.get('volume', 1)) for _, e in cues for f in e['files']))
    # Numeric families are shared by the character banks, not by s<effect> events.
    # DS1's 05xxx are voices, DS2's 06xxx are frequently armour/body sounds.
    # Do not mistake either for the attack reference and report a false step outlier.
    lo, hi = (7000, 8000) if game == 'DarkSouls2' else (6000, 8000) if game == 'DarkSouls3' else (4000, 5000)
    attacks = [r['rms_dbfs'] for e, r in rows.items() if e.startswith('c') and e[1:].isdigit() and lo <= int(e[1:]) % 100000 < hi]
    attack = float(np.median(attacks)) if attacks else None
    steps = [r['rms_dbfs'] for e, r in rows.items() if e.startswith('c') and e[1:].isdigit() and 1000 <= int(e[1:]) % 100000 < 4000]
    step = float(np.median(steps)) if steps else None
    reference = float(np.median([r['rms_dbfs'] for r in cache.values()])) if cache else -240
    return dict(distinct_files=len(uses), unique_file_hashes=len({r['sha256'] for r in cache.values()}),
                max_slots_per_file=max(uses.values(), default=0),
                max_expected_slots_per_file=round(max(expected.values(), default=0), 4),
                file_slots=dict(uses), expected_file_selections=dict(expected),
                single_file_events=[e for e, r in rows.items() if r['files'] == 1],
                attack_reference_dbfs=attack, footstep_reference_dbfs=step,
                footstep_minus_attack_db=round(step - attack, 4) if step is not None and attack is not None else None,
                file_outliers=[n for n, r in cache.items() if r['rms_dbfs'] > reference + 9],
                frequent_loud_events=[e for e, r in rows.items() if attack is not None and r['slots'] >= 32 and r['max_slots_per_clip'] >= 4 and r['rms_dbfs'] > attack + 3],
                events=rows, samples=cache)


def main():
    from probe_ds_audio import OUT, inventory
    inventory()
    rows = json.loads((OUT / 'inventory.json').read_text())
    done = set()
    for row in rows:
        model = row['model']
        if model in done:
            continue
        done.add(model)
        target = OUT / 'before' / (model + '.json')
        target.parent.mkdir(parents=True, exist_ok=True)
        packfile = ROOT / 'mod/audio' / model / 'audio.json'
        raw = packfile.read_bytes()
        if target.exists() and json.loads(target.read_text()).get('metrics_version') == 3 and json.loads(target.read_text()).get('pack_sha256') == hashlib.sha256(raw).hexdigest():
            continue
        pack = json.loads(raw)
        previous = json.loads(target.read_text()) if target.exists() else None
        cached = previous['samples'] if previous and previous.get('pack_sha256') == hashlib.sha256(raw).hexdigest() else None
        report = stats(pack, packfile.parent, cache=cached, game=row['game'])
        # Inventory counts are nested: its 'events'/'files' keys would overwrite the per-event table.
        report.update(pack_sha256=hashlib.sha256(raw).hexdigest(), metrics_version=3, inventory=row)
        target.write_text(json.dumps(report, indent=2))
        print(model, report['distinct_files'], 'files', 'step-attack', report['footstep_minus_attack_db'],
              'frequent loud', report['frequent_loud_events'], flush=True)


if __name__ == '__main__':
    main()
