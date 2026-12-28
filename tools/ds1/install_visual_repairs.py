"""Coordinator-only installer for the reviewed DS1 model package.

Default is a read-only hash check. --install requires Nightreign closed, verifies
all files before copying, and keeps a backup. No build/regulation/DLL changes.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess

from stage_visual_repairs import ROOT, OUT, sha

MODELS = {'c9525', 'c9528', 'c5350', 'c2560', 'c5370'}


def checked_files():
    receipt = json.loads((OUT / 'receipt.json').read_text())
    files = []
    for relative, row in receipt['files'].items():
        target = (ROOT / relative).resolve()
        staged = (ROOT / row['staged']).resolve()
        if target.parent != ROOT / 'mod/chr' or target.name not in {f'{m}.chrbnd.dcx' for m in MODELS}:
            raise ValueError('Unexpected install destination')
        if not staged.is_relative_to(OUT / 'package/chr'):
            raise ValueError('Unexpected stage location')
        if sha(target) != row['base_sha256'] or sha(staged) != row['staged_sha256']:
            raise ValueError(f'{target.name}: base/stage changed; restage before installing')
        for guard, digest in row['guards'].items():
            path = (ROOT / guard).resolve()
            if path.parent != ROOT / 'mod/chr' or sha(path) != digest:
                raise ValueError(f'{target.name}: dependent installed texture/base changed')
        files.append((target, staged))
    if {p.stem.split('.')[0] for p, _ in files} != MODELS:
        raise ValueError('Incomplete reviewed package')
    return files


def closed():
    output = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq nightreign.exe', '/FO', 'CSV'], text=True)
    if 'nightreign.exe' in output.lower():
        raise RuntimeError('Nightreign is running; installation refused')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true')
    args = parser.parse_args()
    files = checked_files()
    if not args.install:
        print(f'PASS: {len(files)} staged character binders and installed bases match; no files installed')
        return
    closed()
    # Backups and receipt remain with the ignored source/staging evidence.
    backup = OUT / 'install_backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup.mkdir(parents=True)
    for target, _ in files:
        shutil.copy2(target, backup / target.name)
    files = checked_files()
    closed()
    copied = []
    try:
        for target, staged in files:
            copied.append(target)
            shutil.copy2(staged, target)
            if sha(target) != sha(staged):
                raise RuntimeError(f'{target.name}: copy verification failed')
    except Exception:
        for target in copied:
            shutil.copy2(backup / target.name, target)
        raise
    (backup / 'receipt.json').write_text(json.dumps({'status': 'INSTALLED_GAMEPLAY_PENDING',
        'files': {str(p.relative_to(ROOT)): sha(p) for p, _ in files}}, indent=2) + '\n')
    print(f'Installed {len(files)} visual binders; backup: {backup}')


if __name__ == '__main__':
    main()
