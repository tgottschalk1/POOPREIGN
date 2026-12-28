"""Explicit native critical permissions; never inherit a donor's eligibility."""
MODES = {'parryable', 'backstabbable', 'both', 'neither'}


def validate(policy):
    mode = policy.get('mode', 'neither')
    if mode not in MODES:
        raise ValueError('Invalid critical mode')
    if type(policy.get('enabled', False)) is not bool:
        raise ValueError('Critical enabled must be a boolean')
    parry = mode in ('parryable', 'both')
    backstab = mode in ('backstabbable', 'both')
    judges = policy.get('parry_judges', [])
    if not parry and judges:
        raise ValueError('Non-parryable character has parry judges')
    if len(judges) != len(set(judges)) or any(type(j) is not int or j < 0 for j in judges):
        raise ValueError('Parry judge IDs must be distinct nonnegative integers')
    for receiver in policy.get('receiver_rows', []):
        kind = receiver['kind']
        if kind not in ('riposte', 'backstab') or (kind == 'riposte' and not parry) or (kind == 'backstab' and not backstab):
            raise ValueError('Critical receiver contradicts character eligibility')
        if receiver['id'] <= 0 or receiver['copy_from'] <= 0:
            raise ValueError('Critical receiver needs independent ID and verified native donor')
        donor = receiver['copy_from']
        if donor in (11435000, 13435000):
            expected_kind = 'backstab' if donor == 11435000 else 'riposte'
            target = receiver.get('set', {}).get('DefChrId')
            if kind != expected_kind or type(target) is not int or target <= 0:
                raise ValueError('Native humanoid receiver requires the correct kind and target character')
            if receiver['id'] != donor - 435000 + target * 100:
                raise ValueError('Native humanoid receiver ID must follow its character-derived lookup key')
    return policy


def attack_parry_flag(policy, judge):
    validate(policy)
    return 0 if policy.get('enabled', False) and judge in policy.get('parry_judges', []) else 1


def receiver_rows(policy):
    validate(policy)
    if not policy.get('enabled', False):
        return []
    return [{'param': 'ThrowParam', 'id': receiver['id'], 'copy_from': receiver['copy_from'],
             'name': receiver['kind'] + ' imported receiver', 'set': receiver['set']}
            for receiver in policy.get('receiver_rows', [])]
