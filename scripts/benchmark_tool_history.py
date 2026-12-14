"""在临时工作区衡量调用记录查询，拒绝传入真实数据库。"""
import argparse
import json
import math
import multiprocessing
import statistics
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter

from cryptography.fernet import Fernet

from stock_predict_mailer.control.memory import Memory
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.control.tool_history import page


def seed(store, count):
    Memory(store)
    with store.db() as con:
        for i in range(count):
            key = str(i)
            mode = "standard" if i % 3 else "professional"
            owner = "peer" if i % 5 == 0 else "fixture"
            data = {"metadata": {"mode": mode}, "report": "x" * 16384}
            con.execute("INSERT INTO tasks VALUES (?,?)", (key, json.dumps(data)))
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (key, owner, "example"))
            events = []
            for j in range(10):
                events.append((key, '{"kind":"step","status":"completed"}'))
                events.append((key, json.dumps({"kind": "tool", "transport": "mcp", "step": "read",
                                                "status": "completed", "tool": f"demo:tool{j}",
                                                "timestamp": "2026-12-14T01:10:00Z"})))
            con.executemany("INSERT INTO task_events(task_id,body) VALUES (?,?)", events)


def measure(store, query):
    def run():
        start = perf_counter()
        result = page(store, "fixture", "standard", query)
        return (perf_counter() - start) * 1000, result

    _, first = run()
    times = []
    for _ in range(7):
        elapsed, repeated = run()
        assert first == repeated
        times.append(round(elapsed, 2))
    return {"median_ms": statistics.median(times), "samples_ms": times, "rows": len(first["items"])}


def summary(samples):
    ordered = sorted(samples)
    return {"count": len(samples), "median_ms": round(statistics.median(samples), 2),
            "p95_ms": round(ordered[math.ceil(len(samples) * .95) - 1], 2), "max_ms": round(ordered[-1], 2)}


class SerializedStore(Store):
    """Reproduce the old history read lock on the disposable database."""

    def history_reader(self):
        return self.db()


def concurrent(root, count=3000, rounds=32, factory=Store):
    """Rotate four queries across two owners and modes sharing the same Store."""
    secret = Fernet.generate_key()
    store = factory(root, secret)
    seed(store, count)
    queries = {"first": {"limit": ["10"]}, "usage": {"view": ["usage"]},
               "missing": {"q": ["unknown"]}, "binding": {"binding": ["demo:tool7"]}}
    scopes = [(owner, mode) for owner in ("fixture", "peer") for mode in ("standard", "professional")]
    tasks = {scope: [] for scope in scopes}
    for i in range(count):
        scope = ("peer" if i % 5 == 0 else "fixture", "standard" if i % 3 else "professional")
        tasks[scope].append(str(i))
    expected = {}
    reopened = []
    for i in range(20):
        start = perf_counter()
        store = factory(root, secret)
        result = page(store, *scopes[i % 4], queries["first"])
        reopened.append((perf_counter() - start) * 1000)
        assert len(result["items"]) == 10
    for scope, ids in tasks.items():
        expected[scope] = {name: page(store, *scope, args) for name, args in queries.items()}
        rows = expected[scope]
        assert not rows["missing"]["items"]
        assert [item["task"] for item in rows["first"]["items"]] == [ids[-1]] * 10
        assert [item["task"] for item in rows["binding"]["items"]] == ids[-20:][::-1]
        assert all(item["binding"] == "demo:tool7" for item in rows["binding"]["items"])
        assert {item["binding"]: item["count"] for item in rows["usage"]["items"]} == {
            f"demo:tool{j}": len(ids) for j in range(10)}

    gate = Barrier(len(scopes), timeout=30)

    def read(scope, name):
        gate.wait()
        start = perf_counter()
        result = page(store, *scope, queries[name])
        elapsed = (perf_counter() - start) * 1000
        assert result == expected[scope][name], (scope, name)
        return name, elapsed

    samples = {name: [] for name in queries}
    with ThreadPoolExecutor(max_workers=len(scopes)) as pool:
        for i in range(rounds):
            jobs = [pool.submit(read, scope, list(queries)[(i + j) % len(queries)]) for j, scope in enumerate(scopes)]
            for job in jobs:
                name, elapsed = job.result()
                samples[name].append(elapsed)
    return {"tasks": count, "events": count * 20, "workers": len(scopes), "rounds": rounds,
            "verified": rounds * len(scopes), "reopen_and_first": summary(reopened),
            "queries": {name: summary(times) for name, times in samples.items()}}


def _first_read(root, key, expected):
    start = perf_counter()
    store = Store(root, key)
    ready = perf_counter()
    assert page(store, "fixture", "standard", {"limit": ["10"]}) == expected
    return (ready - start) * 1000, (perf_counter() - ready) * 1000


def writer_probe(root, count=3000, rounds=20):
    """Separate process startup, cached reads and reads during an uncommitted write."""
    key = Fernet.generate_key()
    store = Store(root, key)
    seed(store, count)
    query = {"limit": ["10"]}
    expected = page(store, "fixture", "standard", query)
    task = expected["items"][0]["task"]
    samples = {name: [] for name in ("process_to_page", "open_store", "first_page", "warm", "writer")}
    for _ in range(rounds):
        start = perf_counter()
        with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
            opened, first = pool.submit(_first_read, root, key, expected).result(timeout=30)
            samples["process_to_page"].append((perf_counter() - start) * 1000)
            samples["open_store"].append(opened)
            samples["first_page"].append(first)

    def read():
        start = perf_counter()
        actual = page(store, "fixture", "standard", query)
        elapsed = (perf_counter() - start) * 1000
        assert actual == expected
        return elapsed

    with ThreadPoolExecutor(max_workers=1) as pool:
        for i in range(rounds):
            for name in (("warm", "writer") if i % 2 else ("writer", "warm")):
                if name == "warm":
                    samples[name].append(pool.submit(read).result(timeout=15))
                    continue
                with store.db() as con:
                    con.execute("BEGIN IMMEDIATE")
                    con.execute("DELETE FROM task_events WHERE task_id=?", (task,))
                    try:
                        samples[name].append(pool.submit(read).result(timeout=15))
                    finally:
                        con.rollback()
    assert page(store, "fixture", "standard", query) == expected
    return {"tasks": count, "events": count * 20, "os_cache": "uncontrolled",
            "timings": {name: summary(values) for name, values in samples.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--concurrent", action="store_true", help="两个身份、两种模式并发查询并核对每一页")
    options.add_argument("--compare-lock", action="store_true", help="在等量合成数据上交替比较原串行读取与独立只读连接")
    options.add_argument("--writer-probe", action="store_true", help="比较新进程、重复读取和持有未提交写事务时的历史首页")
    args = parser.parse_args()
    if args.writer_probe:
        with tempfile.TemporaryDirectory() as root:
            print(json.dumps(writer_probe(Path(root)), indent=2))
        return
    if args.compare_lock:
        batches = []
        for factory in (SerializedStore, Store, Store, SerializedStore):
            with tempfile.TemporaryDirectory() as root:
                batches.append({"reader": factory.__name__, **concurrent(Path(root), factory=factory)})
        print(json.dumps(batches, indent=2))
        return
    if args.concurrent:
        with tempfile.TemporaryDirectory() as root:
            print(json.dumps(concurrent(Path(root)), indent=2))
        return
    report = {}
    for count in (100, 3000):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root), Fernet.generate_key())
            seed(store, count)
            queries = {"first": {"limit": ["10"]}, "older": {"limit": ["10"], "before": [str(count * 10)]},
                       "task": {"task": ["1"]}, "usage": {"view": ["usage"]}, "missing": {"q": ["unknown"]}}
            report[count] = {name: measure(store, args) for name, args in queries.items()}
            assert report[count]["missing"]["rows"] == 0
            assert all(stats["rows"] == 10 for name, stats in report[count].items() if name != "missing")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
