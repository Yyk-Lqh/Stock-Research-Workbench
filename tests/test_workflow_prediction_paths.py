"""Prediction-path regressions with local stores, synthetic fixtures and in-process adapters."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import test_workflow as original
from stock_predict_mailer.agent_service.adapters import MockContextAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError, instant
from stock_predict_mailer.control import forecast_scope, workflow_database, workflow_runtime, workflow_tools
from stock_predict_mailer.control import workflow_breadth as breadth
from stock_predict_mailer.control import workflow_industry as industry
from stock_predict_mailer.control.workflow import catalog, freeze
from test_forecast_tasks import completed, inputs
from test_workflow_breadth import DOWN, FLAT, UP
from test_workflow_extended_nodes import chain
from test_workflow_extended_nodes import field as input_field
from test_workflow_industry import FIRST, FOCUS, SECOND
from test_workflow_nodes import node


def path(*steps):
    nodes = [node("start", "input"), node("check", "validation"), *steps]
    return {"version": 2, "nodes": nodes,
            "edges": [{"source": a["id"], "target": b["id"]} for a, b in zip(nodes[:-1], nodes[1:], strict=True)]}


class PredictionPathTests(unittest.TestCase):
    setUp = original.WorkflowTests.setUp
    request = original.WorkflowTests.request
    terminal = original.WorkflowTests.terminal

    def run_path(self, key, graph, *, debug=None, **params):
        request = self.request(key, value=graph, **params)
        if debug:
            request["workflow"]["debug"] = debug
        return self.terminal(self.engine.submit(request)["id"])

    def test_performance_can_change_fact_presence_at_a_join(self):
        graph = path(node("history", "tool", tool="forecast_performance"),
                     node("writer", "analysis"), node("out", "report"))
        graph["edges"][2]["condition"] = "has_facts"
        graph["edges"].append({"source": "check", "target": "writer", "condition": "no_facts"})
        with self.assertRaises(ServiceError) as denied:
            freeze(self.request("ambiguous", value=graph)["workflow"], self.engine, self.store.settings())
        self.assertIn("SINGLE_INPUT", [issue["code"] for issue in denied.exception.issues])

    def test_private_knowledge_database_is_never_a_business_sqlite_source(self):
        private = self.engine.knowledge.root / "knowledge.sqlite3"
        self.assertTrue(private.is_file())
        cfg = {"source": "sqlite", "path": str(private), "table": "documents", "symbol_column": "",
               "limit": 1, "include_fact": False}
        for operation, action in (
            ("inspect", lambda: workflow_database.inspect(self.store, str(private))),
            ("save", lambda: workflow_database.config_for(cfg, self.store, enabled=True)),
            ("run", lambda: workflow_database.query(self.store, {}, cfg)),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(ServiceError) as denied:
                    action()
                self.assertEqual(denied.exception.code, "PERMISSION_DENIED")
        result = workflow_database.discover(self.store, scope="directory", directory=str(private.parent))
        self.assertEqual(result["files"], [])

    def test_internal_databases_and_aliases_cannot_be_queried_as_business_files(self):
        for name in ("state.sqlite3", "github-plugins.sqlite3", "agent-mail.sqlite3"):
            with self.subTest(name=name):
                original = self.store.root / name
                original.touch(exist_ok=True)
                alias = self.store.root / ("alias-" + name)
                alias.hardlink_to(original)
                for file in (original, alias):
                    with self.assertRaises(ServiceError) as denied:
                        workflow_database.inspect(self.store, str(file))
                    self.assertEqual(denied.exception.code, "PERMISSION_DENIED")

    def test_snapshot_redaction_ignores_incomplete_legacy_graphs(self):
        for graph in (None, "v1", {"nodes": {}}, {"nodes": [None, {"data": 3}]}):
            task = {"metadata": {"workflow": {"graph": graph}}}
            self.assertIs(workflow_database.public_snapshot(task), task)

    def test_database_join_is_valid_only_when_query_does_not_add_facts(self):
        graph = path(node("count", "database", include_fact=False),
                     node("writer", "analysis"), node("out", "report"))
        graph["edges"].append({"source": "check", "target": "writer"})
        read = self.run_path("count-reader", graph)
        self.assertEqual(completed(read)["analysis"]["facts"], [])
        self.assertEqual(next(row["selected"] for row in self.store.events(read["id"])
                              if row["kind"] == "branch" and row["step"] == "writer"), ["count", "check"])
        graph["nodes"][2]["data"]["config"]["include_fact"] = True
        with self.assertRaises(ServiceError) as denied:
            freeze(self.request("count-fact", value=graph)["workflow"], self.engine, self.store.settings())
        self.assertIn("SINGLE_INPUT", [issue["code"] for issue in denied.exception.issues])

    def test_optional_read_failure_metadata_does_not_change_a_neutral_join(self):
        graph = path(node("count", "database", include_fact=False),
                     node("writer", "analysis"), node("out", "report"))
        graph["edges"].append({"source": "check", "target": "writer"})
        graph["nodes"][2]["data"]["failurePolicy"] = "skip"
        with patch.object(workflow_runtime, "database_query", side_effect=ServiceError("WORKFLOW_DATABASE", "模拟不可用")):
            task = self.run_path("count-skipped", graph)
        self.assertEqual(completed(task)["analysis"]["facts"], [])
        event = next(row for row in self.store.events(task["id"]) if row["kind"] == "node_result" and row["step"] == "count")
        self.assertEqual((event["status"], event["code"]), ("degraded", "WORKFLOW_DATABASE"))

    def test_validating_an_archive_rejects_a_post_prediction_fact_without_a_write(self):
        prediction, definition = inputs()
        context = MockContextAdapter().fetch()
        context.pop("chart_data")
        context["facts"][0].update(observed_at=prediction["generated_at"],
                                   available_at=(instant(prediction["generated_at"]) + timedelta(microseconds=1)).isoformat())
        graph = path(node("archive", "forecast"), node("writer", "analysis"), node("out", "report"))
        task = self.run_path("late", graph, prediction=prediction, evaluation_definition=definition,
                             context=context, debug="check")
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "FORECAST_FUTURE_DATA")

    def test_historical_knowledge_window_survives_ancestor_only_debug(self):
        graph = path(node("lookup", "knowledge"), node("history", "tool", tool="forecast_performance"),
                     node("writer", "analysis"), node("out", "report"))
        prediction, _ = inputs()
        with patch.object(self.engine, "analysis_knowledge", return_value={"results": []}) as search:
            for debug in ("lookup", "history", None):
                request = self.request(f"knowledge-{debug}", value=graph, prediction=prediction, knowledge_query="synthetic")
                if debug:
                    request["workflow"]["debug"] = debug
                completed(self.terminal(self.engine.submit(request, knowledge_owner=self.engine.memory.local_knowledge_owner())["id"]))
            self.assertEqual([call.kwargs["prior_day_only"] for call in search.await_args_list], [True] * 3)
            self.assertEqual([call.kwargs["cutoff_at"] for call in search.await_args_list], [prediction["generated_at"]] * 3)

    def test_direct_and_downstream_debug_never_create_an_archive_or_report(self):
        prediction, definition = inputs()
        graph = path(node("archive", "forecast"), node("audit", "tool", tool="prediction_check"),
                     node("writer", "analysis"), node("join", "merge"), node("figure", "chart"),
                     node("out", "report"), node("send", "delivery"))
        payload = {"prediction": prediction, "evaluation_definition": definition}
        with patch.object(workflow_runtime, "register_forecast", wraps=workflow_runtime.register_forecast) as register:
            for key in ("archive", "send"):
                with self.subTest(key=key), self.assertRaisesRegex(ServiceError, "不可单测"):
                    self.run_path(f"denied-{key}", graph, debug=key, **payload)
            for key in ("audit", "writer", "join", "figure", "out"):
                with self.subTest(key=key):
                    task = self.run_path(f"debug-{key}", graph, debug=key, **payload)
                    self.assertEqual(completed(task)["node"], key)
                    events = self.store.events(task["id"])
                    self.assertTrue(any(row.get("step") == "archive" and row.get("status") == "skipped" for row in events))
                    self.assertFalse(any(row["kind"] == "forecast" for row in events))
            omitted = self.run_path("no-definition", graph, prediction=prediction, debug="out")
            self.assertTrue(completed(omitted)["workflow_debug"])
            register.assert_not_called()
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id LIKE ?",
                                         (forecast_scope.PREFIX + "%",)).fetchone()[0], 0)
        self.assertFalse(list(self.store.root.rglob("forecasts/records/*.json")))
        self.assertFalse(list(self.store.root.rglob("report.html")))
        self.assertFalse(list(self.store.root.rglob("*.eml")))

        skipped = self.run_path("no-definition-live", graph, prediction=prediction)
        self.assertNotIn("forecast_evidence", completed(skipped)["analysis"])
        self.assertTrue(any(event.get("step") == "archive" and event.get("reason") == "任务未提供评价定义"
                            for event in self.store.events(skipped["id"])))
        one = self.run_path("live", graph, **payload)
        two = self.run_path("live", graph, **payload)
        self.assertEqual(one["id"], two["id"])
        evidence = completed(one)["analysis"]["forecast_evidence"]
        self.assertEqual(evidence["definition"]["target_at"], definition["target_at"])
        self.assertEqual(evidence["definition"]["reference"]["value"], 100)
        self.assertEqual(len(list(self.store.root.rglob("forecasts/records/*.json"))), 1)
        self.assertEqual([event["created"] for event in self.store.events(one["id"]) if event["kind"] == "forecast"], [True])

    def test_skipped_debug_explains_missing_selection_and_unmatched_route(self):
        graph = path(node("lookup", "knowledge"), node("collect", "retrieval"),
                     node("writer", "analysis"), node("out", "report"))
        graph["edges"][3]["condition"] = "has_facts"
        for key, reason in (("lookup", "知识检索"), ("collect", "只读 MCP"), ("writer", "条件")):
            with self.subTest(key=key):
                output = completed(self.run_path(f"skip-{key}", graph, debug=key))
                self.assertTrue(output.get("skipped"))
                self.assertIsNone(output["summary"])
                self.assertIn(reason, output["reason"])

    def test_inherited_mcp_revoked_after_freeze_is_not_a_successful_empty_read(self):
        profile = self.store.put("mcp", {"name": "本机测试", "url": "http://127.0.0.1:1/mcp",
                                         "allowed_tools": ["quotes"], "effects": {"quotes": "read"}})
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [profile["id"] + ":quotes"]
        self.store.save_settings(settings)
        graph = path(node("collect", "retrieval"), node("writer", "analysis"), node("out", "report"))
        graph["nodes"][2]["data"]["failurePolicy"] = "skip"
        execute = workflow_runtime._node

        async def withdraw(engine, key, *args):
            if key == "collect":
                settings["agents"]["main"]["tools"] = []
                self.store.save_settings(settings)
            return await execute(engine, key, *args)

        with (patch.object(workflow_runtime, "_node", side_effect=withdraw),
              patch.object(self.engine.mcp, "call", side_effect=AssertionError("unexpected dispatch")) as call):
            task = self.run_path("revoked", graph, debug="collect")
        call.assert_not_called()
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "PERMISSION_DENIED")

    def test_chart_and_report_renderers_preserve_the_input_series(self):
        data = MockContextAdapter().fetch()["chart_data"]
        charts = list(catalog()["nodes"]["chart"]["options"])
        reports = list(catalog()["nodes"]["report"]["options"])
        self.assertEqual((len(charts), len(reports)), (2, 3))
        for index, report in enumerate(reports):
            chart = charts[index % len(charts)]
            graph = path(node("writer", "analysis"), node("figure", "chart", renderer=chart),
                         node("out", "report", renderer=report))
            task = self.run_path(f"render-{index}", graph, chart_data=data)
            analysis = completed(task)["analysis"]
            self.assertEqual(analysis["report_renderer"], report)
            self.assertTrue(analysis["charts"])
            self.assertEqual({item["renderer"] for item in analysis["charts"]}, {chart})
            for item in analysis["charts"]:
                self.assertEqual(item["unit"], data["unit"])
                for name, series in item["series"].items():
                    self.assertEqual(series["source"], data["series"][name]["source"])
            self.assertTrue(any(row["kind"] == "chart" and "<svg" in row["svg"] for row in self.store.events(task["id"])))

    def test_six_prediction_tools_keep_false_and_empty_values_separate(self):
        prediction, _ = inputs()
        prediction["confidence"] = 0
        expected = {"prediction_check": ("confidence", 0), "facts_audit": ("count", 0),
                    "series_audit": ("series", []), "forecast_history": ("row_count", 0),
                    "forecast_performance": ("paired_count", 0), "mail_check": ("requested", False)}
        self.assertEqual(set(workflow_tools.TOOLS), set(expected))
        for tool, (field, value) in expected.items():
            with self.subTest(tool=tool):
                graph = path(node("inspect", "tool", tool=tool), node("writer", "analysis"), node("out", "report"))
                task = self.run_path(tool, graph, debug="inspect", prediction=prediction)
                output = completed(task)["summary"]
                self.assertEqual(output[field], value)
                self.assertIs(type(output[field]), type(value))
                self.assertEqual(output["ready"], tool == "prediction_check")
                event = next(row for row in self.store.events(task["id"])
                             if row.get("step") == "inspect" and row["kind"] == "node_result")
                self.assertEqual(event["summary"], output)


class ResearchSamplePathTests(unittest.TestCase):
    setUp = original.WorkflowTests.setUp
    terminal = original.WorkflowTests.terminal

    period = "2025-12-31"
    cutoff = "2026-04-30T16:00:00+08:00"
    industry_header = "代码,行业,报告期,口径,营收同比(%),来源,披露时间,比较截止时间"
    industry_en = "symbol,industry,period,basis,growth_pct,source,disclosed_at,cutoff_at"
    breadth_header = "代码,对照日,对照收盘,复盘日,当日收盘,复权,来源,对照快照时间,复盘快照时间"
    breadth_en = "symbol,previous,before,session,close,basis,source,previous_snapshot_at,session_snapshot_at"

    def execute(self, name, kind, **parameters):
        bindings = {key: "start." + key for key in parameters}
        graph = chain(node("start", "input", fields=[input_field(key, "text") for key in parameters]),
                      node("sample", kind, **bindings), node("out", "output", source="sample.value", format="json"))
        request = {"workflow": {"mode": "custom", "graph": graph, "key": name}, "message": "", "parameters": parameters}
        task = self.terminal(self.engine.submit(request, owner="sample-owner")["id"])
        self.assertEqual(task["metadata"]["workflow"]["graph"]["nodes"][1]["data"]["config"], bindings)
        return completed(task)["workflow_outputs"][0]["value"]

    def industry(self, key, rows):
        return self.execute(key, "industry", target="600001.SH", period=self.period, classification="样本行业 v1",
                            samples="\n".join(rows))

    def breadth(self, key, rows):
        return self.execute(key, "market_breadth", universe="600001.SH,000002.SZ,920003.BJ",
                            previous="2025-11-25", session="2025-11-26", basis="不复权", quotes="\n".join(rows))

    def test_legacy_samples_do_not_invent_timestamps_or_full_market_coverage(self):
        peers = self.industry("old-industry", [industry.HEADER, FOCUS, FIRST, SECOND])
        self.assertEqual((peers["median_pct"], peers["difference_pp"]), (-1.50005, 11.50005))
        self.assertEqual(peers["timing_status"], "unverified")
        self.assertIn("未提供", peers["timing_note"])
        self.assertIsNone(peers["cutoff_at"])
        quotes = self.breadth("old-market", [breadth.HEADER, UP, FLAT])
        self.assertEqual(quotes["counts"], {"up": 1, "flat": 1, "down": 0})
        self.assertEqual((quotes["timing_status"], quotes["scope"]), ("unverified", "declared_universe"))
        self.assertEqual(quotes["missing"], ["920003.BJ"])
        self.assertIn("未核验交易日历", quotes["timing_note"])

    def test_late_duplicate_is_excluded_before_counting_current_peers(self):
        disclosed = "2026-04-25T13:00:00+08:00"
        for index, header in enumerate((self.industry_header, self.industry_en)):
            rows = [header, f"{FOCUS},{disclosed},{self.cutoff}", f"{FIRST},{disclosed},2026-04-30T08:00:00Z",
                    f"{SECOND},{self.cutoff},{self.cutoff}",
                    f"{FIRST},2026-04-30T16:00:00.000001+08:00,{self.cutoff}"]
            if index:
                rows = [row.replace(",", "\t") for row in rows]
            result = self.industry(f"industry-{index}", rows)
            self.assertEqual(result["timing_status"], "verified")
            self.assertEqual(result["cutoff_at"], self.cutoff)
            self.assertEqual(result["subject"]["disclosed_at"], disclosed)
            self.assertEqual(result["peer_count"], 2)
            self.assertEqual(result["difference_pp"], 11.50005)
            self.assertEqual(result["excluded"][0]["line"], 5)
            self.assertIn("晚于", result["excluded"][0]["reason"])

    def test_missing_disclosure_or_inconsistent_cutoff_cannot_supply_a_comparison(self):
        rows = [self.industry_header, f"{FOCUS},2026-03-30T10:00:00,{self.cutoff}",
                f"{FIRST},{self.cutoff},{self.cutoff}", f"{SECOND},{self.cutoff},{self.cutoff}"]
        result = self.industry("missing-time", rows)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("时区", result["reason"])
        self.assertIsNone(result["difference_pp"])
        for cutoff in ("2026-03-20T00:00:00+08:00", "2026-04-30T16:00:00+07:60", "2026-04-30", ""):
            with self.subTest(cutoff=cutoff), self.assertRaisesRegex(ServiceError, "截止"):
                industry.compare("600001.SH", self.period, "样本行业 v1",
                                 "\n".join([*rows[:2], f"{FIRST},{self.cutoff},{cutoff}"]), key="sample")
        with patch.object(industry, "datetime") as clock, self.assertRaisesRegex(ServiceError, "截止时间不能晚于"):
            clock.now.return_value = datetime(2026, 4, 30, 15, 59, 59, tzinfo=industry.SHANGHAI)
            industry.compare("600001.SH", self.period, "样本行业 v1", "\n".join(rows), key="sample")

    def test_premature_or_inexact_disclosure_cannot_hide_an_eligible_target(self):
        rows = [self.industry_header, f"{FOCUS},2025-12-30T22:00:00+08:00,{self.cutoff}",
                f"{FOCUS},2026-04-30T16:00:00.0000001+08:00,{self.cutoff}",
                f"{FOCUS},{self.cutoff},{self.cutoff}", f"{FIRST},{self.cutoff},{self.cutoff}",
                f"{SECOND},{self.cutoff},{self.cutoff}"]
        result = self.industry("valid-focus", rows)
        self.assertEqual(result["subject"]["line"], 4)
        self.assertEqual(result["peer_count"], 2)
        self.assertEqual([row["line"] for row in result["excluded"]], [2, 3])
        self.assertIn("报告期", result["excluded"][0]["reason"])

    def test_timed_tables_allow_sixteen_members_without_cutting_sources(self):
        symbols = [f"{600001+i}.SH" for i in range(16)]
        rows = [f"{code},设备,2025-12-31,合并累计,0,{'甲' * 80},{self.cutoff},{self.cutoff}" for code in symbols]
        industry_data = self.industry("full-peers", [self.industry_header, *rows])
        self.assertEqual(industry_data["peer_count"], 15)
        self.assertEqual(industry_data["peers"][-1]["source"], "甲" * 80)
        quotes = [f"{code},2025-11-25,10,2025-11-26,10,不复权,{'甲' * 64},2025-11-25T15:00:00+08:00,2025-11-26T15:00:00+08:00"
                  for code in symbols]
        review = self.execute("full-market", "market_breadth", universe=",".join(symbols), previous="2025-11-25",
                              session="2025-11-26", basis="不复权", quotes="\n".join([self.breadth_header, *quotes]))
        self.assertEqual(review["status"], "complete")
        self.assertEqual(review["counts"], {"up": 0, "down": 0, "flat": 16})
        self.assertEqual(review["valid"][-1]["source"], "甲" * 64)

    def test_snapshot_clock_and_sample_scope_are_checked_per_security(self):
        for index, header in enumerate((self.breadth_header, self.breadth_en)):
            rows = [header,
                    f"{UP},2025-11-25T07:00:00Z,2025-11-26T15:01:00+08:00",
                    f"{FLAT},2025-11-25T14:59:59+08:00,2025-11-26T15:01:00+08:00",
                    f"{DOWN},2025-11-25T15:00:00+08:00,2025-11-26T23:00:00Z"]
            data = self.breadth(f"market-{index}", rows)
            self.assertEqual(data["scope"], "declared_universe")
            self.assertEqual(data["timing_status"], "verified")
            self.assertEqual(data["status"], "partial")
            self.assertEqual(data["counts"], {"up": 1, "flat": 0, "down": 0})
            self.assertIn("收盘", data["excluded"][0]["reason"])
            self.assertIn("日期", data["excluded"][1]["reason"])
            self.assertEqual(data["valid"][0]["session_snapshot_at"], "2025-11-26T15:01:00+08:00")

    def test_a_future_snapshot_or_missing_time_zone_cannot_be_counted_as_flat(self):
        rows = [self.breadth_header,
                f"{UP},2025-11-25T15:00:00+08:00,2025-11-26T15:03:00+08:00",
                f"{FLAT},2025-11-25T15:00:00,2025-11-26T15:00:00+08:00"]
        with patch.object(breadth, "datetime") as clock:
            clock.now.return_value = datetime(2025, 11, 26, 15, 2, tzinfo=breadth.SHANGHAI)
            result = self.breadth("future", rows)
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["counts"])
        self.assertEqual(result["timing_status"], "unverified")
        self.assertIn("未来", result["excluded"][0]["reason"])
        self.assertIn("时区", result["excluded"][1]["reason"])
