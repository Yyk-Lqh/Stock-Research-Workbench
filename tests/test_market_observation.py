"""Recover an actual daily bar by explicit, one-record consent on a local fixture."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import test_forecast_review as reviews
import test_mode_isolation as modes
from stock_predict_mailer.agent_service.contracts import instant, utcnow
from stock_predict_mailer.control import analysis_tools, market_context
from stock_predict_mailer.control.market_feed import SHANGHAI
from stock_predict_mailer.core import write_json
from stock_predict_mailer.plugins.builtin.market import TencentSource

TARGET = datetime(2025, 3, 14, 15, tzinfo=SHANGHAI)
PATH = "/api/tasks/price/forecast"


class MarketObservationTests(unittest.TestCase):
    owner = modes.ModeIsolationTests.owner
    tearDown = modes.ModeIsolationTests.tearDown
    seed = reviews.ForecastReviewTests.seed
    link = reviews.ForecastReviewTests.link

    def setUp(self):
        modes.ModeIsolationTests.setUp(self)
        self.user = self.owner()
        self.record = self.seed(self.user, "price", generated=TARGET - timedelta(hours=1))
        write_json(self.f.root / "market.json", {"sources": ["market_tencent"]})
        self.install()
        self.body = {"market_revision": self.revision, "subject": "600519.SH",
                     "forecast_record_id": self.record["integrity_id"]}
        self.rows = [{"at": "2025-03-" + day, "symbol": "sh600519", "unit": "CNY", "close": price,
                      "synthetic": True, "adjustment": "none", "available_at": f"2025-03-{day}T15:05:00+08:00"}
                     for day, price in (("12", 101), ("13", 100), ("14", 114), ("17", 9999))]
        self.bars = self.enterContext(patch.object(TencentSource, "bars", return_value=self.rows))

    def install(self, installed=True):
        catalog = analysis_tools.install(self.server.store, self.user, market_context.TOOL, installed)
        if installed:
            self.revision = next(row["market_revision"] for row in catalog["tools"] if row["id"] == market_context.TOOL)

    def post(self, body=None, *, headers=modes.STANDARD, path=PATH, action="market-observation"):
        return self.client.post(path + "/" + action, json=self.body if body is None else body, headers=headers)

    def read(self):
        return self.client.get(PATH, headers=modes.STANDARD).raise_for_status().json()

    def query(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        candidate = response.json()
        self.assertEqual(candidate["state"], "candidate", candidate)
        return candidate

    def preview(self, candidate):
        request = {"candidate_id": candidate["candidate_id"]}
        response = self.post(request, action="preview")
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["metrics"]["absolute_error"], 4)
        self.assertEqual(result["observation"], candidate["observation"])
        self.assertEqual(result["input"]["format"], "market")
        return {"preview": {**request, "as_of": result["as_of"]}, **{
            name: result[name] for name in ("preview_id", "observation_id", "forecast_record_id")}}

    def test_approved_day_only_preview_confirm_and_replay(self):
        self.assertEqual(self.read()["evaluations"], [])
        self.bars.assert_not_called()
        candidate = self.query()
        self.assertEqual(self.bars.call_args.args[:3], ("sh600519", TARGET.date() - timedelta(days=59), TARGET.date()))
        actual = candidate["observation"]
        self.assertIs(actual["synthetic"], True)
        self.assertEqual((actual["value"], instant(actual["observed_at"]), instant(actual["available_at"])),
                         (114, TARGET, TARGET + timedelta(minutes=5)))
        self.assertIn("不复权", actual["source"])
        self.assertNotIn("9999", str(actual))
        self.assertLessEqual(instant(candidate["collected_at"]), utcnow())
        self.assertEqual(candidate["quality"]["excluded_future"], 1)
        self.assertFalse(candidate["persisted"])
        save = self.preview(candidate)
        self.assertEqual(self.read()["evaluations"], [])
        first = self.post(save, action="evaluate").raise_for_status().json()
        self.assertTrue(first["persisted"])
        self.assertEqual(first["evaluation"]["observation"], actual)
        self.assertEqual(self.post(save, action="evaluate").json()["evaluation"], first["evaluation"])
        self.assertEqual(self.bars.call_count, 1)
        again = self.preview(self.query())
        self.assertEqual(self.post(again, action="evaluate").json()["evaluation"], first["evaluation"])
        self.assertEqual(self.read()["evaluations"], [first["evaluation"]])

    def test_only_current_private_standard_consent_is_dispatched(self):
        for changes in ({"subject": "600520.SH"}, {"market_revision": None}, {"market_revision": "old"},
                        {"forecast_record_id": "bad"}, {"url": "http://127.0.0.1/"}):
            with self.subTest(changes=changes):
                self.assertIn(self.post({**self.body, **changes}).status_code, (400, 403, 409))
        for headers in ({}, modes.PROFESSIONAL):
            self.assertIn(self.post(headers=headers).status_code, (400, 403))
        self.install(False)
        self.install()
        self.assertNotEqual(self.body["market_revision"], self.revision)
        self.assertIn(self.post().status_code, (400, 403, 409))
        self.owner()
        self.assertEqual(self.post().status_code, 403)
        self.bars.assert_not_called()

    def test_reject_unowned_forecast_wrong_instrument_horizon_unit_or_future(self):
        for i, (owner, target, changes) in enumerate([
            (None, TARGET, {}), (self.user, TARGET, {"subject": "000001.SH"}),
            (self.user, TARGET, {"metric": "close"}), (self.user, TARGET, {"unit": "USD"}),
            (self.user, TARGET + timedelta(seconds=1), {}), (self.user, utcnow() + timedelta(minutes=50), {}),
        ]):
            tid = f"other-{i}"
            record = self.seed(owner, tid, generated=target-timedelta(hours=1), **changes)
            body = {**self.body, "subject": record["prediction"]["subject"], "forecast_record_id": record["integrity_id"]}
            with self.subTest(case=i):
                self.assertIn(self.post(body, path=f"/api/tasks/{tid}/forecast").status_code, (400, 403, 409))
        self.bars.assert_not_called()

    def test_no_close_substitution_or_unknown_declarations(self):
        for change in ("missing", "synthetic", "available_at", "symbol", "unit", {"suspended": True},
                       {"synthetic": False}, {"adjustment": "qfq"}, {"symbol": "sh600520"},
                       {"available_at": (utcnow() + timedelta(hours=1)).isoformat()}):
            rows = [dict(row) for row in self.rows]
            if change == "missing":
                del rows[2]
            elif isinstance(change, str):
                del rows[2][change]
            elif "synthetic" in change:
                for row in rows:
                    row.update(change)
            else:
                rows[2].update(change)
            self.bars.return_value = rows
            with self.subTest(change=change):
                result = self.post().raise_for_status().json()
                self.assertEqual(result["state"], "unavailable")
                self.assertTrue(result["reason"])
                self.assertFalse({"candidate_id", "observation", "closes"} & result.keys())
        self.assertFalse(self.read()["evaluations"])

    def test_candidate_expires_is_bound_to_task_and_rejects_edits(self):
        candidate = self.query()
        request = {"candidate_id": candidate["candidate_id"]}
        self.seed(self.user, "other", generated=TARGET - timedelta(hours=1))
        self.assertIn(self.post(request, action="preview", path="/api/tasks/other/forecast").status_code, (403, 409))
        altered = {**candidate["observation"], "value": 666}
        self.assertEqual(self.post({**request, "observation": altered}, action="preview").status_code, 400)
        self.assertEqual(self.post({"observation": altered}, action="preview").status_code, 400)
        with patch("stock_predict_mailer.control.market_observation.monotonic", return_value=1e15):
            self.assertEqual(self.post(request, action="preview").status_code, 409)
        self.assertFalse(self.read()["evaluations"])

    def test_failed_primary_cannot_dispatch_to_backup_after_revocation(self):
        from stock_predict_mailer.plugins.builtin.eastmoney import EastmoneySource

        write_json(self.f.root / "market.json", {"sources": ["market_tencent", "market_eastmoney"]})
        self.install()
        self.body["market_revision"] = self.revision

        def fail_and_revoke(*args):
            self.install(False)
            raise OSError("fixture")

        self.bars.side_effect = fail_and_revoke
        with patch.object(EastmoneySource, "bars", return_value=self.rows) as backup:
            self.assertEqual(self.post().status_code, 403)
            backup.assert_not_called()

    def test_revocation_after_preview_or_while_collecting(self):
        save = self.preview(self.query())
        self.install(False)
        self.assertEqual(self.post(save, action="evaluate").status_code, 403)
        self.install()
        self.body["market_revision"] = self.revision

        def revoke(*args):
            self.install(False)
            return self.rows

        self.bars.side_effect = revoke
        response = self.post()
        self.assertEqual(response.status_code, 403, response.text)
        self.assertNotIn("114", response.text)
        self.assertEqual(self.read()["evaluations"], [])
