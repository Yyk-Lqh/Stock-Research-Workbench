"""Local-only checks for candidate MCP bindings on the professional canvas."""
import json
import unittest
from unittest.mock import patch

import test_workflow_chat as fixtures
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools
from stock_predict_mailer.control import workflow_contract_history as history
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node

URL = "/api/workflows/tools/replacement"


class ContractTests(unittest.TestCase):
    setUp = fixtures.WorkflowChatTests.setUp
    tearDown = fixtures.WorkflowChatTests.tearDown
    access = fixtures.WorkflowChatTests.access

    def prepare(self):
        self.access()
        self.store = self.server.store
        self.old = self.f.mcp()
        self.new = self.f.mcp()
        self.before = self.old["id"] + ":get_context"
        self.after = self.new["id"] + ":get_context"
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [self.before, self.after]
        self.store.save_settings(settings)
        self.lookup = node("lookup", "tool", binding=self.before, source="start.args")
        self.graph = {
            "version": 2,
            "nodes": [
                node("start", "input", fields=[{"name": "args", "type": "object"}, {"name": "amount", "type": "number"}]),
                self.lookup,
                node("report", "output", fields=[{"name": "context", "type": "object", "source": "lookup.value"}]),
            ],
            "edges": [edge("start", "lookup"), edge("lookup", "report")],
        }
        self.payload = {"graph": self.graph, "node": "lookup", "before": self.before, "after": self.after}

    def discover(self, service, field="subject", kind="string", output="facts", **extra):
        tool = {"name": "get_context", "inputSchema": {
            "type": "object", "properties": {field: {"type": kind, **extra}}, "required": [field], "additionalProperties": False},
            "outputSchema": {"type": "object", "properties": {output: {"type": "array", "description": "private-output-example"}}}}
        return analysis_tools.record_discovery(self.store, service, {"tools": [tool]})

    def inspect(self):
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError), patch.object(
            self.server.engine.mcp, "call", side_effect=AssertionError
        ):
            result = self.client.post(URL, json=self.payload, headers=MODE)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def reviewed(self, fields, required, outputs):
        tool = {"name": "get_context", "description": "PRIVATE_TEXT", "inputSchema": {
            "type": "object", "properties": fields, "required": required},
            "outputSchema": {"type": "object", "properties": outputs}}
        token = analysis_tools.record_discovery(self.store, self.old, {"tools": [tool]})
        analysis_tools.review(self.store, self.old["id"], {"tools": ["get_context"], "discovery_token": token})

    def save_baseline(self):
        self.graph["nodes"][0] = node("start", "input", fields=[{"name": "args", "type": "object", "required": True}])
        self.graph["nodes"][-1] = node("report", "output", source="lookup.value", format="json")
        response = self.client.post(BASE, headers=MODE, json={"name": "资料对照", "graph": self.graph})
        self.assertEqual(response.status_code, 201, response.text)
        flow = response.json()
        self.payload.update(graph=flow["graph"], after=self.before, rebind=True,
                            baseline={"id": flow["id"], "revision": flow["revision"]})
        return flow

    def test_missing_or_unreviewed_schema_does_not_backfill_legacy_versions(self):
        self.prepare()
        saved = self.save_baseline()
        with self.store.db() as con:
            self.assertFalse(con.execute("SELECT body FROM state WHERE id LIKE 'workflow-fields-v1:%'").fetchall())
        self.reviewed({"subject": {"type": "string"}}, ["subject"], {})
        result = self.inspect()
        self.assertNotIn("field_diff", result)
        self.assertIn("旧版指纹", str(result["warnings"]))
        self.assertNotIn("field_diff", str(saved))

    def revisions_pair(self):
        self.prepare()
        self.reviewed({"ticker": {"type": "string"}, "legacy": {"type": "integer", "default": 710938}},
                      [], {"facts": {"type": "object"}})
        first = self.save_baseline()
        self.reviewed({"ticker": {"type": "string"}, "subject": {"type": "number"}}, ["ticker"], {"facts": {"type": "array"}})
        self.path = BASE + "/" + first["id"]
        updated = self.client.put(self.path, headers=MODE, json={
            "graph": self.graph, "base_revision": first["revision"], "name": "资料新版"}).raise_for_status().json()
        self.query = {"from": first["revision"], "to": updated["revision"]}
        self.compare_url = self.path + "/revisions/compare-tools"
        return first, updated

    def pair(self, **changes):
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError), patch.object(
            self.server.engine.mcp, "call", side_effect=AssertionError
        ):
            response = self.client.get(self.compare_url, params={**self.query, **changes}, headers=MODE)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("710938", response.text)
        self.assertNotIn("PRIVATE_TEXT", response.text)
        self.impact = response.json()["impact"]
        return response.json()["tools"]

    def test_two_historical_versions_ignore_current_schema_and_leave_no_writes(self):
        _, updated = self.revisions_pair()
        self.reviewed({"today": {"type": "string"}}, [], {})
        third = self.client.put(self.path, headers=MODE, json={
            "graph": self.graph, "base_revision": updated["revision"], "name": "第三版"}).raise_for_status().json()

        def snapshot():
            with self.store.db() as con:
                return [con.execute("SELECT * FROM " + table).fetchall()
                        for table in ("workflow_definitions", "state", "tasks", "task_events")]

        before = snapshot()
        row, = self.pair()
        self.assertEqual(row["nodes"], ["lookup"])
        target, = self.impact["targets"]
        self.assertEqual(target["node"], "report")
        self.assertEqual(target["causes"], [{"source": "lookup", "relation": "reference", "whole": True}])
        self.assertFalse(self.impact["incomplete"])
        self.assertEqual(self.impact["links"], ["plain", "plain"])
        self.assertEqual((row["change"], row["status"]), ("changed", "compared"))
        fields = {field["name"]: field for field in row["field_diff"]["changes"]}
        self.assertEqual(set(fields), {"ticker", "legacy", "subject", "facts"})
        self.assertTrue(fields["ticker"]["after"]["required"])
        reverse, = self.pair(**{"from": self.query["to"], "to": self.query["from"]})
        for item in reverse["field_diff"]["changes"]:
            self.assertEqual(item["after"], fields[item["name"]]["before"])
            self.assertEqual(item["before"], fields[item["name"]]["after"])
        self.assertEqual(before, snapshot())
        self.assertEqual(self.client.get(self.path, headers=MODE).json()["revision"], third["revision"])

    def test_comparison_checks_current_review_role_and_service(self):
        self.revisions_pair()
        token = self.discover(self.old)
        row, = self.pair()
        self.assertEqual(row["status"], "unreviewed")
        self.assertNotIn("field_diff", row)
        analysis_tools.review(self.store, self.old["id"], {"tools": ["get_context"], "discovery_token": token})
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = []
        self.store.save_settings(settings)
        row, = self.pair()
        self.assertEqual(row["status"], "denied")
        self.assertNotIn("legacy", str(row))
        self.assertNotIn("facts", str(self.impact))
        self.assertEqual(self.impact["targets"][0]["causes"], [{"source": "lookup", "relation": "reference"}])
        settings["agents"]["main"]["tools"] = [self.before]
        self.store.save_settings(settings)
        self.assertIn("field_diff", self.pair()[0])
        self.store.put("mcp", {**self.old, "enabled": False}, self.old["id"])
        row, = self.pair()
        self.assertEqual(row["status"], "denied")
        self.assertNotIn("field_diff", row)

    def test_comparison_rejects_invalid_cross_owner_flow_and_deleted_versions(self):
        _, current = self.revisions_pair()
        def request(code, headers=MODE, **params):
            response = self.client.get(self.compare_url, headers=headers, params={**self.query, **params})
            self.assertEqual(response.status_code, code, response.text)
            self.assertNotIn("legacy", response.text)
        request(400, to=self.query["from"])
        request(400, to=["x" * 64, self.query["to"]])
        request(400, extra="unexpected")
        request(400, to="")
        request(403, headers={"X-Analysis-Mode": "standard"})
        other = self.server.engine.memory.create_owner()["key"]
        request(404, headers={**MODE, "X-Memory-Key": other})
        another = self.client.post(BASE, headers=MODE, json={"graph": self.graph, "name": "另一流程"}).raise_for_status().json()
        request(404, to=another["revision"])
        self.client.request("DELETE", self.path, headers=MODE, json={"base_revision": current["revision"]}).raise_for_status()
        request(404)

    def test_comparison_marks_missing_partial_and_replaced_tools(self):
        _, second = self.revisions_pair()
        self.reviewed({f"p{i}": {"type": "string"} for i in range(24)}, [], {})
        def update(previous):
            return self.client.put(self.path, headers=MODE, json={
                "graph": self.graph, "draft": True, "base_revision": previous["revision"], "name": "新版本"}).raise_for_status().json()
        third = update(second)
        row, = self.pair(to=third["revision"])
        self.assertEqual(row["status"], "partial")
        self.assertIn("input", row["field_diff"]["partial"])
        self.lookup["data"]["config"]["contracts"] = {self.before: "a" * 64}
        fourth = update(third)
        row, = self.pair(to=fourth["revision"])
        self.assertEqual(row["status"], "missing")
        self.lookup["data"]["config"] = {"binding": self.after, "source": "start.args"}
        fifth = update(fourth)
        self.assertEqual({(r["binding"], r["change"]) for r in self.pair(to=fifth["revision"])},
                         {(self.before, "removed"), (self.after, "added")})

    def test_saved_field_changes_and_owner_scope(self):
        self.prepare()
        text = {"type": "string"}
        self.reviewed({"subject": text, "legacy": text}, [], {"facts": {"type": "object"}})
        flow = self.save_baseline()
        self.reviewed({"subject": text, "market": text}, ["subject"], {"facts": {"type": "array"}})
        result = self.inspect()
        diff = result["field_diff"]
        self.assertEqual(diff["partial"], [])
        rows = {row["name"]: row for row in diff["changes"]}
        self.assertEqual(set(rows), {"legacy", "market", "subject", "facts"})
        self.assertIsNone(rows["legacy"]["after"])
        self.assertIsNone(rows["market"]["before"])
        self.assertFalse(rows["subject"]["before"]["required"])
        self.assertTrue(rows["subject"]["after"]["required"])
        self.assertEqual(rows["facts"]["side"], "output")
        self.assertEqual(rows["facts"]["before"]["types"], ["object"])
        self.assertEqual(rows["facts"]["after"]["types"], ["array"])
        self.assertNotIn("旧版指纹", str(result))
        self.assertNotIn("legacy", str(flow))
        self.assertNotIn("legacy", self.client.get(BASE, headers=MODE).text)
        self.assertNotIn("legacy", self.client.get(BASE + "/" + flow["id"], headers=MODE).text)
        self.assertEqual(self.inspect()["revision"], result["revision"])
        other = self.server.engine.memory.create_owner()["key"]
        denied = self.client.post(URL, json=self.payload, headers={**MODE, "X-Memory-Key": other})
        self.assertEqual(denied.status_code, 404, denied.text)
        self.assertNotIn("legacy", denied.text)
        self.assertEqual(self.client.post(URL, json=self.payload, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        denied = self.client.post(URL, json={**self.payload, "baseline": {**self.payload["baseline"], "extra": True}}, headers=MODE)
        self.assertEqual(denied.status_code, 400)
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = []
        self.store.save_settings(settings)
        denied = self.client.post(URL, json=self.payload, headers=MODE)
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("legacy", denied.text)

    def test_field_history_is_bounded_and_private(self):
        self.prepare()
        fields = {f"p{i:02}": {"type": "string", "default": "PRIVATE_DEFAULT", "examples": ["PRIVATE_EXAMPLE"]}
                  for i in range(24)}
        fields.update({"access_token": {}, "serviceApiKey": {}, "constructor": {}, "internal.cookie": {},
                       "secret_key": {}, "nested": {"type": "object", "properties": {"privateField": {}}}})
        self.reviewed(fields, ["nested", "secret_key", "serviceApiKey"], {"facts": {"type": "array"}})
        flow = self.save_baseline()
        with self.store.db() as con:
            body, = con.execute("SELECT body FROM state WHERE id LIKE 'workflow-fields-v1:%'").fetchone()
        self.assertLessEqual(len(body.encode()), history.MAX_BYTES)
        self.assertEqual(len(next(iter(json.loads(body).values()))["input"]["fields"]), 20)
        for private in ("PRIVATE", "secret", "serviceApiKey", "constructor", "cookie", "privateField", "token"):
            self.assertNotIn(private, body)
        self.reviewed({"p23": {"type": "string"}}, [], {})
        diff = self.inspect()["field_diff"]
        self.assertIn("input", diff["partial"])
        self.assertNotIn("p23", str(diff["changes"]))
        with patch.object(history, "MAX_BYTES", 64):
            self.save_baseline()
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id LIKE 'workflow-fields-v1:%'").fetchone()[0], 1)
        self.reviewed({"another": {"type": "string"}}, [], {})
        self.assertIn("旧版指纹", str(self.inspect()["warnings"]))
        self.assertNotEqual(self.payload["baseline"]["id"], flow["id"])

    def test_summary_failure_rolls_back_revision_and_no_schema_change_is_reported_as_empty(self):
        self.prepare()
        text = {"subject": {"type": "string", "default": "first"}}
        self.reviewed(text, [], {})
        first = self.save_baseline()
        url = BASE + "/" + first["id"]
        body = {"base_revision": first["revision"], "graph": first["graph"], "name": "写入中断"}
        save = history.save

        def abort(*args):
            save(*args)
            raise ServiceError("INVALID_INPUT", "模拟提交前中断")

        with patch.object(history, "save", side_effect=abort):
            self.assertEqual(self.client.put(url, headers=MODE, json=body).status_code, 400)
        self.assertEqual(self.client.get(url, headers=MODE).json()["revision"], first["revision"])
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id LIKE 'workflow-fields-v1:%'").fetchone()[0], 1)
        text["subject"]["default"] = "second"
        self.reviewed(text, [], {})
        self.assertEqual(self.inspect()["field_diff"], {"changes": [], "partial": []})

    def test_draft_cannot_transfer_fields_to_a_different_binding(self):
        self.prepare()
        self.reviewed({"former": {"type": "string"}}, [], {})
        first = self.save_baseline()
        token = self.discover(self.new)
        analysis_tools.review(self.store, self.new["id"], {"tools": ["get_context"], "discovery_token": token})
        cfg = first["graph"]["nodes"][1]["data"]["config"]
        cfg["binding"] = self.after
        cfg["contracts"] = {self.after: cfg["contracts"][self.before]}
        url = BASE + "/" + first["id"]
        draft = self.client.put(url, headers=MODE, json={"name": "切换服务", "graph": first["graph"],
                                "draft": True, "base_revision": first["revision"]}).raise_for_status().json()
        self.assertTrue(draft["draft"])
        self.payload.update(before=self.after, after=self.after, graph=draft["graph"])
        self.payload["baseline"]["revision"] = draft["revision"]
        result = self.inspect()
        self.assertNotIn("field_diff", result)
        self.assertNotIn("former", str(result))

    def test_draft_restore_and_deleted_baseline(self):
        self.prepare()
        self.reviewed({"original": {"type": "string"}}, [], {})
        first = self.save_baseline()
        self.reviewed({"updated": {"type": "string"}}, [], {})
        url = BASE + "/" + first["id"]
        saved = self.client.put(url, headers=MODE, json={"graph": self.graph, "name": "新版", "base_revision": first["revision"]})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertIn("original", str(self.inspect()["field_diff"]))
        restored = self.client.post(url + "/revisions/" + first["revision"] + "/restore", headers=MODE,
                                    json={"base_revision": saved.json()["revision"]})
        self.assertEqual(restored.status_code, 201, restored.text)
        self.assertTrue(restored.json()["draft"])
        self.payload["baseline"]["revision"] = restored.json()["revision"]
        self.assertIn("original", str(self.inspect()["field_diff"]))
        self.payload["baseline"]["revision"] = saved.json()["revision"]
        self.assertNotIn("field_diff", self.inspect())
        self.payload["baseline"]["revision"] = first["revision"]
        self.client.request("DELETE", url, headers=MODE, json={"base_revision": restored.json()["revision"]}).raise_for_status()
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 404)

    def test_rebind_requires_stale_pin_review_and_current_access(self):
        self.prepare()
        self.payload.update(after=self.before, rebind=True)
        cfg = self.lookup["data"]["config"]

        def status():
            return self.client.post(URL, json=self.payload, headers=MODE).status_code

        self.assertEqual(status(), 400)
        cfg["contracts"] = {self.before: "a" * 64}
        self.assertEqual(status(), 403)
        token = self.discover(self.old)
        self.assertEqual(status(), 403)
        analysis_tools.review(self.store, self.old["id"], {"tools": ["get_context"], "discovery_token": token})
        info = self.inspect()
        self.assertFalse(info["errors"])
        self.assertIn("旧版指纹", str(info["warnings"]))
        self.assertNotIn("private-output-example", str(info))
        self.assertRegex(info["current_contract"], r"^[a-f0-9]{64}$")
        cfg["outputs"] = [{"name": "summary", "type": "text", "path": ["facts"]}]
        self.assertIn("所选输出类型", str(self.inspect()["errors"]))
        cfg["outputs"][0]["type"] = "list"
        self.assertFalse(self.inspect()["errors"])
        del cfg["outputs"]
        cfg["contracts"][self.before] = info["current_contract"]
        self.assertEqual(status(), 400)
        cfg["contracts"][self.before] = "b" * 64
        self.assertNotEqual(self.inspect()["revision"], info["revision"])
        cfg["source"] = "start.amount"
        self.assertIn("必须是对象", str(self.inspect()["errors"]))
        self.lookup["data"].update(type="analysis", config={"tools": [self.before], "strategy": "react",
                                                            "contracts": cfg["contracts"]})
        self.assertFalse(self.inspect()["errors"])
        self.lookup["data"]["config"]["disabled_tools"] = [self.before]
        self.assertEqual(status(), 400)
        self.lookup["data"]["config"]["disabled_tools"] = []
        self.discover(self.old, field="ticker")
        self.assertEqual(status(), 403)

    def test_dynamic_object_and_output_changes_do_not_leak_examples(self):
        self.prepare()
        self.discover(self.old)
        self.discover(self.new, output="prices", default="private-input-example")
        info = self.inspect()
        self.assertEqual(info["downstream"], ["report"])
        self.assertEqual(info["inputs"], [{"name": "subject", "types": ["string"], "required": True}])
        self.assertEqual(info["outputs"][0]["name"], "prices")
        self.assertIn("facts", str(info["warnings"]))
        self.assertIn("运行时", str(info["warnings"]))
        self.assertNotIn("private-", str(info))
        self.assertFalse(info["errors"])
        self.discover(self.new, output="prices", default="new-default")
        self.assertNotEqual(info["revision"], self.inspect()["revision"])

    def test_empty_object_and_invalid_source(self):
        self.prepare()
        self.discover(self.new)
        cfg = self.lookup["data"]["config"]
        del cfg["source"]
        self.assertIn("缺少必填参数", str(self.inspect()["errors"]))
        cfg["source"] = "start.amount"
        self.assertIn("必须是对象", str(self.inspect()["errors"]))
        cfg["source"] = "start.missing"
        self.assertIn("找不到参数", str(self.inspect()["errors"]))
        cfg["source"] = "start.args"
        self.graph["edges"].clear()
        self.assertIn("不在当前节点上游", str(self.inspect()["errors"]))

    def test_typed_aggregate_wired_port_takes_precedence(self):
        self.prepare()
        self.discover(self.new)
        item = {"name": "subject", "source": "start.amount"}
        self.graph["nodes"].append(node("params", "aggregate", mode="object", empty="error", entries=[item]))
        self.graph["edges"].append(edge("start", "params"))
        self.graph["edges"].append({**edge("params", "lookup"), "input": "source"})
        result = self.inspect()
        self.assertIn("params.value", result["source"])
        self.assertIn("subject ← start.amount", result["source"])
        self.assertIn("类型冲突", str(result["errors"]))
        item["source"] = "start.message"
        self.assertFalse(self.inspect()["errors"])
        item["name"] = "other"
        self.assertIn("不接受参数", str(self.inspect()["errors"]))

    def test_discovery_absent_stale_missing_or_failed(self):
        self.prepare()
        self.assertIn("测试与发现", str(self.inspect()["warnings"]))
        analysis_tools.record_discovery(self.store, self.new, {"tools": []})
        self.assertTrue(self.inspect()["errors"])
        analysis_tools.record_discovery(self.store, self.new, error="do-not-expose")
        result = self.inspect()
        self.assertNotIn("do-not-expose", str(result))
        self.assertIn("失效", str(result["warnings"]))
        self.discover(self.new)
        self.store.put("mcp", {**self.new, "args": ["changed"]}, self.new["id"])
        self.assertFalse(self.inspect()["inputs"])

    def test_scope_and_current_permissions(self):
        self.prepare()
        self.assertEqual(self.client.post(URL, json=self.payload, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        for invalid in ({"node": "missing"}, {"before": self.after}, {"after": "invalid"}):
            response = self.client.post(URL, json={**self.payload, **invalid}, headers=MODE)
            self.assertGreaterEqual(response.status_code, 400)
            self.assertLess(response.status_code, 500)
        self.store.put("mcp", {**self.new, "enabled": False}, self.new["id"])
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 403)

    def test_dynamic_agent_and_prediction_retrieval_are_distinct(self):
        self.prepare()
        self.discover(self.new, field="other")
        self.lookup["data"].update(type="analysis", config={"tools": [self.before], "strategy": "react"})
        result = self.inspect()
        self.assertFalse(result["errors"])
        self.assertIn("模型", result["source"])
        self.graph["nodes"][0]["data"]["config"] = {}
        self.lookup["data"].update(type="retrieval", config={"binding": self.before})
        self.assertIn("缺少必填参数", str(self.inspect()["errors"]))

    def test_replacement_detects_nested_changes_for_mapped_consumers(self):
        self.prepare()
        self.discover(self.old)
        row = {"name": "subject", "source": "lookup.value", "path": "facts[2].id"}
        self.graph["nodes"].append(node("detail", "tool", binding=self.before, bindings=[row]))
        self.graph["edges"].append(edge("lookup", "detail"))
        self.discover(self.new)
        self.assertIn("facts[2].id", str(self.inspect()["warnings"]))

        def check(kind):
            item = {"type": "object", "properties": {"id": {"type": kind}}}
            output = {"type": "object", "properties": {"facts": {"type": "array", "items": item}}}
            analysis_tools.record_discovery(self.store, self.new, {"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}, "outputSchema": output}]})
            return self.inspect()

        self.assertIn("facts[2].id 类型冲突", str(check("number")["errors"]))
        self.assertFalse(check("string")["errors"])
        self.graph["nodes"][-1]["data"]["enabled"] = False
        self.assertFalse(check("number")["errors"])

    def test_whole_object_transfer_and_downstream_revision(self):
        self.prepare()
        self.discover(self.old)
        self.graph["nodes"].append(node("next", "tool", binding=self.before, source="lookup.value"))
        self.graph["edges"].append(edge("lookup", "next"))

        def output(shape):
            analysis_tools.record_discovery(self.store, self.new, {"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}, "outputSchema": shape}
            ]})

        output({"type": "object", "properties": {"price": {"type": "number"}}, "additionalProperties": False})
        self.assertIn("下游 next · 缺少必填字段", str(self.inspect()["errors"]))
        output({"type": "object", "properties": {"subject": {"type": "number"}}})
        self.assertIn("字段类型冲突", str(self.inspect()["errors"]))
        output({"type": "object", "properties": {"subject": {"type": "string"}}})
        previous = self.inspect()
        self.assertFalse(previous["errors"])
        self.assertIn("不保证提供", str(previous["warnings"]))
        self.discover(self.old, field="code")
        self.assertNotEqual(self.inspect()["revision"], previous["revision"])

    def test_upstream_output_contract_and_non_data_edges(self):
        self.prepare()
        self.discover(self.new)
        self.discover(self.old, output="subject")
        self.graph["nodes"].append(node("upstream", "tool", binding=self.before, source="start.args"))
        self.graph["edges"].append({**edge("upstream", "lookup"), "input": "source"})
        self.graph["nodes"].append(node("other", "tool", binding=self.before, source="start.args"))
        self.graph["edges"].append(edge("lookup", "other"))
        result = self.inspect()
        self.assertIn("上游 upstream · 字段类型冲突", str(result["errors"]))
        self.assertNotIn("other", result["downstream"])

    def test_agent_disabled_duplicate_and_malformed_drafts(self):
        self.prepare()
        self.lookup["data"].update(type="analysis", config={"tools": [self.before, self.after], "disabled_tools": [self.after]})
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 400)
        self.lookup["data"].update(type="tool", config={"binding": self.before})
        self.graph["edges"].append({**edge("missing", "lookup"), "input": "source"})
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 400)
