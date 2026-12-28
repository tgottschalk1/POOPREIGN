"""Offline regressions for the owner's DS routing/weight/level defects."""
from collections import Counter
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np
from scipy.io import wavfile

import ds1_fev
import fev44
from ds_source_mix import ROOT, DSR, balance_movement, staged, weight_samples


class AudioRegressions(unittest.TestCase):
    def test_cross_bank_definitions_keep_ordinals(self):
        def string(s):
            raw = s.encode() + b'\0'
            return struct.pack('<I', len(raw)) + raw
        def definition(owner, name):
            return string('/' + owner + '/' + name) + struct.pack('<II', 0, 1) + struct.pack('<II', 0, 100) + string('bank/' + owner + '/' + name + '.wav') + struct.pack('<III', 0, 0, 100)
        data = b'FEV1' + string('c223105000') + b'\xff\xff\0\0\1\0' + struct.pack('<HH', 0, 1)
        data += definition('frpg_other', 'first') + definition('frpg_c2231', 'second')
        with tempfile.TemporaryDirectory(dir=ROOT / 'extracted/ds_audio') as work:
            path = Path(work) / 'frpg_c2231.fev'
            path.write_bytes(data)
            parsed = ds1_fev.parse(path)
        self.assertEqual(parsed['events']['c223105000'], ['frpg_c2231/second.wav'])

    def test_firesage_uses_own_source_grunt_and_blank(self):
        parsed = ds1_fev.parse(DSR / 'sound/frpg_c2231.fev')
        self.assertEqual(parsed['events']['c223101001'], ['frpg_c2231/c2231_foot.wav'])
        self.assertEqual(parsed['event_definitions']['c223105000'], ['/frpg_c2231/c2231_v_unari3'])
        self.assertEqual(parsed['definition_weights']['/frpg_c2231/c2231_v_unari3'], [2100, 7900])

    def test_absolute_designer_paths_do_not_shift_friede(self):
        parsed = fev44.parse(ROOT / 'extracted/ds3/src/c6020/files/fdp_c6020.fev')
        self.assertEqual(parsed['event_definitions']['c602006502'], ['/fdp_c6020/c602006502'])
        self.assertEqual(len(parsed['events']['c602006502']), 3)
        self.assertEqual(len(parsed['definitions']), 58)

    def test_uneven_capture_counts_preserve_source_weights(self):
        parsed = {'definition_weights': {'grunt': [2100, 7900]}}
        samples = [dict(selection=[['grunt', i]]) for i in (0, 1, 1)]
        mode = weight_samples(parsed, ['grunt'], samples)
        counts = Counter()
        for sample in samples:
            counts[sample['selection'][0][1]] += sample['weight']
        self.assertEqual(counts[0] / sum(counts.values()), .21)
        self.assertIn('exact', mode)

    def test_movement_cap_does_not_attenuate_attacks(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'extracted/ds_audio') as work:
            path = Path(work)
            wavfile.write(path / 'step.wav', 48000, np.full(4800, .5, dtype=np.float32))
            wavfile.write(path / 'attack.wav', 48000, np.full(4800, .1, dtype=np.float32))
            pack = {'clips': {str(i): [dict(t=j / 10, event='c254001001', files=['step.wav'], volume=1.) for j in range(4)] for i in range(200, 208)}}
            pack['clips']['3000'] = [dict(t=0, event='c254004000', files=['attack.wav'], volume=1.)]
            result = balance_movement(pack, path, 'DarkSouls1')
            self.assertEqual(result['attenuation_db']['c254001001'], 9.)
            self.assertEqual(pack['clips']['3000'][0]['volume'], 1.)
            self.assertAlmostEqual(pack['clips']['200'][0]['volume'], 10 ** (-9 / 20))

    def test_live_generation_destinations_are_rejected(self):
        for path in (ROOT / 'mod/audio/c2231', ROOT / 'bin', ROOT / 'src'):
            with self.assertRaises(ValueError):
                staged(path)

    def test_staged_firesage_has_native_choices_and_original_weight(self):
        folder = ROOT / 'extracted/ds_audio/owner_20261213/package/audio/c2231'
        pack = json.loads((folder / 'audio.json').read_text())
        native = json.loads((folder / 'source_mix.json').read_text())['c223105000']
        self.assertEqual(native['status'], 'rendered')
        self.assertEqual(native['missing'], [])
        sounds = {s['file']: s for s in native['samples']}
        cue = next(e for cues in pack['clips'].values() for e in cues if e['event'] == 'c223105000')
        silent = sum(sounds[name.removeprefix('native_')]['silent'] for name in cue['files'])
        self.assertEqual(silent / len(cue['files']), .79)


if __name__ == '__main__':
    unittest.main()
