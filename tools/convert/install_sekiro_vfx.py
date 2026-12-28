"""Install a validated Ogre VFX stage with exact backups and rollback."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def restore(backup):
    backup = backup.resolve()
    if not backup.is_relative_to(ROOT / 'backups/sekiro_vfx'):
        raise ValueError('Backup outside Ogre VFX backup directory')
    for row in json.loads((backup / 'manifest.json').read_text()):
        destination = (ROOT / row['destination']).resolve()
        if not destination.is_relative_to(ROOT / 'mod'):
            raise ValueError('Destination outside mod directory')
        if row['existed']:
            shutil.copy2(backup / row['destination'], destination)
        else:
            destination.unlink(missing_ok=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path, nargs='?')
    parser.add_argument('--restore', type=Path)
    args = parser.parse_args()
    if 'nightreign.exe' in subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq nightreign.exe', '/FO', 'CSV'], text=True).lower():
        raise ValueError('Stop Nightreign before changing loaded packages')
    if args.restore:
        restore(args.restore)
        return
    if args.stage is None:
        parser.error('stage or --restore required')
    stage = args.stage.resolve()
    if not stage.is_relative_to(ROOT / 'extracted/sekiro/build'):
        raise ValueError('Stage outside project build directory')
    report = json.loads((stage / 'build_report.json').read_text())
    events = json.loads((stage / 'events_report.json').read_text())
    if report['status'] != 'STAGED_NOT_INSTALLED' or not events['existing_events_preserved'] or events['added'] < 1:
        raise ValueError('Stage failed event preservation')
    if digest(ROOT / 'mod/chr/c5020.anibnd.dcx') != report['base_animation_sha256']:
        raise ValueError('Ogre animation base changed; rebuild stage')
    files = {'c5020.anibnd.dcx': 'mod/chr/c5020.anibnd.dcx',
             'sfxbnd_c5020.ffxbnd.dcx': 'mod/sfx/sfxbnd_c5020.ffxbnd.dcx'}
    backup = ROOT / 'backups/sekiro_vfx' / datetime.now().strftime('%Y%m%d-%H%M%S')
    backup.mkdir(parents=True)
    manifest = []
    for source, relative in files.items():
        destination = ROOT / relative
        previous = backup / relative
        previous.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            shutil.copy2(destination, previous)
        manifest.append({'destination': relative, 'existed': destination.exists(),
                         'installed_sha256': digest(stage / source)})
    (backup / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    try:
        for source, relative in files.items():
            destination = ROOT / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(stage / source, destination)
            if digest(destination) != digest(stage / source):
                raise ValueError('Installed hash mismatch')
    except Exception:
        restore(backup)
        raise
    (backup / 'installation.json').write_text(json.dumps({'stage': str(stage), 'status': 'INSTALLED_PENDING_GAMEPLAY'}, indent=2))
    print('Installed Ogre original VFX; gameplay pending. Backup:', backup)

if __name__ == '__main__':
    main()
