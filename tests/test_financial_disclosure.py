"""Point-in-time disclosure revisions and local MCP facts, without live collection."""
import csv
import importlib.util
import socket
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from mcp_server import finance_context as local
from mcp_server import quality
from mcp_server.fundamental_snapshot import normalize_row, write_cutoff_view

NOW = datetime(2025, 4, 21, 8, tzinfo=timezone.utc)
FIELDS = {"pubDate": "pub_date", "roeAvg": "ROE"}
CRAWLER = all(importlib.util.find_spec(package) for package in ("requests", "pandas", "baostock"))


def fact(pub, value, **updates):
    return {"code": "000001", "report_date": "2025-03-31", "pubDate": pub, "roeAvg": value,
            "publication_verified": True, "provider_symbol": "sz.000001", "collected_at": NOW.isoformat(), **updates}


class FinancialDisclosureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "view.csv"
        self.enterContext(patch.object(quality, "utc_now", return_value=NOW))
        self.early = fact("2025-04-11", 0.12)
        self.late = fact("2025-04-17", 0.16)

    def view(self, rows, as_of="2025-04-20"):
        meta = write_cutoff_view(self.path, rows, as_of, FIELDS, {})
        self.assertFalse(meta["point_in_time_verified"])
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_latest_disclosed_revision_is_independent_of_input_order(self):
        later = self.view([self.early, self.late])
        self.assertEqual(self.view([self.late, self.early]), later)
        self.assertEqual([(row["pub_date"], row["ROE"]) for row in later], [("2025-04-17", "0.16")])
        earlier = self.view([self.late, self.early], "2025-04-16")
        self.assertEqual([(row["pub_date"], row["ROE"]) for row in earlier], [("2025-04-11", "0.12")])

    def test_conflicting_values_do_not_replace_a_previous_view(self):
        self.view([self.early])
        before = self.path.read_bytes()
        with self.assertRaises(quality.DataQualityError) as caught:
            self.view([self.early, {**self.early, "roeAvg": 99}])
        self.assertEqual(caught.exception.code, "DATA_CONFLICT")
        self.assertEqual(self.path.read_bytes(), before)

    def test_identical_values_do_not_refresh_first_collection(self):
        earlier = (NOW - timedelta(days=1)).isoformat()
        rows = self.view([{**self.early, "collected_at": earlier}, self.early])
        self.assertEqual(rows[0]["collected_at"], earlier)

    def test_missing_disclosure_cannot_be_promoted_by_a_truthy_number(self):
        for flag in (1, 1.0, "1", "yes"):
            with self.subTest(flag=flag):
                self.assertEqual(self.view([{**self.early, "publication_verified": flag}]), [])

    def test_reject_noncanonical_dates(self):
        for changes in ({"pubDate": "20250411"}, {"report_date": "20250331"}):
            with self.subTest(changes=changes), self.assertRaises(quality.DataQualityError):
                normalize_row({**self.early, **changes}, ["roeAvg"])

    @unittest.skipUnless(CRAWLER, "requires crawler extra")
    def test_crawler_save_preserves_revisions_and_ignores_input_order(self):
        timeout = socket.getdefaulttimeout()
        self.addCleanup(socket.setdefaulttimeout, timeout)
        from mcp_server import fundamental_crawler as collector

        with patch.object(collector, "OUTPUT_FILE", str(self.path)):
            collector._save([self.late, self.early, self.early])
            rows, _, _ = collector._load_existing()
            self.assertEqual([row["pubDate"] for row in rows], ["2025-04-11", "2025-04-17"])
            previous = self.path.read_bytes()
            with self.assertRaises(quality.DataQualityError):
                collector._save([self.early, {**self.early, "roeAvg": 4.2}])
            self.assertEqual(self.path.read_bytes(), previous)


class LocalFinanceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(local, "utcnow", return_value=NOW))
        self.quote = local.demo_data().quotes[0]

    def test_filing_period_cannot_extend_past_its_disclosure(self):
        fields = local.demo_data().filings[0].model_dump()
        with self.assertRaises(ValueError):
            local.Filing(**{**fields, "period": "2025Q2"})
        self.assertEqual(local.Filing(**{**fields, "period": "2025Q1"}).period, "2025Q1")

    def test_coincident_conflicts_fail_without_mutating_the_snapshot(self):
        other = self.quote.model_copy(update={"close": 224})
        with self.assertRaisesRegex(ValueError, "冲突"):
            local._latest([self.quote, other], self.quote.symbol, NOW)
        self.assertEqual(local._latest([self.quote, self.quote], self.quote.symbol, NOW), self.quote)

    def test_later_release_or_other_symbol_does_not_change_eligible_quote(self):
        other = self.quote.model_copy(update={"symbol": "OTHER", "close": 224})
        late = self.quote.model_copy(update={"available_at": NOW + timedelta(minutes=1), "close": 225})
        self.assertEqual(local._latest([self.quote, other, late], self.quote.symbol, NOW), self.quote)
        self.assertIsNone(local._latest([other, late], self.quote.symbol, NOW))
        stale = self.quote.model_copy(update={"observed_at": NOW - timedelta(hours=25)})
        self.assertIsNone(local._latest([stale], stale.symbol, NOW))

    def test_distinct_filing_periods_on_same_day_choose_the_latest_period(self):
        filing = local.demo_data().filings[0]
        later = filing.model_copy(update={"period": "2025Q1"})
        self.assertEqual(local._latest([filing, later], filing.symbol, NOW).period, "2025Q1")
