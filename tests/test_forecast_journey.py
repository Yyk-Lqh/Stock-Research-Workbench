"""普通模式合成研究从归档、到期、手动评价到可比样本统计的 HTTP 演练。"""
import math
import unittest
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import test_mode_isolation as modes
from stock_predict_mailer.agent_service import forecast_archive
from stock_predict_mailer.agent_service.contracts import instant, utcnow
from stock_predict_mailer.control import forecast_views
from test_forecast_tasks import inputs
from test_observation_preview import actual


@contextmanager
def after_two_hours():
    """只推进本测试的档案时钟，保留事前预测、注册和报告的原始时刻。"""
    at = utcnow() + timedelta(hours=2)
    with patch.object(forecast_views, "utcnow", return_value=at), patch.object(forecast_archive, "utcnow", return_value=at):
        yield


class ForecastJourney:
    """共享本地 HTTP 研究流程，供演练、并发和恢复测试复用。"""
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal

    def research(self, label, *, hours=1, kind="both", subject="000001.SZ"):
        p, d = inputs()
        p.update(prediction_id=label, subject=subject, horizon={"unit": "hours", "value": hours})
        d["target_at"] = (instant(p["generated_at"]) + timedelta(hours=hours)).isoformat()
        if kind == "direction":
            del p["value"], p["value_unit"]
        elif kind == "numeric":
            del p["direction"]
        tid = self.run_task(self.new(modes.STANDARD), modes.STANDARD, prediction=p, evaluation_definition=d,
                            message="合成研究，核对归档和到期观测")
        self.terminal(tid, modes.STANDARD)
        return f"/api/tasks/{tid}/forecast"

    def read(self, path):
        return self.client.get(path, headers=modes.STANDARD).raise_for_status().json()

    def review(self, view="1", **params):
        return self.client.get("/api/forecasts", headers=modes.STANDARD, params={"review": view, **params}).raise_for_status().json()

    def preview(self, path, value):
        view = self.read(path)
        self.assertEqual(view["state"], "due")
        payload = {"observation": actual(view["record"], value=value)}
        preview = self.client.post(path + "/preview", headers=modes.STANDARD, json=payload).raise_for_status().json()
        self.assertEqual(preview["state"], "ready")
        self.assertFalse(preview["persisted"])
        self.assertEqual(preview["forecast_record_id"], view["record"]["integrity_id"])
        self.assertRegex(preview["preview_id"], r"^[a-f0-9]{64}\.[a-f0-9]{64}$")
        self.assertEqual(self.read(path)["evaluations"], [])
        return {"preview": {**payload, "as_of": preview["as_of"]}, "forecast_record_id": preview["forecast_record_id"],
                "observation_id": preview["observation_id"], "preview_id": preview["preview_id"]}

    def confirm(self, path, body):
        saved = self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body).raise_for_status().json()
        self.assertTrue(saved["persisted"])
        return saved["evaluation"]


class ForecastJourneyTests(ForecastJourney, unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown

    def test_personal_queue(self):
        self.owner()
        self.research("other")
        self.owner()
        old = self.research("older")
        new = self.research("newer")
        self.research("different", subject="600519.SH")
        self.research("later", hours=3)
        with after_two_hours():
            query = {"state": "due", "subject": "000001", "limit": 1}
            page = self.review(**query)
            self.assertEqual(page["total"], 2)
            self.assertEqual([row["task_id"] for row in page["items"]], [self.read(new)["task_id"]])
            self.assertIsNotNone(page["next_before"])
            tail = self.review(before=page["next_before"], **query)
            self.assertEqual([row["task_id"] for row in tail["items"]], [self.read(old)["task_id"]])
            self.assertIsNone(tail["next_before"])
            self.assertEqual(self.review("summary")["counts"], {"pending": 1, "due": 3, "evaluated": 0})

    def test_structured_observation(self):
        self.owner()
        path = self.research("review")
        pending = self.read(path)
        self.assertEqual(pending["state"], "pending")
        report = self.client.get(path.removesuffix("forecast") + "report", headers=modes.STANDARD).raise_for_status()
        self.assertIn(pending["record"]["forecast_id"], report.text)
        with after_two_hours():
            body = self.preview(path, 112)
            receipt = self.confirm(path, body)
            self.assertEqual(receipt["metrics"]["absolute_error"], 2)
            self.assertTrue(receipt["metrics"]["direction_correct"])
            self.assertEqual(receipt["observation"], body["preview"]["observation"])
            self.assertEqual(receipt["as_of"], body["preview"]["as_of"])
            self.assertEqual(self.read(path)["evaluations"], [receipt])
            summary = self.review("summary")
            self.assertEqual(summary["counts"], {"pending": 0, "due": 0, "evaluated": 1})
            self.assertEqual([row["forecast_id"] for row in summary["recent"]], [receipt["forecast_id"]])

    def test_replays_and_access(self):
        self.owner()
        path = self.research("isolated")
        with after_two_hours():
            body = self.preview(path, 112)
            first = self.confirm(path, body)
            self.assertEqual(self.confirm(path, body), first)
            other = self.server.engine.memory.create_owner()
            for headers in (modes.PROFESSIONAL, {**modes.STANDARD, "X-Memory-Key": other["key"]}):
                self.assertEqual(self.client.get(path, headers=headers).status_code, 403)
                self.assertEqual(self.client.post(path + "/preview", headers=headers, json=body["preview"]).status_code, 403)
                self.assertEqual(self.client.post(path + "/evaluate", headers=headers, json=body).status_code, 403)
            self.assertEqual(self.read(path)["evaluations"], [first])
            self.assertEqual(self.read(path)["state"], "evaluated")
            self.assertEqual(self.review("summary")["counts"], {"pending": 0, "due": 0, "evaluated": 1})
            hidden = self.client.get("/api/forecasts?review=summary", headers={**modes.STANDARD, "X-Memory-Key": other["key"]})
            self.assertEqual(hidden.raise_for_status().json()["counts"], {"pending": 0, "due": 0, "evaluated": 0})
            self.assertNotIn(first["forecast_id"], hidden.text)
            self.assertEqual(self.client.get("/api/forecasts?review=summary", headers=modes.PROFESSIONAL).status_code, 403)

    def test_paired_statistics(self):
        self.owner()
        both = self.research("both")
        numeric = self.research("numeric", kind="numeric")
        direction = self.research("direction", kind="direction")
        self.research("unobserved")
        with after_two_hours():
            for path, value in ((both, 112), (numeric, 106), (direction, 80)):
                self.confirm(path, self.preview(path, value))
            group, = self.review("stats")["groups"]
            self.assertTrue(group["synthetic"])
            self.assertEqual(group["count"], 3)
            self.assertEqual((group["direction_count"], group["correct_count"]), (2, 1))
            # 仅两个数值样本。方向样本 80 不得进入基准均值或平方误差。
            self.assertEqual(group["numeric_count"], 2)
            self.assertEqual(group["mae"], 3)
            self.assertAlmostEqual(group["rmse"], math.sqrt(10))
            self.assertEqual(group["baseline_mae"], 9)
            self.assertAlmostEqual(group["baseline_rmse"], math.sqrt(90))
            self.assertEqual(sum(row["count"] for row in group["trend"]), 3)
