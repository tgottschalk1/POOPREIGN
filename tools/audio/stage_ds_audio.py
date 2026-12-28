"""Audit/stage every installed DS audio rig; never installs or starts a game."""
import argparse
import copy
import json
import re
from pathlib import Path
import shutil
import sys

from ds_source_mix import ROOT, bank_data, digest, source_mix, staged, DSR, VERSION, PACK_VERSION
from ds_audio_metrics import stats
from probe_ds_audio import inventory, OUT


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def source_assets(game, source, events, files=()):
    if game == 'DarkSouls1':
        from build_boss_audio import banks_for
        return [DSR / 'sound' / (n + '.fev') for n in banks_for(source)], {p.stem: p for p in (DSR / 'sound').glob('*.fsb')}
    if game == 'DarkSouls3':
        src = ROOT / 'extracted/ds3/src' / source / 'files'
        banks = [src / ('fdp_' + source + '.fev')]
        sound = Path('C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS III/Game/sound')
        fsbs = {p.stem: p for p in sound.glob('*.fsb')}
        fsbs.update({p.stem: p for p in src.glob('*.fsb')})
        return banks, fsbs
    # Importing Soulstruct otherwise attempts to open an AppData log. Use the
    # existing workspace logging adapter, without changing user configuration.
    sys.path.insert(0, str(ROOT / 'tools/ds3'))
    from local_logging import configure
    configure()
    sys.path.insert(0, str(ROOT / 'tools/ds2'))
    from ds2_audio import fev_events, FEV_INDEX, fsb_of
    from ds2_common import fetch
    routes = fev_events()
    events = set(events) | {m.group(1) for name in files for m in re.finditer(r'(c\d{9})(?:[a-z])?\.', name)}
    banks = sorted(FEV_INDEX.parent.glob('*.fev'))
    needed = {bank for event in events for bank, _ in routes.get(event, [])}
    fsbs = {}
    for name in needed:
        fsbs[name] = fsb_of(fetch('/sound/' + name + '.bnd'),
                            ROOT / 'extracted/ds2/audio_banks' / (name + '.fsb'))
    return banks, fsbs


def main(models=None, retry_fallbacks=False):
    inventory()
    rows = read(OUT / 'inventory.json')
    done, results, failures = set(), [], []
    for row in rows:
        model = row['model']
        if model in done or models and model not in models:
            continue
        done.add(model)
        print('Staging', row['game'], row['folder'], model, flush=True)
        installed = ROOT / 'mod/audio' / model
        base = read(installed / 'audio.json')
        directory = staged(OUT / 'package/audio' / model)
        base_files = ['audio.json', *sorted({f for cues in base['clips'].values() for cue in cues for f in cue['files']})]
        base_hashes = {f: digest(installed / f) for f in base_files}
        receipt = OUT / 'models' / (model + '.json')
        receipt.parent.mkdir(parents=True, exist_ok=True)
        if receipt.exists():
            previous = read(receipt)
            if not (retry_fallbacks and previous.get('mix', {}).get('fallback_events')) and previous.get('mix', {}).get('cache_version') == VERSION and previous.get('mix', {}).get('pack_version') == PACK_VERSION and previous.get('base_hashes') == base_hashes and all((directory / f).exists() and digest(directory / f) == h for f, h in previous.get('staged_hashes', {}).items()):
                print('  validated cache', flush=True)
                results.append(previous)
                continue
        try:
            if row['game'] == 'DarkSouls1':
                from build_boss_audio import main as ds1_build
                pack = ds1_build(ROOT / 'bosses' / row['game'] / row['folder'], directory)
            else:
                pack = copy.deepcopy(base)
                for filename in base_files:
                    if filename != 'audio.json':
                        shutil.copyfile(installed / filename, directory / filename)
                banks, fsbs = source_assets(row['game'], base['source'], {e['event'] for cues in base['clips'].values() for e in cues}, base_files)
                source_mix(pack, directory, banks, fsbs, row['game'])
                (directory / 'audio.json').write_text(json.dumps(pack, indent=1), encoding='utf-8')
            after = stats(pack, directory, game=row['game'])
            stage_files = ['audio.json', *sorted({f for cues in pack['clips'].values() for e in cues for f in e['files']})]
            report = dict(**row, base_hashes=base_hashes, staged_hashes={f: digest(directory / f) for f in stage_files},
                          mix=pack['source_mix_audit'], after=after,
                          installed=False, gameplay_verified=False)
            receipt.write_text(json.dumps(report, indent=2))
            results.append(report)
            print(' ', pack['source_mix_audit']['rendered_events'], 'native events,',
                  len(pack['source_mix_audit']['fallback_events']), 'fallbacks,', len(stage_files)-1, 'files', flush=True)
        except Exception as error:
            failures.append(dict(**row, error=repr(error)))
            print('  FAILED', repr(error), flush=True)
        (OUT / 'stage_status.json').write_text(json.dumps(dict(models=[r['model'] for r in results], failures=failures), indent=2))
    if failures:
        raise SystemExit(f'{len(failures)} model staging failures; see stage_status.json')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+')
    parser.add_argument('--retry-fallbacks', action='store_true')
    args = parser.parse_args()
    main(args.models, args.retry_fallbacks)
