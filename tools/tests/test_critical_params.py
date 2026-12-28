import sys
from pathlib import Path
import unittest
import json
import tempfile
import contextlib
import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from critical_params import attack_parry_flag, receiver_rows, validate
from ds1_params_spec import main as build_spec


class CriticalPermissions(unittest.TestCase):
    def test_attack_specific_and_staged_permissions(self):
        policy = {'mode': 'parryable', 'enabled': True, 'parry_judges': [100]}
        self.assertEqual(attack_parry_flag(policy, 100), 0)
        self.assertEqual(attack_parry_flag(policy, 160), 1)
        policy['enabled'] = False
        self.assertEqual(attack_parry_flag(policy, 100), 1)

    def test_gwyn_cannot_gain_backstab_from_receiver_donor(self):
        policy = {'mode': 'parryable', 'enabled': True, 'receiver_rows': [
            {'kind': 'backstab', 'id': 90000000, 'copy_from': 11435000, 'set': {}}]}
        with self.assertRaises(ValueError):
            receiver_rows(policy)

    def test_generated_rows_preserve_fire_and_attack_permissions(self):
        combat = {'npc': {'turnVellocity': 180, 'hitRadius': .5, 'hitHeight': 1.7},
                  'behaviors': {'1': {'behaviorJudgeId': 100, 'refType': 0, 'refId': 1}},
                  'attacks': {'1': {'atkPhys': 150, 'atkFire': 100, 'atkStam': 60,
                                   'atkSuperArmor': 40, 'dmgLevel': 1}}}
        tuning = {'name': 'fixture', 'npc_id': 90000000, 'donor_npc': 46000000,
                  'behavior_variation': 90000, 'atk_base': 9000000, 'donor_behavior': 246000350,
                  'donor_attack': 4600350, 'hp': 100, 'poise': 0,
                  'critical': {'mode': 'parryable', 'enabled': True, 'parry_judges': [100]}}
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base/'combat.json').write_text(json.dumps(combat))
            (base/'tuning.json').write_text(json.dumps(tuning))
            with contextlib.redirect_stdout(io.StringIO()):
                build_spec(base/'combat.json', base/'tuning.json', base/'out.json')
            rows = json.loads((base/'out.json').read_text())['rows']
        attack = next(row['set'] for row in rows if row['param'] == 'AtkParam_Npc')
        self.assertEqual(attack['atkFire'], 100)
        self.assertEqual(attack['atkStam'], 60)
        self.assertEqual(attack['isDisableParry'], 0)

    def test_neither_cannot_enable_attack_parry(self):
        with self.assertRaises(ValueError):
            validate({'mode': 'neither', 'parry_judges': [100]})

    def test_native_receiver_lookup_key_and_kind(self):
        receiver = {'kind': 'riposte', 'id': 13255000, 'copy_from': 13435000,
                    'set': {'DefChrId': 2550}}
        policy = {'mode': 'both', 'enabled': True, 'receiver_rows': [receiver]}
        self.assertEqual(receiver_rows(policy)[0]['id'], 13255000)
        receiver['id'] = 92550020
        with self.assertRaisesRegex(ValueError, 'lookup key'):
            receiver_rows(policy)
        receiver.update(id=13255000, kind='backstab')
        with self.assertRaisesRegex(ValueError, 'correct kind'):
            receiver_rows(policy)


if __name__ == '__main__':
    unittest.main()
