"""Check generated combat clocks against physical clips and extracted source data.

These integration checks use the owner's ignored RoR2 extraction. They never
launch a game or install files. Missing source data skips the asset checks.
"""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/ror2"))
import build_ror2_enemy as builder
import ror2_controller as controller


def generated(key, output):
    src = ROOT / "extracted/ror2" / key
    cfg = builder.roster()[key]
    gameplay = json.loads((src / "gameplay.json").read_text())
    model = json.loads((src / "model.json").read_text())
    clips = builder.Clips(src)
    loco = builder.locomotion(clips, cfg)
    loco["idle"] = builder.measured_idle(key, clips, loco["idle"])
    _, events, sources, _, sounds, plan = builder.plan_attacks(cfg, gameplay, clips, model, loco, key)
    clip_dir = output / "clips"
    shutil.copytree(src / "clips", clip_dir)
    manifest = json.loads((clip_dir / "manifest.json").read_text())
    tracks = json.loads((src / "dummy_tracks.json").read_text())
    for nid, sid in plan["aliases"].items():
        clip = controller.retime_clip(json.loads((clip_dir / f"{sid}.json").read_text()), 1, nid)
        clip.pop("root_motion", None)
        (clip_dir / f"{nid}.json").write_text(json.dumps(clip))
        manifest["clips"].append(dict(anim_id=nid, duration=clip["duration"]))
        if str(sid) in tracks["clips"]:
            tracks["clips"][str(nid)] = tracks["clips"][str(sid)]
    (clip_dir / "manifest.json").write_text(json.dumps(manifest))
    tracks_path = output / "tracks.json"
    tracks_path.write_text(json.dumps(tracks))
    plan.update(events=events, sources=sources, capsule=builder.capsule_of(cfg, gameplay, model["nr_scale"]))
    config, _, _ = controller.build(cfg, gameplay, clips, loco, model, plan, src, clip_dir, sounds, tracks_path)
    rows, _ = builder.param_rows(cfg, gameplay, sources, model["nr_scale"])
    return config, events, rows, clips


class PinnedHeight(unittest.TestCase):
    def test_templar_uses_player_height(self):
        cfg = builder.roster()["claybruiser"]
        self.assertEqual(cfg["height_m"], 1.75)
        def mesh(height):
            return {"meshes": [{"positions": [[0, -0.2, 0], [0, height - 0.2, 0]]}]}
        self.assertEqual(builder.check_roster_height(cfg, mesh(1.75)), 1.75)
        self.assertAlmostEqual(builder.check_roster_height({}, mesh(6.63)), 6.63)
        with self.assertRaisesRegex(ValueError, "--extract"):
            builder.check_roster_height(cfg, mesh(6.63))


    def test_cached_models_and_hitboxes_match_roster(self):
        checked = 0
        for key, cfg in builder.roster().items():
            src = ROOT / "extracted/ror2" / key
            if not (src / "model.json").exists():
                continue
            with self.subTest(enemy=key):
                model = json.loads((src / "model.json").read_text())
                self.assertAlmostEqual(builder.check_roster_height(cfg, model), cfg["height_m"], delta=0.01)
                tracks = json.loads((src / "dummy_tracks.json").read_text())["rest"]
                for dummy in model["dummies"]:
                    for x, y in zip(dummy["position"], tracks[str(dummy["id"])]):
                        self.assertAlmostEqual(x, y, delta=0.002)
                for group in json.loads((src / "gameplay.json").read_text())["hitbox_groups"]:
                    for box in group["boxes"]:
                        a, b, length = sorted(box["box_size"])
                        self.assertAlmostEqual(box["radius"], (a*a + b*b)**0.5 / 2, delta=0.001)
                        ends = [tracks[str(i)] for i in box["dummies"]]
                        span = sum((x-y)**2 for x,y in zip(*ends))**0.5
                        self.assertAlmostEqual(span, max(0, length - 2*box["radius"]), delta=0.004)
                checked += 1
        if not checked:
            self.skipTest("No local RoR2 models")


class GeneratedCombatClocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.results = {}
        for key, cfg in builder.roster().items():
            if cfg.get("shelved"):
                continue
            if not (ROOT / "extracted/ror2" / key / "gameplay.json").exists():
                continue
            out = Path(cls.temp.name) / key
            out.mkdir()
            cls.results[key] = (out, *generated(key, out))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def result(self, key):
        if key not in self.results:
            self.skipTest(f"No local RoR2 extraction for {key}")
        return self.results[key]

    def test_manifest_and_metadata_match_physical_clip_duration(self):
        self.result("imp")
        for key, (out, _, _, _, clips) in self.results.items():
            entries = json.loads((out / "clips/manifest.json").read_text())["clips"]
            for entry in entries:
                cid = entry["anim_id"]
                physical = json.loads((out / "clips" / f"{cid}.json").read_text())["duration"]
                with self.subTest(key=key, clip=cid):
                    self.assertAlmostEqual(entry["duration"], physical, places=5)
                    # Old raw clip metadata predates frame quantization. Derived
                    # entries must use the exact newly encoded/retimed duration.
                    if entry.get("source_entry", "").endswith(".anim"):
                        continue
                    self.assertAlmostEqual(clips.meta[cid]["duration"], physical, places=5)

    def test_elder_lemurian_telegraphs_flame_before_damage(self):
        _, config, *_ = self.result("lemurianbruiser")
        step = next(t for s in config["skills"].values() for t in s["steps"]
                    if t["state"] == "Flamebreath" and t["hits"])
        stream = next(e for e in step["vfx"] if e.get("fx") == "FlamebreathEffect")
        self.assertGreaterEqual(step["hits"][0]["t"] - stream["t"], 0.44)
        self.assertLessEqual(step["hits"][-1]["t"], stream["t"] + stream["duration"])
        self.assertTrue(all(h["dummy"] == stream["dummy"] for h in step["hits"]))

    def test_imp_blink_arrival_matches_blast(self):
        _, config, *_ = self.result("impboss")
        blink = next(t for s in config["skills"].values() for t in s["steps"] if t["state"] == "BlinkState")
        arrival = next(e for e in blink["vfx"] if e.get("fx") == "ImpBossBlinkDestination")
        self.assertAlmostEqual(arrival["t"], blink["hits"][0]["t"], places=3)
        self.assertEqual(blink["hits"][0]["radius"], 5.0)

    def test_templar_uses_muzzle_for_all_minigun_events(self):
        _, config, *_ = self.result("claybruiser")
        shots = [t for t in config["skills"]["primary"]["steps"] if t["state"].startswith("Minigun")]
        self.assertTrue(any(t["hits"] for t in shots))
        self.assertEqual({e["dummy"] for t in shots for e in t["vfx"] + t["hits"]}, {104})

    def test_voidling_emits_thirty_missiles_then_recovers(self):
        _, config, events, rows, clips = self.result("voidraidcrab")
        steps = [s for s in config["skills"]["primary"]["steps"] if s["state"] == "FireMissiles"]
        self.assertEqual(len(steps), 1)
        step = steps[0]
        self.assertAlmostEqual(step["duration"], 5, places=3)
        releases = [e["start"] for e in events[step["clip"]] if e["type"] == 2]
        self.assertEqual(len(releases), 5)
        for actual, expected in zip(releases, (0, .5, 1, 1.5, 2)):
            self.assertAlmostEqual(actual, expected, delta=.002)
        missiles = next(r["set"] for r in rows if r["param"] == "Bullet" and r.get("name") == "RoR2 VoidRaidCrabMissileProjectile")
        self.assertEqual(len(releases) * missiles["numShoot"], 30)
        self.assertEqual(missiles["homingAngle"], 360)
        self.assertEqual(missiles["homingAngleX"], 360)
        self.assertAlmostEqual(missiles["initVellocity"], 70 * controller.SPEED)
        self.assertAlmostEqual(step["duration"] - releases[-1], 3, delta=.002)
        self.assertIn("FireEyeBlast1", clips.meta[step["clip"]]["name"])
        self.assertNotIn("Windup", clips.meta[step["clip"]]["name"])

    def test_shared_eye_animation_does_not_share_damage_events(self):
        _, config, events, rows, _ = self.result("voidraidcrab")
        bullet = next(r for r in rows if r["param"] == "Bullet" and r.get("name") == "RoR2 VoidRaidCrabMissileProjectile")
        missile_judge = next(r["set"]["behaviorJudgeId"] for r in rows if r["param"] == "BehaviorParam" and r["set"].get("refId") == bullet["id"])
        for step in config["skills"]["secondary"]["steps"]:
            judges = [v["i32"] for e in events.get(step["clip"], []) if e["type"] == 2
                      for v in e["set"] if v["offset"] == 8]
            self.assertNotIn(missile_judge, judges)

    def test_imp_additive_and_override_layers_share_source_clock(self):
        _, config, events, _, _ = self.result("imp")
        step = config["skills"]["primary"]["steps"][0]
        self.assertAlmostEqual(step["duration"], 1.2, places=3)
        strikes = [e["start"] for e in events[step["clip"]] if e["type"] == 1]
        self.assertEqual(len(strikes), 2)
        # Source reference overlap_active receipts: right .467 s / left .657 s.
        self.assertAlmostEqual(strikes[0], .467, delta=.01)
        self.assertAlmostEqual(strikes[1], .657, delta=.01)

    def test_sustained_states_share_one_duration_budget(self):
        _, config, _, _, _ = self.result("voidraidcrab")
        for name, expected in (("SpinBeamAttack", 8), ("VacuumAttack", 10)):
            steps = [s for skill in config["skills"].values() for s in skill["steps"] if s["state"] == name]
            self.assertAlmostEqual(sum(s["duration"] for s in steps), expected, delta=.01)
        _, config, _, _, _ = self.result("clayboss")
        steps = [s for s in config["skills"]["special"]["steps"] if s["state"] == "Recover"]
        self.assertAlmostEqual(sum(s["duration"] for s in steps), 1.5 + 15, delta=.02)

    def test_siphon_keeps_damage_ticks_after_its_short_animation_loop(self):
        _, config, events, _, _ = self.result("clayboss")
        step = next(s for s in config["skills"]["special"]["steps"] if s["state"] == "Recover" and s["duration"] == 15)
        hits = [e["start"] for e in events[step["clip"]] if e["type"] == 1]
        self.assertGreater(len(hits), 20)
        self.assertGreater(hits[-1], 14)

    def test_looped_pose_preserves_binding_and_cadence(self):
        from hk_spline import decode_clip
        out, config, _, _, _ = self.result("clayboss")
        source = json.loads((out / "clips/3010.json").read_text())
        step = next(s for s in config["skills"]["special"]["steps"] if s["duration"] == 15)
        loop = json.loads((out / "clips" / f"{step['clip']}.json").read_text())
        self.assertEqual(loop["binding"], source["binding"])
        # ChannelSiphon's four-frame cycle must keep the same phase many cycles
        # later, instead of being stretched over the whole fifteen seconds.
        period_frames = round(source["duration"] * 30)
        for frame in (1, 2):
            a = decode_clip(loop, frame)
            b = decode_clip(loop, frame + 20 * period_frames)
            for bone in a:
                for x, y in zip(a[bone][0], b[bone][0]):
                    self.assertAlmostEqual(x, y, delta=.002)


if __name__ == "__main__":
    unittest.main()
