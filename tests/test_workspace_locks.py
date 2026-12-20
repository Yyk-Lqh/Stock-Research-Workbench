"""Workspace writers and readers must reject shared or replaced lock files."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_server.quality import DataQualityError
from mcp_server.runtime import lock_held, workspace_lock
from stock_predict_mailer.core import Config
from stock_predict_mailer.delivery import lock_owned, process_lock
from stock_predict_mailer.operations import probes


class WorkspaceLockTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cfg = Config(self.root)

    def test_contender_never_initializes_an_empty_file_owned_by_another_writer(self):
        for name, writer, error in (("pipeline.lock", lambda: process_lock(self.cfg), RuntimeError),
                                    (".crawler.lock", lambda: workspace_lock(self.root), DataQualityError)):
            path = self.root / name
            with self.subTest(lock=name):
                # Pause the first writer between taking the lock and writing its marker.
                with path.open("x+b") as owner:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with self.assertRaises(error) as caught, writer():
                        self.fail("concurrent writer acquired the lock")
                    if name == ".crawler.lock":
                        self.assertEqual(caught.exception.code, "WORKSPACE_BUSY")
                    else:
                        self.assertIn("another pipeline", str(caught.exception))
                    self.assertEqual(path.stat().st_size, 0)
                with writer():
                    self.assertEqual(probes.lock_state(self.root, name), "busy")
                self.assertEqual(probes.lock_state(self.root, name), "available")

    def test_shared_lock_is_not_available_to_probes_or_writers(self):
        for name, factory, error in (("pipeline.lock", lambda: process_lock(self.cfg), RuntimeError),
                                     (".crawler.lock", lambda: workspace_lock(self.root), DataQualityError)):
            for payload in (b"", b"0"):
                with self.subTest(lock=name, empty=not payload):
                    original = self.root / "other-file"
                    original.write_bytes(payload)
                    path = self.root / name
                    path.hardlink_to(original)
                    try:
                        self.assertTrue(path.samefile(original))
                        with self.assertRaises(error) as caught, factory():
                            self.fail("unsafe lock acquired")
                        if name == ".crawler.lock":
                            self.assertEqual(caught.exception.code, "WORKSPACE_LOCK_PATH")
                        self.assertEqual(probes.lock_state(self.root, name), "unknown")
                        self.assertEqual(original.read_bytes(), payload)
                        self.assertFalse(lock_owned(self.cfg) or lock_held(self.root))
                    finally:
                        path.unlink()

    def test_descriptor_must_match_entry_before_initializing_lock(self):
        lock = self.root / "pipeline.lock"
        lock.touch()
        other = self.root / "other-file"
        other.touch()
        with patch.object(os, "fstat", return_value=other.stat()), self.assertRaises(RuntimeError), process_lock(self.cfg):
            self.fail("unexpected lock descriptor accepted")
        self.assertEqual(lock.read_bytes(), b"")
        self.assertFalse(lock_owned(self.cfg))
        with process_lock(self.cfg):
            self.assertTrue(lock_owned(self.cfg))

    def test_probe_does_not_create_a_lock_and_normal_contention_is_preserved(self):
        for name in ("pipeline.lock", ".crawler.lock"):
            self.assertEqual(probes.lock_state(self.root, name), "absent")
            self.assertFalse((self.root / name).exists())
        with process_lock(self.cfg), workspace_lock(self.root), workspace_lock(self.root):
            self.assertTrue(lock_owned(self.cfg) and lock_held(self.root))
            for name in ("pipeline.lock", ".crawler.lock"):
                self.assertEqual(probes.lock_state(self.root, name), "busy")
        for name in ("pipeline.lock", ".crawler.lock"):
            self.assertEqual(probes.lock_state(self.root, name), "available")
