import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'convert'))
from controller_schema import required_animations, native_reactions


class ActionClipTests(unittest.TestCase):
    def fixture(self):
        return {'death': 2200, 'walk': 200, 'run': 500, 'turn': {'left90': 602},
                'reactions': [1500], 'reposition': {'step_back': 701, 'strafe_left': 202,
                                                   'strafe_right': 203, 'leave': 201},
                'attacks': {'10003': {'animation': 3003}, '3003': {'combo': 10004},
                            '10004': {'animation': 3004},
                            '3000': {'combo_branches': [{'chance': 100, 'clips': [10003, 10004]}]}}}

    def test_shared_clip_actions_request_actual_animations(self):
        required = required_animations(self.fixture())
        self.assertTrue({3000, 3003, 3004}.issubset(required))
        self.assertTrue({10003, 10004}.isdisjoint(required))

    def test_native_reactions_do_not_consume_forced_request_slots(self):
        ai = self.fixture()
        ai['critical_reactions'] = [2510]
        self.assertEqual(native_reactions(ai), {1500, 2510})
        self.assertTrue({1500, 2510}.isdisjoint(required_animations(ai)))

    def test_missing_followup_action_is_rejected(self):
        ai = self.fixture()
        del ai['attacks']['10004']
        with self.assertRaisesRegex(ValueError, 'no attack definition'):
            required_animations(ai)

    def test_fractional_selection_weights_cannot_be_silently_truncated(self):
        ai = self.fixture()
        ai['bands'] = [{'weights': {'3000': 7.5}}]
        with self.assertRaisesRegex(ValueError, 'nonnegative integers'):
            required_animations(ai)

    def test_invalid_distance_calibration_is_rejected(self):
        for offset in (-1, float('inf'), True):
            ai = self.fixture()
            ai['distance_offset_m'] = offset
            with self.assertRaisesRegex(ValueError, 'finite and nonnegative'):
                required_animations(ai)

    def test_negative_animation_is_rejected(self):
        ai = self.fixture()
        ai['attacks']['10003']['animation'] = -1
        with self.assertRaisesRegex(ValueError, 'invalid animation'):
            required_animations(ai)


if __name__ == '__main__':
    unittest.main()
