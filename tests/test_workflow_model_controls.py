"""Workflow parameter rules, transmitted payloads and receipts. Never call a provider."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import httpx

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import model_catalog, models, workflow_llm
from stock_predict_mailer.control.store import Store


class ModelControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.profile = self.store.put("models", {
            "name": "test", "provider": "openai_compatible", "model": "deepseek-flash",
            "base_url": "https://api.deepseek.com/v1", "api_key": "offline-fixture",
            "input_usd_per_million": 0, "output_usd_per_million": 0, "retries": 0,
            "supported_parameters": ["max_tokens", "response_format"],
            "parameters": {"max_tokens": 512}, "reasoning_effort_map": {"high": "medium"},
        })
        self.settings = dict(self.store.settings(), reasoning_effort="high")
        self.adapter = models.ModelAdapter(self.store)
        self.events = []
        self.budget = models.Budget(self.settings["limits"])
        self.budget.progress = Mock(emit=lambda kind, **data: self.events.append(dict(kind=kind, **data)))
        self.reply = {"choices": [{"message": {"content": '{"text":"ok"}'}, "finish_reason": "stop"}]}
        self.http = AsyncMock(return_value=self.reply)
        self.enterContext(patch.object(models, "request_json", self.http))

    def generate(self, params, output="text", **kw):
        return asyncio.run(self.adapter.workflow_generate(
            self.profile["id"], "fixture", output, self.settings, self.budget, "agent",
            overrides=params, rich=True, **kw,
        ))

    def check(self, params, **config):
        workflow_llm.validate_profile({"parameters": params, **config}, self.profile, self.settings, "node", None)

    def test_legacy_profile_directory_and_execution_do_not_rewrite_settings(self):
        raw = {k: v for k, v in self.profile.items() if k not in ("config_revision", "workflow_capabilities")}
        with self.store.db() as con:
            con.execute("UPDATE profiles SET body=? WHERE id=?", (json.dumps(raw), raw["id"]))
        entry, = asyncio.run(model_catalog.analysis_entries(self.store))
        self.assertEqual(entry["capabilities"], [])
        self.assertEqual(self.adapter.profile(raw["id"], self.settings)["workflow_capabilities"], [])
        rules = entry["workflow_rules"]
        self.assertEqual(rules["adapter"], "deepseek-flash")
        self.assertIn("enable_read_url", rules["parameters"])
        self.assertNotIn("presence_penalty", rules["parameters"])
        params = {"temperature": 0, "enable_thinking": False, "max_tokens": 200, "stop": ["END", "终止"]}
        self.check(params)
        self.generate(params)
        payload = self.http.await_args.args[1]
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertNotIn("enable_thinking", payload)
        self.assertNotIn("reasoning_effort", payload)
        for name in ("temperature", "max_tokens", "stop"):
            self.assertEqual(payload[name], params[name])
        self.assertEqual(self.store.get("models", raw["id"]), raw)

    def test_native_server_tools_title_and_safety_with_react_json(self):
        params = dict(enable_thinking=False, enable_search=True,
                      enable_read_url=True, safety_check="high", enable_title=True)
        self.check(params)
        self.reply["choices"][0]["message"].update(title="简短题目", server_tool_calls=[{"signature": "do-not-store"}])
        self.reply["usage"] = {"server_tool_use": {"tool_search": 2, "tool_fetch": 1, "secret": "do-not-store"}}
        self.generate(params, "json")
        payload = self.http.await_args.args[1]
        self.assertEqual(payload["tools"], [{"type": "deepseek_web_search"}, {"type": "deepseek_read_url"}])
        self.assertEqual(payload["title"], {"enabled": True})
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["safety_check"], {"level": "high"})
        self.assertNotIn("reasoning_effort", payload)
        self.assertFalse({"enable_thinking", "enable_search", "enable_read_url", "enable_title", "response_format"} & payload.keys())
        self.assertIn("JSON", payload["messages"][0]["content"])
        self.assertEqual(self.events[0]["response_mode"], "prompt_json")
        self.assertEqual(self.events[-1]["generated_title"], "简短题目")
        self.assertEqual(self.events[-1]["server_tool_use"], {"tool_search": 2, "tool_fetch": 1})
        self.assertNotIn("do-not-store", str(self.events))

    def test_explicit_off_and_separate_function_tools(self):
        local_tool = {"type": "function", "function": {"name": "lookup"}}
        self.generate(dict(enable_thinking=True, reasoning_effort="low", top_p=0.97, enable_search=False, enable_read_url=False,
                           enable_title=False, safety_check="low"), tool_definitions=[local_tool])
        sent = self.http.await_args.args[1]
        self.assertEqual(sent["tools"], [local_tool])
        self.assertEqual(sent["thinking"], {"type": "enabled"})
        self.assertEqual(sent["reasoning_effort"], "low")
        self.assertEqual(sent["top_p"], 0.97)
        self.assertEqual(sent["title"], {"enabled": False})
        self.assertEqual(sent["safety_check"], {"level": "low"})
        self.generate(dict(enable_read_url=True), tool_definitions=[local_tool])
        self.assertEqual(self.http.await_args.args[1]["tools"], [local_tool, {"type": "deepseek_read_url"}])
        self.generate({}, "json")
        sent = self.http.await_args.args[1]
        self.assertNotIn("tools", sent)
        self.assertNotIn("title", sent)
        self.assertEqual(sent["response_format"], {"type": "json_object"})

    def test_conflicts_and_deprecated_parameters_are_not_silently_ignored(self):
        for params in (dict(enable_thinking=True, temperature=0.6), dict(top_p=0.92),
                       dict(enable_thinking=False, top_p=0.99), dict(enable_thinking=False, reasoning_effort="max"),
                       dict(enable_search=True, stop=["END"]), dict(safety_check="high", top_p=1),
                       dict(enable_title=True, stop=["END"]), dict(presence_penalty=0), dict(frequency_penalty=1),
                       dict(enable_search=True, enable_read_url=True, enable_thinking=True)):
            with self.subTest(params=params):
                with self.assertRaises(ServiceError) as caught:
                    self.check(params)
                self.assertEqual(caught.exception.code, "PARAMETER_UNSUPPORTED")
                with self.assertRaises(ServiceError):
                    self.generate(params)
        self.http.assert_not_called()
        self.assertEqual(self.budget.calls, 0)

    def test_endpoint_and_model_identity_not_display_name(self):
        for change in ({"base_url": "https://api.deepseek.com.example.org/v1"},
                       {"base_url": "https://api.deepseek.com/other"},
                       {"model": "unlisted"}, {"provider": "mock"}):
            with self.subTest(change=change), self.assertRaises(ServiceError):
                workflow_llm.validate_profile({"parameters": {"enable_read_url": True}}, {**self.profile, **change},
                                              self.settings, "node", None)
        for key, value in (("enable_read_url", 1), ("enable_title", "false"), ("safety_check", "off"),
                           ("safety_check", {"level": "low"}), ("enable_search", "yes")):
            self.assertFalse(models.valid_workflow_parameter(key, value))

    def test_declared_proxy_parameters_keep_wire_names_and_explicit_falsy_values(self):
        params = {"max_completion_tokens": 200, "temperature": 0, "top_p": 0.7, "frequency_penalty": -0.25,
                  "presence_penalty": 0.3, "enable_thinking": False, "enable_search": False, "stop": ["END"]}
        profile = {**self.profile, "base_url": "https://gateway.example.com/v1",
                   "supported_parameters": [*params, "response_format"], "reasoning_effort_map": {},
                   "parameters": {"max_completion_tokens": 768, "enable_search": True}}
        with patch.object(self.adapter, "profile", return_value=profile):
            self.generate(params, "json")
            sent = self.http.await_args.args[1]
            self.assertEqual({k: sent[k] for k in params}, params)
            self.assertEqual(sent["response_format"], {"type": "json_object"})
            self.assertFalse({"max_tokens", "tools", "thinking", "title", "safety_check"} & sent.keys())
            self.generate({})
            self.assertNotIn("enable_search", self.http.await_args.args[1])

    def test_content_filter_is_terminal_and_suppresses_metadata(self):
        self.reply["choices"][0].update(finish_reason="content_filter", message={"content": "blocked", "title": "blocked"})
        with self.assertRaises(ServiceError) as caught:
            self.generate(dict(safety_check="high", enable_title=True))
        self.assertEqual(caught.exception.code, "CONTENT_FILTERED")
        self.assertIn("CONTENT_FILTERED", workflow_llm.TERMINAL)
        self.assertNotIn("blocked", str(self.events))
        self.assertEqual(self.http.await_count, 1)

    def stream_from(self, *events, done=True):
        wire = "".join("data: " + json.dumps(item) + "\n\n" for item in events)
        if done:
            wire += "data: [DONE]\n\n"
        def reply(request):
            self.assertEqual(request.url.host, "api.deepseek.com")
            self.assertIs(json.loads(request.content)["stream"], True)
            return httpx.Response(200, content=wire.encode())
        original = httpx.AsyncClient
        self.enterContext(patch.object(models.httpx, "AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(reply), **kw)))

    def test_approved_stream_exposes_text_title_and_known_counts_only(self):
        self.stream_from(
            {"choices": [{"delta": {"content": "approved "}}]},
            {"choices": [{"delta": {"content": "result", "title": "  测试\n  标题  "}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"total_tokens": 8, "server_tool_use": {
                "tool_search": 1, "tool_fetch": -1, "tool_image_search": True, "other": "private"}}},
        )
        preview = Mock()
        response = self.generate(dict(enable_search=True, enable_title=True), stream=True, reply_preview=preview)
        self.assertEqual(response["text"], "approved result")
        self.assertEqual(response["usage"]["total_tokens"], 8)
        self.assertEqual(self.events[-1]["generated_title"], "测试 标题")
        self.assertEqual(self.events[-1]["server_tool_use"], {"tool_search": 1})
        self.assertNotIn("private", str(self.events))
        self.assertEqual([e["delta"] for e in self.events if e["kind"] == "model_delta"], ["approved result"])
        preview.flush.assert_called_once()

    def test_stream_refusal_before_done_never_publishes_or_retries(self):
        self.stream_from(
            {"choices": [{"delta": {"content": "blocked", "title": "blocked"}}]},
            {"choices": [{"delta": {}, "finish_reason": "content_filter"}]}, done=False,
        )
        preview = Mock()
        with self.assertRaises(ServiceError) as caught:
            self.generate(dict(safety_check="high", enable_title=True), stream=True, reply_preview=preview,
                          retry={"count": 2, "interval_ms": 5, "backoff": 1})
        self.assertEqual(caught.exception.code, "CONTENT_FILTERED")
        self.assertEqual(self.budget.calls, 1)
        self.assertNotIn("blocked", str(self.events))
        self.assertFalse(any(event["kind"] == "model_delta" for event in self.events))
        preview.append.assert_not_called()
        preview.flush.assert_not_called()

    def test_forced_extraction_tool_and_pro_sampling_are_distinct(self):
        for params in ({"enable_thinking": True}, {"enable_search": True}, {"top_p": 0.99},
                       {"enable_read_url": True}, {"safety_check": "high"}, {"reasoning_effort": "max"}):
            with self.subTest(params=params), self.assertRaises(ServiceError):
                self.check(params, inference="tools")
        tool = {"type": "function", "function": {"name": "extract_parameters"}}
        self.generate({"temperature": 0.2}, tool_choice="extract_parameters", tool_definitions=[tool])
        payload = self.http.await_args.args[1]
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["tool_choice"], tool)
        self.assertNotIn("reasoning_effort", payload)
        pro = {**self.profile, "model": "deepseek-v4-pro"}
        for params in ({"enable_thinking": False, "top_p": 0}, {"top_p": 1}, {"enable_search": True}):
            with self.subTest(params=params), self.assertRaises(ServiceError):
                models.workflow_model_parameters(pro, self.settings, params)
        values = models.workflow_model_parameters(pro, self.settings, {"reasoning_effort": "none", "top_p": 0.005})
        self.assertIs(values["enable_thinking"], False)
        self.assertEqual(values["top_p"], 0.005)

    def test_inherited_settings_never_enable_server_tools_or_invalid_sampling(self):
        defaults = dict(enable_search=True, enable_title=True, enable_read_url=True, safety_check="high",
                        max_completion_tokens=768, top_p=0.2, presence_penalty=1, seed=1)
        profile = {**self.profile, "parameters": defaults}
        values = models.workflow_model_parameters(profile, self.settings, {})
        self.assertEqual(values, {"max_tokens": 768, "reasoning_effort": "high"})
        self.assertIs(defaults["enable_search"], True)
        proxy = {**profile, "base_url": "https://gateway.example.com/v1", "supported_parameters": ["enable_title"]}
        with self.assertRaises(ServiceError):
            models.workflow_model_parameters(proxy, self.settings, {"enable_title": True})

    def test_rejected_input_is_distinct_from_invalid_parameters_without_echoing_it(self):
        for message, code in (("Content Exists Risk: private", "CONTENT_FILTERED"),
                              ("unsupported parameter: private", "PARAMETER_UNSUPPORTED")):
            with self.subTest(message=message), self.assertRaises(ServiceError) as caught:
                response = httpx.Response(400, json={"error": {"message": message}})
                asyncio.run(models.check_model_status(response, "https://api.deepseek.com/v1/chat/completions", local=False))
            self.assertEqual(caught.exception.code, code)
            self.assertFalse(caught.exception.retryable)
            self.assertNotIn("private", caught.exception.message)

    def test_managed_schema_fallback_stays_in_system_message(self):
        schema = {"type": "object", "properties": {"ticker": {"type": "string"}}}
        self.generate({"enable_read_url": True}, "json", messages=[{"role": "user", "content": "fixture"}], schema=schema)
        payload = self.http.await_args.args[1]
        self.assertNotIn("response_format", payload)
        self.assertIn("ticker", payload["messages"][0]["content"])
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["messages"][-1]["content"], "fixture")
        self.assertEqual(self.events[0]["response_mode"], "prompt_json")
