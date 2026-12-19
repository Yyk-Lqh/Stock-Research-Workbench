"""History and corrections from fixed local industry events. No provider requests."""
import asyncio
import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_server import datamart_core, datamart_servers, quality

HEADER = "symbol,classification,industry,action,effective_at,available_at,source,synthetic"
START = "2025-01-01T00:00:00+08:00"
DAY = "2025-04-18T15:00:00+08:00"
NOW = datetime(2025, 4, 21, tzinfo=timezone.utc)


def event(symbol, industry="电子", *, effective=START, available=START, source="本地演练",
          classification="示例分类一版", synthetic="true", action="assign"):
    return ",".join((symbol, classification, industry, action, effective, available, source, synthetic))


class IndustryHistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "industry_membership.csv"
        self.enterContext(patch.dict(os.environ, {
            datamart_core.DATASETS["big"].env: str(self.root),
            datamart_core.DATASETS["small"].env: str(self.root / "small"),
        }))
        self.enterContext(patch.object(quality, "utc_now", return_value=NOW))
        self.args = {"target": "600519.SH", "classification": "示例分类一版",
                     "as_of": DAY, "synthetic": True, "dataset": "big"}

    def write(self, *rows):
        self.file.write_text("\n".join((HEADER, *rows)) + "\n", encoding="utf-8-sig")

    def read(self, **changes):
        from mcp_server import industry_history

        return json.loads(industry_history.members(**{**self.args, **changes}))

    def test_excludes_future_knowledge_and_replays_effective_membership(self):
        self.write(event("600519.SH"), event("000001.SZ"), event("600000.SH", "银行"),
                   event("000001.SZ", "银行", effective="2025-03-01T00:00:00Z", available=DAY),
                   event("600000.SH", "电子", effective="2025-04-21T09:30:00+08:00", available=DAY),
                   event("000002.SZ", synthetic="false"), event("000003.SZ", classification="另一版"))
        old = self.read(as_of="2025-04-18T06:59:59Z")
        self.assertEqual(old["target"]["symbol"], "600519.SH")
        self.assertEqual([row["symbol"] for row in old["peers"]], ["000001.SZ"])
        self.assertEqual(old["peers"][0]["source"], "本地演练")
        self.assertEqual(old["total"], 1)
        self.assertTrue(old["synthetic"])
        self.assertFalse(old["historical_pool_verified"])
        self.assertFalse(old["point_in_time_verified"])
        self.assertEqual(self.read()["peers"], [])
        self.assertNotIn("银行", str(old))
        self.assertEqual(self.read(synthetic=False)["state"], "no_membership")

    def test_no_current_pool_or_automatic_source_substitution_after_exit(self):
        self.write(event("600519.SH"), event("600519.SH", "", effective=DAY, available=DAY, action="remove"))
        (self.root / "small").mkdir()
        (self.root / "small" / self.file.name).write_text(HEADER + "\n" + event("600519.SH"), encoding="utf-8")
        (self.root / "stock_data117.csv").write_text("股票代码,行业\n600519,今日分类\n", encoding="utf-8")
        result = self.read()
        self.assertEqual(result["state"], "no_membership")
        self.assertIsNone(result["target"])
        self.assertFalse(result["peers"])
        self.assertEqual(self.read(dataset="small")["state"], "matched")
        self.assertEqual(self.read(dataset="auto")["error"]["code"], "INVALID_ARGUMENT")

    def test_revisions_are_order_independent_and_same_version_conflicts_fail(self):
        later = event("600519.SH", "银行", available=DAY)
        self.write(later, event("600519.SH"), event("600519.SH"))
        self.assertEqual(self.read()["target"]["industry"], "银行")
        self.assertEqual(self.read(as_of=START)["target"]["industry"], "电子")
        self.write(event("600519.SH"), event("600519.SH", "银行"))
        self.assertEqual(self.read()["error"]["code"], "DATA_CONFLICT")

    def test_pagination_uses_sorted_unique_exchange_symbols_and_source_stamps(self):
        self.write(event("600519.SH"), event("000002.SZ"), event("000001.SZ"), event("000001.SZ"))
        first = self.read(limit=1)
        self.assertEqual((first["total"], first["next_offset"]), (2, 1))
        self.assertEqual(first["peers"][0]["symbol"], "000001.SZ")
        second = self.read(offset=first["next_offset"], limit=1, view_id=first["view_id"])
        self.assertIsNone(second["next_offset"])
        self.assertEqual(second["peers"][0]["symbol"], "000002.SZ")
        self.assertTrue(second["peers"][0]["effective_at"])
        self.assertTrue(second["peers"][0]["available_at"])
        self.write(event("600519.SH"), event("000003.SZ"))
        self.assertEqual(self.read(offset=1, view_id=first["view_id"])["error"]["code"], "VIEW_CHANGED")

    def test_rejects_ambiguous_rows_and_unsafe_arguments(self):
        for args in ({"target": "600519"}, {"target": "600519.SZ"}, {"as_of": "2025-04-17"},
                     {"as_of": "2099-01-01T00:00:00Z"}, {"classification": " "}, {"dataset": "../"},
                     {"synthetic": 1}, {"limit": True}, {"offset": -1}, {"limit": 101}):
            with self.subTest(args=args):
                self.assertEqual(self.read(**args)["error"]["code"], "INVALID_ARGUMENT")
        for row in (event("000001"), event("000001.SZ", ""), event("000001.SZ", source=""),
                    event("000001.SZ", available="2025-04-07"), event("000001.SZ", synthetic="1"),
                    event("000001.SZ", action="remove"), event("000001.SZ", action="NA")):
            with self.subTest(row=row):
                self.write(row)
                self.assertEqual(self.read()["error"]["code"], "INVALID_DATA")

    def test_limits_path_size_and_record_count_without_returning_local_paths(self):
        from mcp_server import industry_history

        result = self.read()
        self.assertEqual(result["error"]["code"], "ARTIFACT_MISSING")
        self.assertNotIn(str(self.root), str(result))
        self.write(event("600519.SH"), event("000001.SZ"))
        for key, value in (("MAX_BYTES", 1), ("MAX_EVENTS", 1)):
            with self.subTest(bound=key), patch.object(industry_history, key, value):
                self.assertEqual(self.read()["error"]["code"], "DATA_LIMIT")
        for metadata in (SimpleNamespace(st_mode=stat.S_IFLNK),
                         SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x400)):
            with patch.object(Path, "lstat", return_value=metadata):
                self.assertEqual(self.read()["error"]["code"], "INVALID_DATA")

    def test_mcp_registration_is_read_only_and_replays_the_same_view(self):
        self.write(event("600519.SH"), event("000001.SZ"))
        server = datamart_servers.build()
        tools = asyncio.run(server.list_tools())
        names = {tool.name: tool for tool in tools}
        self.assertIn("datamart_industry", names)
        self.assertTrue(names["datamart_industry"].annotations.readOnlyHint)
        response = asyncio.run(server.call_tool("datamart_industry", self.args))
        if isinstance(response, tuple):
            response = response[0]
        self.assertEqual(json.loads(response[0].text), self.read())

    def test_stdio_history_is_local_and_never_writes_the_event_file(self):
        self.write(event("600519.SH"), event("000001.SZ"), event("000002.SZ", available="2026-01-01T00:00:00Z"))
        original = self.file.read_bytes()

        async def verify():
            params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.datamart_servers"],
                                           env=dict(os.environ))
            async with asyncio.timeout(25), stdio_client(params) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    result = await client.call_tool("datamart_industry", self.args)
                    self.assertFalse(result.isError)
                    self.assertEqual(json.loads(result.content[0].text), self.read())
                    invalid = await client.call_tool("datamart_industry", {**self.args, "synthetic": 1})
                    self.assertTrue(invalid.isError)

        asyncio.run(verify())
        self.assertEqual(self.file.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [self.file])
