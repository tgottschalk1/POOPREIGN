"""Offline regressions for the owner's repeated/loud ER source audio report."""
import tempfile
from pathlib import Path
import unittest
import hashlib
import json
from unittest.mock import patch
import numpy as np
from scipy.io import wavfile
from audio_variants import variants, pcm_event, measure, level_pack


class AudioVariantsTests(unittest.TestCase):
    def test_nested_random_expands_only_active_children(self):
        text='a.wem\nb.wem\ngroup = -R2>1\nc.wem\nd.wem\ne.wem\ngroup = -R3>1\ngroup = -R2>1\n'
        choices, _, _ = variants(text)
        self.assertEqual(len(choices), 5)
        self.assertEqual([len(p) for _, p in choices], [2]*5)
        self.assertEqual([p[7] for _, p in choices], [1,1,2,2,2])

    def test_layer_product_and_sequence_keep_source_timing(self):
        text='a.wem\nb.wem\ngroup = -R2>1 #p 0.1\nc.wem\nd.wem\ngroup = -R2>1\ngroup = -L2\ne.wem\ngroup = -S2\n'
        choices, _, _ = variants(text)
        self.assertEqual(len(choices), 4)
        self.assertTrue(all('#p 0.1' in t and 'group = -S2' in t for t,_ in choices))

    def test_large_layer_product_covers_each_child(self):
        text=''.join(''.join(f'{i}_{j}.wem\n' for j in range(4))+'group = -R4>1\n' for i in range(8))+'group = -L8\n'
        choices, _, notes = variants(text)
        self.assertEqual(len(choices), 4)
        self.assertTrue(notes)
        for line in range(4, 40, 5):
            self.assertEqual({p[line] for _,p in choices}, {1,2,3,4})

    def test_step_sequence_is_not_randomized(self):
        with self.assertRaisesRegex(ValueError, 'ordered'):
            variants('a.wem\nb.wem\ngroup = -S2>1\n')

    def test_auto_volume_is_reversed(self):
        _, gain, _ = variants('a.wem\n# * master volume: auto (20.0dB)\n')
        self.assertEqual(gain, -20)

    def test_pcm_retains_variant_gain_and_avoids_clipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths=[Path(tmp)/f'{i}.wav' for i in range(2)]
            signal=np.sin(np.arange(4800)*.15).astype(np.float32)*2
            for p in paths:wavfile.write(p,48000,signal)
            gain=pcm_event([dict(path=paths[0],source_db=-20),dict(path=paths[1],source_db=-26)])
            self.assertAlmostEqual(measure(paths[0])['rms_dbfs']+20*np.log10(gain),
                                   20*np.log10(np.sqrt(np.mean(signal**2)))-20,places=2)
            self.assertAlmostEqual(measure(paths[0])['rms_dbfs']-measure(paths[1])['rms_dbfs'],6,places=2)
            self.assertLess(measure(paths[0])['peak_dbfs'],0)

    def test_only_frequent_loud_body_layer_attenuated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);wave=np.sin(np.arange(4800)*.15).astype(np.float32)
            wavfile.write(root/'body.wav',48000,wave*.8)
            wavfile.write(root/'attack.wav',48000,wave*.1)
            body=dict(event='Play_c472005000',files=['body.wav'],volume=1,t=0)
            attack=dict(event='Play_c472006000',files=['attack.wav'],volume=1,t=0)
            pack=dict(clips={str(i):[body.copy() for _ in range(4)]+[attack.copy()] for i in range(3000,3008)})
            report=level_pack(pack,root)
            self.assertEqual(report['outliers'][0]['attenuation_db'],9)
            self.assertAlmostEqual(pack['clips']['3000'][0]['volume'],10**(-9/20))
            self.assertEqual(pack['clips']['3000'][-1]['volume'],1)

    def test_legacy_annotation_requires_owned_original_and_source_cutoff(self):
        import repair_audio
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/'audio.json'
            original=dict(source_model='c4720',clips={'3000':[dict(t=0,event='Play_c472005000',files=['step.wav'],volume=1)]})
            expected=hashlib.sha256((json.dumps(original,indent=2)+'\n').encode()).hexdigest()
            original['clips']['3000'][0].update(end=1,cutoff=True)
            path.write_text(json.dumps(original,indent=2)+'\n')
            tae=root/'extracted/eldenring/source/tae/c4720.json';tae.parent.mkdir(parents=True)
            tae.write_text(json.dumps([dict(id=3000,events=[dict(start=0,end=1,name='Play Sound',params={'Sound Type':1,'Sound ID':472005000,'Playback Behavior Type':1})])]))
            with patch.object(repair_audio,'ROOT',root):
                self.assertTrue(repair_audio.legacy_cutoff_annotation(path,expected))
                self.assertFalse(repair_audio.legacy_cutoff_annotation(path,'0'*64))
                original['clips']['3000'][0]['end']=2
                path.write_text(json.dumps(original,indent=2)+'\n')
                self.assertFalse(repair_audio.legacy_cutoff_annotation(path,expected))


if __name__=='__main__':unittest.main()
