"""Durable, encrypted checkpoints for a workflow awaiting human input."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace

from cryptography.fernet import InvalidToken

from ..agent_service.contracts import ServiceError, instant, utcnow
from ..agent_service.input_evidence import fingerprint
from ..core import digest
from . import prediction_review, workflow_delivery
from .modes import PROFESSIONAL, task_mode


def _invalid():
    return ServiceError("WORKFLOW_CHECKPOINT_INVALID", "人工介入检查点与本次运行不一致，已停止恢复")


def _checked_values(pending, state, response, *, legacy=False):
    """Confirm that a stored reply still satisfies this form before resuming its route."""
    from .workflow_values import bind_fields

    action = response.get("@action")
    values = {key: value for key, value in response.items() if key != "@action"}
    if "actions" in state:
        if action == "timeout":
            if values:
                raise _invalid()
            return response
        if not any(item["id"] == action for item in state["actions"]):
            raise _invalid()
        dialog = state.get("dialog")
        if legacy and action == "send" and dialog in (*workflow_delivery.DIALOGS, prediction_review.DIALOG):
            raise ServiceError("WORKFLOW_CHECKPOINT_INVALID", "旧版投递确认无法核对所属请求，已停止投递。请重新运行并确认")
        if action == "skip" and dialog == workflow_delivery.RECIPIENT:
            if values:
                raise _invalid()
            return response
    elif "@action" in response:
        raise _invalid()
    try:
        fields = state["fields"]
        # Acceptance already resolved defaults. An explicitly cleared optional field stays absent.
        provided = {item["name"]: None for item in fields}
        provided.update(values)
        if bind_fields(fields, provided, pending.node) != values:
            raise _invalid()
        if len(json.dumps(values, ensure_ascii=False, allow_nan=False).encode()) > 4000:
            raise _invalid()
    except (ServiceError, KeyError, TypeError, ValueError, RecursionError):
        raise _invalid() from None
    return response


@dataclass(frozen=True)
class PendingInput:
    task: str
    request_id: str
    node: str
    expires: float
    checkpoint: bytes
    response: bytes | None

    def scope(self):
        return self.task, self.request_id, self.node, self.expires

    def row(self):
        return *self.scope(), self.checkpoint, self.response


class WorkflowPauses:
    _columns = "task,request_id,node,expires,checkpoint,response"
    _match = "task=? AND request_id=? AND node=? AND expires=? AND checkpoint=? AND response IS ?"

    def __init__(self, store):
        self.store = store
        with store.db() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS workflow_pauses (
                task TEXT PRIMARY KEY, request_id TEXT NOT NULL, node TEXT NOT NULL,
                expires REAL NOT NULL, checkpoint BLOB NOT NULL, response BLOB)""")
            con.execute("""DELETE FROM workflow_pauses WHERE NOT EXISTS (
                SELECT 1 FROM tasks WHERE tasks.id=workflow_pauses.task
                AND CASE WHEN json_valid(tasks.body) THEN json_extract(tasks.body,'$.status.state') END
                    IN ('submitted','working'))""")

    def _seal(self, value):
        return self.store.cipher.encrypt(json.dumps(value, ensure_ascii=False, allow_nan=False).encode())

    def _open(self, value):
        try:
            result = json.loads(self.store.cipher.decrypt(value))
        except (InvalidToken, ValueError, TypeError, RecursionError):
            raise ServiceError("WORKFLOW_CHECKPOINT_INVALID", "人工介入检查点无法读取") from None
        if not isinstance(result, dict) or not isinstance(value, bytes):
            raise _invalid()
        return result

    @staticmethod
    def _binding(con, pending, state):
        # Use the execution snapshot. Editing the saved definition while waiting is allowed.
        row = con.execute("""SELECT t.body,m.owner,m.conversation FROM tasks t
            JOIN memory_tasks m ON m.task=t.id WHERE t.id=?""", (pending.task,)).fetchone()
        if not row:
            raise _invalid()
        body, owner, conversation = row
        try:
            task = json.loads(body)
            request, runner = state["request"], state["runner"]
            spec = task["metadata"]["workflow"]
            if (task["id"] != pending.task or task["status"]["state"] not in ("submitted", "working")
                    or task_mode(task) != PROFESSIONAL or request["_mode"] != PROFESSIONAL
                    or not owner or request["_owner"] != owner or (request.get("conversation_id") or "") != conversation):
                raise _invalid()
            node = next(item["data"] for item in spec["graph"]["nodes"] if item["id"] == pending.node)
            if state.get("dialog") == prediction_review.DIALOG:
                if node["type"] != "delivery" or runner["node"] != pending.node:
                    raise _invalid()
            else:
                index = runner["index"]
                if (node["type"] != "human" or type(index) is not int or index < 0
                        or spec["order"][index] != pending.node
                        or any(state.get(key) != node["config"].get(key) for key in ("fields", "actions", "dialog"))):
                    raise _invalid()
            if state["version"] == 1:
                # Old records predate the binding. Check the event written in the same transaction.
                event_row = con.execute("""SELECT body FROM task_events WHERE task_id=?
                    AND CASE WHEN json_valid(body) THEN json_extract(body,'$.status')='needs_input' END
                    ORDER BY seq DESC LIMIT 1""",
                                        (pending.task,)).fetchone()
                event = json.loads(event_row[0])
                if (event["request_id"] != pending.request_id or event["step"] != pending.node
                        or event["expires_at"] != pending.expires
                        or any(event.get(key) != state.get(key) for key in ("fields", "actions", "dialog"))
                        or instant(event["timestamp"]).timestamp() != state["paused_at"]):
                    raise _invalid()
            return fingerprint([pending.scope(), owner, conversation, spec])
        except (AttributeError, IndexError, KeyError, StopIteration, TypeError, ValueError, RecursionError, ServiceError):
            raise _invalid() from None

    @staticmethod
    def _event(con, tid, when, **event):
        con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (
            tid, json.dumps({"kind": "step", "timestamp": when, **event}, ensure_ascii=False)))

    def get(self, tid):
        with self.store.db() as con:
            row = con.execute(f"SELECT {self._columns} FROM workflow_pauses WHERE task=?", (tid,)).fetchone()
        return PendingInput(*row) if row else None

    def ids(self):
        with self.store.db() as con:
            return {tid for (tid,) in con.execute("SELECT task FROM workflow_pauses")}

    def expired(self, now):
        with self.store.db() as con:
            return [PendingInput(*row) for row in con.execute(
                f"SELECT {self._columns} FROM workflow_pauses WHERE response IS NULL AND expires<=?", (now,))]

    def ready(self):
        with self.store.db() as con:
            return [PendingInput(*row) for row in con.execute(
                f"SELECT {self._columns} FROM workflow_pauses WHERE response IS NOT NULL")]

    def park(self, tid, request_id, node, label, config, checkpoint, now):
        deadline = now.timestamp() + config["wait_seconds"]
        if "expires_at" in config:
            deadline = min(deadline, config["expires_at"])
        form = {"actions": config["actions"], "prompt": config["prompt"]} if "actions" in config else {}
        dialog = {"dialog": config["dialog"]} if "dialog" in config else {}
        state = {**checkpoint, "version": 2, "paused_at": now.timestamp(), "fields": config["fields"], **form, **dialog}
        pending = PendingInput(tid, request_id, node, deadline, b"", None)
        with self.store.db() as con:
            con.execute("BEGIN IMMEDIATE")
            state["binding"] = self._binding(con, pending, state)
            con.execute("INSERT INTO workflow_pauses VALUES (?,?,?,?,?,NULL)", (*pending.scope(), self._seal(state)))
            self._event(con, tid, now.isoformat(), step=node, label=label, status="needs_input", request_id=request_id,
                        prompt=config["prompt"], fields=config["fields"], wait_seconds=config["wait_seconds"],
                        **({"actions": form["actions"]} if form else {}), **dialog,
                        expires_at=deadline)

    def checkpoint(self, pending):
        with self.store.db() as con:
            return self._checkpoint(con, pending)

    def _checkpoint(self, con, pending):
        value = self._open(pending.checkpoint)
        if type(value.get("version")) is not int or value["version"] not in (1, 2):
            raise ServiceError("WORKFLOW_CHECKPOINT_INVALID", "人工介入检查点版本不受支持")
        binding = self._binding(con, pending, value)
        if value["version"] == 2 and value.get("binding") != binding:
            raise _invalid()
        return value

    @staticmethod
    def _reply_binding(pending):
        return fingerprint([pending.scope(), digest(pending.checkpoint)])

    def response(self, pending):
        response = self._open(pending.response)
        state = self._open(pending.checkpoint)
        if "@checkpoint" not in response and state.get("version") == 1:
            return _checked_values(pending, state, response, legacy=True)
        if response.get("@checkpoint") != self._reply_binding(pending) or not isinstance(response.get("values"), dict):
            raise _invalid()
        return _checked_values(pending, state, response["values"])

    def _record(self, pending, values):
        if pending.response is not None:
            return None
        response = self._seal({"@checkpoint": self._reply_binding(pending), "values": values})
        with self.store.db() as con:
            changed = con.execute(f"UPDATE workflow_pauses SET response=? WHERE {self._match}",
                                  (response, *pending.row())).rowcount
            if changed:
                self._checkpoint(con, pending)  # Roll back if ownership or the frozen run changed before acceptance.
        return replace(pending, response=response) if changed else None

    def accept(self, pending, values, now):
        accepted = self._record(pending, values) if pending.expires > now else None
        if not accepted:
            raise ServiceError("WORKFLOW_CONFLICT", "此节点已处理或本次运行已停止", True)
        return accepted

    def timeout(self, pending, now):
        return self._record(pending, {"@action": "timeout"}) if pending.expires <= now else None

    def claim(self, pending):
        if pending.response is None:
            return False
        try:
            with self.store.db() as con:
                if not con.execute(f"DELETE FROM workflow_pauses WHERE {self._match}", pending.row()).rowcount:
                    return False
                self._checkpoint(con, pending)
                self.response(pending)
        except ServiceError:
            # Roll back the claim. Maintenance will record the error on the current row.
            return False
        return True

    def finish(self, pending, task, state, error=None):
        now = utcnow().isoformat()
        if error and error.code == "WORKFLOW_INPUT_TIMEOUT" and pending.response is not None:
            return task
        with self.store.db() as con:
            if not con.execute(f"DELETE FROM workflow_pauses WHERE {self._match}", pending.row()).rowcount:
                return task
            row = con.execute("SELECT body FROM tasks WHERE id=?", (pending.task,)).fetchone()
            if not row:
                return task
            task = json.loads(row[0])
            if task["status"]["state"] not in ("submitted", "working"):
                return task
            task["status"] = {"state": state, "timestamp": now}
            metadata = task.setdefault("metadata", {})
            if error:
                metadata["error"] = error.as_dict()["error"]
            try:
                label = next(item["data"]["label"] for item in metadata["workflow"]["graph"]["nodes"] if item["id"] == pending.node)
            except (KeyError, TypeError, StopIteration):
                label = pending.node
            con.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), pending.task))
            self._event(con, pending.task, now, step=pending.node, label=label, status=state,
                        code=error.code if error else "CANCELLED")
        return task
