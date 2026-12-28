"""Audit existing imports against local DS1 parry windows and receiver ThrowParam rows.

Writes source evidence, never certifies or enables runtime mechanics automatically.
"""
import json
from pathlib import Path
import re
import subprocess

from ds1_combat_export import GP, row_dict
from soulstruct.darksouls1r.params import GameParamBND

ROOT = Path(__file__).resolve().parents[2]


def integer(value):
    return int(re.match(r'-?\d+', str(value)).group())


def main():
    game = GP.parents[2]
    params = GameParamBND.from_path(GP)
    work = ROOT / 'extracted/critical_audit'
    work.mkdir(parents=True, exist_ok=True)
    audit = []
    for boss_path in sorted((ROOT / 'bosses/DarkSouls1').glob('*/boss.json')):
        boss = json.loads(re.sub(r'^\s*//.*$', '', boss_path.read_text(), flags=re.M))
        if 'import' not in boss:
            continue
        model = boss['source']['chr']
        number = int(model[1:])
        output = work / (model + '_tae.json')
        result = subprocess.run([str(ROOT / 'tools/NrTool/bin/out/NrTool.exe'), 'tae-dump',
                                 str(game / 'chr' / (model + '.anibnd.dcx')), 'DS1', '--json', str(output)],
                                capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f'{model}: source TAE audit failed: {result.stderr[-500:]}')
        animations = json.loads(output.read_text())
        windows = []
        for animation in animations:
            parries = [e for e in animation['events'] if e['type'] == 0
                       and integer(e['params']['Jump Table ID']) == 5]
            if parries:
                windows.append({'animation': animation['id'],
                                'windows': [[e['start'], e['end']] for e in parries],
                                'associated_judges': sorted({integer(e['params']['Behavior Judge ID'])
                                                            for e in animation['events'] if e['type'] == 1})})
        received = [{'id': rid, **row_dict(row)} for rid, row in params.Throws.items()
                    if row_dict(row).get('AtkChrId') == 0 and row_dict(row).get('DefChrId') == number]
        backstab = any(r['throwType'] in (0, 11) for r in received)
        riposte = any(r['throwType'] in (8, 12) for r in received)
        parry = bool(windows) and riposte
        mode = 'both' if parry and backstab else 'parryable' if parry else 'backstabbable' if backstab else 'neither'
        evidence = {'id': boss['id'], 'source_chr': model, 'source_mode': mode,
                    'source_parry_windows': windows, 'source_receiver_throws': received,
                    'runtime_status': 'PENDING', 'runtime_verified': False,
                    'limitations': 'Source eligibility only. Associated judges may include auxiliary fire/effect hitboxes; review before enabling. Native receiver graph, target ThrowParam, damage events, alignment and recovery still require validation.'}
        evidence_path = boss_path.parent / 'critical.json'
        if evidence_path.exists():
            previous = json.loads(evidence_path.read_text())
            source_keys = ('id', 'source_chr', 'source_mode', 'source_parry_windows', 'source_receiver_throws')
            unchanged = all(previous.get(key) == evidence[key] for key in source_keys)
            # Keep reviewed configuration and runtime evidence when re-auditing identical sources.
            # Changed source eligibility invalidates certification and must be reviewed again.
            if unchanged:
                evidence = {**previous, **{key: evidence[key] for key in source_keys}}
            else:
                evidence['previous_review'] = previous
                evidence['limitations'] += ' Source evidence changed; previous review retained for comparison.'
        evidence_path.write_text(json.dumps(evidence, indent=2) + '\n')
        audit.append({'id': boss['id'], 'source_mode': mode, 'parry_clips': len(windows),
                      'receiver_rows': len(received), 'runtime_status': evidence['runtime_status']})
        print(f"{boss['id']}: source {mode}; runtime {evidence['runtime_status']}", flush=True)
    (ROOT / 'data/ds1_critical_audit.json').write_text(json.dumps(audit, indent=2) + '\n')


if __name__ == '__main__':
    main()
