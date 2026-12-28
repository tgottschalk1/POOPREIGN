"""Inspect source Bullet sound routing; no native params/assets are changed."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def bullet_sounds(source_model):
    recipes = json.loads((ROOT / 'content/eldenring/encounters.json').read_text())['encounters']
    roots = [r['id'].removeprefix('er.') for r in recipes if source_model in r['models']]
    events = {}
    for root in roots:
        path = ROOT / 'extracted/eldenring/source/encounters' / root / 'params.json'
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        for row_id, row in data.get('Bullet', {}).items():
            for field, sound in row['fields'].items():
                if field.startswith('seId_') and sound >= 0:
                    name = f'Play_s{sound:09d}'
                    events.setdefault(name, []).append(dict(encounter=root, bullet=int(row_id), field=field))
    return events
