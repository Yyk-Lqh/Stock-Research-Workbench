"""Unmapped cards remain recoverable drafts, never executable aliases."""
import unittest
import uuid
from copy import deepcopy
from unittest.mock import patch

import test_workflow_extended_nodes as fixture
import test_workflow_schedule as schedule
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import edge, node

LEGACY = ("model", "trained", "review", "custom", "unknown_step")


def diagram(kind):
    # The browser converts file v1 into this v2 draft shape before reaching the API.
    entry = node("entry", "input", fields=[field("count", "number")])
    old = node("bridge", kind)
    old["position"] = {"x": 335, "y": -12}
    old["data"].update(label="模板转换", detail="请核对旧字段", enabled=True, failurePolicy="stop",
                       legacy={"type": kind, "condition": "旧条件", "actualKey": "main",
                               "config": {"source": "entry.message", "lookback": 30, "inclusive": False, "parameters": {"max_tokens": 200}}})
    if kind == "trained":
        old["data"]["modelVersion"] = "trained-fixture"
    return {"version": 2, "nodes": [entry, old, node("out", "output", source="bridge.value", format="text")],
            "edges": [dict(edge("entry", "bridge"), id="inbound", condition="always"),
                      dict(edge("bridge", "out"), id="outbound", condition="always")]}


class LegacyNodeTests(unittest.TestCase):
    setUp = fixture.ExtendedWorkflowTests.setUp
    tearDown = fixture.ExtendedWorkflowTests.tearDown
    access = fixture.ExtendedWorkflowTests.access
    save = fixture.ExtendedWorkflowTests.save
    submit = fixture.ExtendedWorkflowTests.submit
    terminal = fixture.ExtendedWorkflowTests.terminal
    run_flow = fixture.ExtendedWorkflowTests.run_flow
    result = fixture.ExtendedWorkflowTests.result
    events = fixture.ExtendedWorkflowTests.events
    waiting = fixture.ExtendedWorkflowTests.waiting

    def read(self, url):
        return self.client.get(url, headers=MODE).raise_for_status().json()

    def listed(self, flow):
        return next(item for item in self.read(BASE)["items"] if item["id"] == flow["id"])

    def revise(self, flow, graph, *, draft=False):
        request = {"name": flow["name"], "graph": graph, "base_revision": flow["revision"], "draft": draft}
        return self.client.put(f"{BASE}/{flow['id']}", headers=MODE, json=request)

    def assert_missing_executor(self, issues):
        self.assertTrue(any(issue.get("node") == "bridge" and issue["severity"] == "error"
                            and "执行器" in issue["message"] for issue in issues), issues)

    def test_unmapped_cards_remain_drafts_until_explicit_replacement_and_reopen(self):
        self.access()
        for kind in LEGACY:
            with self.subTest(kind=kind):
                graph = diagram(kind)
                key = "legacy-" + kind
                flow = self.save("旧节点 " + kind, graph, draft=True, import_key=key)
                self.assertTrue(flow["draft"])
                self.assert_missing_executor(flow["issues"])
                route = f"{BASE}/{flow['id']}"
                self.assertEqual(self.read(route)["graph"], graph)
                self.assertFalse(self.listed(flow)["runnable"])
                spec = {"mode": "custom", "graph": graph, "key": uuid.uuid4().hex}
                checked = self.client.post("/api/workflows/validate", headers=MODE,
                                           json={"workflow": spec, "include_dependencies": True}).raise_for_status().json()
                self.assertFalse(checked["runnable"])
                self.assert_missing_executor(checked["issues"])
                payload = {"key": spec["key"], "revision": flow["revision"], "message": "旧版", "parameters": {"count": 0}}
                denied = [self.revise(flow, graph), self.client.post(route + "/runs", headers=MODE, json=payload),
                          self.client.post("/api/workflows/preview", headers=MODE, json={"workflow": spec})]
                for target in (None, "bridge", "out"):
                    invocation = {**spec, **({"debug": target} if target else {})}
                    denied.append(self.client.post("/api/tasks", headers=MODE, json={
                        "workflow": invocation, "message": payload["message"], "parameters": payload["parameters"]}))
                for response in denied:
                    self.assertEqual(response.status_code, 400, response.text)
                    self.assert_missing_executor(response.json()["error"]["issues"])
                self.assertEqual(self.read(route + "/runs")["items"], [])
                self.assertEqual(self.read(route), flow)

                changed = deepcopy(flow["graph"])
                bridge = changed["nodes"][1]
                original = bridge["data"]["legacy"]["config"]
                bridge["data"]["type"] = "template"
                self.assertEqual(self.revise(flow, changed).status_code, 400)
                template = "{{" + original["source"] + "}} / {{entry.count}} / " + str(original["lookback"])
                bridge["data"]["config"] = {"template": template}
                repaired = self.revise(flow, changed).raise_for_status().json()
                self.assertNotEqual(repaired["revision"], flow["revision"])
                self.assertEqual(self.read(route), repaired)
                self.assertTrue(self.listed(repaired)["runnable"])
                self.assertEqual(self.save(flow["name"], graph, draft=True, import_key=key), repaired)
                self.assertEqual(self.read(f"{route}/revisions/{flow['revision']}"), flow)
                self.assertEqual([r["revision"] for r in self.read(route + "/revisions")["items"]],
                                 [repaired["revision"], flow["revision"]])
                new_graph = repaired["graph"]
                self.assertEqual(repaired["legacy_nodes"], {"bridge": {
                    k: bridge["data"][k] for k in ("legacy", "modelVersion") if k in bridge["data"]}})
                self.assertNotIn("legacy", new_graph["nodes"][1]["data"])
                self.assertNotIn("modelVersion", new_graph["nodes"][1]["data"])
                self.assertEqual(new_graph["nodes"][1]["position"], bridge["position"])
                self.assertEqual(new_graph["nodes"][-1]["data"]["config"]["source"], "bridge.value")
                # Publication canonicalizes transient canvas IDs, preserving endpoints, ports and conditions.
                self.assertEqual(new_graph["edges"], [{k: v for k, v in e.items() if k != "id"} for e in graph["edges"]])
                task = self.run_flow(repaired, "复核", count=0)
                self.assertEqual(self.result(task), "复核 / 0 / 30")
                self.assertEqual(task["metadata"]["workflow"]["graph"], new_graph)
                self.assertNotIn("旧条件", str((task, self.events(task))))
                self.assertEqual([row["id"] for row in self.read(route + "/runs")["items"]], [task["id"]])
                self.assertEqual(self.read(f"{route}/revisions/{flow['revision']}/runs")["items"], [])

    def test_editor_records_survive_card_edits_and_restore_without_changing_execution(self):
        self.access()
        graph = diagram("trained")
        data = graph["nodes"][1]["data"]
        data.update(type="template", config={"template": "{{entry.count}}"})
        flow = self.save("旧卡替换", graph)
        url = f"{BASE}/{flow['id']}"
        archive = flow["legacy_nodes"]
        self.assertEqual(archive["bridge"]["modelVersion"], "trained-fixture")
        self.assertEqual(archive["bridge"]["legacy"], data["legacy"])
        self.assertEqual(self.listed(flow)["legacy_nodes"], archive)
        change = self.revise({**flow, "name": "卡片改名"}, flow["graph"]).raise_for_status().json()
        self.assertEqual(change["legacy_nodes"], archive)
        self.assertEqual(change["graph_version"], flow["graph_version"])
        self.assertNotEqual(change["revision"], flow["revision"])
        data["legacy"]["condition"] = "另存版本"
        newer = self.revise(change, graph).raise_for_status().json()
        self.assertNotEqual(newer["legacy_nodes"], archive)
        self.assertEqual(newer["graph_version"], flow["graph_version"])
        self.assertEqual(newer["graph"], flow["graph"])
        source = f"{url}/revisions/{flow['revision']}"
        restored = self.client.post(source + "/restore", headers=MODE, json={
            "base_revision": newer["revision"]}).raise_for_status().json()
        self.assertEqual(self.read(source), flow)
        self.assertEqual(restored["legacy_nodes"], archive)
        self.assertEqual(restored["graph_version"], flow["graph_version"])
        self.assertNotIn("legacy_nodes", self.run_flow(restored, "旧卡", count=1)["metadata"]["workflow"])
        fresh = deepcopy(flow["graph"])
        fresh["nodes"][1]["data"]["label"] = "同 ID 新卡"
        self.assertNotIn("legacy_nodes", self.revise(restored, fresh).raise_for_status().json())

    def test_legacy_credentials_never_enter_draft_or_revision_history(self):
        self.access()
        graph = diagram("custom")
        draft = self.save("旧配置", graph, draft=True)
        route = f"{BASE}/{draft['id']}"
        marker = "synthetic-unrecorded-credential"
        for name, slot, content, pending in (
            ("original", "legacy", {"config": {"api_key": marker}}, False),
            ("headers", "legacy", {"config": {"rows": [{"headers": {"Authorization": marker}}]}}, False),
            ("mapping", "config", {"nested": [{"access_token": marker}]}, False),
            ("key", "config", {"api_key": marker}, False),
            ("unapplied", "legacy", {"config": {"api_key": marker}}, True),
            ("pending", "config", {"nested": [{"password": marker}]}, True),
        ):
            with self.subTest(location=name):
                body = {"name": draft["name"], "graph": deepcopy(graph), "base_revision": draft["revision"], "draft": True}
                if pending:
                    body["draft_edits"] = [["bridge", {slot: content}]]
                else:
                    body["graph"]["nodes"][1]["data"][slot] = content
                if name == "original":
                    response = self.client.put(route, headers=MODE, json=body)
                else:
                    del body["base_revision"]
                    response = self.client.post(BASE, headers=MODE, json=body)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn(marker, response.text)
                problem = response.json()["error"]["issues"][0]
                self.assertEqual((problem["node"], problem["field"]), ("bridge", slot))
                self.assertIn("凭据", problem["message"])
        self.assertEqual(self.read(route), draft)
        self.assertEqual([r["revision"] for r in self.read(route + "/revisions")["items"]], [draft["revision"]])
        self.assertNotIn(marker, str(self.read(BASE)))
        with self.server.store.db() as con:
            self.assertFalse(con.execute("SELECT 1 FROM workflow_definitions WHERE instr(body,?)", (marker,)).fetchone())

    def test_deferred_type_and_embedded_legacy_card_cannot_carry_credentials(self):
        self.access()
        marker = "synthetic-nested-credential"
        original = chain(node("start", "input", fields=[]), node("view", "template", template="{{start.message}}"),
                         node("out", "output", source="view.value", format="text"))
        body = fixture.calculation_body("item", "index", "12 / value")
        outer = chain(node("start", "input", fields=[field("items", "list")]),
                      node("each", "iteration", source="start.items", body=body, limit=8, on_error="null"),
                      node("out", "output", source="each.value", format="json"))
        child = body["nodes"][1]["data"]
        child.update(type="custom", legacy={"config": {"api_key": marker}})
        edit = {"type": "trained", "config": {"api_key": marker}}
        for key, path, candidate in (
            ("view", "config", {"graph": original, "draft_edits": [["view", edit]]}),
            ("each", "body.nodes.1.data.legacy", {"graph": outer}),
        ):
            with self.subTest(node=key):
                response = self.client.post(BASE, headers=MODE, json={"name": "嵌套草稿", "draft": True, **candidate})
                self.assertEqual(response.status_code, 400)
                self.assertNotIn(marker, response.text)
                issue = response.json()["error"]["issues"][0]
                self.assertEqual((issue["node"], issue["field"]), (key, path))
                self.assertIn("凭据", issue["message"])
        self.assertNotIn(marker, str(self.read(BASE)))
        with self.server.store.db() as con:
            self.assertFalse(con.execute("SELECT 1 FROM workflow_definitions WHERE instr(body,?)", (marker,)).fetchone())

    def test_upgraded_named_output_preserves_original_run_and_pinned_trigger(self):
        owner = self.server.engine.memory.owner(self.access())
        entry = schedule.graph("旧模板")["nodes"][0]
        source = chain(entry, node("calc", "code", source="start.count", expression="value + 1", value_type="number"),
                       node("render", "template", template="{{start.message}} / {{calc.value}}"),
                       node("out", "output", source="render.value", format="text"))
        original = self.save("旧版模板升级", source)
        base = f"{BASE}/{original['id']}"
        endpoint = base + "/schedule"
        original_revision = f"{base}/revisions/{original['revision']}"

        # A previously bound row belongs only to this disposable database. No scheduler can dispatch it.
        self.server.workflow_schedules.close()
        with self.server.store.db() as con:
            con.execute("INSERT INTO workflow_schedules(owner,flow,revision,next_at) VALUES(?,?,?,?)",
                        (owner, original["id"], original["revision"], schedule.timestamp("2099-01-01T01:00:00+00:00")))

        def simulate(flow):
            return self.client.post(endpoint + "/test", headers=MODE,
                                    json={"revision": flow["revision"], "key": uuid.uuid4().hex})

        def check_binding():
            self.assertEqual(self.read(endpoint), pinned)
            self.assertEqual(self.listed(original)["schedule_revision"], original["revision"])

        pinned = self.read(endpoint)
        self.assertTrue(pinned["enabled"])
        first = self.terminal(simulate(original).raise_for_status().json()["id"])
        self.assertEqual(self.result(first), "旧模板 / 1")
        receipt_url = f"{base}/runs/{first['id']}"
        trace_url = f"{original_revision}/runs/{first['id']}"
        receipt, trace, events = self.read(receipt_url), self.read(trace_url), self.events(first)
        self.assertEqual(receipt["trigger"], {"kind": "schedule_test"})
        check_binding()

        with patch.object(self.server.engine, "submit", side_effect=AssertionError) as submit:
            incomplete = deepcopy(original["graph"])
            code = incomplete["nodes"][1]["data"]
            code.update(type="unknown_step", legacy={"config": code["config"]}, config={})
            draft = self.revise(original, incomplete, draft=True).raise_for_status().json()
            self.assertTrue(draft["draft"])
            self.assertEqual(simulate(draft).status_code, 400)
            check_binding()
            self.assertEqual(self.read(original_revision), original)
            upgraded = deepcopy(original["graph"])
            config = upgraded["nodes"][1]["data"]["config"]
            upgraded["nodes"][1]["data"]["config"] = {
                "bindings": [{"name": "value", "source": config["source"]}],
                "fields": [field("result", config["value_type"])],
                "program": 'def main(value):\n    return {"result": (\n        ' + config["expression"] + '\n    )}',
            }
            upgraded["nodes"][2]["data"]["config"] = {
                "template": '{{ vars["start.message"] | workflow_json }} / {{ vars["calc.result"] | workflow_json }}',
                "mode": "jinja2", "bindings": [],
            }
            upgraded["nodes"][3]["data"]["config"] = {"format": "json", "fields": [
                {**field("result", "text"), "template": "{{render.value}}"}]}
            spec = {"mode": "custom", "graph": upgraded, "key": uuid.uuid4().hex}
            response = self.client.post("/api/workflows/preview", headers=MODE, json={"workflow": spec})
            preview = response.raise_for_status().json()
            self.assertEqual([item["id"] for item in preview["nodes"] if item["state"] == "ready"],
                             ["start", "calc", "render", "out"])
            check_binding()
            repaired = self.revise(draft, upgraded).raise_for_status().json()
            self.assertEqual(self.read(base), repaired)
            self.assertEqual(preview["version"], repaired["graph_version"])
            self.assertNotEqual(repaired["revision"], original["revision"])
            self.assertEqual(self.read(f"{base}/revisions/{draft['revision']}"), draft)
            self.assertTrue(self.listed(repaired)["runnable"])
            check_binding()
        submit.assert_not_called()
        current = self.terminal(simulate(repaired).raise_for_status().json()["id"])
        self.assertEqual(self.result(current), {"result": "旧模板 / 1"})
        self.assertEqual(current["metadata"]["workflow"]["flow"]["revision"], repaired["revision"])
        check_binding()
        with patch.object(self.server.engine, "submit", side_effect=AssertionError) as submit:
            self.assertEqual(self.read(original_revision), original)
            self.assertEqual(self.read(receipt_url), receipt)
            self.assertEqual(self.read(trace_url), trace)
            self.assertEqual(self.events(first), events)
            self.assertEqual(self.result(self.read(receipt_url)["task"]), "旧模板 / 1")
            self.assertEqual([row["id"] for row in self.read(original_revision + "/runs")["items"]], [first["id"]])
            self.assertEqual([row["id"] for row in self.read(base + "/runs")["items"]], [current["id"], first["id"]])
            check_binding()
        submit.assert_not_called()

    def test_replacing_review_does_not_move_a_waiting_confirmation_to_the_new_revision(self):
        self.access()
        graph = chain(node("start", "input", fields=[]),
                      node("gate", "human", prompt="旧版复核", fields=[field("name", "text")], wait_seconds=60),
                      node("out", "output", template="原版 {{gate.name}}", format="text"))
        original = self.save("核对复核版本", graph)

        def start(flow):
            task = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex,
                                      "message": "请复核", "parameters": {}, "conversation": False})
            return task, self.waiting(task, "gate")["request_id"]

        old_id, old_request = start(original)
        editing = deepcopy(graph)
        data = editing["nodes"][1]["data"]
        data.update(type="review", legacy={"condition": "旧复核条件", "config": data["config"]}, config={})
        draft = self.revise(original, editing, draft=True).raise_for_status().json()
        self.assertFalse(self.listed(draft)["runnable"])
        graph["nodes"][1]["data"]["config"].update(prompt="新版本复核", channel="webapp",
                                                actions=[{"id": "confirm", "label": "确认", "style": "primary"}])
        graph["nodes"][2]["data"]["config"] = {"format": "json", "fields": [
            {**field("result", "text"), "template": "新版 {{gate.name}}"}]}
        repaired = self.revise(draft, graph).raise_for_status().json()
        new_id, new_request = start(repaired)
        self.assertNotEqual(new_request, old_request)
        old = {"request_id": old_request, "node": "gate", "values": {"name": "甲"}}
        new = {"request_id": new_request, "node": "gate", "values": {"name": "乙"}, "action": "confirm"}
        for tid, body, wrong, flow, expected in (
            (new_id, new, old_request, repaired, {"result": "新版 乙"}),
            (old_id, old, new_request, original, "原版 甲"),
        ):
            endpoint = f"/api/tasks/{tid}/continue"
            stale = self.client.post(endpoint, headers=MODE, json={**body, "request_id": wrong})
            self.assertEqual(stale.status_code, 400)
            self.assertEqual(stale.json()["error"]["code"], "WORKFLOW_CONFLICT")
            self.assertEqual(self.client.post(endpoint, headers=MODE, json=body).status_code, 202)
            task = self.terminal(tid)
            self.assertEqual(self.result(task), expected)
            self.assertEqual(task["metadata"]["workflow"]["graph"], flow["graph"])
            self.assertEqual(task["metadata"]["workflow"]["flow"]["revision"], flow["revision"])
            self.assertEqual(sum(event.get("status") == "needs_input" for event in self.events(task)), 1)
            self.assertEqual(self.client.post(endpoint, headers=MODE, json=body).status_code, 400)
