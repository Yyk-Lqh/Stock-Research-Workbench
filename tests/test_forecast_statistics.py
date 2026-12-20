"""个人复盘只汇总同口径样本，并按生成月份解释最新有效回执。"""
import json
import math
import unittest
from datetime import timedelta

import test_forecast_review as fixtures
import test_mode_isolation as modes
from stock_predict_mailer.agent_service.contracts import instant
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive
from stock_predict_mailer.control.forecast_review import _errors
from test_forecast_tasks import inputs
from test_observation_preview import actual


class ForecastStatisticsTests(unittest.TestCase):
    setUp = fixtures.ForecastReviewTests.setUp
    tearDown = fixtures.ForecastReviewTests.tearDown
    owner = fixtures.ForecastReviewTests.owner
    read = fixtures.ForecastReviewTests.read
    link = fixtures.ForecastReviewTests.link

    def add(self, owner, tid, generated, value, *, model="第一版", zone="Asia/Shanghai", kind="both", subject="600519.SH"):
        p, d = inputs()
        issued = instant(generated)
        target = issued + timedelta(hours=1)
        p.update(prediction_id=tid, subject=subject, model_version=model, generated_at=issued.isoformat(),
                 valid_until=(issued + timedelta(minutes=30)).isoformat())
        if kind == "numeric":
            del p["direction"]
        elif kind == "direction":
            del p["value"], p["value_unit"]
        d.update(timezone=zone, target_at=target.isoformat())
        d["reference"].update(observed_at=p["generated_at"], available_at=p["generated_at"])
        archive = ForecastArchive(self.f.root)
        record = archive.register(p, d, now=issued + timedelta(seconds=1))["record"]
        self.link(owner, tid, record["forecast_id"])
        archive.evaluate(record["forecast_id"], actual(record, value=value), now=target + timedelta(minutes=2))
        return record

    def test_model_and_zone_partition_before_cursor_without_splitting_each_issue_time(self):
        owner = self.owner()
        self.add(owner, "first", "2024-01-01T00:00:00Z", 110)
        self.add(owner, "second", "2024-01-01T01:02:03.000004Z", 116, subject="SH600519")
        self.add(owner, "new-model", "2024-01-01T02:00:00Z", 130, model="第二版")
        self.add(owner, "other-zone", "2024-01-01T03:00:00Z", 60, zone="UTC")
        page = self.read("stats", limit=2)
        self.assertEqual(page["total"], 3)
        self.assertEqual([(g["model_version"], g["timezone"], g["mae"]) for g in page["groups"]],
                         [("第一版", "UTC", 50), ("第二版", "Asia/Shanghai", 20)])
        tail = self.read("stats", limit=2, before=page["next_before"])
        group, = tail["groups"]
        self.assertIsNone(tail["next_before"])
        self.assertEqual((group["model_version"], group["timezone"], group["count"]), ("第一版", "Asia/Shanghai", 2))
        self.assertEqual((group["mae"], group["baseline_mae"]), (3, 13))
        for row in (self.read()["items"][0], self.read("summary")["recent"][0]):
            self.assertEqual((row["task_id"], row["model_version"], row["timezone"]), ("other-zone", "第一版", "UTC"))

    def test_revision_contributes_once_to_generation_month_with_paired_baseline(self):
        owner = self.owner()
        old = self.add(owner, "old", "2024-01-31T15:59:59Z", 112)
        self.add(owner, "numeric", "2024-01-31T16:00:00Z", 0, kind="numeric")
        self.add(owner, "direction", "2024-02-01T11:00:00Z", 100.1, kind="direction")
        self.assertEqual(self.read("stats")["groups"][0]["trend"][0]["mae"], 2)
        ForecastArchive(self.f.root).evaluate(old["forecast_id"], actual(old, value=108), now=instant("2024-04-01T00:00:00Z"))
        self.link(owner, "duplicate", old["forecast_id"])
        group, = self.read("stats")["groups"]
        self.assertEqual((group["count"], group["direction_count"], group["correct_count"], group["numeric_count"]), (3, 2, 1, 2))
        self.assertEqual((group["start"], group["end"]), ("2024-01-31", "2024-02-01"))
        self.assertAlmostEqual(group["mae"], 56)
        self.assertAlmostEqual(group["rmse"], math.sqrt((2**2 + 110**2) / 2))
        self.assertAlmostEqual(group["baseline_mae"], 54)
        self.assertAlmostEqual(group["baseline_rmse"], math.sqrt((8**2 + 100**2) / 2))
        jan, feb = group["trend"]
        self.assertEqual((jan["month"], jan["count"], jan["baseline_mae"]), ("2024-01", 1, 8))
        self.assertEqual((feb["month"], feb["count"], feb["numeric_count"], feb["mae"]), ("2024-02", 2, 1, 110))
        self.assertEqual(self.read("stats", start="2024-02-01")["groups"][0]["trend"], [feb])
        self.assertEqual(self.read("summary")["recent"][0]["task_id"], "duplicate")

    def test_full_exchange_code_is_exact_and_legacy_subjects_remain_searchable(self):
        owner = self.owner()
        for tid, symbol in (("canonical", "600519.SH"), ("alias", "sh600519"),
                            ("legacy", "600519.SH 历史样本"), ("other", "1600519.SH")):
            self.add(owner, tid, "2024-01-01T00:00:00Z", 110, subject=symbol)
        for query in ("600519.sh", "SH600519", " 600519.SH "):
            with self.subTest(query=query):
                self.assertEqual([r["task_id"] for r in self.read(subject=query)["items"]], ["alias", "canonical"])
                group, = self.read("stats", subject=query)["groups"]
                self.assertEqual((group["subject"], group["count"]), ("600519.SH", 2))
        self.assertEqual(self.read(subject="00519")["total"], 4)
        self.assertEqual(self.read(subject="历史")["items"][0]["task_id"], "legacy")
        self.assertEqual(self.read("stats", subject="历史")["groups"][0]["subject"], "600519.SH 历史样本")

    def test_first_event_must_agree_with_report_even_on_warm_cache(self):
        owner = self.owner()
        record = self.add(owner, "linked", "2024-01-01T00:00:00Z", 110)
        store = self.f.store
        original = {"kind": "forecast", "forecast_id": record["forecast_id"], "forecast_record_id": record["integrity_id"]}
        store.append_event("linked", {**original, "forecast_id": "a"*64})

        def replace_first(event):
            with store.db() as con:
                con.execute("UPDATE task_events SET body=? WHERE seq=(SELECT min(seq) FROM task_events WHERE task_id=?)",
                            (json.dumps(event), "linked"))

        def assert_conflict(name):
            result = self.client.get(fixtures.PATH, params={"review": name}, headers=modes.STANDARD).json()
            self.assertEqual(result.get("error", {}).get("code"), "FORECAST_CONFLICT")
            self.assertFalse({"items", "counts", "groups"}.intersection(result))

        replace_first(original)
        self.assertEqual(self.read()["total"], 1)
        replace_first({"kind": "forecast", "forecast_record_id": "f"*64})
        assert_conflict("stats")
        task = store.task("linked")
        task["artifacts"][0]["parts"][0]["data"]["analysis"]["forecast_evidence"]["integrity_id"] = record["integrity_id"]
        store.task("linked", task)
        replace_first({**original, "forecast_id": "b"*64})
        assert_conflict("summary")
        replace_first({**original, "forecast_record_id": "c"*64})
        assert_conflict("1")
        replace_first(original)
        self.assertEqual(self.read("stats")["groups"][0]["count"], 1)


class ForecastErrorScaleTests(unittest.TestCase):
    def test_no_samples_zero_error_and_extreme_finite_values(self):
        self.assertEqual(_errors([]), (None, None))
        self.assertEqual(_errors([0] * 1000), (0, 0))
        for scale in (1e-300, 1e308):
            with self.subTest(scale=scale):
                mae, rmse = _errors([scale, 0] * 5000)
                self.assertAlmostEqual(mae / scale, .5)
                self.assertAlmostEqual(rmse / scale, math.sqrt(.5))
