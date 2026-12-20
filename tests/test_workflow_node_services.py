"""Saved local workflows around documents, HTTP and a human-gated fallback tool."""
import json
import os
import unittest
import uuid
from unittest.mock import patch

import httpx

import test_workflow_tool_recovery as recovery
from mock_tool_review import review_context
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_http
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import edge, node


def extraction(source):
    return node("extract", "extract", source=source, fields=[field("change", "number"), field("verified", "boolean")])


class NodeServiceTests(unittest.TestCase):
    setUp = recovery.ToolRecoveryTests.setUp
    tearDown = recovery.ToolRecoveryTests.tearDown
    access = recovery.ToolRecoveryTests.access
    save = recovery.ToolRecoveryTests.save
    submit = recovery.ToolRecoveryTests.submit
    terminal = recovery.ToolRecoveryTests.terminal
    result = recovery.ToolRecoveryTests.result
    run_flow = recovery.ToolRecoveryTests.run_flow
    events = recovery.ToolRecoveryTests.events
    prepare = recovery.ToolRecoveryTests.prepare
    waiting = recovery.ToolRecoveryTests.waiting

    def reopen(self, name, graph):
        saved = self.save(name, graph)
        catalog = self.client.get(BASE, headers=MODE).raise_for_status().json()["items"]
        flow = next(item for item in catalog if item["id"] == saved["id"])
        self.assertTrue(flow["runnable"], flow.get("issues") or flow.get("reason"))
        self.assertEqual((flow["revision"], flow["graph"]), (saved["revision"], saved["graph"]))
        return flow

    def run_payload(self, flow, **parameters):
        return {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": parameters}

    def blocked(self, flow, **parameters):
        denied = self.client.post(f"{BASE}/{flow['id']}/runs", headers=MODE, json=self.run_payload(flow, **parameters))
        self.assertEqual(denied.status_code, 403, denied.text)
        return denied.json()["error"]

    def replay(self, flow, task):
        base = f"{BASE}/{flow['id']}"
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            receipt = self.client.get(f"{base}/runs/{task['id']}", headers=MODE).raise_for_status().json()
            frozen = receipt["task"]
            self.assertEqual(self.result(frozen), self.result(task))
            self.assertEqual(frozen["metadata"]["workflow"]["flow"]["revision"], flow["revision"])
            self.assertEqual(frozen["metadata"]["workflow"]["graph"], task["metadata"]["workflow"]["graph"])
            revision = f"{base}/revisions/{flow['revision']}/runs/{task['id']}"
            trace = self.client.get(revision, headers=MODE).raise_for_status().json()["trace"]
        return {row["id"]: row for row in trace}

    def test_document_to_extract_to_code_replays_and_refuses_retired_source(self):
        owner = self.server.engine.memory.owner(self.access())
        knowledge = self.server.engine.knowledge
        graph = chain(node("start", "input", fields=[field("report", "file")]),
                      node("read", "document", source="start.report"),
                      extraction("read.text"),
                      node("convert", "code", source="extract.change", expression="value * 100", value_type="number"),
                      node("out", "output", format="json", fields=[
                          {**field("basis_points", "number"), "source": "convert.value"},
                          {**field("verified", "boolean"), "source": "extract.verified"}]))
        flow = self.reopen("变动百分比换算为基点", graph)
        contents = b'{"change":-1.25,"verified":false}'
        document = knowledge.upload(owner, "sample.txt", contents, None)
        self.assertEqual(knowledge.process_one()["status"], "ready")
        task = self.run_flow(flow, "", report=document["id"])
        self.assertEqual(self.result(task), {"basis_points": -125, "verified": False})
        self.assertIs(self.result(task)["verified"], False)
        events = self.events(task)
        self.assertEqual(next(item for item in events if item["kind"] == "workflow_document")["files"],
                         [{"name": "sample.txt", "bytes": len(contents)}])
        self.assertEqual(next(item for item in events if item["kind"] == "extraction")["extracted"], ["change", "verified"])
        self.assertFalse(any(item["kind"] in ("model", "tool", "mail") for item in events))
        invalid = knowledge.upload(owner, "mismatch.txt", b'{"change":false,"verified":true}', None)
        self.assertEqual(knowledge.process_one()["status"], "ready")
        failed = self.run_flow(flow, "", report=invalid["id"])
        self.assertEqual(failed["metadata"]["error"]["code"], "WORKFLOW_VALUE")
        errors = self.events(failed)
        self.assertEqual(next(item for item in errors if item["kind"] == "extraction")["invalid"], ["change"])
        self.assertFalse(any(item.get("step") in ("convert", "out") for item in errors))
        self.assertFalse(failed["artifacts"])
        knowledge.retire(owner, document["id"])
        self.assertEqual(self.blocked(flow, report=document["id"])["code"], "FORBIDDEN")
        with patch.object(knowledge, "document", side_effect=AssertionError):
            trace = self.replay(flow, task)
        self.assertEqual(trace["extract"]["parents"], ["read"])
        self.assertEqual(trace["convert"]["parents"], ["extract"])
        self.assertEqual(trace["out"]["parents"], ["convert"])

    def test_controlled_http_to_extract_to_template_replays_and_refuses_revoked_target(self):
        self.access()
        graph = chain(
            node("start", "input", fields=[field("params", "object")]),
            node("request", "http", target="prices", source="start.params", timeout=3),
            # An application/json response yields an object. The extractor accepts JSON text.
            node("encode", "template", mode="jinja2", template="{{ payload|workflow_json }}",
                 bindings=[{"name": "payload", "source": "request.body"}]),
            extraction("encode.output"),
            node("caption", "template", mode="jinja2",
                 bindings=[{"name": "pct", "source": "extract.change"}, {"name": "checked", "source": "extract.verified"}],
                 template="{{ pct }}% · {% if checked %}已核实{% else %}未核实{% endif %}"),
            node("out", "output", source="caption.output", format="text"),
        )
        token_env = "STOCK_PREDICT_MAILER_WORKFLOW_HTTP_TOKEN_SAMPLE"
        targets = {"prices": {"method": "GET", "url": "https://quotes.fixture.invalid/change?market=CN", "token_env": token_env}}
        secret = "synthetic-price-credential"
        seen = []

        def reply(request):
            seen.append(request)
            sample = request.url.params["sample"]
            if sample == "empty":
                return httpx.Response(204)
            if sample == "missing":
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"change": 0, "verified": False}, headers={"set-cookie": "fixture-cookie"})

        client = httpx.AsyncClient
        with (patch.dict(os.environ, {workflow_http.TARGETS_ENV: json.dumps(targets), token_env: secret}),
              patch.object(httpx, "AsyncClient", side_effect=lambda **kw: client(**kw, transport=httpx.MockTransport(reply)))):
            flow = self.reopen("受控行情提取并标注核实状态", graph)
            params = {"sample": "zero", "market": "override"}
            task = self.run_flow(flow, "", params=params)
            self.assertEqual(self.result(task), "0% · 未核实")
            self.assertEqual((seen[0].method, seen[0].url.host, seen[0].url.path), ("GET", "quotes.fixture.invalid", "/change"))
            self.assertEqual(dict(seen[0].url.params), {"sample": "zero", "market": "CN"})
            self.assertEqual(seen[0].headers["authorization"], f"Bearer {secret}")
            events = self.events(task)
            self.assertEqual([row["status"] for row in events if row["kind"] == "tool"], ["running", "completed"])
            self.assertEqual(next(row for row in events if row["kind"] == "extraction")["extracted"], ["change", "verified"])
            for marker in (secret, "fixture-cookie", "quotes.fixture.invalid"):
                self.assertNotIn(marker, json.dumps([task, events]))
            for sample in ("empty", "missing"):
                with self.subTest(sample=sample):
                    failed = self.run_flow(flow, "", params={"sample": sample})
                    self.assertEqual(failed["metadata"]["error"]["code"], "WORKFLOW_VALUE")
                    errors = self.events(failed)
                    self.assertEqual([row["step"] for row in errors if row["kind"] == "node_result" and row["status"] == "failed"], ["extract"])
                    self.assertFalse(any(row.get("step") in ("caption", "out") for row in errors))
                    self.assertFalse(failed["artifacts"])
                    if sample == "missing":
                        self.assertEqual(next(row for row in errors if row["kind"] == "extraction")["missing"], ["change", "verified"])
            self.assertEqual(len(seen), 3)
            os.environ[workflow_http.TARGETS_ENV] = "{}"
            self.assertEqual(self.blocked(flow, params=params)["code"], "PERMISSION_DENIED")
            trace = self.replay(flow, task)
            self.assertEqual(trace["request"]["calls"], 1)
            self.assertEqual(trace["extract"]["parents"], ["encode"])
            self.assertEqual(trace["out"]["parents"], ["caption"])
            self.assertEqual(len(seen), 3)

    def test_failed_tool_rechecks_backup_on_approval_and_replays_without_new_calls(self):
        self.prepare()
        backup = self.f.mcp()
        review_context(self.store, backup)
        binding = backup["id"] + ":get_context"

        def permit_backup(enabled):
            settings = self.store.settings()
            settings["agents"]["main"]["tools"] = [self.binding, binding] if enabled else [self.binding]
            self.store.save_settings(settings)

        permit_backup(True)
        self.cfg["recovery"] = {"error": True, "retries": 1, "interval_ms": 0, "timeout": 4}
        self.graph["nodes"].extend([
            node("review", "human", prompt="主来源失败，请补充后备来源说明", fields=[field("note", "text")], wait_seconds=120),
            node("backup", "tool", binding=binding, bindings=[{"name": "subject", "source": "start.ticker"}]),
            node("done", "output", format="json", fields=[
                {**field("evidence", "object"), "source": "backup.value"},
                {**field("note", "text"), "source": "review.note"},
                {**field("failure", "object"), "source": "fetch.error"}]),
        ])
        self.graph["edges"].extend([edge("fetch", "review", "error"), edge("review", "backup"), edge("backup", "done")])
        flow = self.reopen("主来源失败后复核并切换", self.graph)
        ticker = "SAMPLE.SZ"

        async def synthetic_call(service, name, arguments, *, role_tools, before_call, check_contract):
            before_call()
            self.assertEqual(role_tools, [service + ":get_context"])
            self.assertEqual((name, arguments), ("get_context", {"subject": ticker}))
            if service == self.service["id"]:
                raise ServiceError("CALL_TIMEOUT", "private-transport-detail")
            self.assertEqual(service, backup["id"])
            return {"subject": ticker, "facts": [0]}

        with patch.object(self.server.engine.mcp, "call", side_effect=synthetic_call) as calls:
            tid = self.submit(flow, self.run_payload(flow, ticker=ticker))
            request = self.waiting(tid, "review")
            self.assertEqual(calls.await_count, 2)
            path = f"/api/tasks/{tid}/continue"
            answer = {"node": "review", "request_id": request["request_id"], "values": {"note": "核对合成报价"}}
            permit_backup(False)
            denied = self.client.post(path, headers=MODE, json=answer)
            self.assertEqual(denied.status_code, 403, denied.text)
            self.assertEqual(denied.json()["error"]["code"], "PERMISSION_DENIED")
            self.assertIn("backup", denied.text)
            pending = self.server.engine.pauses.get(tid)
            self.assertEqual(pending.request_id, request["request_id"])
            self.assertIsNone(pending.response)
            self.assertEqual(calls.await_count, 2)
            permit_backup(True)
            stale = self.client.post(path, headers=MODE, json={**answer, "request_id": uuid.uuid4().hex})
            self.assertEqual(stale.json()["error"]["code"], "WORKFLOW_CONFLICT")
            self.assertIsNone(self.server.engine.pauses.get(tid).response)
            self.assertEqual(calls.await_count, 2)
            accepted = self.client.post(path, headers=MODE, json=answer)
            self.assertEqual(accepted.status_code, 202, accepted.text)
            task = self.terminal(tid)
            self.assertEqual(self.result(task), {"evidence": {"subject": ticker, "facts": [0]}, "note": "核对合成报价",
                                                 "failure": {"code": "CALL_TIMEOUT", "attempts": 2}})
            duplicate = self.client.post(path, headers=MODE, json=answer)
            self.assertEqual(duplicate.json()["error"]["code"], "WORKFLOW_CONFLICT")
            events = self.events(task)
            self.assertEqual([row["selected"] for row in events if row["kind"] == "workflow_tool_recovery"], ["retry", "error"])
            self.assertEqual([row["step"] for row in events if row["kind"] == "tool" and row["status"] == "running"],
                             ["fetch", "fetch", "backup"])
            self.assertNotIn("private-transport-detail", json.dumps(events))
            self.assertEqual([call.args[0] for call in calls.await_args_list], [self.service["id"]] * 2 + [backup["id"]])
            permit_backup(False)
            self.assertEqual(self.blocked(flow, ticker=ticker)["code"], "PERMISSION_DENIED")
            trace = self.replay(flow, task)
            self.assertEqual((trace["fetch"]["state"], trace["fetch"]["calls"], trace["fetch"]["retries"]), ("degraded", 2, 1))
            self.assertEqual((trace["backup"]["parents"], trace["backup"]["calls"]), (["review"], 1))
            self.assertEqual(trace["out"]["state"], "skipped")
            self.assertEqual(trace["done"]["parents"], ["backup"])
            self.assertEqual(calls.await_count, 3)
