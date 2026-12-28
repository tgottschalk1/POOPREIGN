"""Source event classification regressions; no game or source asset required."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/audio"))
from build_sekiro_audio import events


class SekiroAudioEvents(unittest.TestCase):
    def test_floor_events_do_not_disappear_into_voice_namespace(self):
        tae=[dict(id=3000,events=[dict(type=128,start=.2,params={"Sound Type":"8 (Floor Material Determined)","Sound ID":"510001001"}),
                                 dict(type=128,start=.4,params={"Sound Type":"7 (Voice)","Sound ID":"510001001"})])]
        self.assertEqual(list(events(tae)),[(3000,.2,"c510001001",0),(3000,.4,"v510001001",0)])

    def test_source_state_filters_and_timing_survive(self):
        tae=[dict(id=100003000,events=[dict(type=129,start=1.25,params={"Sound Type":"1 (Character)","Sound ID":"540008000","State Info":"4"})])]
        self.assertEqual(list(events(tae)),[(100003000,1.25,"c540008000",4)])


if __name__=="__main__":unittest.main()
