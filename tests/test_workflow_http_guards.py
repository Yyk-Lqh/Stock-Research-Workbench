"""Exercise HTTP retry authorization and event redaction without a network target."""
import json
import os
import unittest
from unittest.mock import patch

import httpx

import test_workflow_extended_nodes as extended
from stock_predict_mailer.control import workflow_http
from stock_predict_mailer.naming import env_key
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


class HTTPGuardTests(unittest.TestCase):
    setUp = extended.ExtendedWorkflowTests.setUp
    tearDown = extended.ExtendedWorkflowTests.tearDown
    access = extended.ExtendedWorkflowTests.access
    save = extended.ExtendedWorkflowTests.save
    run_flow = extended.ExtendedWorkflowTests.run_flow
    submit = extended.ExtendedWorkflowTests.submit
    terminal = extended.ExtendedWorkflowTests.terminal
    events = extended.ExtendedWorkflowTests.events
    result = extended.ExtendedWorkflowTests.result

    def attempt(self, change, *, reflect=False):
        self.access()
        token_env = env_key("WORKFLOW_HTTP_TOKEN_GUARD")
        initial, rotated = "fixture-credential-initial", "fixture-credential-rotated"
        target = {"url": "https://authorized.fixture.invalid/quote?desk=private-desk", "method": "GET",
                  "token_env": token_env}
        env = workflow_http.TARGETS_ENV
        graph = chain(node("start", "input", fields=[field("params", "object")]),
                      node("quote", "http", target="quotes", source="start.params", timeout=3,
                           retry={"count": 1, "delay_ms": 5},
                           on_error={"mode": "default", "status": 0, "value": "安全降级"}),
                      node("out", "output", source="quote.body", format="json"))
        attempts = []

        def handler(request):
            attempts.append(request.headers["authorization"])
            if len(attempts) == 1:
                if change == "withdraw":
                    os.environ[env] = "{}"
                elif change == "replace":
                    os.environ[env] = json.dumps({"quotes": {**target, "url": "https://replacement.fixture.invalid"}})
                elif change == "disable_retry":
                    os.environ[env] = json.dumps({"quotes": {**target, "retry_safe": False}})
                elif change == "revoke":
                    del os.environ[token_env]
                elif change == "rotate":
                    os.environ[token_env] = rotated
                return httpx.Response(503)
            if reflect:
                return httpx.Response(200, json={"trace": [initial, {"message": f"echo {rotated}"}]},
                                      headers={"etag": rotated})
            return httpx.Response(200, json={"price": 0})

        client = httpx.AsyncClient
        with patch.dict(os.environ, {env: json.dumps({"quotes": target}), token_env: initial}), patch.object(
                httpx, "AsyncClient", side_effect=lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(handler))):
            flow = self.save("HTTP 重试时复核授权", graph)
            task = self.run_flow(flow, "", params={})
        history = self.events(task)
        recorded = json.dumps([task, history])
        for secret in (initial, rotated, token_env, "private-desk", "authorized.fixture.invalid"):
            self.assertNotIn(secret, recorded)
        if change == "rotate":
            self.assertEqual(attempts, [f"Bearer {initial}", f"Bearer {rotated}"])
        else:
            self.assertEqual(attempts, [f"Bearer {initial}"])
            self.assertFalse(any(item["kind"] == "workflow_http_exit" for item in history))
        return task

    def test_target_removal_rejects_retry_even_with_default_output(self):
        self.assertEqual(self.attempt("withdraw")["metadata"]["error"]["code"], "PERMISSION_DENIED")

    def test_target_replacement_rejects_retry(self):
        self.assertEqual(self.attempt("replace")["metadata"]["error"]["code"], "WORKFLOW_PROFILE_CHANGED")

    def test_retry_capability_revocation_rejects_retry(self):
        self.assertEqual(self.attempt("disable_retry")["metadata"]["error"]["code"], "PERMISSION_DENIED")

    def test_credential_removal_rejects_retry(self):
        self.assertEqual(self.attempt("revoke")["metadata"]["error"]["code"], "PERMISSION_DENIED")

    def test_rotation_reads_the_current_credential_for_each_attempt(self):
        self.assertEqual(self.result(self.attempt("rotate")), {"price": 0})

    def test_reflected_credentials_never_reach_history_or_outputs(self):
        task = self.attempt("rotate", reflect=True)
        self.assertEqual(self.result(task), "安全降级")
        self.assertTrue(any(item.get("code") == "WORKFLOW_HTTP_RESPONSE" for item in self.events(task)))
