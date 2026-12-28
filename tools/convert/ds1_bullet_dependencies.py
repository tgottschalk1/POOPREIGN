"""Read character-referenced projectile chains without enabling native conversion."""


def collect(roots, load_bullet, load_attack):
    bullets, attacks, missing = {}, {}, []
    pending, visited = list(roots), set()
    while pending:
        row_id = pending.pop()
        if row_id <= 0 or row_id in visited:
            continue
        visited.add(row_id)
        try:
            row = load_bullet(row_id)
        except (KeyError, IndexError):
            missing.append({'kind': 'bullet', 'id': row_id})
            continue
        bullets[row_id] = row
        child = row.get('HitBulletID', -1)
        if child > 0:
            pending.append(child)
        attack = row.get('atkId_Bullet', -1)
        if attack > 0 and attack not in attacks:
            try:
                attacks[attack] = load_attack(attack)
            except (KeyError, IndexError):
                missing.append({'kind': 'attack', 'id': attack, 'bullet': row_id})
    return {'roots': sorted(set(roots)), 'bullets': bullets, 'attacks': attacks,
            'missing': missing, 'runtime_status': 'NOT_CONVERTED',
            'limitations': 'Source dependency evidence only; native params, projectile logic, VFX and runtime verification remain required.'}
