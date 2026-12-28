"""Account for source behavior rows and explicitly configured projectiles."""


def summarize(combat, params=None):
    melee, projectiles, unsupported, missing = [], [], [], []
    configured = (params or {}).get('projectiles', {})
    for row_id, row in sorted(combat['behaviors'].items(), key=lambda item: int(item[0])):
        evidence = {'source_row': int(row_id), 'judge': row['behaviorJudgeId'],
                    'ref_type': row['refType'], 'ref_id': row['refId']}
        if row['refType'] == 1 and str(row['refId']) in configured:
            projectiles.append(evidence)
        elif row['refType'] != 0:
            unsupported.append(evidence)
        elif str(row['refId']) not in combat['attacks']:
            missing.append(evidence)
        else:
            melee.append(evidence)
    return {'source_behaviors': len(combat['behaviors']), 'melee_behaviors': melee,
            'projectile_behaviors': projectiles,
            'unsupported_references': unsupported, 'missing_attack_references': missing,
            'limitations': 'Row coverage only; converted rows do not prove runtime hits, effects or native behavior.'}
