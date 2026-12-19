"""Only local, deterministic MCP sessions. Never release an obsolete read result."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import test_plugin_lifecycle as lifecycle
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools


class ToolAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        lifecycle.LifecycleTests.setUp(self)
        self.client.read_resource = AsyncMock()
        self.reply = SimpleNamespace(isError=False, structuredContent={"result": "private-fixture"})
        self.client.call_tool.return_value = self.reply
        self.layer.pages = AsyncMock(return_value=[self.tool])

    def review(self):
        token = analysis_tools.record_discovery(self.store, self.profile, {"tools": [self.tool]})
        request = {"tools": ["lookup"], "discovery_token": token}
        analysis_tools.review(self.store, self.sid, request)
        return request

    def authorize_resource(self):
        self.uri = "stock://demo/synthetic"
        self.profile = self.store.put("mcp", {**self.profile, "allowed_resources": [self.uri]}, self.sid)
        self.resource = Mock()
        self.resource.model_dump.return_value = {"contents": [{"uri": self.uri, "text": "private-fixture"}]}
        self.client.read_resource.return_value = self.resource

    async def denied(self, request, code="PERMISSION_DENIED"):
        with self.assertRaises(ServiceError) as caught:
            await request
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn("private-fixture", json.dumps(caught.exception.as_dict()))

    async def test_revoke_after_tool_dispatch_cannot_return_unreviewed_data(self):
        async def revoke(*args):
            self.store.put("mcp", {**self.profile, "allowed_tools": []}, self.sid)
            return self.reply

        self.client.call_tool.side_effect = revoke
        await self.denied(self.layer.call(self.sid, "lookup", {}))
        self.client.call_tool.assert_awaited_once()

    async def test_changed_credentials_in_flight_discard_the_original_read(self):
        async def change(*args):
            self.store.put("mcp", {**self.profile, "auth_token": "fixture-replacement"}, self.sid)
            return self.reply

        self.client.call_tool.side_effect = change
        await self.denied(self.layer.call(self.sid, "lookup", {}))
        self.client.call_tool.assert_awaited_once()

    async def test_revocation_at_local_dispatch_stops_the_outgoing_read(self):
        self.review()

        def revoke():
            self.store.put("mcp", {**self.profile, "enabled": False}, self.sid)

        await self.denied(self.layer.call(self.sid, "lookup", {}, before_call=revoke))
        self.client.call_tool.assert_not_called()

    async def test_replacement_review_at_local_dispatch_prevents_using_the_prior_contract(self):
        self.review()

        def change():
            self.tool = {**self.tool, "title": "新版行情"}
            self.review()

        await self.denied(self.layer.call(self.sid, "lookup", {}, before_call=change), "TOOL_CONTRACT_CHANGED")
        self.client.call_tool.assert_not_called()
        self.layer.pages.return_value = [self.tool]
        self.assertEqual(await self.layer.call(self.sid, "lookup", {}), self.reply.structuredContent)

    async def test_direct_read_drift_invalidates_review_until_fresh_discovery(self):
        request = self.review()
        self.layer.pages.return_value = [{**self.tool, "description": "用途变化"}]
        await self.denied(self.layer.call(self.sid, "lookup", {}), "TOOL_CONTRACT_CHANGED")
        self.client.call_tool.assert_not_called()
        with self.assertRaises(ServiceError) as caught:
            analysis_tools.review(self.store, self.sid, request)
        self.assertEqual(caught.exception.code, "CONFIG_CONFLICT")
        self.layer.pages.return_value = [self.tool]
        await self.denied(self.layer.call(self.sid, "lookup", {}))
        self.review()
        self.assertEqual(await self.layer.call(self.sid, "lookup", {}), self.reply.structuredContent)
        self.client.call_tool.assert_awaited_once()

    async def test_missing_live_tool_invalidates_discovery_and_prior_token(self):
        request = self.review()
        self.layer.pages.return_value = []
        await self.denied(self.layer.call(self.sid, "lookup", {}), "TOOL_NOT_FOUND")
        with self.assertRaises(ServiceError) as caught:
            analysis_tools.review(self.store, self.sid, request)
        self.assertEqual(caught.exception.code, "CONFIG_CONFLICT")
        self.client.call_tool.assert_not_called()

    async def test_rediscovery_during_call_requires_recheck_without_erasing_the_new_review(self):
        self.review()

        async def change(*args):
            self.tool = {**self.tool, "title": "新版行情"}
            self.review()
            return self.reply

        self.client.call_tool.side_effect = change
        await self.denied(self.layer.call(self.sid, "lookup", {}), "TOOL_CONTRACT_CHANGED")
        self.layer.pages.return_value = [self.tool]
        self.client.call_tool.side_effect = None
        self.assertEqual(await self.layer.call(self.sid, "lookup", {}), self.reply.structuredContent)

    async def test_revoked_resource_after_dispatch_is_not_returned(self):
        self.authorize_resource()

        async def revoke(uri):
            self.store.put("mcp", {**self.profile, "allowed_resources": []}, self.sid)
            return self.resource

        self.client.read_resource.side_effect = revoke
        await self.denied(self.layer.read(self.sid, self.uri))
        self.client.read_resource.assert_awaited_once()

    async def test_resource_response_must_not_include_unapproved_uris(self):
        self.authorize_resource()
        valid = await self.layer.read(self.sid, self.uri)
        self.assertEqual(valid["contents"][0]["uri"], self.uri)
        for changed in ({"uri": "stock://demo/other", "text": "private-fixture"}, {"text": "private-fixture"}):
            with self.subTest(fields=list(changed)):
                self.resource.model_dump.return_value = {"contents": [*valid["contents"], changed]}
                await self.denied(self.layer.read(self.sid, self.uri))

    async def test_old_allowlisted_service_without_discovery_still_validates_each_live_schema(self):
        self.layer.pages.return_value = [{**self.tool, "inputSchema": {"type": "object", "required": ["subject"]}}]
        await self.denied(self.layer.call(self.sid, "lookup", {}), "INVALID_TOOL_DATA")
        result = await self.layer.call(self.sid, "lookup", {"subject": "示例"})
        self.assertEqual(result, self.reply.structuredContent)
        self.client.call_tool.assert_awaited_once()
