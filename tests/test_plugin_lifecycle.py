"""工具声明、发现和调用边界，所有连接均为受控桩。"""
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools
from stock_predict_mailer.control.mcp_layer import MCPLayer, public_schema, validate_data
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.plugins.contract import declare
from stock_predict_mailer.plugins.doctor import check
from stock_predict_mailer.plugins.errors import PluginIncompatible


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name))
        self.profile = self.store.put("mcp", {"name": "本地测试", "allowed_tools": ["lookup"], "effects": {"lookup": "read"}})
        self.sid = self.profile["id"]
        self.tool = {"name": "lookup", "inputSchema": {"type": "object"}}
        self.layer = MCPLayer(self.store)
        self.client = SimpleNamespace(list_tools=AsyncMock(), call_tool=AsyncMock())

        @asynccontextmanager
        async def session(*args):
            yield self.client, None, self.profile

        self.layer.session = session

    def test_manifest_boundaries_and_purpose(self):
        base = dict(id="sample", kind="market_source", label="测试", capabilities=("quotes",))
        for invalid in ({"id": "sample\n"}, {"requires": (123,)}, {"capabilities": ([],)}, {"extra": []}):
            with self.assertRaises(PluginIncompatible):
                declare(**{**base, **invalid})
        plugins = {row["id"]: row for row in check()["plugins"]}
        self.assertEqual(plugins["report_text"]["workflow_nodes"], [])
        self.assertEqual(plugins["report_html"]["workflow_nodes"], ["report"])
        self.assertEqual(plugins["chart_line"]["workflow_nodes"], ["chart"])

    def test_schema_cache_respects_changes_and_public_projection(self):
        schema = {"type": "object", "properties": {"token": {"type": "string", "default": "hidden"},
                  "chart": {"type": "boolean", "default": False, "examples": ["hidden"]}}}
        self.assertNotIn("hidden", json.dumps(public_schema(schema)))
        self.assertIs(public_schema(schema)["properties"]["chart"]["default"], False)
        validate_data(schema, {"chart": False})
        schema["properties"]["chart"]["type"] = "number"
        with self.assertRaises(ServiceError):
            validate_data(schema, {"chart": False})

    async def test_duplicate_contract_never_approved_or_called(self):
        duplicates = [self.tool, {**self.tool, "description": "不同用途"}]
        with self.assertRaisesRegex(ServiceError, "重名"):
            analysis_tools.record_discovery(self.store, self.profile, {"tools": duplicates})
        with patch.object(self.layer, "pages", AsyncMock(return_value=duplicates)), self.assertRaisesRegex(ServiceError, "重名"):
            await self.layer.call(self.sid, "lookup", {})
        self.client.call_tool.assert_not_called()

    async def test_revoke_during_discovery(self):
        async def revoke(*args):
            self.store.put("mcp", {**self.profile, "allowed_tools": []}, self.sid)
            return [self.tool]
        with patch.object(self.layer, "pages", revoke), self.assertRaises(ServiceError) as error:
            await self.layer.call(self.sid, "lookup", {})
        self.assertEqual(error.exception.code, "PERMISSION_DENIED")
        self.client.call_tool.assert_not_called()

    def test_review_install_and_revoke_are_distinct(self):
        binding = self.sid + ":lookup"
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [binding]
        self.store.save_settings(settings)
        token = analysis_tools.record_discovery(self.store, self.profile, {"tools": [self.tool]})

        def lookup(owner):
            return next(x for x in analysis_tools.catalog(self.store, owner)["tools"] if x["id"] == binding)

        self.assertFalse(lookup("alice")["workflow_available"])
        analysis_tools.review(self.store, self.sid, {"tools": ["lookup"], "discovery_token": token})
        self.assertTrue(lookup("alice")["workflow_available"])
        analysis_tools.install(self.store, "alice", binding, True)
        self.assertTrue(lookup("alice")["available"])
        self.assertFalse(lookup("bob")["installed"])
        self.store.put("mcp", {**self.profile, "enabled": False}, self.sid)
        self.assertFalse(lookup("alice")["workflow_available"])
        self.assertFalse(lookup("alice")["available"])
