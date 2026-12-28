"""Render DS FMOD events offline, retaining source layers, gains and wave choices.

Uses the owner's FMOD Ex DLLs, never a game process or audio device. Rendered
assets and caches must remain below extracted/. FMOD's source distance parameter
uses its near-field default; the DLL continues to supply positional attenuation.
Selection coverage is checked from native SOUNDDEF_START callbacks, rather than
assuming repeated renders produced different source samples.
"""
from collections import Counter
from functools import lru_cache
import ctypes as c
import hashlib
import json
import math
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

import numpy as np
from scipy.io import wavfile

import ds1_fev
import fev44
from render_fmod_events import Renderer, P, I
from ds_fmod_metadata import DSR, inspect

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'extracted/ds_audio/source_mix_v1'
CALLBACK = c.WINFUNCTYPE(I, P, I, P, P, P)
VERSION = 2
PACK_VERSION = 3


def staged(path):
    path = Path(path).resolve()
    if not path.is_relative_to((ROOT / 'extracted').resolve()):
        raise ValueError('DS audio generation requires an extracted/ destination')
    path.mkdir(parents=True, exist_ok=True)
    return path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class SourceRenderer(Renderer):
    def __init__(self):
        super().__init__(DSR)
        self.available = {}
        self.started = []
        self.index_map = {}
        self.callback = CALLBACK(self.on_callback)
        self.event.FMOD_Event_SetCallback.argtypes = [P, CALLBACK, P]

    def on_callback(self, event, kind, first, second, userdata):
        if kind == 1:
            definition, index = c.cast(first, c.c_char_p).value.decode('latin1'), int(second or 0)
            self.started.append((definition, self.index_map.get(definition, {}).get(index, index)))
        return 0

    def groups(self, project):
        # Bank structure is unchanged across opens for the same render request.
        if not self.available:
            self.available = super().groups(project)
        return self.available

    def call(self, name, *args):
        if name == 'Event_Start':
            self.started = []
            code = self.event.FMOD_Event_SetCallback(args[0], self.callback, None)
            if code:
                raise RuntimeError(f'FMOD SetCallback: {code}')
        return super().call(name, *args)


@lru_cache(maxsize=256)
def bank_data(path):
    path = Path(path)
    try:
        parsed = ds1_fev.parse(path) if path.read_bytes()[:4] == b'FEV1' else fev44.parse(path)
    except ValueError as error:
        if not str(error).endswith(': no wave entries'):
            raise
        return dict(events={}, event_definitions={}, definitions={}, definition_weights={})
    return parsed


@lru_cache(maxsize=256)
def silent_wave(fsb, filename, stream=None):
    """Authenticate blank choices whose designer filename does not say 'blank'."""
    fsb = Path(fsb)
    from ds_audio_metrics import measure
    if fsb.read_bytes()[:4] != b'FSB4':
        if stream is None:
            return False
        vgm = ROOT / 'tools/vgmstream/vgmstream-cli.exe'
        meta = subprocess.run([str(vgm), '-m', '-s', str(stream), str(fsb)], capture_output=True, text=True, check=True).stdout
        found = re.search(r'stream name: (.+)', meta)
        if not found or Path(found[1].strip()).stem.lower() != Path(filename).stem.lower():
            return False
        with tempfile.TemporaryDirectory(dir=ROOT / 'extracted/ds_audio') as work:
            path = Path(work) / 'source.wav'
            subprocess.run([str(vgm), '-i', '-s', str(stream), '-o', str(path), str(fsb)], capture_output=True, check=True)
            return measure(path)['peak_dbfs'] <= -200
    import ds1_fsb4
    for sample in ds1_fsb4.samples(fsb):
        if Path(sample['name']).stem.lower() == Path(filename).stem.lower():
            with tempfile.TemporaryDirectory(dir=ROOT / 'extracted/ds_audio') as work:
                path = Path(work) / 'source.mp3'
                path.write_bytes(ds1_fsb4.unpad_mp3(sample['bytes']))
                return measure(path)['peak_dbfs'] <= -200
    return False


def weight_samples(parsed, definitions, samples):
    weights = []
    weighting = 'unresolved layer-product weights; native combinations retained'
    if len(definitions) == 1 and all(len(s['selection']) == 1 for s in samples):
        values = parsed['definition_weights'][definitions[0]]
        divisor = math.gcd(*values)
        reduced = [v // max(divisor, 1) for v in values]
        counts = Counter(s['selection'][0][1] for s in samples)
        multiplier = math.lcm(*counts.values()) if counts else 1
        if sum(reduced) * multiplier <= 2000:
            weights = [reduced[s['selection'][0][1]] * multiplier // counts[s['selection'][0][1]] for s in samples]
            weighting = 'exact single-definition source weights (duplicated filenames)'
    for sample, weight in zip(samples, weights or [1] * len(samples)):
        sample['weight'] = weight
    return weighting


def render_event(bank, name, fsbs, max_attempts=48):
    """Cache by original FEV+FSB hashes; require every declared wave choice.

    Layer products use observed native combinations. All constituent wave choices
    must be covered; no exponential cross-product or exact weighting is claimed.
    Unrenderable/conditional/long-running events stay explicit failures.
    """
    bank = Path(bank).resolve()
    parsed = bank_data(bank)
    definitions = parsed['event_definitions'].get(name, [])
    required = {(d, i) for d in definitions for i in range(len(parsed['definitions'][d]))}
    # Preserve waveform order: callbacks report the original definition entry index.
    if not required:
        return dict(status='unresolved', reason='No source waveform definitions', event=name)
    needed = set(inspect(bank)[name]['wave_banks'])
    logical_banks = set()
    for d in definitions:
        for wav in parsed['definitions'][d]:
            parts = wav.replace('\\', '/').split('/')
            logical_banks.add(parts[parts.index('bank') + 1] if 'bank' in parts else parts[parts.index('bank_dlc') + 1] if 'bank_dlc' in parts else parts[0])
    if not needed:
        needed = logical_banks
    missing = sorted(n for n in needed if n not in fsbs)
    if missing:
        return dict(status='unresolved', reason='Missing source FSB banks: ' + ', '.join(missing), event=name)
    fingerprint = dict(version=VERSION, bank=digest(bank), fsbs={n: digest(fsbs[n]) for n in sorted(needed)},
                       event=name, attempts=max_attempts, library=digest(DSR / 'fmod_event64.dll'))
    key = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    out = staged(CACHE / key)
    receipt = out / 'render.json'
    if receipt.exists():
        previous = json.loads(receipt.read_text())
        if previous['status'] == 'rendered' and all((out / f['file']).exists() and digest(out / f['file']) == f['sha256'] for f in previous.get('samples', [])):
            previous['weighting'] = weight_samples(parsed, definitions, previous['samples'])
            return dict(previous, directory=str(out))
    # Only private staging copies are exposed to FMOD. Source installations are read-only.
    local_bank = out / bank.name
    shutil.copyfile(bank, local_bank)
    for n in needed:
        target = out / (n + '.fsb')
        if not target.exists():
            # Avoid multiplying the much larger banks across event cache entries.
            try:
                target.hardlink_to(Path(fsbs[n]).resolve())
            except OSError:
                shutil.copyfile(fsbs[n], target)
    renderer = SourceRenderer()
    samples, observed, signatures, failures = [], set(), Counter(), []
    reordered = False
    for attempt in range(max_attempts):
        # Source sequence selectors restart at their first entry whenever a new
        # offline system opens. Rotate whole wave records in the PRIVATE FEV to
        # expose otherwise unreachable entries, retaining each record's weight,
        # bank/index and all surrounding layer/event settings. Restore callback
        # indices to original source ordinals for coverage and weighting.
        if attempt >= max_attempts // 2 and len(definitions) == 1 and required - observed:
            definition, first_index = sorted(required - observed)[0]
            ranges = parsed['definition_ranges'][definition]
            if all(a[1] == b[0] for a, b in zip(ranges, ranges[1:])):
                order = list(range(first_index, len(ranges))) + list(range(first_index))
                original = bank.read_bytes()
                entries = b''.join(original[ranges[i][0]:ranges[i][1]] for i in order)
                changed = original[:ranges[0][0]] + entries + original[ranges[-1][1]:]
                assert len(changed) == len(original)
                local_bank.write_bytes(changed)
                renderer.index_map[definition] = dict(enumerate(order))
                reordered = True
        target = out / f'{name}_{attempt:02d}.wav'
        silent = False
        try:
            renderer.render(local_bank, name, target)
        except ValueError as error:
            # A real blank waveform is one of DS1's random choices, not a decoder error.
            if str(error).startswith('Silent decoded event') and renderer.started:
                silent = True
            else:
                failures.append(str(error))
                break
        except (RuntimeError, KeyError) as error:
            failures.append(str(error))
            break
        selection = tuple(sorted(set(renderer.started)))
        if not selection or any(item not in required for item in selection):
            failures.append('Native definition/entry mapping differs from parsed table: ' + repr(selection))
            break
        if silent:
            # Reject silent renders of nonblank streams (conditional routing / unsupported decode).
            selected_waves = [parsed['definitions'][d][i].lower() for d, i in selection]
            def is_silent(d, i, w):
                parts = w.replace('\\', '/').split('/')
                owner = parts[parts.index('bank') + 1] if 'bank' in parts else parts[parts.index('bank_dlc') + 1] if 'bank_dlc' in parts else parts[0]
                actual = owner if owner in needed else next(iter(needed)) if len(needed) == 1 else None
                stream = parsed.get('definition_indices', {}).get(d, [None] * len(parsed['definitions'][d]))[i]
                return 'blank' in w or 'silence' in w or actual is not None and silent_wave(fsbs[actual], parts[-1], stream)
            if not all(is_silent(d, i, w) for (d, i), w in zip(selection, selected_waves)):
                failures.append('Silent native playback of nonblank wave: ' + repr(selected_waves))
                break
        observed.update(selection)
        signatures[selection] += 1
        # Keep two native draws per waveform combination for pitch/gain variation.
        if signatures[selection] <= 2:
            rate, pcm = wavfile.read(target)
            if not len(pcm):
                raise ValueError('Empty native render')
            # Strip only the initial mixer latency; keep source-internal delays intact.
            # No sample-wise normalization or gain compensation is performed.
            samples.append(dict(file=target.name, sha256=digest(target), silent=silent,
                                selection=[list(s) for s in selection], seconds=len(pcm) / rate))
        else:
            target.unlink()
        if observed == required and min(signatures.values()) >= 2:
            break
    complete = observed == required and not failures
    # Filename duplication preserves source weights with the existing uniform RNG.
    weighting = weight_samples(parsed, definitions, samples)
    result = dict(status='rendered' if complete else 'incomplete', event=name,
                  fingerprint=fingerprint, attempts=attempt + 1, samples=samples,
                  required=[list(s) for s in sorted(required)], observed=[list(s) for s in sorted(observed)],
                  missing=[list(s) for s in sorted(required - observed)], failures=failures,
                  private_wave_rotation=reordered,
                  weighting=weighting,
                  limitation='Native constituent wave coverage; layered combination weights/no-repeat and live parameters remain unsupported')
    receipt.write_text(json.dumps(result, indent=2))
    # Remove staged bank links after rendering; cache contains decoded assets + provenance only.
    for p in [local_bank, *(out / (n + '.fsb') for n in needed)]:
        p.unlink(missing_ok=True)
    return dict(result, directory=str(out))


def balance_movement(pack, directory, game):
    """Owner mix policy: only measured, frequent movement outliers, at most -9 dB."""
    from ds_audio_metrics import stats
    measured = stats(pack, directory, game=game)
    reference = measured['attack_reference_dbfs']
    movement = set()
    for clip, cues in pack['clips'].items():
        local = int(clip) % 1000000
        loco = int(clip) < 200000 and int(clip) % 100000 // 10000 in (0, 1, 3, 4, 6, 7) if game == 'DarkSouls2' else local < 3000
        if loco:
            movement.update(e['event'] for e in cues)
    reductions = {}
    for event, row in measured['events'].items():
        if not re.fullmatch(r'c\d{9}', event) or reference is None:
            continue
        family = int(event[1:]) % 100000
        body = (family < 5000 if game == 'DarkSouls1' else 6000 <= family < 7000 if game == 'DarkSouls2' else 5000 <= family < 6000)
        eligible = 1000 <= family < 3000 or body and event in movement
        if eligible and row['slots'] >= 32 and row['max_slots_per_clip'] >= 4 and row['rms_dbfs'] > reference + 3:
            reductions[event] = round(min(9.0, row['rms_dbfs'] - (reference - 3)), 4)
    for cues in pack['clips'].values():
        for cue in cues:
            if cue['event'] in reductions:
                reduction = reductions[cue['event']]
                cue['volume'] *= 10 ** (-reduction / 20)
                cue['owner_movement_attenuation_db'] = reduction
    return dict(attack_reference_dbfs=reference, attenuation_db=reductions,
                rule='Movement > attack median +3 dB, >=32 slots and >=4/clip; target attack median -3 dB, reduction capped at 9 dB')


def source_mix(pack, directory, banks, fsbs, game=None):
    directory = staged(directory)
    game = game or ('DarkSouls2' if pack['model'].startswith('c64') else 'DarkSouls3' if pack['model'].startswith('c63') else 'DarkSouls1')
    bankmap = {}
    metadata = {}
    for path in banks:
        parsed = bank_data(path)
        # First event bank with a matching event wins (same ownership order as resolver).
        for name in parsed['events']:
            bankmap.setdefault(name, path)
        metadata[str(path)] = None
    aliases = {}
    for cues in pack['clips'].values():
        for cue in cues:
            name = cue['event']
            if name in bankmap:
                continue
            choices = {m.group(1) for filename in cue['files'] for m in re.finditer(r'(c\d{9})(?:[a-z])?\.', filename)
                       if m.group(1) in bankmap and m.group(1)[-5:] == name[-5:]}
            if len(choices) == 1:
                aliases[name] = choices.pop()
    renders, fallback = {}, {}
    for name in sorted({e['event'] for cues in pack['clips'].values() for e in cues}):
        native_name = aliases.get(name, name)
        if native_name not in bankmap:
            fallback[name] = 'Event not present in available FEV banks'
            continue
        render = render_event(bankmap[native_name], native_name, fsbs)
        renders[name] = render
        if render['status'] != 'rendered':
            fallback[name] = render.get('reason', render.get('failures') or ('Missing native wave choices: ' + repr(render.get('missing'))))
            continue
        for sample in render['samples']:
            shutil.copyfile(Path(render['directory']) / sample['file'], directory / ('native_' + sample['file']))
    for cues in pack['clips'].values():
        for cue in cues:
            name = cue['event']
            native_name = aliases.get(name, name)
            render = renders.get(name, {})
            if render.get('status') == 'rendered':
                cue['files'] = ['native_' + s['file'] for s in render['samples'] for _ in range(s['weight'])]
                cue['source_mix'] = 'FMOD native layers/gains, wave-coverage checked'
                if native_name != name:
                    cue['source_event'] = native_name
            elif native_name in bankmap:
                key = str(bankmap[native_name])
                if metadata[key] is None:
                    metadata[key] = inspect(bankmap[native_name])
                props = metadata[key].get(native_name)
                if props:
                    cue['volume'] *= props['volume']
                    cue['source_event_gain'] = props['volume']
                    pitch, random = props['pitch_semitones'], props['pitch_randomization_semitones']
                    cue['pitch_min'] = 2 ** ((pitch - random) / 12)
                    cue['pitch_max'] = 2 ** ((pitch + random) / 12)
    pack['audio_pipeline_version'] = PACK_VERSION
    balance = balance_movement(pack, directory, game)
    pack['source_mix_audit'] = dict(rendered_events=sum(r['status'] == 'rendered' for r in renders.values()),
                                    fallback_events=fallback, cache_version=VERSION,
                                    pack_version=PACK_VERSION, movement_balance=balance,
                                    limitations='Single-definition weights preserved; layered weights/no-repeat, live switches, distance curves and event concurrency limits remain unsupported')
    (directory / 'source_mix.json').write_text(json.dumps(renders, indent=2))
    return pack
