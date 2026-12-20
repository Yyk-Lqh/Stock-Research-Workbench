"""Run the developer guide against one temporary console and the bundled OpenAPI stdio adapter."""
import json
import unittest

import yaml

import test_openapi_mock as sample
import test_workflow_nodes as helpers
from mcp_server.openapi_mock import DEMO
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node

TOOL = "demo_quote"


class WorkbenchPluginLifecycleTests(unittest.TestCase):
    setUp = helpers.VariableWorkflowTests.setUp
    tearDown = helpers.VariableWorkflowTests.tearDown
    access = helpers.VariableWorkflowTests.access
    save = helpers.VariableWorkflowTests.save
    submit = helpers.VariableWorkflowTests.submit
    terminal = helpers.VariableWorkflowTests.terminal
    run_flow = helpers.VariableWorkflowTests.run_flow
    result = helpers.VariableWorkflowTests.result

    def main_tools(self, bindings):
        settings = self.client.get("/api/settings").raise_for_status().json()
        settings["agents"]["main"]["tools"] = bindings
        self.client.put("/api/settings", json=settings).raise_for_status()

    def import_quote(self, path, *, created, changed=False):
        preview = self.client.post(sample.API, json={"path": str(path)}).raise_for_status().json()
        operation, = preview["operations"]
        self.assertEqual(operation["name"], TOOL)
        self.assertEqual(operation["input_types"]["days"], "integer")
        paths = [row["path"] for row in operation["output_paths"]]
        self.assertIn("data.close", paths)
        self.assertEqual("data.sample" in paths, changed)
        request = {"path": str(path), "sha256": preview["sha256"]}
        imported = self.client.post(sample.API, json=request).raise_for_status().json()
        self.assertEqual(imported["created"], created)
        profile = imported["profile"]
        self.assertEqual(profile["allowed_tools"], [])
        return "/api/mcp/" + profile["id"], request

    def allow(self, root, *, prior_token=None):
        found = self.client.post(root + "/test", json={}).raise_for_status().json()
        self.assertEqual([tool["name"] for tool in found["tools"]], [TOOL])
        profile = self.client.get(root).raise_for_status().json()
        self.client.put(root, json={**profile, "allowed_tools": [TOOL], "effects": {TOOL: "read"}}).raise_for_status()
        self.assert_denied(root)
        if prior_token:
            stale = self.client.post(root + "/tool-review", json={"tools": [TOOL], "discovery_token": prior_token})
            self.assertEqual(stale.json()["error"]["code"], "CONFIG_CONFLICT")
        token = found["discovery_token"]
        self.client.post(root + "/tool-review", json={"tools": [TOOL], "discovery_token": token}).raise_for_status()
        binding = profile["id"] + ":" + TOOL
        self.main_tools([binding])
        return binding, token

    def assert_denied(self, root):
        blocked = self.client.post(root + "/call", json={"tool": TOOL, "arguments": sample.QUOTE})
        self.assertEqual(blocked.json()["error"]["code"], "PERMISSION_DENIED")

    def revoke(self, root):
        self.main_tools([])
        profile = self.client.get(root).raise_for_status().json()
        self.client.put(root, json={**profile, "allowed_tools": [], "effects": {}}).raise_for_status()
        self.assert_denied(root)

    def quote(self, binding, expected, *, previous=None):
        graph = {"version": 2, "nodes": [
            node("start", "input", fields=[]),
            node("quote", "tool", binding=binding, arguments={"symbol": {"source": "start.message"},
                 "days": {"value": 3}, "X-Region": {"value": "demo"}}),
            node("end", "output", format="json", source="quote.value"),
        ], "edges": [edge("start", "quote"), edge("quote", "end")]}
        if previous is None:
            flow = self.save("开发者演练 · 合成行情", graph)
        else:
            flow = self.client.put(f"{BASE}/{previous['id']}", headers=MODE, json={
                "name": previous["name"], "graph": graph, "base_revision": previous["revision"],
            }).raise_for_status().json()
            self.assertEqual(flow["id"], previous["id"])
            self.assertNotEqual(flow["revision"], previous["revision"])
        task = self.run_flow(flow, "DEMO.SZ")
        output = self.result(task)
        self.assertTrue(output["synthetic"])
        self.assertEqual(output["data"], expected)
        self.assertEqual(output["request"]["path"], "/quotes/DEMO.SZ?days=3")
        return flow, task["id"], output

    def test_versioned_openapi_install_review_change_rollback_revoke_and_replay(self):
        self.access()
        path = self.f.root / "合成行情.yaml"
        original = DEMO.read_bytes()
        path.write_bytes(original)
        v1, pinned = self.import_quote(path, created=True)
        first_binding, first_token = self.allow(v1)
        first_data = {"symbol": "DEMO.SZ", "close": 12.5}
        first = self.quote(first_binding, first_data)
        self.revoke(v1)

        update = yaml.safe_load(original)
        endpoint = update["paths"]["/quotes/{symbol}"]["get"]
        endpoint["parameters"][0]["schema"]["maximum"] = 4
        payload = endpoint["responses"]["200"]["content"]["application/json"]
        payload["schema"]["properties"]["sample"] = {"type": "string"}
        payload["example"].update(close=13.75, sample="v2")
        path.write_text(yaml.safe_dump(update, allow_unicode=True), encoding="utf-8")
        stale = self.client.post(sample.API, json=pinned)
        self.assertEqual(stale.json()["error"]["code"], "CONFIG_CONFLICT")
        v2, changed = self.import_quote(path, created=True, changed=True)
        self.assertNotEqual(v1, v2)
        self.assertNotEqual(pinned["sha256"], changed["sha256"])
        second_binding, second_token = self.allow(v2, prior_token=first_token)
        invalid = self.client.post(v2 + "/call", json={"tool": TOOL, "arguments": {**sample.QUOTE, "days": 5}})
        self.assertEqual(invalid.json()["error"]["code"], "INVALID_TOOL_DATA")
        second = self.quote(second_binding, payload["example"], previous=first[0])
        self.revoke(v2)

        path.write_bytes(original)
        restored, copied = self.import_quote(path, created=False)
        self.assertEqual((restored, copied), (v1, pinned))
        self.assert_denied(restored)
        restored_binding, _ = self.allow(restored, prior_token=second_token)
        self.assertEqual(restored_binding, first_binding)
        third = self.quote(restored_binding, first_data, previous=second[0])
        self.revoke(restored)
        self.assert_denied(v2)

        replay = []
        for flow, tid, output in (first, second, third):
            history = f"{BASE}/{flow['id']}/runs/{tid}"
            task = self.client.get(history, headers=MODE).raise_for_status().json()["task"]
            self.assertEqual(task["metadata"]["workflow"]["flow"]["revision"], flow["revision"])
            saved = self.result(task)
            self.assertEqual(saved, output)
            replay.append({"synthetic": saved["synthetic"], "data": saved["data"]})
        timeline = f"/api/memory/tools/{first_binding}/history"
        entries = self.client.get(timeline, headers=MODE).raise_for_status().json()["items"]
        self.assertEqual([item["task"] for item in entries], [third[1], first[1]])
        self.assertEqual(self.client.get(timeline).json()["items"], [])
        self.access()
        self.assertEqual(self.client.get(timeline, headers=MODE).json()["items"], [])
        other_user = self.client.get(history, headers=MODE)
        self.assertEqual(other_user.status_code, 404)
        if __name__ == "__main__":
            print(json.dumps({"tool": TOOL, "history_after_revocation": replay, "first_binding_calls": len(entries),
                              "other_user_status": other_user.status_code}, indent=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
