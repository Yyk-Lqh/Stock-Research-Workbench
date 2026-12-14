"""在临时工作区衡量调用记录查询，拒绝传入真实数据库。"""
import json
import statistics
import tempfile
from pathlib import Path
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


def main():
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
