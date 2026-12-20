import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from stock_predict_mailer.core import Config, atomic_write, connect, load_config, timestamp, tracked_run


class CoreTests(unittest.TestCase):
    def test_subsecond_zone_is_rejected_even_if_the_parser_preserves_it(self):
        for suffix, micros in (("-00:00:00.000001", -1), ("+000000,999999", 999999)):
            with self.subTest(suffix=suffix), patch("stock_predict_mailer.core.datetime") as parser:
                parser.fromisoformat.return_value = datetime(
                    2026, 11, 16, 10, 10, tzinfo=timezone(timedelta(microseconds=micros))
                )
                with self.assertRaisesRegex(ValueError, "timezone offset"):
                    timestamp("2026-11-16T10:10:00" + suffix)

    def test_zero_and_whole_second_offsets_preserve_fractional_local_time(self):
        expected = datetime(2026, 11, 16, 10, 10, 0, 1, tzinfo=timezone.utc)
        for clock in ("10:10:00.000001-00:00:00.000000", "10:10:01.000001+00:00:01",
                      "10:09:59.000001-000001", "18:10:00.000001+08:00"):
            with self.subTest(clock=clock):
                self.assertEqual(timestamp("2026-11-16T" + clock), expected)

    def test_config_relative_paths_and_reject_unknown(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text('workspace="state"\nhorizon=5\n', encoding="utf-8")
            # resolve() turns the file-relative workspace into an absolute path; compare
            # resolved paths so a short 8.3 TEMP directory on CI still matches.
            self.assertEqual(load_config(path).workspace, (Path(folder) / "state").resolve())
            path.write_text('workspace="state"\nhorizno=5\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_failed_run_records_type_without_secret(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Config(Path(folder))
            with self.assertRaises(RuntimeError):
                with tracked_run(cfg, "test"):
                    raise RuntimeError("secret-token")
            with connect(cfg) as con:
                row = con.execute("SELECT status,error FROM runs").fetchone()
            self.assertEqual(tuple(row), ("failed", "RuntimeError"))

    def test_atomic_replace_and_timezone(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a"
            atomic_write(path, b"first")
            atomic_write(path, b"second")
            self.assertEqual(path.read_bytes(), b"second")
        with self.assertRaises(ValueError):
            timestamp("2026-10-24T20:00:00")


if __name__ == "__main__":
    unittest.main()
