"""Immutable local forecast records and evidence-based maturity evaluations."""
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

from ..core import Config, atomic_create
from ..delivery import process_lock
from ..lock_files import UnsafeLockFile
from .contracts import ServiceError, decode, instant, keys, prediction, utcnow
from .forecast_contracts import MARKET_PREFIX, check_market_evidence, definition, forecast_id, observation, registration, score
from .input_evidence import canonical, fingerprint

KEY = re.compile("[a-f0-9]{64}")
MAX_FILE = 1024 * 1024
MAX_RECORDS = 1000
MAX_EVALUATIONS = 32
MAX_READ = 16 * 1024 * 1024


def fail(code, message):
    raise ServiceError(code, message)


def seal(value):
    return {**value, "integrity_id": fingerprint(value)}


def archive_storage_root(root):
    """Use the same local I/O paths for forecast writers, readers and backup.

    Only called with resolved roots. Keep the configured path and writer lock
    in the normal namespace. Two digest filenames can exceed Windows MAX_PATH
    while the workspace, database and lock still fit comfortably.
    """
    if os.name == "nt" and root.is_absolute() and len(root.drive) == 2:
        suffix = len("/forecasts/evaluations/") + 64 + 1 + 64 + len(".json")
        if len(str(root).encode("utf-16-le", "surrogatepass")) // 2 + suffix >= 260:
            return Path("\\\\?\\" + str(root))
    return root


def history_id(evaluations):
    """Identify the exact immutable revisions visible to a preview."""
    return fingerprint(sorted(item["integrity_id"] for item in evaluations))


def check_entry(info, *, directory=False):
    """Use one no-follow stat for the file type and Windows reparse flags."""
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not valid or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        fail("FORECAST_PATH", "归档路径只允许普通目录或文件，不跟随链接或重解析点")


class ForecastArchive:
    def __init__(self, workspace):
        self.root = Path(workspace).resolve()
        self._storage = archive_storage_root(self.root)
        self.read_bytes = 0
        self.next_evaluation_at = None

    def _directory(self, *parts, create=False):
        path = self._storage
        for part in (None, "forecasts", *parts):
            if part is not None:
                path /= part
            try:
                info = path.lstat()
            except FileNotFoundError:
                if not create:
                    continue
                path.mkdir(parents=True, exist_ok=True)
                info = path.lstat()
            check_entry(info, directory=True)
        return path

    def _path(self, key, evaluation=None, create=False):
        if not isinstance(key, str) or not KEY.fullmatch(key) or (evaluation is not None and (not isinstance(evaluation, str) or not KEY.fullmatch(evaluation))):
            fail("INVALID_INPUT", "预测/评估标识必须为 64 位摘要")
        return (self._directory("records", create=create) / (key + ".json") if evaluation is None else
                self._directory("evaluations", key, create=create) / (evaluation + ".json"))

    def _read(self, path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            fail("FORECAST_NOT_FOUND", "预测或评估记录不存在")
        check_entry(info)
        if info.st_size > MAX_FILE:
            fail("FORECAST_LIMIT", "归档文件超过 1 MiB")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
        self.read_bytes += len(raw)
        if len(raw) > MAX_FILE or self.read_bytes > MAX_READ:
            fail("FORECAST_LIMIT", "归档读取超过大小预算")
        try:
            value = decode(raw)
            if not isinstance(value, dict) or value.get("integrity_id") != fingerprint({k: v for k, v in value.items() if k != "integrity_id"}):
                raise ValueError()
            return value
        except (ServiceError, ValueError, TypeError, KeyError):
            fail("FORECAST_CORRUPT", "归档记录损坏或摘要不符")

    def _record(self, key):
        value = self._read(self._path(key))
        try:
            value = registration(value)
            if key != value["forecast_id"]:
                raise ValueError()
            return value
        except (ServiceError, ValueError, TypeError, KeyError):
            fail("FORECAST_CORRUPT", "归档预测或事前定义不符合契约")

    def _entries(self, folder, limit):
        # Path.glob can turn a denied or incomplete scan into an empty history.
        # Only a missing directory at open time denotes a new archive.
        result = []
        try:
            try:
                entries = os.scandir(folder)
            except FileNotFoundError:
                return []
            with entries as scan:
                for entry in scan:
                    if not os.path.normcase(entry.name).endswith(".json"):
                        continue
                    if not KEY.fullmatch(entry.name[:-5]):
                        fail("FORECAST_PATH", "归档中存在未知 JSON 文件名")
                    result.append(folder / entry.name)
                    if len(result) > limit:
                        fail("FORECAST_LIMIT", "归档条数超过读取上限")
        except OSError:
            fail("FORECAST_BUSY", "无法完整读取预测归档目录，请检查文件权限后重试")
        return sorted(result)

    @contextmanager
    def _writer(self):
        try:
            with process_lock(Config(self.root)):
                yield
        except UnsafeLockFile:
            fail("FORECAST_PATH", "工作区写锁不是安全的普通文件")
        except RuntimeError:
            fail("FORECAST_BUSY", "工作区存在另一个写入操作")

    def _publish(self, path, value):
        payload = canonical(value)
        if len(payload) > MAX_FILE:
            fail("FORECAST_LIMIT", "待保存记录超过 1 MiB")
        try:
            atomic_create(path, payload)
        except OSError:
            fail("FORECAST_PUBLISH", "无法安全发布不可覆盖的归档")

    def register(self, raw_prediction, raw_definition, *, now=None):
        self.read_bytes = 0
        now = instant((now or utcnow()).isoformat())
        # Clone and bound input before retaining nested dictionaries.
        p = prediction(decode(canonical(raw_prediction)), now=now)
        d = definition(decode(canonical(raw_definition)), p, now)
        key = forecast_id(p)
        content_id = fingerprint({"prediction": p, "definition": d})
        with self._writer():
            path = self._path(key)
            if os.path.lexists(path):
                existing = self._record(key)
                if existing["content_id"] != content_id:
                    fail("FORECAST_CONFLICT", "同一预测身份已有不同预测或评价定义，请使用新的预测 ID")
                return {"created": False, "record": existing}
            if len(self._entries(self._directory("records"), MAX_RECORDS)) >= MAX_RECORDS:
                fail("FORECAST_LIMIT", "预测归档已满")
            record = seal({"schema_version": "1", "forecast_id": key, "registered_at": now.isoformat(),
                           "prediction": p, "definition": d, "content_id": content_id})
            self._publish(self._path(key, create=True), record)
            return {"created": True, "record": record}

    def _as_of(self, as_of, now):
        now = instant((now or utcnow()).isoformat())
        at = instant(as_of) if as_of is not None else now
        if at > now:
            fail("INVALID_INPUT", "评估/查询截止时间不能晚于现在")
        return at, now

    def _evaluations(self, record, at):
        folder = self._directory("evaluations", record["forecast_id"])
        result = []
        # Internal expiry for the current read only. A cached projection must
        # be recomputed when a later receipt becomes visible, even without I/O.
        self.next_evaluation_at = None
        for path in self._entries(folder, MAX_EVALUATIONS):
            value = self._evaluation(path, record)
            evaluated = instant(value["evaluated_at"])
            if evaluated <= at:
                result.append(value)
            elif self.next_evaluation_at is None or evaluated < self.next_evaluation_at:
                self.next_evaluation_at = evaluated
        return sorted(result, key=lambda r: (instant(r["evaluated_at"]), r["evaluation_id"]))

    def _evaluation(self, path, record):
        value = self._read(path)
        try:
            fields = ("schema_version", "evaluation_id", "forecast_id", "forecast_content_id", "observation",
                      "metrics", "as_of", "evaluated_at", "integrity_id")
            if value.get("schema_version") == "2":
                fields += ("market_evidence",)
            elif value.get("schema_version") != "1":
                raise ValueError()
            keys(value, fields)
            actual = observation(value["observation"], record)
            if "market_evidence" in value:
                check_market_evidence(value["market_evidence"], actual, instant(value["evaluated_at"]))
            key = fingerprint({"forecast_content_id": record["content_id"], "observation": actual})
            if (value["forecast_id"] != record["forecast_id"] or value["forecast_content_id"] != record["content_id"]
                    or value["evaluation_id"] != key or path.stem != key
                    or canonical(value["metrics"]) != canonical(score(record, actual))
                    or not instant(record["registered_at"]) <= instant(value["as_of"]) <= instant(value["evaluated_at"])
                    or instant(actual["available_at"]) > instant(value["as_of"])):
                raise ValueError()
            return value
        except (ServiceError, ValueError, KeyError, TypeError):
            fail("FORECAST_CORRUPT", "评估记录与事前预测或观测不匹配")

    def _view(self, record, at):
        evaluations = self._evaluations(record, at)
        return {"record": record, "as_of": at.isoformat(), "evaluations": evaluations,
                "state": "evaluated" if evaluations else "due" if at >= instant(record["definition"]["target_at"]) else "pending"}

    def show(self, key, *, as_of=None, now=None):
        self.read_bytes = 0
        at, _ = self._as_of(as_of, now)
        record = self._record(key)
        if instant(record["registered_at"]) > at:
            fail("FORECAST_NOT_YET_REGISTERED", "截止时点该预测尚未注册")
        return self._view(record, at)

    def listing(self, *, as_of=None, now=None, limit=50, offset=0):
        self.read_bytes = 0
        if type(limit) is not int or not 1 <= limit <= 100:
            fail("INVALID_INPUT", "列表数量必须为 1 至 100")
        if type(offset) is not int or not 0 <= offset <= MAX_RECORDS:
            fail("INVALID_INPUT", "列表偏移无效")
        at, _ = self._as_of(as_of, now)
        records = [self._record(path.stem) for path in self._entries(self._directory("records"), MAX_RECORDS)]
        records = sorted((r for r in records if instant(r["registered_at"]) <= at), key=lambda r: (r["registered_at"], r["forecast_id"]), reverse=True)
        values = [self._view(record, at) for record in records[offset:offset + limit]]
        return {"as_of": at.isoformat(), "total": len(records), "returned": len(values), "records": values, "offset": offset,
                "next_offset": offset + len(values) if offset + len(values) < len(records) else None}

    def evaluate(self, key, raw_observation=None, *, as_of=None, now=None, dry_run=False,
                 expected_record_id=None, expected_history_id=None, market_evidence=None):
        self.read_bytes = 0
        if type(dry_run) is not bool:
            fail("INVALID_INPUT", "dry_run 必须为布尔值")
        fixed_time = now is not None
        at, now = self._as_of(as_of, now)
        record = self._record(key)
        if expected_record_id is not None and record["integrity_id"] != expected_record_id:
            fail("FORECAST_CONFLICT", "预测快照发生变化，请重新校验观测")
        if instant(record["registered_at"]) > at:
            fail("FORECAST_NOT_YET_REGISTERED", "截止时点该预测尚未注册")
        result = {"forecast_id": key, "as_of": at.isoformat(), "persisted": False, "synthetic": record["prediction"]["synthetic"],
                  "limitations": ["来源及其时间为提供方声明，未独立认证；这些指标不代表交易收益或置信度校准。"]}
        if at < instant(record["definition"]["target_at"]):
            return {**result, "state": "not_due"}
        if raw_observation is None:
            return {**result, "state": "awaiting_observation"}
        actual = observation(decode(canonical(raw_observation)), record)
        if instant(actual["available_at"]) > at:
            return {**result, "state": "awaiting_observation"}
        # Collection time belongs to the first saved receipt, not to the
        # identity of the price. A repeated lookup reuses the original file.
        evaluation_id = fingerprint({"forecast_content_id": record["content_id"], "observation": actual})
        data = {"schema_version": "1", "evaluation_id": evaluation_id, "forecast_id": key,
                "forecast_content_id": record["content_id"], "as_of": at.isoformat(), "evaluated_at": now.isoformat(),
                "observation": actual, "metrics": score(record, actual)}
        if market_evidence is not None:
            evidence = decode(canonical(market_evidence))
            check_market_evidence(evidence, actual, now)
            data.update(schema_version="2", market_evidence=evidence)
        elif actual["source"].startswith(MARKET_PREFIX):
            fail("INVALID_INPUT", "授权日线须通过控制台核对并确认，手动录入须注明自己的来源")
        value = seal(data)
        if dry_run:
            return {**result, "state": "evaluated", "evaluation": value}
        with self._writer():
            if self._record(key)["integrity_id"] != record["integrity_id"]:
                fail("FORECAST_CONFLICT", "计算期间事前记录发生变化")
            path = self._path(key, evaluation_id)
            if os.path.lexists(path):
                value = self._evaluation(path, record)
                # Another request may have committed after this one started.
                # Recheck at the lock, preserving an explicit historical clock.
                if instant(value["evaluated_at"]) > (now if fixed_time else utcnow()):
                    fail("FORECAST_CONFLICT", "已有回执的保存时间晚于当前时点，请核对工作区时间")
            else:
                if expected_history_id is not None:
                    existing = self._evaluations(record, now)
                    if self.next_evaluation_at is not None or history_id(existing) != expected_history_id:
                        fail("FORECAST_CONFLICT", "评价历史已有变化，请刷新查看回执并重新预览")
                if len(self._entries(self._directory("evaluations", key), MAX_EVALUATIONS)) >= MAX_EVALUATIONS:
                    fail("FORECAST_LIMIT", "此预测的评估修订数量已满")
                self._publish(self._path(key, evaluation_id, create=True), value)
        return {**result, "state": "evaluated", "persisted": True, "evaluation": value}
