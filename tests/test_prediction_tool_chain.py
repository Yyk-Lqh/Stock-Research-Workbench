"""预测图的五项只读检查、渲染与显式选择的文件投递。"""
import unittest
from pathlib import Path

import test_workflow as helpers
from stock_predict_mailer.agent_service.adapters import MockContextAdapter


class PredictionToolChainTests(unittest.TestCase):
    setUp = helpers.WorkflowTests.setUp
    request = helpers.WorkflowTests.request
    terminal = helpers.WorkflowTests.terminal

    def test_checks_render_and_optional_simulation(self):
        recipient = "qa@example.invalid"
        settings = self.store.settings()
        settings["mail"].update(transport="file", recipient_allowlist=[recipient], allow_synthetic=True)
        self.store.save_settings(settings)
        context = MockContextAdapter().fetch()
        charts = context.pop("chart_data")
        checks = ["prediction_check", "forecast_history", "facts_audit", "series_audit", "mail_check"]
        graph = helpers.graph()
        nodes = graph["nodes"]
        nodes[2:3] = [{"id": key, "data": {"type": "tool", "label": key, "config": {"tool": key}}} for key in checks]
        nodes[-3]["data"]["config"]["renderer"] = "chart_line"
        nodes[-2]["data"]["config"]["renderer"] = "report_evidence"
        graph["edges"] = [{"source": a["id"], "target": b["id"], "condition": "always"}
                          for a, b in zip(nodes[:-1], nodes[1:], strict=True)]
        for notify in (False, True):
            request = self.request(f"checks-{notify}", value=graph, context=context, chart_data=charts,
                                   notify=notify, recipient=recipient, reasoning_effort="extreme")
            task = self.terminal(self.engine.submit(request)["id"])
            self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
            events = self.store.events(task["id"])
            self.assertEqual([e["step"] for e in events if e["kind"] == "step" and e["status"] == "completed"
                              and e["step"] in checks], checks)
            result = task["artifacts"][0]["parts"][0]["data"]
            self.assertEqual(result["analysis"]["charts"][0]["renderer"], "chart_line")
            self.assertIn("<title>来源核对</title>", Path(result["report_path"]).read_text(encoding="utf8"))
            self.assertEqual([e["status"] for e in events if e["kind"] == "mail"], ["simulated"] if notify else [])
            if notify:
                self.assertEqual(result["mail"]["status"], "simulated")
