"""Lossless score endpoints and masked reference contrasts, without training."""

import hashlib
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "extensions/serving/tools"
previous_path = sys.path.copy()
sys.path.insert(0, str(TOOLS))
from contrast import Model, canonical, contrast
from replay_serving import VerificationError, reader_code

sys.path[:] = previous_path


class ContrastTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "model.zlib"
        self.layer = {"single": [], "interaction": [
            [[0, 1], [[0, 1, 2], [0, 15, 3]], [2, 5] + [0] * 13 + [-2]]
        ]}
        self.state = {
            "format": reader_code().FORMAT, "producer": "2.2.0", "columns": ["x", "y"],
            "schemas": [{"kind": "numeric", "missing": 2, "thresholds": [0]}] * 2,
            "task": "regression", "classes": [], "maps": [[[0, 1, 2]] * 2],
            "support": [[[True, True, False]] * 2],
            "banks": [{"intercept": -0.5, "levels": [self.layer]}],
        }

    def model(self):
        raw = zlib.compress(canonical(self.state))
        self.path.write_bytes(raw)
        return Model(self.path, hashlib.sha256(raw).hexdigest())

    def test_equal_scores_can_hide_opposing_terms(self):
        model = self.model()
        report = contrast(model, [-1, -1], {"y": 1, "x": 1})
        self.assertEqual(report["outputs"][0], report["outputs"][1])
        head = report["heads"][0]
        self.assertTrue(head["reads"][0]["alias"])
        self.assertEqual(head["individual"], [3, -4])
        self.assertEqual(head["pairs"], [{"features": [0, 1], "joint": 1}])
        self.assertEqual(head["delta"], 0)
        self.assertEqual(head["rounding"], 0)
        self.assertEqual(report, contrast(model, [-1, -1], [1, 1]))

    def test_mask_and_zero_are_distinct(self):
        model = self.model()
        read = contrast(model, [None, -1], [1, -1])["heads"][0]["reads"][0]
        self.assertEqual(read["supported"], [False, True])
        self.assertFalse(read["alias"])
        self.assertEqual(read["individual"], [5, 0])
        self.assertEqual(read["joint"], 0)
        self.layer["interaction"][0][2][1] = -0.0
        zero = contrast(self.model(), [None, -1], [1, -1])["heads"][0]["reads"][0]
        self.assertEqual(canonical(zero["values"]), b"[0.0,-0.0]")
        self.assertEqual(zero["supported"], [False, True])

    def test_singleton_and_unsupported_order(self):
        self.layer["interaction"] = [[[1], [[0, 1, 2]], [1, 2, 3]]]
        self.layer["single"] = [[0, [-1, 2, 3]]]
        head = contrast(self.model(), [-1, 1], [1, 1])["heads"][0]
        self.assertEqual(head["individual"], [3, 0])
        self.assertEqual(head["pairs"], [])
        self.layer["interaction"] = [[[0, 1, 0], [[0, 1, 2]] * 3, [0]]]
        with self.assertRaisesRegex(ValueError, "singleton and pair"):
            contrast(self.model(), [-1, -1], [1, 1])

    def test_invalid_requests(self):
        model = self.model()
        with self.assertRaises(VerificationError):
            Model(self.path, "00" * 32)
        for row in ([1], {"x": 1}, [1, "bad"]):
            with self.assertRaises(ValueError):
                contrast(model, [1, 1], row)


if __name__ == "__main__":
    unittest.main()
