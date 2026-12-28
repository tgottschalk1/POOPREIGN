"""Offline TXTP selector expansion and source-level audio measurements.

TXTP is postfix: each group consumes the preceding N streams/groups. Expand
only active random branches, retaining layers, delays, envelopes and continuous
sequences. Large independent layer products use deterministic coverage (every
branch option, not every cross-product); record that approximation explicitly.
"""
from collections import Counter, defaultdict
from itertools import product
import math
import re
import hashlib

import numpy as np
from scipy.io import wavfile

GROUP = re.compile(r"^(\s*group\s*=\s*)(-?)([RSL])(\d+)(?:>(\d+|-))?(.*)$")
AUTO = re.compile(r"# \* master volume: auto \(([-+\d.eE]+)dB\)")
MAX_PRODUCTS = 128


def variants(text):
    lines = text.splitlines()
    stack, notes = [], []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith('#') or stripped.startswith('commands ='):
            continue
        match = GROUP.match(line)
        if not match:
            if stripped.startswith('group'):
                raise ValueError('Unsupported TXTP group: ' + line)
            stack.append([{}])
            continue
        _, position, kind, count, selection, _ = match.groups()
        count = int(count)
        if position != '-' or count < 1 or count > len(stack):
            raise ValueError('Unsupported TXTP group position/count: ' + line)
        children = stack[-count:]
        del stack[-count:]
        if kind == 'R':
            choices = [{**child, i: option} for option, plans in enumerate(children, 1) for child in plans]
            if selection == '-':
                notes.append('Continuous random group: variants select each child with original loop/delay commands')
        else:
            if kind == 'S' and selection is not None:
                raise ValueError('Step sequence requires ordered event playback in src/lab/audio.cpp; not randomized')
            combinations = math.prod(len(c) for c in children)
            if combinations <= MAX_PRODUCTS:
                combinations = product(*children)
            else:
                notes.append('Independent layer product covered cyclically; every child variant retained, not every combination')
                combinations = ([c[j % len(c)] for c in children] for j in range(max(map(len, children))))
            choices = [dict(pair for child in combination for pair in child.items()) for combination in combinations]
        stack.append(choices)
    if len(stack) != 1:
        raise ValueError(f'Expected one TXTP root, got {len(stack)}')
    output = []
    for plan in stack[0]:
        rewritten = list(lines)
        for i, choice in plan.items():
            match = GROUP.match(lines[i])
            prefix, position, kind, count, _, tail = match.groups()
            rewritten[i] = f'{prefix}{position}{kind}{count}>{choice}{tail}'
        output.append(('\n'.join(rewritten) + '\n', plan))
    auto = AUTO.search(text)
    return output, -float(auto[1]) if auto else 0.0, sorted(set(notes))


def db(value):
    return round(20 * math.log10(max(float(value), 1e-12)), 4)


def samples(path):
    rate, data = wavfile.read(path)
    if data.dtype.kind in 'iu':
        data = data.astype(np.float64) / (2 ** (data.dtype.itemsize * 8 - 1))
    else:
        data = data.astype(np.float64)
    if not np.all(np.isfinite(data)) or data.size == 0:
        raise ValueError('Invalid/empty rendered WAV: ' + str(path))
    return rate, data


def measure(path):
    rate, data = samples(path)
    return dict(rms_dbfs=db(np.sqrt(np.mean(data * data))), peak_dbfs=db(np.max(np.abs(data))),
                seconds=round(len(data) / rate, 4))


def pack_stats(pack, directory):
    uses = Counter()
    expected = Counter()
    events = defaultdict(list)
    for clip, cues in pack['clips'].items():
        for cue in cues:
            for name in cue['files']:
                uses[name] += 1
                expected[name] += 1 / len(cue['files'])
            events[cue.get('event', '')].append((clip, cue))
    for name, cue in pack.get('events', {}).items():
        for filename in cue['files']:
            uses.setdefault(filename, 0)
    stats = {name: measure(directory / name) for name in sorted(uses)}
    rows = {}
    for name, cues in events.items():
        levels = [stats[f]['rms_dbfs'] + db(cue.get('volume', 1)) for _, cue in cues for f in cue['files']]
        peaks = [stats[f]['peak_dbfs'] + db(cue.get('volume', 1)) for _, cue in cues for f in cue['files']]
        rows[name] = dict(slots=len(cues), clips=len(set(c for c, _ in cues)),
                          max_slots_per_clip=max(Counter(c for c, _ in cues).values()),
                          rms_dbfs=round(float(np.median(levels)), 4), peak_dbfs=max(peaks),
                          files=len({f for _, cue in cues for f in cue['files']}))
    return dict(distinct_files=len(uses), max_slots_per_file=max(uses.values(), default=0),
                distinct_pcm_hashes=len({hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in uses}),
                max_expected_slots_per_file=round(max(expected.values(), default=0), 4),
                events=rows, wavs=stats)


def level_pack(pack, directory):
    """Preserve attack levels; tame only measured frequent movement/body layers.

    05xxx is the shared ER body/movement family, observed in all flagged rigs.
    Also admit events actually used in locomotion clips (<3000), never voices
    (08xxx). Require >=32 slots and >=4 in one clip. An outlier exceeds the
    median 06xxx attack event by 3 dB; aim for reference-3 dB, capped at -9 dB.
    """
    before = pack_stats(pack, directory)
    rows = before['events']
    attacks = [row['rms_dbfs'] for event, row in rows.items()
               if event.startswith('Play_c') and 6000 <= int(event[6:]) % 100000 < 7000]
    reference = float(np.median(attacks)) if attacks else None
    locomotion = {cue['event'] for clip, cues in pack['clips'].items() if int(clip) % 1000000 < 3000 for cue in cues}
    outliers, attenuation = [], {}
    for event, row in rows.items():
        family = int(event[6:]) % 100000 if re.fullmatch(r'Play_c\d+', event) else -1
        frequent = row['slots'] >= 32 and row['max_slots_per_clip'] >= 4
        if reference is None or not frequent or row['rms_dbfs'] <= reference + 3:
            continue
        body = 5000 <= family < 6000 or (event in locomotion and not 8000 <= family < 9000)
        reduction = min(9.0, row['rms_dbfs'] - (reference - 3)) if body else 0.0
        outliers.append(dict(event=event, **row, body_layer=body, attenuation_db=round(reduction, 4)))
        if reduction:
            attenuation[event] = reduction
    for cues in pack['clips'].values():
        for cue in cues:
            if cue['event'] in attenuation:
                reduction = attenuation[cue['event']]
                cue['volume'] *= 10 ** (-reduction / 20)
                cue['body_attenuation_db'] = round(reduction, 4)
    return dict(attack_reference_dbfs=reference, outliers=outliers,
                source_levels=before, after=pack_stats(pack, directory))


def pcm_event(rendered):
    """Move a common source gain into the cue; preserve relative layer levels.

    Float decode avoids clipping intermediate mixes. Shared headroom keeps all
    PCM16 variants below full scale; compensate in the cue, without normalizing
    source events against one another.
    """
    gain = max(10 ** (row['source_db'] / 20) for row in rendered)
    headroom = max(1.0, *(np.max(np.abs(samples(row['path'])[1])) *
                         10 ** (row['source_db'] / 20) / gain / .98 for row in rendered))
    for row in rendered:
        rate, data = samples(row['path'])
        data *= 10 ** (row['source_db'] / 20) / gain / headroom
        wavfile.write(row['path'], rate, np.round(data * 32767).astype(np.int16))
    return float(gain * headroom)
