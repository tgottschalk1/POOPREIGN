"""Enforce the user's curated DS1 scope for newly scaffolded characters."""
import json


def check_new_import(root, source_chr, existing=False):
    path = root / 'data/ds1_mission.json'
    if not path.exists():
        return
    mission = json.loads(path.read_text())
    if mission['scope'] == 'POLISH_ONLY':
        if not existing or source_chr not in mission['frozen_source_roster']:
            raise ValueError('DS1 roster is frozen: polish existing imports only; no new scaffolds or characters')
        return
    allowed = {item for phase in mission['phases'].values() for item in phase}
    if mission['scope'] == 'CURATED_ONLY' and not existing and source_chr not in allowed:
        raise ValueError(f'{source_chr} is outside the curated DS1 import mission; preserve existing imports, do not expand the roster')
