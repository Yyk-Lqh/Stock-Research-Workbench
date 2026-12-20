"""Tasks may share an immutable forecast only inside the same owner and mode."""
import unittest

import test_mode_isolation as modes
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive
from stock_predict_mailer.agent_service.forecast_contracts import forecast_id
from stock_predict_mailer.control.orchestrator import a2a_task
from test_forecast_tasks import inputs


class ForecastScopeTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal

    def submit(self, pair, mode=modes.STANDARD, expected="completed"):
        p, d = pair
        tid = self.run_task(self.new(mode), mode, prediction=p, evaluation_definition=d, message="合成预测")
        task = self.terminal(tid, mode, expected)
        if expected == "failed":
            self.assertEqual(task["metadata"]["error"]["code"], "FORECAST_CONFLICT")
            self.assertFalse(any(event["kind"] == "forecast" for event in self.f.store.events(tid)))
            self.assertEqual(self.client.get(f"/api/tasks/{tid}/forecast", headers=mode).status_code, 404)
        return tid

    def test_reuse_requires_original_owner_even_after_deleting_task(self):
        self.owner()
        pair = inputs()
        first = self.submit(pair)
        self.submit(pair)
        self.owner()
        self.submit(pair, expected="failed")
        self.assertEqual(self.client.get(f"/api/tasks/{first}/forecast", headers=modes.STANDARD).status_code, 403)
        pair[0]["prediction_id"] = "deleted"
        tid = self.submit(pair)
        self.client.delete("/api/tasks/" + tid, headers=modes.STANDARD).raise_for_status()
        self.owner()
        self.submit(pair, expected="failed")

    def test_reuse_cannot_move_receipts_between_modes(self):
        self.owner()
        pair = inputs()
        self.submit(pair)
        self.submit(pair, modes.PROFESSIONAL, "failed")

    def test_unlinked_cli_archive_is_not_adopted_by_import(self):
        self.owner()
        pair = inputs()
        ForecastArchive(self.f.root).register(*pair)
        self.submit(pair, expected="failed")

    def test_historical_alias_is_not_an_authorized_record(self):
        self.owner()
        pair = inputs()
        tid = self.submit(pair)
        key = forecast_id(pair[0])
        self.owner()
        alias = "historical-alias"
        self.f.store.task(alias, a2a_task(alias, "failed", mode="standard"))
        self.f.store.append_event(alias, {"kind": "forecast", "forecast_id": key, "created": False})
        with self.f.store.db() as con:
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (alias, self.server.engine.memory.owner(
                self.client.headers["X-Memory-Key"]), "fixture"))
        self.assertEqual(self.client.get(f"/api/tasks/{tid}/forecast", headers=modes.STANDARD).status_code, 403)
        for path in (f"/api/tasks/{alias}/forecast", "/api/forecasts", "/api/forecasts?review=1"):
            with self.subTest(path=path):
                response = self.client.get(path, headers=modes.STANDARD)
                self.assertEqual(response.status_code, 403)
                self.assertNotIn(key, response.text)
