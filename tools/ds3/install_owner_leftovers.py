"""Coordinator installer. Default checks staged files and all input hashes only.

After --install, rebuild the combined regulation and preserve/reinstall the
native plan. This helper never builds a DLL, launches a game, or changes saves.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/ds_leftovers_20261213'


def sha(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def inside(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f'Path escapes repository: {relative}')
    return path


def allowed(path):
    relative = path.relative_to(ROOT).as_posix()
    if path.parent == ROOT / 'mod/chr':
        return path.name.split('.')[0].split('_')[0] in {'c2520', 'c2560', 'c6300', 'c6310', 'c6322', 'c6344', 'c6398'} and path.suffix == '.dcx'
    if path.parent == ROOT / 'mod/audio/c6398':
        return True
    if relative in {'mod/sfx/sfxbnd_c6398.ffxbnd.dcx', 'mod/sfx/sfxbnd_c6322.ffxbnd.dcx'}:
        return True
    if path.parent == ROOT / 'bosses/DarkSouls1/Assassin':
        return path.name == 'params.json'
    if path.parent == ROOT / 'bosses/DarkSouls3/PusOfMan':
        return path.name == 'animations.json'
    if path.parent in {ROOT / ('bosses/' + name) for name in (
            'DarkSouls3/IudexGundyr', 'DarkSouls3/IudexGundyrPhase2',
            'DarkSouls3/PusOfManCastle', 'DarkSouls2/CovetousDemon')}:
        return path.name in {'boss.json', 'ai.json', 'animations.json'}
    return relative in {'extracted/sekiro/roster_specs/c6404.json', 'extracted/sekiro/roster_specs/c6322.json',
                         'data/poopreign/ds_leftovers_amendments.json', 'data/enemies.json', 'data/scaling_matches.txt'}


def merged_catalog(staged):
    current = json.loads((ROOT / 'data/enemies.json').read_text())
    proposed = json.loads(staged.read_text())
    phase = next(e for e in proposed['entries'] if e['id'] == 'ds3.iudex_gundyr_phase2')
    if phase['definition'] != 'bosses/DarkSouls3/IudexGundyrPhase2/boss.json':
        raise ValueError('Unexpected phase catalog entry')
    if any(e['id'] == phase['id'] for e in current['entries']):
        raise ValueError('Gundyr transformed phase is already registered; review before reapplying')
    current['entries'].append(phase)
    return json.dumps(current, indent=2) + '\n'


def checked_files():
    receipt = json.loads((OUT / 'receipt.json').read_text())
    if receipt['status'] != 'STAGED_GAMEPLAY_PENDING':
        raise ValueError('Package is not staged')
    for relative, expected in receipt['guards'].items():
        if relative == 'data/enemies.json':
            row = receipt['files'][relative]
            if row.get('operation') != 'append_gundyr_phase':
                raise ValueError('Catalog requires the append-only operation')
            merged_catalog(inside(row['staged']))
            continue
        if sha(inside(relative)) != expected:
            raise ValueError(f'Input changed: {relative}; review and restage first')
    files = []
    for relative, row in receipt['files'].items():
        target, staged = inside(relative), inside(row['staged'])
        if not allowed(target) or not staged.is_relative_to(OUT):
            raise ValueError(f'Unexpected destination/stage: {relative}')
        if relative not in receipt['guards'] or sha(staged) != row['sha256']:
            raise ValueError(f'Staged file changed: {relative}')
        files.append((target, staged))
    if not files:
        raise ValueError('Empty package')
    return files


def closed():
    result = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq nightreign.exe', '/FO', 'CSV'],
                            capture_output=True, text=True, check=True)
    if 'nightreign.exe' in result.stdout.lower():
        raise RuntimeError('Nightreign is running; installation refused')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true')
    args = parser.parse_args()
    files = checked_files()
    if not args.install:
        print(f'PASS: {len(files)} staged files, guarded input hashes and catalog append check; nothing installed')
        return
    closed()
    backup = OUT / 'install_backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup.mkdir(parents=True)
    for target, _ in files:
        if target.exists():
            dest = backup / target.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dest)
    files = checked_files()
    closed()
    copied = []
    try:
        for target, staged in files:
            target.parent.mkdir(parents=True, exist_ok=True)
            copied.append(target)
            if target == ROOT / 'data/enemies.json':
                content = merged_catalog(staged)
                target.write_text(content, encoding='utf-8')
                correct = target.read_text(encoding='utf-8') == content
            else:
                shutil.copy2(staged, target)
                correct = sha(target) == sha(staged)
            if not correct:
                raise RuntimeError(f'Copy verification failed: {target}')
    except Exception:
        for target in reversed(copied):
            original = backup / target.relative_to(ROOT)
            if original.exists():
                shutil.copy2(original, target)
            else:
                target.unlink(missing_ok=True)
        raise
    shutil.copy2(OUT / 'receipt.json', backup / 'receipt.json')
    print(f'Copied {len(files)} files; backup: {backup}')
    print('Next: rebuild combined regulation and preserve/reinstall native plan; validate before launch.')


if __name__ == '__main__':
    main()
