"""在内存数据库比较节点时间线和执行链摘要，所有事件均为合成记录。"""
import json
import math
import platform
import sqlite3
import statistics
from time import perf_counter_ns

from stock_predict_mailer.control import workflow_call_timeline, workflow_run_trace
from stock_predict_mailer.control.store import HISTORY_INDEX

GRAPH = {"nodes": [{"id": "fetch", "data": {"type": "tool"}}], "edges": []}


def measure(operation):
    for _ in range(10):
        operation()
    times = []
    for _ in range(200):
        start = perf_counter_ns()
        operation()
        times.append((perf_counter_ns() - start) / 1e6)
    return {"median_ms": round(statistics.median(times), 4), "p95_ms": round(sorted(times)[math.ceil(.95 * len(times)) - 1], 4)}


def benchmark(con):
    con.execute("CREATE TABLE task_events(seq INTEGER PRIMARY KEY, task_id TEXT NOT NULL, body TEXT NOT NULL)")
    con.execute("CREATE INDEX task_events_lookup ON task_events(task_id,seq)")
    con.execute(HISTORY_INDEX)
    event = json.dumps({"kind": "tool", "tool": "local:read", "transport": "mcp", "step": "fetch", "status": "completed"})
    count = 0
    for total in (60, 60000, 120000):
        con.executemany("INSERT INTO task_events(task_id,body) VALUES (?,?)", ((str(i // 60), event) for i in range(count, total)))
        con.commit()
        count = total
        call = {"task": "0", "step": "fetch", "event_id": "30"}

        def timeline(call=call):
            result = workflow_call_timeline.read(con, call, "tool")
            assert len(result["items"]) == 41 and result["items"][20]["event_id"] == "30"

        def trace():
            row, = workflow_run_trace.Trace(GRAPH).finish(con, "0", {})
            assert row["calls"] == 60 and row["call"] == "60"

        print(json.dumps({"events": total, "timeline": measure(timeline), "trace": measure(trace)}))


if __name__ == "__main__":
    print(platform.platform(), platform.python_version(), sqlite3.sqlite_version)
    database = sqlite3.connect(":memory:")
    try:
        benchmark(database)
    finally:
        database.close()
