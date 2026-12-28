"""Coordinator-only DS audio installer. Default is a hash-checked dry run.

  tools/.venv/Scripts/python.exe tools/audio/install_ds_audio.py --install

Only files listed in staged model receipts are copied into mod/audio/. Existing
referenced files must still match the audited base (or desired final hash).
No DLL, character, regulation, controller or encounter installation is involved.
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess

from ds_source_mix import ROOT, digest, PACK_VERSION
from probe_ds_audio import OUT


def closed():
    result = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, check=True)
    if any(line.lower().startswith('"nightreign.exe",') for line in result.stdout.splitlines()):
        raise RuntimeError('Nightreign is running; coordinator must close the game before installation')


def plan(models=None):
    receipts = sorted((OUT / 'models').glob('*.json'))
    if not receipts:
        raise ValueError('No staged model receipts; run stage_ds_audio.py first')
    changes, selected = [], []
    for receipt in receipts:
        row = json.loads(receipt.read_text())
        model = row['model']
        if models and model not in models:
            continue
        if row.get('mix', {}).get('pack_version') != PACK_VERSION:
            raise ValueError('Staged model uses an older audio pipeline: ' + model)
        if not model.startswith('c') or not model[1:].isdigit():
            raise ValueError('Unsafe model: ' + model)
        selected.append(model)
        target_dir = ROOT / 'mod/audio' / model
        stage_dir = OUT / 'package/audio' / model
        # Check all referenced base files as well as each replacement destination.
        # New native WAV names are never allowed to overwrite unrelated files.
        for name, expected in row['base_hashes'].items():
            target = target_dir / name
            current = digest(target) if target.exists() else None
            if current not in (expected, row['staged_hashes'].get(name)):
                raise ValueError('Audited base changed: ' + str(target))
        for name, desired in row['staged_hashes'].items():
            if Path(name).name != name:
                raise ValueError('Unsafe staged sample path: ' + name)
            source, target = stage_dir / name, target_dir / name
            if not source.is_file() or digest(source) != desired:
                raise ValueError('Staged file changed: ' + str(source))
            current = digest(target) if target.exists() else None
            if current is not None and current not in (row['base_hashes'].get(name), desired):
                raise ValueError('Destination changed outside audited base: ' + str(target))
            if current != desired:
                changes.append(dict(model=model, name=name, source=str(source), target=str(target),
                                    previous=current, desired=desired))
    if models and set(models) != set(selected):
        raise ValueError('Requested models without receipts: ' + repr(set(models) - set(selected)))
    # An unfiltered install requires every audited rig to have a staged receipt.
    if not models:
        inventory = json.loads((OUT / 'inventory.json').read_text())
        missing = {r['model'] for r in inventory} - set(selected)
        if missing:
            raise ValueError('Incomplete staging: ' + repr(sorted(missing)))
    return selected, changes


def main(install=False, models=None):
    if install:
        closed()
    selected, changes = plan(models)
    result = dict(installed=False, models=selected, changes=changes)
    if install and changes:
        backup = OUT / ('install-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir()
        result['backup'] = str(backup)
        # Samples first; switch cue JSON only after its referenced samples exist.
        changes.sort(key=lambda row: row['name'] == 'audio.json')
        for row in changes:
            closed()
            target = Path(row['target'])
            if (digest(target) if target.exists() else None) != row['previous']:
                raise ValueError('Concurrent destination edit: ' + str(target))
            if digest(row['source']) != row['desired']:
                raise ValueError('Concurrent staging edit: ' + row['source'])
            if target.exists():
                saved = backup / row['model'] / row['name']
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.ds-audio-tmp')
            shutil.copyfile(row['source'], temporary)
            os.replace(temporary, target)
        result['installed'] = True
        (backup / 'receipt.json').write_text(json.dumps(result, indent=2))
    (OUT / ('install_receipt.json' if install else 'install_plan.json')).write_text(json.dumps(result, indent=2))
    print(('Installed' if install else 'Dry run:'), len(selected), 'DS rigs,', len(changes), 'changed files')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--models', nargs='+')
    args = parser.parse_args()
    main(args.install, args.models)
