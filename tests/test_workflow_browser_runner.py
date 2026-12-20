"""Batch acceptance reports without starting a browser or fixture service."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_workflow_browser as runner


class ReviewFixtureStartupTests(unittest.TestCase):
    def startup(self, count, ticks):
        from unittest.mock import Mock

        process = Mock()
        process.poll.return_value = None
        clock = [0.0]
        origin = "http://127.0.0.1:19595"
        seen = []

        def read():
            seen.append(clock[0])
            return "\n".join(line for when, line in ticks if clock[0] >= when)

        def advance(seconds):
            clock[0] += seconds

        options = ("--review-load", str(count)) if count else ()
        with (patch.object(runner.time, "monotonic", side_effect=lambda: clock[0]),
              patch.object(runner.time, "sleep", side_effect=advance)):
            runner.wait_console_fixture(process, origin, options, read)
        return seen[-1]

    def test_archive_setup_reports_all_batches_before_browser_navigation(self):
        ticks = [(n * 4, f"Review archives prepared: {n * 100}/1000") for n in range(1, 11)]
        ticks.append((42, "Disposable browser fixture: http://127.0.0.1:19595 (synthetic cleaner only)"))
        self.assertGreaterEqual(self.startup(1000, ticks), 42)
        self.assertGreaterEqual(self.startup(100, [(4, "Review archives prepared: 100/100"), (8, ticks[-1][1])]), 8)

    def test_stalls_bad_counts_and_wrong_origin_still_fail(self):
        ready = "Disposable browser fixture: http://127.0.0.1:19595 (synthetic cleaner only)"
        first = "Review archives prepared: 100/1000"
        for count, ticks in (
                (None, [(21, ready)]), (100, [(0, ready)]),
                (100, [(2, "Review archives prepared: 100/1000"), (3, ready)]),
                (100, [(1, "Review archives prepared: 100/100"), (25, ready)]),
                (100, [(1, "Review archives prepared: 100/100"), (2, ready.replace("19595", "19594"))]),
                (1000, [(0, first), (15, first), (17, "Review archives prepared: 300/1000"), (18, ready)])):
            with self.subTest(count=count, ticks=ticks), self.assertRaisesRegex(RuntimeError, "did not become ready"):
                self.startup(count, ticks)


class DesktopReceiptTests(unittest.TestCase):
    def test_desktop_group_uses_separate_seed_data_and_fixed_check_counts(self):
        cases = {case.name: case for case in runner.GROUPS["desktop"]}
        self.assertEqual({name: case.dataset_checks for name, case in cases.items()},
                         {"desktop-archive": 4, "desktop-library": 5, "desktop-records": 7, "desktop-intake": 8})
        self.assertEqual(cases["desktop-archive"].options, ("--forecast-fixtures",))
        self.assertEqual(cases["desktop-records"].options, ("--record-fixtures",))
        self.assertEqual(cases["desktop-intake"].fixture, "browser_intake_fixture.py")

    def test_only_complete_distinct_desktop_assertions_can_pass(self):
        case = runner.Scenario("archive", "test.js", 18851, "desktopArchiveCheck", dataset_checks=2)
        checks = ["first", "second"]
        for item in ({"checks": ["first"]}, {"checks": [1, 2]}, {"checks": ["", "valid"]},
                     {"checks": ["x", "x"]}, {"checks": checks, "error": "failed"}, {"checks": "ok"}):
            with self.subTest(item=item), self.assertRaises(RuntimeError):
                runner.desktop_checks(case, lambda *args, payload=item: json.dumps(payload))
        self.assertEqual(runner.desktop_checks(case, lambda *args: json.dumps({"checks": checks, "extra": "private"})),
                         {"stage": "passed", "checks": checks})


class FixturePortTests(unittest.TestCase):
    def test_shared_port_waits_even_when_used_by_the_other_fixtures_provider(self):
        a = runner.Scenario("a", "a", 9328, options=("--agent-provider-port", "9428", "--agent-prediction"))
        self.assertEqual(runner.fixture_ports(a), [9328, 9428])
        with tempfile.TemporaryDirectory() as temp, patch.object(runner, "TEMP", Path(temp)):
            with runner.reserve_ports(a):
                for port in (9328, 9428):
                    with self.assertRaisesRegex(RuntimeError, str(port)), runner.reserve_ports(
                        runner.Scenario("b", "b", port), timeout=0
                    ):
                        self.fail("The second browser run acquired an active fixture port")
                with runner.reserve_ports(runner.Scenario("other", "other", 18660), timeout=0):
                    pass
            with runner.reserve_ports(a, timeout=0):
                pass

    def test_interrupted_or_partially_acquired_suite_releases_its_ports(self):
        a = runner.Scenario("a", "a", 18895)
        b = runner.Scenario("b", "b", 18865, options=("--agent-provider-port", "18895"))
        with tempfile.TemporaryDirectory() as temp, patch.object(runner, "TEMP", Path(temp)):
            with runner.reserve_ports(a):
                with self.assertRaisesRegex(RuntimeError, "18895"), runner.reserve_ports(b, timeout=0):
                    self.fail("The provider port was already held")
                with runner.reserve_ports(runner.Scenario("c", "c", b.port), timeout=0):
                    pass
            with self.assertRaises(KeyboardInterrupt), runner.reserve_ports(b, timeout=0):
                raise KeyboardInterrupt
            with runner.reserve_ports(b, timeout=0):
                pass


class BrowserRunReportTests(unittest.TestCase):
    def test_browser_fixtures_keep_live_and_local_workspaces_free(self):
        for cases in runner.GROUPS.values():
            for case in cases:
                self.assertNotIn(case.port, (8767, 8768), case.name)
                self.assertFalse({8767, 8768}.intersection(runner.fixture_ports(case)), case.name)

    def test_node_views_reject_wrong_size_or_occluded_control(self):
        for invalid in ({"width": 375}, {"issues": ["关闭按钮不可达"]}):
            def browser(*args, invalid=invalid):
                if args[0] == "js":
                    if "startNodeViews" in args[1]:
                        return '{"state":"completed","task":"synthetic"}'
                    return json.dumps({"stage": "canvas", "theme": "light", "width": 1600, "height": 1000,
                                       "issues": [], **invalid})

            with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(RuntimeError, "canvas-light-1600x1000"):
                runner.check_node_views(browser, Path(temp))

    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.folder = Path(workspace.name)
        self.browse = self.folder / "browse"
        self.scenarios = [runner.Scenario(name, name, 18807) for name in ("first", "second", "third")]
        self.scenario_outcomes = iter(())
        self.browser = self.enterContext(patch.object(runner, "browser_command"))
        self.scenario = self.enterContext(patch.object(runner, "run_scenario", side_effect=self.run_mock_scenario))
        self.find = self.enterContext(patch.object(runner, "find_browse", return_value=self.browse))
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def run_mock_scenario(self, scenario, folder, browse, env):
        folder.mkdir()
        outcome = next(self.scenario_outcomes)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def evidence(self, filename):
        return json.loads((self.folder / filename).read_text(encoding="utf-8"))

    def assert_report(self, status, exit_code, *, passed=0, failed=0, interrupted=0, not_run=0, errors=None):
        self.assertEqual(self.evidence("run.json"), {
            "status": status,
            "exit_code": exit_code,
            "counts": {"passed": passed, "failed": failed, "interrupted": interrupted, "not_run": not_run},
            "errors": errors or [],
        })

    def simulate_browser_stop(self, *, removes_state):
        def browser_command(browse, env, action, *args):
            state = Path(env["BROWSE_STATE_FILE"])
            if action == "viewport":
                state.write_text("{}", encoding="utf-8")
            if action == "stop":
                if removes_state:
                    state.unlink()
                raise RuntimeError("gstack connection closed")

        self.browser.side_effect = browser_command

    def test_missing_browser_records_startup_failure_for_all_selected_scenarios(self):
        self.find.side_effect = RuntimeError("gstack unavailable")

        self.assertEqual(runner.run_suite(self.scenarios, None, self.folder), 1)

        self.browser.assert_not_called()
        self.scenario.assert_not_called()
        self.assertEqual(self.evidence("summary.json"), {case.name: {"status": "not_run"} for case in self.scenarios})
        self.assert_report("failed", 1, not_run=3, errors=[{"phase": "startup", "message": "gstack unavailable"}])

    def test_scenario_failure_preserves_details_and_runs_remaining_scenarios(self):
        self.scenario_outcomes = iter((RuntimeError("fixture failed"), {"stage": "passed"}, {"stage": "completed"}))

        self.assertEqual(runner.run_suite(self.scenarios, self.browse, self.folder), 1)

        summary = self.evidence("summary.json")
        self.assertEqual(summary, {
            "first": {"status": "failed", "error": "fixture failed"},
            "second": {"status": "passed", "evidence": {"stage": "passed"}},
            "third": {"status": "passed", "evidence": {"stage": "completed"}},
        })
        self.assertEqual(self.evidence("first/result.json"), summary["first"])
        self.assertEqual(self.evidence("third/result.json"), summary["third"])
        self.assert_report("failed", 1, passed=2, failed=1)

    def test_cleanup_failure_cannot_leave_an_all_green_batch_report(self):
        self.scenario_outcomes = iter(({"stage": "passed"},) * 3)
        self.simulate_browser_stop(removes_state=False)

        self.assertEqual(runner.run_suite(self.scenarios, self.browse, self.folder), 1)

        self.assertTrue(all(result["status"] == "passed" for result in self.evidence("summary.json").values()))
        self.assert_report("failed", 1, passed=3, errors=[{"phase": "cleanup", "message": "gstack connection closed"}])

    def test_cleanup_that_removes_state_before_acknowledging_keeps_batch_green(self):
        self.scenario_outcomes = iter(({"stage": "passed"},) * 3)
        self.simulate_browser_stop(removes_state=True)

        self.assertEqual(runner.run_suite(self.scenarios, self.browse, self.folder), 0)

        self.assertFalse((self.folder / "browse.json").exists())
        self.assert_report("passed", 0, passed=3)

    def test_user_interrupt_preserves_completed_results_and_marks_the_rest(self):
        self.scenario_outcomes = iter(({"stage": "passed"}, KeyboardInterrupt()))

        self.assertEqual(runner.run_suite(self.scenarios, self.browse, self.folder), 130)

        summary = self.evidence("summary.json")
        self.assertEqual(summary, {
            "first": {"status": "passed", "evidence": {"stage": "passed"}},
            "second": {"status": "interrupted"},
            "third": {"status": "not_run"},
        })
        self.assertEqual(self.evidence("second/result.json"), summary["second"])
        self.assertEqual(self.scenario.call_count, 2)
        self.assert_report("interrupted", 130, passed=1, interrupted=1, not_run=1)

    def test_list_selection_does_not_start_a_batch(self):
        with (patch.object(sys, "argv", ["run_workflow_browser.py", "--list", "--group", "main", "--case", "catalog"]),
              patch.object(runner, "TEMP", self.folder)):
            self.assertEqual(runner.main(), 0)

        self.assertEqual(self.stdout.getvalue().splitlines(), ["catalog"])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.find.assert_not_called()
        self.browser.assert_not_called()


class FixtureEvidenceTests(unittest.TestCase):
    def test_failed_teardown_preserves_the_original_scenario_error(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "evidence"
            scenario = runner.Scenario("example", "example", 18807)
            browse = folder / "browse"
            with (patch.object(runner.subprocess, "Popen"),
                  patch.object(runner, "wait_ready"),
                  patch.object(runner, "run_checks", side_effect=RuntimeError("browser check failed")),
                  patch.object(runner, "stop_fixture", side_effect=RuntimeError("fixture stop failed")),
                  patch.object(runner, "browser_command") as browser):
                with self.assertRaisesRegex(RuntimeError, "browser check failed\nFixture cleanup: fixture stop failed"):
                    runner.run_scenario(scenario, folder, browse, {})

            browser.assert_called_once_with(browse, {}, "screenshot", str(folder / "failed.png"))


class ToolObservationTests(unittest.TestCase):
    def setUp(self):
        subject = "DEMO.SZ"
        close, fundamental = "fixture:closes", "fixture:fundamentals"
        selections = [[close], [close, fundamental], [], [close], [close]]
        statuses = [["returned"], ["returned", "returned"], [], ["returned"], ["not_called"]]
        self.result = {"requests": [], "receipts": []}
        for number, (bindings, states) in enumerate(zip(selections, statuses, strict=True)):
            self.result["requests"].append({"prediction": {"subject": subject}, "tool_selection": "installed", "tools": bindings})
            self.result["receipts"].append({
                "id": str(number), "selected": [{"id": binding} for binding in bindings],
                "receipts": [{"binding": binding, "status": state} for binding, state in zip(bindings, states, strict=True)],
                "references": [["expert-tool:1"]] if number == 3 else [],
            })
        declaration = {"function": {"name": "context_1", "description": "Context tool closes", "parameters": {
            "properties": {"subject": {"type": "string", "enum": [subject]}}, "required": ["subject"], "additionalProperties": False,
        }}}
        models = []
        for index in range(6):
            data = {"prediction": {"subject": subject}}
            if index == 4:
                data["tool_evidence"] = [{"id": "expert-tool:1", "status": "returned"}]
            models.append({"model": "same-fixture", "messages": [{"content": json.dumps({"data": data})}],
                           "tools": [declaration] if index in (3, 5) else []})
        self.trace = {
            "model_requests": models,
            "mcp_calls": [{"tool": name, "arguments": {"subject": subject}}
                          for name in ("closes", "closes", "fundamentals", "closes")],
            "timeline": [{"kind": kind, "index": index} for kind, index in (
                ("mcp", 0), ("model", 0), ("mcp", 1), ("mcp", 2), ("model", 1), ("model", 2),
                ("model", 3), ("mcp", 3), ("model", 4), ("model", 5),
            )],
        }

    def test_matches_each_report_to_observed_calls_and_declarations(self):
        observed = runner.verify_tool_observations(self.result, self.trace)
        self.assertEqual([len(item["mcp_calls"]) for item in observed["rounds"]], [1, 2, 0, 1, 0])
        self.assertEqual(observed["rounds"][3]["citations"], ["expert-tool:1"])

    def test_rejects_a_call_in_the_wrong_round_even_when_total_matches(self):
        timeline = self.trace["timeline"]
        timeline[5], timeline[7] = timeline[7], timeline[5]
        with self.assertRaisesRegex(RuntimeError, "events do not match"):
            runner.verify_tool_observations(self.result, self.trace)

    def test_rejects_extra_tool_arguments_and_wider_model_scope(self):
        args = self.trace["mcp_calls"][0]["arguments"]
        args["unselected"] = True
        with self.assertRaisesRegex(RuntimeError, "MCP arguments"):
            runner.verify_tool_observations(self.result, self.trace)
        del args["unselected"]
        schema = self.trace["model_requests"][3]["tools"][0]["function"]["parameters"]
        schema["properties"]["subject"]["enum"].append("OTHER.SZ")
        with self.assertRaisesRegex(RuntimeError, "selected subject"):
            runner.verify_tool_observations(self.result, self.trace)
