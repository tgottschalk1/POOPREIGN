"""Register observed native critical gameplay without certifying whole-character polish."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('folder', type=Path)
parser.add_argument('--parry', type=Path)
parser.add_argument('--backstab', type=Path)
args = parser.parse_args()
if args.parry is None and args.backstab is None:
    parser.error('Supply at least one actual gameplay evidence file')
folder = args.folder.resolve()
definition = json.loads((folder / 'boss.json').read_text())
mission = json.loads((ROOT / 'data/ds1_mission.json').read_text())
if not any(entry['id'] == definition['id'] for entry in json.loads((ROOT / 'data/ds1_polish.json').read_text())['entries']):
    parser.error('Character is outside the existing DS1 polish roster')
critical_path = folder / 'critical.json'
critical = json.loads(critical_path.read_text())
if mission['scope'] == 'POLISH_ONLY' and critical['source_chr'] not in mission['frozen_source_roster']:
    parser.error('Character is outside the frozen source roster')
policy = json.loads((folder / 'params.json').read_text())['critical']
if not policy['enabled']:
    parser.error('Critical mechanics are disabled for this character')
summaries = {}
evidence = list(critical.get('runtime_evidence', []))
for kind, path in [('parry', args.parry), ('backstab', args.backstab)]:
    if path is None:
        continue
    if kind == 'backstab' and policy['mode'] not in ('both', 'backstabbable'):
        parser.error('Source policy excludes backstabs')
    if kind == 'parry' and policy['mode'] not in ('both', 'parryable'):
        parser.error('Source policy excludes parries')
    path = path.resolve()
    relative = path.relative_to(ROOT).as_posix()
    trace = json.loads(path.read_text())
    if trace['character'] != definition['id'] or trace['mode'] != kind:
        parser.error('Evidence character/mode does not match requested verification')
    samples = trace['samples']
    receiver = 2510 if kind == 'parry' else 2500
    paired = next((i for i, sample in enumerate(samples) if sample['animation'] == receiver), None)
    if paired is None or not trace['paired_receiver_observed']:
        parser.error('No native paired critical receiver observed')
    if kind == 'parry' and not trace['native_parry_observed']:
        parser.error('No native parry reaction observed')
    initial_hp = samples[paired]['hp']
    subsequent = samples[paired:]
    damage = initial_hp - min(sample['hp'] for sample in subsequent)
    recovery = any(sample['animation'] == 0 and sample['hp'] > 0 for sample in subsequent)
    death = any(sample['animation'] == receiver + 1 and sample['hp'] == 0 for sample in subsequent)
    corpse = any(sample['animation'] == 2250 and sample['hp'] == 0 for sample in subsequent)
    if damage <= 0 or not (recovery or death and corpse):
        parser.error('Critical damage and natural recovery/death sequence must both be observed')
    summaries[kind] = dict(damage=damage, natural_idle_recovery=recovery,
                           lethal_reaction=death, corpse_reaction=corpse, evidence=relative)
    critical['riposte_verified' if kind == 'parry' else 'backstab_verified'] = True
    if kind == 'parry':
        critical['parry_reaction_verified'] = True
    if relative not in evidence:
        evidence.append(relative)
critical.setdefault('runtime_observations', {}).update(summaries)
critical['runtime_evidence'] = evidence
both = critical.get('riposte_verified', False) and critical.get('backstab_verified', False)
status = 'PAIRED_CRITICALS_VERIFIED' if both else 'PAIRED_RIPOSTE_VERIFIED' if critical.get('riposte_verified') else 'PAIRED_BACKSTAB_VERIFIED'
critical['runtime_status'] = status
critical['runtime_verified'] = both if policy['mode'] == 'both' else True
critical['limitations'] = 'Native critical gameplay observations recorded below. Other weapon families and detailed visual alignment remain to audit; whole-character polish is not certified.'
critical_path.write_text(json.dumps(critical, indent=2) + '\n')
note_marker = ' Native critical gameplay: '
verified = []
if critical.get('riposte_verified'):
    verified.append('parry/riposte')
if critical.get('backstab_verified'):
    verified.append('backstab')
note = note_marker + ' and '.join(verified) + ' verified with paired receiver, damage, and natural recovery/death. Detailed alignment and other weapon families remain pending.'
definition['notes'] = definition.get('notes', '').split(note_marker)[0] + note
(folder / 'boss.json').write_text(json.dumps(definition, indent=2) + '\n')
for filename, key in [('data/enemies.json', 'critical_runtime_status'), ('data/ds1_polish.json', 'critical_runtime_status'), ('data/ds1_critical_audit.json', 'runtime_status')]:
    path = ROOT / filename
    data = json.loads(path.read_text())
    entries = data if isinstance(data, list) else data['entries']
    entry = next(entry for entry in entries if entry['id'] == definition['id'])
    entry[key] = status
    if filename == 'data/enemies.json':
        entry['critical_status'] = status
        entry['notes'] = entry.get('notes', '').split(note_marker)[0] + note
    path.write_text(json.dumps(data, indent=2) + '\n')
print(json.dumps({'character': definition['id'], 'critical_status': status, 'observations': summaries}, indent=2))
