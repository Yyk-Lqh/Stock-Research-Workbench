"""Compare indexed and scanning report queries using disposable synthetic tasks."""
import json
import platform
import sqlite3
import statistics
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

from stock_predict_mailer.control.memory import Memory
from stock_predict_mailer.control.orchestrator import a2a_task
from stock_predict_mailer.control.recent_research import archive
from stock_predict_mailer.control.store import REPORT_INDEX, Store

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def populate(store, owner, start, end):
    with store.db() as con:
        for i in range(start, end):
            tid = f"report-{i}"
            prediction = {"subject": f"{600000+i%100}.SH", "synthetic": True, "model_version": "fixture"}
            analysis = {"status": "ok" if i % 3 else "degraded", "prediction": prediction, "notes": "x"*2048}
            task = a2a_task(tid, "completed", result={"analysis": analysis}, mode="standard")
            task["status"]["timestamp"] = (BASE + timedelta(minutes=i)).isoformat()
            con.execute("INSERT INTO tasks VALUES (?,?)", (tid, json.dumps(task)))
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, ""))


def measure(memory, owner, query, expected):
    store = memory.store
    reader = store.history_reader
    indexed = True

    @contextmanager
    def connect():
        with reader() as con:
            class Reader:
                create_function = con.create_function

                def execute(self, sql, params):
                    if not indexed:
                        assert "INDEXED BY personal_report_time" in sql
                        sql = sql.replace("INDEXED BY personal_report_time", "NOT INDEXED")
                    return con.execute(sql, params)
            yield Reader()

    timings = {"indexed": [], "scan": []}
    with patch.object(store, "history_reader", connect):
        for run in range(22):
            pages = []
            for indexed in (True, False) if run % 2 else (False, True):
                begin = time.perf_counter_ns()
                pages.append(archive(memory, owner, query))
                elapsed = (time.perf_counter_ns()-begin)/1e6
                if run >= 2:
                    timings["indexed" if indexed else "scan"].append(elapsed)
            assert pages[0] == pages[1]
            assert len(pages[0]["items"]) == expected
    return {key: {"median_ms": round(statistics.median(v), 3), "p95_ms": round(sorted(v)[18], 3)}
            for key, v in timings.items()}


def main():
    report = {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "runs": 20}
    with tempfile.TemporaryDirectory() as folder:
        store = Store(Path(folder), Fernet.generate_key())
        memory = Memory(store)
        owner = memory.create_owner()["owner"]
        start = 0
        for size in (1000, 5000, 20000):
            populate(store, owner, start, size)
            start = size
            # Rehearse the one-time upgrade on this disposable database only.
            with store.db() as con:
                con.execute("DROP INDEX personal_report_time")
            begin = time.perf_counter_ns()
            with store.db() as con:
                con.execute(REPORT_INDEX)
            build_ms = round((time.perf_counter_ns()-begin)/1e6, 3)
            # Leave the oldest 100 reports behind the deep cursor.
            stamp = (BASE + timedelta(minutes=100)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            cases = {"first": {}, "miss": {"q": ["no-match"]}, "deep": {"before": [stamp+"|101"]},
                     "day": {"start": ["2026-01-01"], "end": ["2026-01-01"], "status": ["degraded"]}}
            report[size] = {k: measure(memory, owner, {"limit": ["10"], **v}, 0 if k == "miss" else 10)
                            for k, v in cases.items()}
            report[size]["rebuild_ms"] = build_ms
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
