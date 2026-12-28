"""Keep forced tests and commanded kills out of natural reaction evidence."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combat_report import report


class ReactionEvidenceTest(unittest.TestCase):
    def test_session_hit_windows_and_forced_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'boss.json').write_text(json.dumps({
                'id': 'ds1.test', 'display_name': 'Test',
                'controller': {'config': 'ai.json'}}))
            (folder / 'animations.json').write_text(json.dumps({
                'animations': [{'id': i} for i in (0, 1750, 2200)]}))
            (folder / 'ai.json').write_text(json.dumps({'reactions': [1750]}))
            lines = [
                '==== Nightreign Boss Lab old session',
                '2026-10-05 06:00:00.000 anim: Test now playing 1750',
                '==== Nightreign Boss Lab new session',
                '2026-10-05 06:59:59.000 lab: Other spawned:',
                '2026-10-05 06:59:59.100 combat: player took 999 damage',
                '2026-10-05 06:59:59.200 lab: Other despawned (command)',
                '2026-10-05 06:59:59.300 lab: Test spawned:',
                '2026-10-05 07:00:00.000 lab: boss controller OFF',
                '2026-10-05 07:00:00.050 combat: player took 25 damage',
                '2026-10-05 07:00:00.100 anim: Test now playing 0',
                '2026-10-05 07:00:01.000 combat: Test took 10 damage (100 -> 90)',
                '2026-10-05 07:00:01.200 anim: Test now playing 1750',
                '2026-10-05 07:00:03.000 lab: anim play 1750 via request 20020',
                '2026-10-05 07:00:03.100 anim: Test now playing 1750 | requested 1750',
                '2026-10-05 07:00:03.200 combat: Test took 10 damage (90 -> 80)',
                '2026-10-05 07:00:04.000 lab: boss controller ON',
                '2026-10-05 07:00:05.000 combat: Test took 10 damage (80 -> 70)',
                '2026-10-05 07:00:07.000 anim: Test now playing 1750',
                '2026-10-05 07:00:08.000 lab: boss killed',
                '2026-10-05 07:00:08.100 combat: Test took 70 damage (70 -> 0) - DEFEATED',
                '2026-10-05 07:00:09.000 combat: Test took 70 damage (70 -> 0) - DEFEATED',
                '2026-10-05 07:00:09.100 combat: player took 888 damage',
                '2026-10-05 07:00:10.000 lab: Test spawned:',
                '2026-10-05 07:00:10.100 combat: player took 30 damage',
                '2026-10-05 07:00:11.000 lab: Test despawned (command)',
                '2026-10-05 07:00:11.100 combat: player took 777 damage',
            ]
            log = folder / 'runtime.log'
            log.write_text('\n'.join(lines))
            result = report(folder, log)
            hits = result['nonlethal_hit_reactions']
            self.assertEqual(len(hits), 2)
            self.assertTrue(hits[0]['controller_paused'])
            self.assertEqual(hits[0]['clip_at_hit'], 0)
            self.assertEqual(hits[0]['reaction_starts_within_1s'], [1750])
            self.assertFalse(hits[1]['controller_paused'])
            self.assertEqual(hits[1]['reaction_starts_within_1s'], [])
            self.assertEqual(result['animation_test_reaction_clips'], {1750: 1})
            self.assertEqual(result['reaction_clips_observed'], {1750: 2})
            self.assertEqual(result['commanded_kill_damage'], [70])
            self.assertEqual(result['player_damage_observed'], [25, 30])
            self.assertEqual(result['player_damage_outside_spawn_windows'], 3)


if __name__ == '__main__':
    unittest.main()
