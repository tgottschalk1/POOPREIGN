"""Offline regression: weighted helpers must inherit animated parents without shifting NSA tracks."""
import unittest

from ds2_model_helpers import include_weighted_helpers, require_weighted_coverage


class WeightedHelpersTest(unittest.TestCase):
    def setUp(self):
        self.root = dict(name="Root", parent=-1, t=[0, 0, 0, 1], r=[0, 0, 0, 1], s=[1, 1, 1, 1])
        self.skeleton = {"bones": [self.root]}
        self.bind = {"Twist": dict(parent="Helper", t=[1, 0, 0], r=[0, 0, 0, 1], s=[1, 1, 1]),
                     "Helper": dict(parent="Root", t=[0, 2, 0], r=[0, 0, 0, 1], s=[1, 1, 1])}
        self.mesh = dict(nodes=["Root", "Twist", "Helper"], bones=[[1, 0, 0, 0]], weights=[[1, 0, 0, 0]])

    def test_appends_ancestry_and_preserves_original_channel(self):
        result, added = include_weighted_helpers(self.skeleton, self.bind, self.mesh)
        self.assertEqual(added, ["Helper", "Twist"])
        self.assertEqual(result["bones"][0], self.root)
        self.assertEqual([b["parent"] for b in result["bones"]], [-1, 0, 1])
        self.assertEqual(result["bones"][2]["t"], [1, 0, 0, 1])
        self.assertEqual(self.skeleton["bones"], [self.root])
        self.assertEqual(include_weighted_helpers(result, self.bind, self.mesh), (result, []))

    def test_absent_source_bind_fails(self):
        with self.assertRaisesRegex(ValueError, "no source bind"):
            include_weighted_helpers(self.skeleton, {}, self.mesh)

    def test_cycle_fails(self):
        self.bind["Helper"]["parent"] = "Twist"
        with self.assertRaisesRegex(ValueError, "ancestry cycle"):
            include_weighted_helpers(self.skeleton, self.bind, self.mesh)

    def test_zero_weight_extra_ignored(self):
        self.mesh["weights"] = [[0, 1, 0, 0]]
        self.assertEqual(include_weighted_helpers(self.skeleton, {}, self.mesh), (self.skeleton, []))

    def test_coverage_fails_for_bind_only_weighted_node(self):
        with self.assertRaisesRegex(ValueError, "outside animation rig"):
            require_weighted_coverage(self.skeleton, self.mesh)

    def test_wrong_index_order_fails(self):
        with self.assertRaisesRegex(ValueError, "node prefix"):
            require_weighted_coverage({"bones": [{"name": "Twist"}]}, self.mesh)

    def test_fixed_indices_pass(self):
        result, _ = include_weighted_helpers(self.skeleton, self.bind, self.mesh)
        require_weighted_coverage(result, dict(nodes=["Root", "Helper", "Twist"], bones=[[2]], weights=[[1]]))


if __name__ == "__main__":
    unittest.main()
