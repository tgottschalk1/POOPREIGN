"""Configure existing source-eligible imports using the gameplay-tested Soldier protocol.

Requires an existing verified build for source combat evidence. Writes configuration
only; rebuild and actual paired-critical gameplay remain mandatory.
"""
import argparse
import json
from pathlib import Path
import re
from mission_scope import check_new_import

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', path.read_text(), flags=re.M))


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def configure(folder, workspace):
    boss = read(folder / 'boss.json')
    check_new_import(ROOT, boss['source']['chr'], existing=True)
    evidence = read(folder / 'critical.json')
    mode = evidence['source_mode']
    if mode not in ('both', 'parryable', 'backstabbable'):
        raise ValueError('Source evidence does not permit critical mechanics')
    report = read(workspace / 'build_report.json')
    if report['status'] != 'built' or report['boss'] != boss['id']:
        raise ValueError('Requires a successful matching character build')
    model = boss['spawn']['model']
    combat = read(workspace / f'{model}_combat.json')
    animations = {a['id']: a for a in read(folder / 'animations.json')['animations']}
    parry = mode in ('both', 'parryable')
    backstab = mode in ('both', 'backstabbable')
    states = [(2510, 11010), (2511, 11011), (2250, 11012)] if parry else []
    if backstab:
        states += [(2500, 11000), (2501, 11001)]
    if parry:
        states += [(1500, 8500)]
    if any(target not in animations or not animations[target]['converted'] for target, _ in states):
        raise ValueError('Missing converted critical reaction')
    tuning_path = folder / boss['import'].get('params', 'params.json')
    tuning = read(tuning_path)
    previous = tuning.get('critical', {})
    source_judges = {j for clip in evidence['source_parry_windows'] for j in clip['associated_judges']}
    physical = {b['behaviorJudgeId'] for b in combat['behaviors'].values() if b['refType'] == 0}
    judges = sorted(source_judges & physical) if parry else []
    # Preserve an explicitly reviewed narrower attack list, such as Gwyn's sword-only policy.
    if previous.get('enabled'):
        judges = previous.get('parry_judges', judges)
        if not set(judges).issubset(source_judges & physical):
            raise ValueError('Reviewed parry judges contradict source physical attack evidence')
    if parry and not judges:
        raise ValueError('No source-confirmed physical parry attacks')
    receivers = []
    number = int(model[1:])
    for kind, donor, native_anim in ([('backstab', 11435000, 11000)] if backstab else []) + ([('riposte', 13435000, 11010)] if parry else []):
        receivers.append({'kind': kind, 'id': donor - 4350 * 100 + number * 100,
                          'copy_from': donor, 'set': {'DefChrId': number, 'Dist': 1.5,
                          'defAnimId': native_anim, 'upperYRange': .5, 'lowerYRange': .65}})
    tuning['critical'] = {'mode': mode, 'enabled': True, 'parry_judges': judges,
                          'receiver_rows': receivers,
                          'comment': 'Source-eligible physical attacks; Soldier-tested native state protocol and character-derived receiver IDs. Per-character gameplay pending.'}
    graph = read(folder / boss['import'].get('graph_map', 'graph_map.json'))
    for target, native in states:
        graph['roles'][str(native)] = {'to': target, 'role': 'native critical state with original source reaction'}
    scale = animations[1500]['duration'] / 3 if parry else 1
    if parry:
        graph['roles']['8501'] = {'to': 1500, 'role': 'alternate native parry; same three-second window'}
        graph.setdefault('playback_speeds', {})['1500'] = scale
    ai_path = folder / boss['controller']['config']
    ai = read(ai_path)
    ai['critical_reactions'] = sorted(set(ai.get('critical_reactions', [])) | {target for target, _ in states})
    boss['import']['behavior_donor'] = 'c4350'
    boss['import']['required_animations'] = 'controller'
    boss['import']['native_states'] = 'native_states.json'
    native = {'states': [{'animation': target, 'native_animation': donor,
                         'time_scale': scale if target == 1500 else 1, 'event_types': [0, 67]}
                        for target, donor in states],
              'evidence': 'Soldier native riposte and nonlethal backstab verified. Review source eligibility and preserve per-character gameplay status.'}
    for path, data in [(tuning_path, tuning), (folder / boss['import'].get('graph_map', 'graph_map.json'), graph),
                       (ai_path, ai), (folder / 'boss.json', boss), (folder / 'native_states.json', native)]:
        write(path, data)
    evidence['configured_enabled'] = True
    evidence['runtime_status'] = 'EXPERIMENTAL_PENDING'
    evidence['limitations'] = 'Shared native protocol configured from verified Soldier; this character requires rebuild and actual parry/backstab/paired damage/recovery verification.'
    write(folder / 'critical.json', evidence)
    print(f"Configured {boss['id']}: {mode}, {len(judges)} physical parry judges; gameplay pending")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    configure(args.folder.resolve(), args.workspace.resolve())
