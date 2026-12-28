"""Export source NPC/think candidates for the discovered DS1 roster (read-only).

Candidates are inferred from conventional NPC ID prefixes, never certified identities.
The report preserves source stats/goal IDs for review before scaffolding variants.
"""
import json
from pathlib import Path
from ds1_combat_export import GP, row_dict
from soulstruct.darksouls1r.params import GameParamBND

ROOT = Path(__file__).resolve().parents[2]

def main():
    catalog = json.loads((ROOT / 'data/enemies.json').read_text())
    game = GameParamBND.from_path(GP)
    rows = {rid: row_dict(row) for rid, row in game.Characters.items()}
    think_rows = {rid: row_dict(row) for rid, row in game.AI.items()}
    results = []
    for entry in catalog['entries']:
        model = entry.get('source_chr', '')
        if entry['source_game'] != 'Dark Souls 1' or not model:
            continue
        prefix = int(model[1:]) * 100
        candidates = []
        for rid, npc in rows.items():
            if prefix <= rid < prefix + 100:
                candidates.append({'npc_id': rid, 'name': game.Characters[rid].Name,
                    'stats': {key: npc.get(key) for key in
                    ('hp', 'superArmorDurability', 'def_phys', 'behaviorVariationId',
                     'hitRadius', 'hitHeight', 'turnVellocity')}})
        think_candidates = [
            {'think_id': rid, 'name': game.AI[rid].Name,
             'logic_id': think.get('logicId'), 'battle_goal': think.get('battleGoalID')}
            for rid, think in sorted(think_rows.items()) if prefix <= rid < prefix + 100
        ]
        results.append({'registry_id': entry['id'], 'model': model,
            'name': entry['display_name'], 'status': entry['status'],
            'identity_review': entry.get('identity_review'),
            'candidate_basis': 'Independent NPC/think row ID prefixes; not a certified pairing; review required',
            'npc_candidates': candidates, 'think_candidates': think_candidates})
    output = ROOT / 'extracted/convert/ds1_source_catalog.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'{len(results)} source characters -> {output}')
    for entry in results:
        if entry['model'] in ('c2500', 'c2540', 'c2520', 'c2560'):
            # Windows consoles may use cp1252; keep the UTF-8 artifact intact.
            print(json.dumps(entry, ensure_ascii=True))

if __name__ == '__main__':
    main()
