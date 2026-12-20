"""Canaries for the synthetic exercise receipts. All HTTP calls use in-memory fixtures."""
import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import check_business_scenarios as scenarios
    from business_scenario_receipts import ScenarioReceipt

MARK = "PRIVATE_RECEIPT_CANARY"
ADDRESS = "sensitive+fixture@example.invalid"
ROOT = "http://127.0.0.1:18443"


class ReceiptPrivacyTests(unittest.TestCase):
    def assert_safe(self, value):
        saved = json.dumps(value, ensure_ascii=False, allow_nan=False)
        for marker in (MARK, ADDRESS, "@", "Bearer ", "memory_key", "X-Memory-Key", ROOT, '"port":',
                       "raw-credential", "discovery_token", "private-cursor", "private-owner", "private-subject"):
            self.assertNotIn(marker, saved)

    def test_forecast_projection_links_only_within_one_receipt_and_keeps_paired_statistics(self):
        query = "/api/forecasts?review=stats&subject=private-subject&before=private-cursor&limit=1"
        request = httpx.Request("GET", ROOT + query, headers={"X-Memory-Key": MARK, "X-Analysis-Mode": MARK})
        body = {"counts": {"due": 1, MARK: 5}, "total": 1, "next_before": MARK,
                "items": [{"task_id": MARK, "forecast_id": MARK, "subject": MARK}],
                "groups": [{"count": 3, "numeric_count": 2, "direction_count": 2, "mae": 3., "baseline_mae": 9.,
                            "model_version": MARK, "unit": MARK, "trend": [{"month": "2026-01", "count": 3, MARK: MARK}]}]}
        receipt = ScenarioReceipt()
        receipt.request(request, httpx.Response(200, json=body))
        receipt.request(httpx.Request("POST", ROOT + "/api/tasks/" + MARK + "/forecast/evaluate",
                                      json={"preview_id": MARK, "content": ADDRESS}),
                        httpx.Response(200, json={"persisted": True, "evaluation": {
                            "forecast_id": MARK, "evaluation_id": MARK, "observation": {"value": 88771},
                            "metrics": {"absolute_error": 2, "direction_correct": True, "unknown": MARK}}}))
        receipt.task({"id": MARK, "status": {"state": "completed"}})
        first, second = receipt.requests
        self.assertEqual(first["forecast"]["filter"], {"review": "stats", "limit": 1})
        page = first["forecast"]["result"]
        self.assertEqual(page["counts"], {"due": 1})
        self.assertEqual(page["groups"][0]["numeric_count"], 2)
        self.assertEqual(page["groups"][0]["baseline_mae"], 9)
        self.assertEqual(page["groups"][0]["trend"], [{"month": "2026-01", "count": 3}])
        self.assertEqual(second["id"], page["items"][0]["task_id"])
        self.assertIn(second["id"], receipt.runs)
        self.assertEqual(second["forecast"]["forecast_id"], page["items"][0]["forecast_id"])
        self.assertEqual(second["forecast"]["metrics"], {"absolute_error": 2, "direction_correct": True})
        self.assertNotIn("observation", second["forecast"])
        self.assertNotEqual(second["forecast"]["forecast_id"], second["forecast"]["evaluation_id"])
        self.assertNotEqual(ScenarioReceipt().forecast(request, body)["result"]["items"][0]["task_id"], second["id"])
        self.assert_safe([receipt.requests, receipt.runs])

    def test_tainted_workflow_outputs_steps_and_retrieval_never_reach_saved_text(self):
        evidence = ScenarioReceipt()
        opinion = {"decision": "approved", "opinions": {"research": MARK, "risk": ADDRESS},
                   "checks": {"checked_sources": True, "note": MARK}, "recipient": ADDRESS}
        secret = {"kind": MARK, "step": MARK, "status": MARK, "value": MARK,
                  "authorization": "Bearer raw-credential", "preview_id": MARK, MARK: MARK}
        data = {"workflow_outputs": [{"value": opinion}, {"value": secret}], "scope": MARK}
        evidence.task({"id": MARK, "status": {"state": "completed"}, "artifacts": [{"parts": [{"data": data}]}],
                       "metadata": {"owner": "private-owner", "error": {"code": MARK, "message": ADDRESS}}})
        evidence.event(MARK, secret)
        evidence.operation("search", {"results": [{"document_id": MARK, "text": MARK, "citation_id": MARK}]})
        evidence.operation(MARK, error=RuntimeError(MARK))
        run, = evidence.runs.values()
        self.assertEqual(run["events"][0]["kind"], "other")
        self.assertEqual(run["result"]["outputs"], [{"decision": "approved", "opinion_count": 2, "checked_sources": True}, {}])
        self.assertEqual(evidence.operations[0]["hits"], 1)
        self.assert_safe([evidence.runs, evidence.operations])
        self.assertEqual(opinion["checks"]["note"], MARK)

    def test_invalid_numerics_and_controls_are_omitted_not_serialized(self):
        recorder = ScenarioReceipt()
        request = httpx.Request("POST", ROOT + "/api/tasks/" + MARK + "/forecast/preview")
        value = recorder.forecast(request, {"state": {"private": MARK}, "as_of": MARK, "metrics": {
            "signed_error": math.inf, "absolute_error": math.nan, "count": True, "direction_correct": MARK,
            "change_from_reference": 0, "mae": 10 ** 1000, "realized_direction": MARK}})
        self.assertEqual(value["metrics"], {"change_from_reference": 0, "realized_direction": "other"})
        self.assert_safe(value)

    def test_legacy_projection_keeps_public_metrics_without_free_text(self):
        sample = {"input": {"message": MARK}, "events": [{"text": MARK, "metrics": {"absolute_error": 0}}],
                  "result": {"fields": {"note": MARK}}, "path": "/api/tasks/" + MARK,
                  "filter": {"subject": MARK}, "recipient": MARK}
        safe = scenarios.clean(sample)
        self.assertEqual(safe, {"path": "/api/tasks/{ref}", "events": [{"metrics": {"absolute_error": 0}}]})
        self.assert_safe(safe)

    def test_watchlist_report_tool_and_market_counts_survive_redaction(self):
        recorder = ScenarioReceipt()
        fixtures = [
            ("/api/memory/watchlist", {"symbols": [MARK, "private-subject"], "revision": 4}),
            ("/api/tasks/stock", {"watched": True, "latest": {"id": MARK, "model_version": MARK, "notes": MARK}}),
            ("/api/memory/tools/history", {"items": [{"task": MARK, "binding": MARK, "count": 2}]}),
            ("/api/memory/tools/preview", {"checks": [{"reason": MARK, "code": "INVALID_TOOL_DATA", "binding": MARK}]}),
            ("/api/tasks/" + MARK + "/forecast/market-observation", {"quality": {"excluded_future": 1, MARK: MARK}}),
        ]
        for path, body in fixtures:
            recorder.request(httpx.Request("GET", ROOT + path), httpx.Response(200, json=body))
        watch, stock, history, preview, market = recorder.requests
        self.assertEqual(watch["watchlist"]["items"], 2)
        self.assertTrue(stock["stock"]["watched"])
        self.assertEqual(history["history"]["items"][0]["task"], stock["stock"]["latest"]["id"])
        self.assertEqual(history["history"]["items"][0]["count"], 2)
        self.assertFalse(preview["checks"][0]["accepted"])
        self.assertEqual(market["forecast"]["quality"]["excluded_future"], 1)
        self.assert_safe(recorder.requests)

    def test_full_collector_never_dumps_headers_body_exceptions_or_urls_on_failure(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.json"

        class BrokenFixture(unittest.TestCase):
            def runTest(self):
                mock = httpx.MockTransport(lambda request: httpx.Response(
                    403, json={"error": {"code": "FORBIDDEN", "message": MARK}, "discovery_token": MARK}))
                with httpx.Client(transport=mock, base_url=ROOT) as client:
                    client.post("/api/mcp/" + MARK + "/call?secret=" + MARK,
                                headers={"Authorization": "Bearer raw-credential", "X-Memory-Key": MARK},
                                json={"path": MARK, "input": ADDRESS})
                print(MARK)
                self.fail(MARK)

        case = BrokenFixture()
        out = io.StringIO()
        with patch.dict(scenarios.CASES, {"canary": case.id()}), redirect_stdout(out), redirect_stderr(out):
            self.assertFalse(scenarios.collect(case, path))
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertFalse(saved["passed"])
        self.assertEqual(saved["checks"]["failures"], 1)
        self.assertEqual(saved["requests"][0]["error"], "FORBIDDEN")
        self.assertEqual(saved["requests"][0]["path"], "/api/mcp/{ref}/call")
        self.assert_safe([saved, out.getvalue()])

    def test_only_disposable_loopback_can_reach_the_transport_and_existing_evidence_stays_intact(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        callback = Mock(side_effect=AssertionError("transport must be unreachable"))

        class ForbiddenFixture(unittest.TestCase):
            def runTest(self):
                with httpx.Client(transport=httpx.MockTransport(callback)) as client:
                    for destination in ("https://example.invalid", "http://127.0.0.1:8767"):
                        with self.assertRaises(RuntimeError):
                            client.get(destination + "/api/tasks")

        case = ForbiddenFixture()
        targets = folder / "empty.json", folder / "previous.json"
        targets[1].write_bytes(b"historical")
        with patch.dict(scenarios.CASES, {"canary": case.id()}):
            self.assertFalse(scenarios.collect(case, targets[0]))  # no business evidence
            with self.assertRaises(FileExistsError):
                scenarios.collect(ForbiddenFixture(), targets[1])
        callback.assert_not_called()
        self.assertEqual(targets[1].read_bytes(), b"historical")

    def test_round_two_cases_have_dedicated_test_ids(self):
        for index in range(37, 55):
            with self.subTest(index=index):
                self.assertEqual(sum(label.startswith(f"{index}-") for label in scenarios.CASES), 1)
        self.assertEqual(len(set(scenarios.CASES.values())), len(scenarios.CASES))
