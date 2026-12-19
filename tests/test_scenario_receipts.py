"""本地演练只记录可复查的业务结果。"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import check_business_scenarios as scenarios


class ScenarioReceipts(unittest.TestCase):
    def test_mask_addresses_paths_and_replay_credentials_recursively(self):
        payload = {
            "path": "/api/forecasts", "status": 200, "forecast_id": "abc",
            "events": [{"report_path": r"D:\workspace\file", "preview_id": "private",
                        "owner": "user1", "authorization": "Bearer token",
                        "recipient": "abc@example.invalid", "recipients": ["abc@example.invalid"],
                        "__rendered_content": "abc@example.invalid", "metrics": {"absolute_error": 0}},
                       {"note": "发送到 abc+test@example.invalid。", "memory_key": "key"}],
        }
        cleaned = scenarios.clean(payload)
        self.assertEqual(cleaned["path"], "/api/forecasts")
        self.assertEqual(cleaned["events"][0], {"metrics": {"absolute_error": 0}})
        self.assertEqual(cleaned["forecast_id"], "abc")
        self.assertNotIn("@", json.dumps(cleaned))
        self.assertEqual(payload["events"][0]["owner"], "user1")

    def test_every_case_points_at_a_distinct_real_test(self):
        self.assertEqual(len(set(scenarios.CASES.values())), len(scenarios.CASES))
        for test in scenarios.CASES.values():
            with self.subTest(test=test):
                self.assertRegex(test, r"^test_\w+\.\w+\.test_\w+$")
