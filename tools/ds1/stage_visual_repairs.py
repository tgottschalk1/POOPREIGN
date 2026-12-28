"""Stage the reviewed DS1 owner visual repairs; never writes mod/ or bin/.

Uses installed binders as the base to preserve death mist and concurrent combat
work. Re-run after any model install; coordinator installation checks hashes.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/convert'))
from ds1_model_repair import main as repair, TOOL

OUT = ROOT / 'extracted/ds1_visuals_20261208'
FOLDERS = ('Quelaag', 'Gwyndolin', 'BellGargoyles', 'BalderKnightSword', 'Gwyn')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    dsr = Path(os.environ.get('DS1_GAME_DIR', 'C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))
    donor = ROOT / 'extracted/build/c9525-20261116-102912-403279/donor/c4600.chrbnd.dcx'
    receipt = {'status': 'STAGED_GAMEPLAY_PENDING', 'files': {}, 'models': {}}
    package = OUT / 'package/chr'
    package.mkdir(parents=True, exist_ok=True)
    for name in FOLDERS:
        boss = json.loads((ROOT / 'bosses/DarkSouls1' / name / 'boss.json').read_text())
        model = boss['spawn']['model']
        current = ROOT / 'mod/chr' / f'{model}.chrbnd.dcx'
        base_hash = sha(current)
        staged = package / current.name
        shutil.copy2(current, staged)
        guards = {str(current.relative_to(ROOT)): base_hash}
        for lod in ('h', 'l'):
            texture = current.with_name(f'{model}_{lod}.texbnd.dcx')
            shutil.copy2(texture, package / texture.name)
            guards[str(texture.relative_to(ROOT))] = sha(texture)
        work = OUT / name
        report = repair(dsr / 'chr' / f"{boss['source']['chr']}.chrbnd.dcx", donor, staged, work)
        subprocess.run([str(TOOL), '--verify', str(current), str(staged), str(work / 'preservation.json')], cwd=ROOT, check=True)
        if any(sha(ROOT / p) != digest for p, digest in guards.items()):
            raise RuntimeError(f'{name}: installed base changed while staging')
        receipt['files'][str(current.relative_to(ROOT))] = {
            'base_sha256': base_hash, 'staged_sha256': sha(staged), 'staged': str(staged.relative_to(ROOT)), 'guards': guards}
        skin = json.loads(report.read_text())
        visuals = json.loads((work / 'visuals.json').read_text())
        receipt['models'][name] = {'model': model, 'repaired_indices': skin['repaired_indices'],
                                  'wide': skin['wide'], 'cutout_materials': len(visuals['changes'])}
        print(name, receipt['models'][name], flush=True)
    (OUT / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print('Staged only:', OUT)


if __name__ == '__main__':
    main()
