"""Check source eligibility, native critical wiring, and gameplay status for the frozen DS1 roster."""
import argparse
import json
import math
from pathlib import Path
from convert.critical_params import validate

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--require-runtime', action='store_true')
args = parser.parse_args()
read = lambda path: json.loads(path.read_text())
registry = {entry['id']: entry for entry in read(ROOT / 'data/enemies.json')['entries']}
eligible = 0
for entry in read(ROOT / 'data/ds1_polish.json')['entries']:
    folder = (ROOT / registry[entry['id']]['definition']).parent
    boss = read(folder / 'boss.json')
    evidence = read(folder / 'critical.json')
    policy = read(folder / boss['import'].get('params', 'params.json')).get('critical', {})
    validate(policy)
    mode = evidence['source_mode']
    if mode == 'neither':
        assert not policy.get('enabled', False), f'{entry["id"]}: unsupported criticals enabled'
        print(f'{entry["name"]}: neither (disabled)')
        continue
    eligible += 1
    assert policy.get('enabled') and policy['mode'] == mode, f'{entry["id"]}: source eligibility not implemented'
    kinds = {receiver['kind'] for receiver in policy['receiver_rows']}
    expected = ({'riposte'} if mode in ('both', 'parryable') else set()) | ({'backstab'} if mode in ('both', 'backstabbable') else set())
    assert kinds == expected, f'{entry["id"]}: missing or unsupported receiver'
    model_number = int(boss['spawn']['model'][1:])
    assert all(receiver['set']['DefChrId'] == model_number for receiver in policy['receiver_rows'])
    source_judges = {judge for clip in evidence['source_parry_windows'] for judge in clip['associated_judges']}
    assert set(policy['parry_judges']).issubset(source_judges)
    graph = read(folder / boss['import'].get('graph_map', 'graph_map.json'))
    protocols = {state['animation']: state for state in read(folder / boss['import']['native_states'])['states']}
    ai = read(folder / boss['controller']['config'])
    required = {2250}
    if 'riposte' in kinds:
        required |= {1500, 2510, 2511}
        assert graph['roles']['8500']['to'] == graph['roles']['8501']['to'] == 1500
        assert math.isclose(protocols[1500]['time_scale'], graph['playback_speeds']['1500'], rel_tol=1e-6)
        assert policy['parry_judges']
    if 'backstab' in kinds:
        required |= {2500, 2501}
    assert required.issubset(protocols) and required.issubset(ai['critical_reactions'])
    assert all(set(protocols[target]['event_types']) == {0, 67} for target in required)
    if args.require_runtime:
        assert evidence.get('runtime_verified'), f'{entry["id"]}: gameplay pending'
        assert 'riposte' not in kinds or evidence.get('parry_reaction_verified') and evidence.get('riposte_verified')
        assert 'backstab' not in kinds or evidence.get('backstab_verified')
        assert entry['critical_runtime_status'] == evidence['runtime_status']
    print(f'{entry["name"]}: {mode}, {evidence["runtime_status"]}')
print(f'Checked {len(read(ROOT / "data/ds1_polish.json")["entries"])} existing imports; {eligible} support native criticals.')
