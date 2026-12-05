"""Keep the collector's Phase 2.1 preset, version and client contract aligned."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import sys

COLLECTOR = Path(__file__).resolve().parents[1] / "code" / "collector"
sys.path.insert(0, str(COLLECTOR))

import nero_vla_client as client
import nero_vla_web as web

VARIANT = "M5-P21-Prefix"


class Phase21CollectorTest(unittest.TestCase):
    def test_checked_in_preset_matches_embedded_default(self):
        presets = json.loads((COLLECTOR / "nero_vla_presets.json").read_text())
        self.assertEqual([p for p in presets if p["name"] == VARIANT], [web.PHASE21_PREFIX_PRESET])
        with patch.object(Path, "read_text", return_value=json.dumps([{"name": "local"}])):
            self.assertEqual(web.load_presets(), [{"name": "local"}, *web.CURRENT_PRESETS])
        with patch.object(Path, "read_text", side_effect=FileNotFoundError):
            self.assertIn(web.PHASE21_PREFIX_PRESET, web.load_presets())

    def test_local_override_preserved(self):
        local = dict(web.PHASE21_PREFIX_PRESET, host="127.0.0.1", port=16717)
        with patch.object(Path, "read_text", return_value=json.dumps([local])):
            self.assertEqual([p for p in web.load_presets() if p["name"] == VARIANT], [local])

    def test_plan_reports_running_web_source_hash(self):
        results = []
        handler = SimpleNamespace(path="/api/plan", _send=lambda *args: results.append(args))
        with patch.object(web, "plan_state", return_value={}), patch.object(web, "load_presets", return_value=[]):
            web.H.do_GET(handler)
        [(code, payload)] = results
        self.assertEqual(code, 200)
        self.assertEqual(payload["web_source_sha256"], sha256((COLLECTOR / "nero_vla_web.py").read_bytes()).hexdigest())

    def test_phase21_client_validates_joint_step_flag_contract(self):
        metadata = {
            "action_layout": "nero_joint_sb", "action_dim": 8, "action_horizon": 30,
            "gripper_mode": "absolute", "step_flag": {"enabled": True, "manual_step_confirmation": True},
        }
        client.check_step_controls(metadata, "dry", True, "/tmp/step", VARIANT)
        client.check_step_controls(metadata, "live", True, "/tmp/step", VARIANT)
        for mismatch in (
            {"action_layout": "nero_ee_sb"}, {"action_dim": 14}, {"action_horizon": 10},
            {"gripper_mode": "delta"}, {"step_flag": {"enabled": True}}, {"step_flag": None},
        ):
            with self.subTest(mismatch=mismatch), self.assertRaisesRegex(ValueError, VARIANT):
                client.check_step_controls({**metadata, **mismatch}, "dry", True, "/tmp/step", VARIANT)
        with self.assertRaisesRegex(ValueError, "--step-prompt"):
            client.check_step_controls(metadata, "dry", False, "/tmp/step", VARIANT)


if __name__ == "__main__":
    unittest.main()
