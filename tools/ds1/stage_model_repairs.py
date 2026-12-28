"""Stage Quelaag/Gwyndolin source skin repairs against the current installed binders.

Never installs. Existing installed dummies, geometry and textures are retained;
corrupted bone indices/stream width and source Edge alpha cutouts are repaired.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/convert'))
from ds1_model_repair import main as repair


def main(names):
    output = ROOT / 'extracted/ds1_owner_test_20261208'
    dsr = Path(os.environ.get('DS1_GAME_DIR', 'C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED'))
    receipt = {}
    for name in names or ('Quelaag', 'Gwyndolin'):
        if name not in ('Quelaag', 'Gwyndolin'):
            raise ValueError('Only reviewed Quelaag/Gwyndolin skin repairs are supported')
        boss = json.loads((ROOT / 'bosses/DarkSouls1' / name / 'boss.json').read_text())
        model = boss['spawn']['model']
        current = ROOT / 'mod/chr' / f'{model}.chrbnd.dcx'
        staged = output / 'package/chr' / current.name
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(current, staged)
        for lod in ('h', 'l'):
            texture = ROOT / 'mod/chr' / f'{model}_{lod}.texbnd.dcx'
            shutil.copy2(texture, staged.parent / texture.name)
        donor = ROOT / boss['pipeline']['build'] / 'donor/c4600.chrbnd.dcx'
        report = repair(dsr / 'chr' / f"{boss['source']['chr']}.chrbnd.dcx", donor, staged, output / name / 'skin_repair')
        receipt[name] = {'base_sha256': hashlib.sha256(current.read_bytes()).hexdigest(),
                         'staged_sha256': hashlib.sha256(staged.read_bytes()).hexdigest(),
                         'staged': str(staged.relative_to(ROOT)), 'report': str(report.relative_to(ROOT))}
    (output / 'model_stage_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')


if __name__ == '__main__':
    main(sys.argv[1:])
