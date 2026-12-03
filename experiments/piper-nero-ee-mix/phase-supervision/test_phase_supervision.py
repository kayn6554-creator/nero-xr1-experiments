import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from phase_supervision import PHASE_IDS, PhaseSupervision, infer_phases, load_phase_manifest
from prepare import patch_dataset, patch_model


class PhaseSupervisionTests(unittest.TestCase):
    def test_phases_follow_sustained_feedback_and_leave_static_episodes_unknown(self):
        feedback = [1] * 12 + [0] + [1] * 7 + [0] * 20 + [1] * 20
        labels = infer_phases(feedback, 10)
        self.assertEqual(labels[12], PHASE_IDS["pre_grasp"])
        self.assertEqual(labels[20], PHASE_IDS["gripper_transition"])
        self.assertEqual(labels[32], PHASE_IDS["holding"])
        self.assertEqual(labels[-1], PHASE_IDS["after_release"])
        self.assertTrue((infer_phases([0.5] * 50, 10) == PHASE_IDS["unknown"]).all())

    def test_chunk_crosses_phase_boundary_without_reenabling_padding_or_nero_channels(self):
        with tempfile.TemporaryDirectory() as directory:
            episode = Path(directory) / "piper.json"
            episode.write_text(json.dumps({
                "num_frames": 5, "fps": 10,
                "proprios": {"left_gripper_pos": [1] * 5},
            }))
            manifest = Path(directory) / "manifest.json"
            manifest.write_text(json.dumps({episode.name: [[2, 4, "alignment"]]}))
            model = PhaseSupervision(manifest)
            mask = np.zeros((30, 60), dtype=np.int32)
            mask[:4, :7] = 1
            weights = model.sample_weights(mask, str(episode), 1, 4, True)
            np.testing.assert_allclose(weights[:4, [0, 3, 6]], [
                [0.60, 0.40, 0.25],
                [0.35, 0.20, 0.0],
                [0.35, 0.20, 0.0],
                [0.60, 0.40, 0.25],
            ])
            self.assertFalse(weights[4:].any())
            self.assertFalse(weights[:, 7:].any())
            mask[:4, 7:9] = 1
            np.testing.assert_array_equal(model.sample_weights(mask, "missing", 1, 4, False), mask)

    def test_manifest_rejects_conflicting_intervals(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text('{"piper.json": [[1, 6, "alignment"], [5, 8, "holding"]]}')
            with self.assertRaisesRegex(ValueError, "overlapping"):
                load_phase_manifest(manifest)

    def test_atlas_dataset_patch_and_incompatible_source_failure(self):
        snapshot = Path(__file__).resolve().parent.parent / "atlas-export-20261126/xr1_overlay"
        original = (snapshot / "mibot/data/datasets/json_dataset.py").read_text()
        updated = patch_dataset(original)
        self.assertIn('phase_fields["action_supervision_weight"]', updated)
        self.assertIn('"action_mask": torch.from_numpy(action_mask)', updated)
        with self.assertRaisesRegex(ValueError, "expected one source match"):
            patch_model("class XR1: pass\n")


if __name__ == "__main__":
    unittest.main()
