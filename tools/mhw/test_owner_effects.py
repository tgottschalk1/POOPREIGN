"""Offline regressions for the 2026-12-13 MHW owner notes. No game or live asset writes."""
import unittest

import mhw_hits as hits


class OwnerEffectsTests(unittest.TestCase):
    def test_roster_requires_explicit_element(self):
        from mhw_roster import ROSTER
        for _, _, em, *_ in ROSTER:
            if em != "em127":
                self.assertIn(hits.projectile_profile(em)["visual"], hits.VISUAL_FX)
        with self.assertRaises(KeyError):
            hits.projectile_profile("em999")

    def test_deathblight_and_ice_are_not_fire(self):
        for em in ("em043", "em115"):
            self.assertEqual(hits.projectile_profile(em)["status"], ("curseAttackPower", 60))
            self.assertEqual(hits.projectile_profile(em)["visual"], "death")
        self.assertEqual(hits.projectile_profile("em042")["status"], ("freezeAttackPower", 60))
        for em in ("em007", "em110", "em116", "em118", "em101", "em103", "em108"):
            self.assertEqual(hits.projectile_profile(em)["element"], "physical")

    def test_fatalis_breath_keeps_the_full_stream(self):
        frames, beam = hits.stream_frames("em013", "L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT",
                                         [(148, 16), (212, 134), (399, 134)], [{"beam": False}], 450, (7, 451))
        self.assertTrue(beam)
        self.assertGreater(len(frames), 30)
        self.assertEqual((min(frames), max(frames)), (148, 404))

    def test_bomb_contact_only_starts_the_fuse(self):
        source = {"judge": 101, "kind": "projectile", "element": "physical", "visual": "fire",
                  "bomb": {"speed": 1.5, "spread": 60, "per_spawn": 1, "fuse": 3.0}, "blast": 3.2}
        rows = [{"param": "Bullet", "id": i, "set": {}} for i in (1001, 1501)]
        hits.fireball_visuals(rows, [source], lambda _: 1001)
        shot, blast, fuse = (r["set"] for r in rows)
        self.assertEqual(shot["atkId_Bullet"], -1)
        self.assertEqual(shot["isPenetrateMap"], 0)
        self.assertEqual(shot["HitBulletID"], 1601)
        self.assertEqual(fuse["intervalCreateBulletId"], 1501)
        self.assertEqual(fuse["intervalCreateWaitTime"], 3.0)
        self.assertEqual(blast["hitRadius"], 3.2)

    def test_muzzle_companion_does_not_shorten_anjanath_breath(self):
        frames, beam = hits.stream_frames("em100", "BREATH_SHOOT_RG", [(14, 11), (16, 17)], [{"beam": False}], 150)
        self.assertTrue(beam)
        self.assertGreaterEqual(max(frames), 70)

    def test_visual_stream_has_no_damage_or_impact_child(self):
        source = {"judge": 1, "kind": "projectile", "element": "fire", "visual": "flame", "beam": True, "visual_only": True}
        rows = [{"param": "Bullet", "id": 1001, "set": {"atkId_Bullet": 1001, "HitBulletID": 1501}}]
        hits.fireball_visuals(rows, [source], lambda _: 1001)
        self.assertEqual(rows[0]["set"]["atkId_Bullet"], -1)
        self.assertEqual(rows[0]["set"]["HitBulletID"], -1)

    def test_native_effects_follow_the_profile(self):
        for em in ("em043", "em115", "em042", "em110", "em116", "em105", "em023"):
            source = {"judge": 1, "kind": "projectile", **hits.projectile_profile(em)}
            rows = [{"param": "Bullet", "id": 1001, "set": {}}]
            hits.fireball_visuals(rows, [source], lambda _: 1001)
            self.assertNotEqual(rows[0]["set"]["sfxId_Bullet"], hits.FIRE_FX["bullet"])


if __name__ == "__main__":
    unittest.main()
