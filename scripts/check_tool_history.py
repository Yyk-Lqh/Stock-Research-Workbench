"""在一次性工作区测量历史检索，并循环复核、重启、取消、超时及模拟投递。"""
import argparse
import json
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]


def benchmark(root, count):
    from stock_predict_mailer.control import tool_history
    from stock_predict_mailer.control.memory import Memory
    from stock_predict_mailer.control.store import Store

    store = Store(root)
    owner = Memory(store).create_owner()["owner"]
    # The only database touched here was just created under TemporaryDirectory.
    with store.db() as con:
        con.execute("DROP INDEX task_execution_history")
        task = json.dumps({"metadata": {"mode": "standard"}, "padding": "x" * 2048})
        noise = json.dumps({"kind": "step", "status": "completed", "label": "fixture"})
        event = json.dumps({"kind": "tool", "tool": "demo:price", "transport": "mcp", "status": "completed"})
        for i in range(count):
            tid = f"{i:032x}"
            con.execute("INSERT INTO tasks VALUES (?,?)", (tid, task))
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, "fixture"))
            con.executemany("INSERT INTO task_events(task_id,body) VALUES (?,?)", [(tid, noise)] * 100 + [(tid, event)])

    def measure():
        timings = {}
        for label, query, size in (("first", {}, 20), ("absent", {"q": ["missing"]}, 0)):
            times = []
            for _ in range(6):
                start = perf_counter()
                result = tool_history.page(store, owner, "standard", query)
                times.append((perf_counter() - start) * 1000)
                if len(result["items"]) != size:
                    raise AssertionError("调用记录数量不符")
            timings[label] = round(median(times[1:]), 3)
        return timings

    before = measure()
    start = perf_counter()
    store = Store(root)
    build = round((perf_counter() - start) * 1000, 3)
    with store.db() as con:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise AssertionError("数据库一致性检查未通过")
    return {"tasks": count, "events": count * 101, "cold_reopen_ms": build,
            "unindexed_median_ms": before, "indexed_median_ms": measure()}


def exercise(cycles):
    from test_prediction_review import MODE, PredictionReviewTests

    case = PredictionReviewTests()
    case.setUp()
    counts = {"cancel": 0, "timeout": 0, "skip": 0, "send": 0}
    samples = []
    tasks = set()
    started = perf_counter()
    try:
        for index in range(cycles):
            case.start()
            tasks.add(case.tid)
            action = "send" if index == cycles - 1 else ("skip", "cancel", "timeout")[index % 3]
            counts[action] += 1
            preview = case.review().json()
            case.restart_console(case.key)
            case.assertEqual(case.review().json(), preview)
            if action == "cancel":
                case.client.post(case.path + "/cancel", headers=MODE, json={}).raise_for_status()
                case.assertEqual(case.terminal(case.tid)["status"]["state"], "canceled")
            else:
                if action == "timeout":
                    deadline = datetime.fromtimestamp(case.pending.expires, UTC)
                    with patch("stock_predict_mailer.control.orchestrator.utcnow", return_value=deadline):
                        case.server.engine.expire_workflow_inputs()
                else:
                    case.assertEqual(case.respond(action).status_code, 202)
                data = case.completed()
                case.assertEqual(data["analysis"]["analysis_id"], preview["analysis_id"])
                if action == "send":
                    case.assertEqual(data["mail"]["status"], "simulated")
                else:
                    case.assertIsNone(data["mail"])
                case.assertEqual(case.respond("send").json()["error"]["code"], "WORKFLOW_CONFLICT")
            case.assertFalse(case.server.engine.pauses.ids())
            case.assertEqual(len(case.outbox()), counts["send"])
            samples.append(threading.active_count())
        history = "/api/memory/tools/history"
        seen, query = [], {"source": "report", "limit": 10}
        while True:
            page = case.client.get(history, params=query, headers=MODE).raise_for_status().json()
            seen.extend(row["task"] for row in page["items"])
            if page["next_before"] is None:
                break
            query["before"] = page["next_before"]
            case.assertLess(len(seen), cycles)
        case.assertEqual(len(tasks), cycles)
        case.assertCountEqual(seen, tasks)
        case.assertFalse(case.client.get(history).raise_for_status().json()["items"])
        return {"restarts": cycles, "actions": counts, "report_rows": len(seen), "outbox": len(case.outbox()),
                "threads_first_last_max": [samples[0], samples[-1], max(samples)],
                "database_bytes": case.server.store.db_path.stat().st_size, "elapsed_s": round(perf_counter() - started, 2)}
    finally:
        case.tearDown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=int, default=1000)
    parser.add_argument("--cycles", type=int, default=12)
    args = parser.parse_args()
    if not 20 <= args.tasks <= 10000 or not 4 <= args.cycles <= 1000:
        parser.error("任务数支持 20 至 10000，重启轮数支持 4 至 1000")
    with TemporaryDirectory() as folder:
        print(json.dumps(benchmark(Path(folder), args.tasks)), flush=True)
    print(json.dumps(exercise(args.cycles)), flush=True)
