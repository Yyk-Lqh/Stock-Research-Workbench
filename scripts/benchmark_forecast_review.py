"""在临时库核对个人预测复盘，分别测量回环 HTTP、简单 SQL 及并发读取。"""
import argparse
import json
import math
import platform
import sqlite3
import statistics
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet

from stock_predict_mailer.agent_service import forecast_archive
from stock_predict_mailer.agent_service.contracts import utcnow
from stock_predict_mailer.agent_service.input_evidence import fingerprint
from stock_predict_mailer.control import forecast_review, forecast_scope, task_submission
from stock_predict_mailer.control.orchestrator import a2a_task
from stock_predict_mailer.control.server import make_server

STANDARD = {"X-Analysis-Mode": "standard"}
SHANGHAI = ZoneInfo("Asia/Shanghai")
LIST = "/api/forecasts?review=1&limit=20"
SUMMARY = "/api/forecasts?review=summary"
STATS = "/api/forecasts?review=stats"
LEGACY = "/api/forecasts?limit=20"


def elapsed_ms(start):
    return (perf_counter_ns() - start) / 1e6


def summary(values):
    """P95 取排序后第 ceil(0.95n) 个实测值。"""
    ordered = sorted(values)
    return {"n": len(values), "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(ordered[math.ceil(.95 * len(values)) - 1], 3),
            "samples_ms": [round(v, 3) for v in values]}


class FixtureArchive(forecast_archive.ForecastArchive):
    """仅用于新临时库的单线程建档，按成功次数计数，避免每次重扫目录。"""

    created = 0

    def _entries(self, folder, limit):
        if folder == self.root / "forecasts" / "records":
            return range(self.created)
        return super()._entries(folder, limit)


def seed(store, owner, count, *, legacy_links=False, progress=None):
    archive = FixtureArchive(store.root)
    now = utcnow().replace(microsecond=0) - timedelta(minutes=3)
    rows = []
    with store.db() as con:
        for i in range(count):
            tid = f"review-{i}"
            state = ("evaluated", "due", "pending")[i % 3]
            generated = now if state == "pending" else now - timedelta(days=i % 91, hours=2)
            target = generated + timedelta(hours=1)
            subject = f"{600000 + i % 10}.SH"
            p = {"schema_version": "1", "prediction_id": tid, "subject": subject, "generated_at": generated.isoformat(),
                 "valid_until": (generated + timedelta(minutes=30)).isoformat(), "horizon": {"value": 1, "unit": "hours"},
                 "model_version": "synthetic-v1", "synthetic": True, "direction": "up", "value": 110, "value_unit": "CNY"}
            d = {"schema_version": "1", "target_at": target.isoformat(), "timezone": "Asia/Shanghai",
                 "metric": "close_unadjusted", "unit": "CNY", "flat_tolerance": .1,
                 "reference": {"value": 100, "source": "synthetic-reference", "synthetic": True,
                               "observed_at": generated.isoformat(), "available_at": generated.isoformat()}}
            registered = generated + timedelta(seconds=10)
            receipt = archive.register(p, d, now=registered)
            assert receipt["created"]
            archive.created += 1
            record = receipt["record"]
            key = record["forecast_id"]
            if state == "evaluated":
                actual = {"schema_version": "1", "subject": subject, "metric": d["metric"], "unit": d["unit"],
                          "value": 112, "observed_at": d["target_at"], "available_at": d["target_at"],
                          "source": "synthetic-observation", "synthetic": True}
                saved = archive.evaluate(key, actual, now=target + timedelta(seconds=1))
                assert saved["persisted"]
            evidence = {k: v for k, v in record.items() if k != "prediction"}
            task = a2a_task(tid, "completed", mode="standard", result={"analysis": {
                "prediction": record["prediction"], "forecast_evidence": evidence, "notes": "x" * 2048}})
            task["status"]["timestamp"] = registered.isoformat()
            con.execute("INSERT INTO tasks VALUES (?,?)", (tid, json.dumps(task)))
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, "benchmark"))
            if not legacy_links:
                task_submission.register(con, task, owner=owner, tid=tid)
                con.execute("INSERT INTO state VALUES (?,?)", (forecast_scope.PREFIX + key, fingerprint([owner, "standard"])))
            event = {"kind": "forecast", "forecast_id": key, "created": True}
            con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (tid, json.dumps(event)))
            rows.append((tid, state, subject, generated.astimezone(SHANGHAI).date()))
            if progress is not None and len(rows) % 100 == 0:
                progress(len(rows))
    return rows[::-1]


@contextmanager
def console(root):
    server = make_server(root, 0, Fernet.generate_key())
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False, timeout=600) as client:
            client.get("/").raise_for_status()  # Obtain the local console session cookie.
            yield server, client
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def request(client, path, identity):
    start = perf_counter_ns()
    response = client.get(path, headers={**STANDARD, "X-Memory-Key": identity["key"]})
    duration = elapsed_ms(start)
    if response.status_code != 200:
        raise RuntimeError(f"{path}: {response.status_code} {response.json()['error']['code']}")
    return duration, response.json()


def verify(name, data, rows):
    if name == "peer":
        assert data["total"] == 0 and data["items"] == []
    elif name == "summary":
        assert data["counts"] == Counter(r[1] for r in rows)
        assert data["recent"] and all(row["state"] == "evaluated" and row["synthetic"] for row in data["recent"])
    elif name == "stats":
        counts = Counter(r[2] for r in rows if r[1] == "evaluated")
        assert len(data["groups"]) == len(counts) == data["total"]
        assert {g["subject"]: g["count"] for g in data["groups"]} == counts
        for group in data["groups"]:
            assert group["synthetic"] and group["correct_count"] == group["count"] == group["numeric_count"]
            assert group["mae"] == group["rmse"] == 2 and group["baseline_mae"] == group["baseline_rmse"] == 12
    elif name == "detail":
        assert data["task_id"] == "review-0" and data["record"]["prediction"]["synthetic"]
        assert len(data["evaluations"]) == 1 and data["evaluations"][0]["metrics"]["absolute_error"] == 2
    else:
        if name != "legacy":
            assert data["total"] == len(rows)
        if name == "next":
            rows = rows[20:]
        if name != "legacy":
            assert (data["next_before"] is not None) == (len(rows) > 20)
        assert [(item["task_id"], item["state"], item["subject"]) for item in data["items"]] == [r[:3] for r in rows[:20]]
        assert all(item["synthetic"] for item in data["items"])


def measure_sql(store, owner, rows, rounds):
    """仅基线 SELECT，包含只读连接开关，不解析归档或校验模式。"""
    timings = []
    for _ in range(rounds):
        start = perf_counter_ns()
        with store.history_reader() as con:
            ids = con.execute("""SELECT t.id FROM tasks t JOIN memory_tasks m ON m.task=t.id
                                 WHERE m.owner=? ORDER BY t.rowid DESC LIMIT 20""", (owner,)).fetchall()
        timings.append(elapsed_ms(start))
        assert [row[0] for row in ids] == [row[0] for row in rows[:20]]
    return summary(timings)


def measure_links(store, owner, rows, rounds):
    """单独测量服务端真实归属、去重及档案关联查询，排除文件读取和 HTTP 传输。"""
    expected = [row[0] for row in rows]
    timings = []
    for _ in range(rounds):
        start = perf_counter_ns()
        found = forecast_review._links(store, owner)
        timings.append(elapsed_ms(start))
        assert [row[1] for row in found] == expected
    return summary(timings)


def measure_aggregation(store, rows, rounds):
    """仅测已验证投影的筛选和分组计算，排除权限、文件、时钟、JSON 与传输开销。"""
    by_task = {tid: (state, subject) for tid, state, subject, _ in rows}
    with store.history_reader() as con:
        links = con.execute("""SELECT rowid,id,json_extract(body,
            '$.artifacts[0].parts[0].data.analysis.forecast_evidence.forecast_id')
            FROM tasks ORDER BY rowid DESC""").fetchall()
    with store.forecast_lock:
        items = [(pos, {**store.forecast_cache[key][1].item, "task_id": tid, "state": by_task[tid][0]})
                 for pos, tid, key in links]
    assert len(items) == len(rows)
    kind, opts = forecast_review._options({"review": ["stats"]})
    timings = []
    for _ in range(rounds):
        start = perf_counter_ns()
        page = forecast_review._page(items, kind, opts)
        timings.append(elapsed_ms(start))
        verify("stats", page, rows)
    return summary(timings)


def cold_list(client, owner, size):
    """同步直到请求可以返回完整分页。未完成时不得返回部分统计或样本。"""
    requests = []
    synced = 0
    for _ in range(size):
        ms, page = request(client, LIST, owner)
        if not page.get("needs_sync"):
            requests.append({"ms": round(ms, 3), "synced": size})
            return requests, page
        assert not {"items", "groups", "total", "counts", "recent"}.intersection(page)
        assert page["total_records"] == size and synced < page["synced"] < size
        synced = page["synced"]
        requests.append({"ms": round(ms, 3), "synced": synced})
    raise AssertionError("归档未在有限同步次数内完成")


def benchmark(size, rounds, *, legacy_links=False):
    """独立工作区从冷缓存开始，所有热查询逐次核对期望集合。"""
    normal_limit = forecast_archive.MAX_RECORDS
    with tempfile.TemporaryDirectory(prefix="review-bench-") as folder, console(Path(folder)) as (server, client), \
            patch.object(forecast_archive, "MAX_RECORDS", max(size, normal_limit)):
        owner, peer = (server.engine.memory.create_owner() for _ in range(2))
        start = perf_counter_ns()
        rows = seed(server.store, owner["owner"], size, legacy_links=legacy_links)
        report = {"size": size, "extended": size > normal_limit, "setup_ms": round(elapsed_ms(start), 3),
                  "legacy_links": legacy_links,
                  "counts": Counter(row[1] for row in rows)}
        print(f"{size} 条合成预测已就绪，开始查询", file=sys.stderr, flush=True)
        cold, home = request(client, SUMMARY, owner)
        if home.get("needs_sync"):
            assert "counts" not in home and "recent" not in home
        else:
            verify("summary", home, rows)
        initial, page = cold_list(client, owner, size)
        verify("list", page, rows)
        report["cold_http"] = {"summary_ms": round(cold, 3), "needs_sync": bool(home.get("needs_sync")),
                               "list_ms": round(sum(item["ms"] for item in initial), 3), "list_requests": initial}
        print(f"{size} 冷查询 {report['cold_http']}", file=sys.stderr, flush=True)
        due = [row for row in rows if row[1] == "due"]
        upper = max(row[3] for row in due)
        lower = upper - timedelta(days=44)
        multiple = [row for row in due if row[2] == "600001.SH" and lower <= row[3] <= upper]
        assert multiple
        detail = "/api/tasks/review-0/forecast"
        other_detail = client.get(detail, headers={**STANDARD, "X-Memory-Key": peer["key"]})
        cross_mode = client.get(LIST, headers={"X-Analysis-Mode": "professional", "X-Memory-Key": owner["key"]})
        assert other_detail.status_code == cross_mode.status_code == 403
        report["denied"] = {"other_owner_detail": other_detail.status_code, "professional_mode": cross_mode.status_code}
        cases = {
            "summary": (SUMMARY, rows), "list": (LIST, rows),
            "due": (LIST + "&state=due", due),
            "combined": (LIST + f"&state=due&subject=600001&start={lower}&end={upper}", multiple),
            "stats": (STATS, rows), "detail": (detail, rows), "peer": (LIST, []), "legacy": (LEGACY, rows),
        }
        report["combined_matches"] = len(multiple)
        if page["next_before"] is not None:
            cases["next"] = (LIST + "&before=" + str(page["next_before"]), rows)

        def run(name):
            path, expected = cases[name]
            ms, data = request(client, path, peer if name == "peer" else owner)
            verify(name, data, expected)
            return ms

        timings = {name: [] for name in cases}
        for i in range(rounds + 1):
            for name in reversed(cases) if i % 2 else cases:
                ms = run(name)
                if i:
                    timings[name].append(ms)
        report["warm_http"] = {name: summary(values) for name, values in timings.items()}
        print(f"{size} 热查询 {rounds} 轮通过，开始四路并发", file=sys.stderr, flush=True)
        report["sql_owner_ids_only"] = measure_sql(server.store, owner["owner"], rows, rounds)
        report["database_links"] = measure_links(server.store, owner["owner"], rows, rounds)
        report["aggregation_only"] = measure_aggregation(server.store, rows, rounds)
        jobs = ("summary", "due", "stats", "peer")
        gate = threading.Barrier(len(jobs), timeout=620)

        def simultaneous(name):
            gate.wait()
            return run(name)

        timings = {name: [] for name in jobs}
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            for _ in range(rounds):
                for name, ms in zip(jobs, pool.map(simultaneous, jobs), strict=True):
                    timings[name].append(ms)
        report["concurrent_http"] = {name: summary(values) for name, values in timings.items()}
        print(f"{size} 四路并发 {rounds} 轮通过", file=sys.stderr, flush=True)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, choices=(100, 1000, 10000, 20000), default=[100, 1000],
                        help="超过工作区容量的样本仅在隔离压测进程临时扩展归档数量上限")
    parser.add_argument("--rounds", type=int, default=20, help="预热一次后的采样轮数")
    parser.add_argument("--legacy-links", action="store_true", help="复测无独立归属回执的旧档案路径")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("采样轮数必须为正整数")
    if not __debug__:
        parser.error("请在启用断言的 Python 下执行")
    report = {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
              "logical_limit": forecast_archive.MAX_RECORDS, "rounds": args.rounds, "synthetic": True,
              "notes": "全新临时工作区，操作系统文件缓存不受控。HTTP 时长含回环传输与响应读取，不含 JSON 解码及断言。"
                       "四并发包含一个空身份。简单 SQL 只查任务标识，database_links 含鉴权、去重和档案关联。"
                       "P95 取升序第 ceil(0.95n) 项。",
              "results": [benchmark(size, args.rounds, legacy_links=args.legacy_links) for size in args.sizes]}
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
