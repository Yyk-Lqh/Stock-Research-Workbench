"""Ordinary users manage a private list independently from recalled memories."""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

import httpx

import test_control
from stock_predict_mailer.control.server import make_server

PATH = "/api/memory/watchlist"
MODE = {"X-Analysis-Mode": "standard"}


class WatchlistTests(unittest.TestCase):
    setUp = test_control.ConsoleAPITests.setUp
    tearDown = test_control.ConsoleAPITests.tearDown

    def identity(self):
        key = self.client.post("/api/memory/access").json()["key"]
        self.client.headers["X-Memory-Key"] = key
        return key

    def read(self):
        result = self.client.get(PATH, headers=MODE)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def write(self, revision, symbol, action="add", status=200):
        result = self.client.put(PATH, headers=MODE, json={"symbol": symbol, "revision": revision, "action": action})
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    def test_restart_conflict_and_isolation(self):
        key = self.identity()
        self.assertEqual(self.read()["symbols"], [])
        self.assertEqual(self.write(0, " sh600519 ")["symbols"], ["600519.SH"])
        self.write(0, "000001.SZ", status=409)
        self.assertEqual(self.write(1, "000001.sz")["symbols"], ["600519.SH", "000001.SZ"])
        self.identity()
        self.assertEqual(self.read()["symbols"], [])
        self.write(0, "830001.BJ")
        self.client.headers["X-Memory-Key"] = key
        self.assertEqual(self.client.get("/api/memory", headers=MODE).json(), [])
        with self.server.store.db() as con:
            encrypted = con.execute("SELECT body FROM state WHERE id GLOB 'watchlist:standard:*'").fetchall()
            self.assertEqual(len(encrypted), 2)
            self.assertNotIn("600519", str(encrypted))
        self.client.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.server = make_server(self.f.root, 0, self.f.key)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.server.server_port}", trust_env=False)
        self.client.get("/")
        self.client.headers.update({"X-CSRF-Token": self.client.get("/api/session").json()["csrf_token"], "X-Memory-Key": key})
        self.assertEqual(self.read()["symbols"], ["600519.SH", "000001.SZ"])
        self.assertEqual(self.write(2, "SZ000001", "remove")["symbols"], ["600519.SH"])
        self.assertEqual(self.write(3, "600519.SH", "remove")["revision"], 4)
        self.write(0, "600519.SH", status=409)
        self.assertEqual(self.read()["symbols"], [])

    def test_requires_valid_owner_and_explicit_standard_mode(self):
        self.assertEqual(self.client.get(PATH, headers=MODE).status_code, 403)
        self.identity()
        for headers in ({}, {"X-Analysis-Mode": "professional"}, {"X-Analysis-Mode": "legacy"}):
            self.assertEqual(self.client.get(PATH, headers=headers).status_code, 403)
            self.assertEqual(self.client.put(PATH, headers=headers, json={}).status_code, 403)
        self.assertEqual(self.client.delete(PATH, headers=MODE).status_code, 404)
        self.assertEqual(self.read()["revision"], 0)
        self.client.delete("/api/memory/access").raise_for_status()
        self.assertEqual(self.client.get(PATH, headers=MODE).status_code, 403)

    def test_validation_and_idempotent_operations(self):
        self.identity()
        for bad in ("", "600519", "SH600519.SH", "SZ.000001", "600519.SHx", "123456.US", "１２３４５６.SH", None, 1):
            self.write(0, bad, status=400)
        for bad in (False, "0", -1, None, 0.5):
            self.write(bad, "600519.SH", status=400)
        self.write(0, "600519.SH", "replace", 400)
        payload = {"owner": "other", "symbol": "600519.SH", "action": "add", "revision": 0}
        self.assertEqual(self.client.put(PATH, json=payload, headers=MODE).status_code, 400)
        added = self.write(0, "600519.SH")
        self.assertEqual(added, self.write(1, "SH600519"))
        self.assertEqual(added, self.write(1, "000001.SZ", "remove"))

    def test_concurrent_writes_and_capacity(self):
        self.identity()
        def add(symbol):
            return self.client.put(PATH, headers=MODE, json={"revision": 0, "action": "add", "symbol": symbol}).status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(add, ["600519.SH", "000001.SZ"])), [200, 409])
        value = self.read()
        self.assertEqual(len(value["symbols"]), 1)
        from stock_predict_mailer.control.personal_watchlist import change
        memory = self.server.engine.memory
        owner = memory.owner(self.client.headers["X-Memory-Key"])
        for revision in range(1, value["limit"]):
            change(memory, owner, {"revision": revision, "action": "add", "symbol": f"{600000+revision}.SH"})
        self.write(value["limit"], "000002.SZ", status=400)
        self.assertEqual(len(self.read()["symbols"]), value["limit"])
