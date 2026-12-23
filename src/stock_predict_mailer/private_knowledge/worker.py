"""Independent import service with an OS lock and durable checkpoints."""
from __future__ import annotations

import math
import os
import socket
import threading
import time
from functools import partial

from ..agent_service.contracts import ServiceError, utcnow
from ..core import Config
from ..delivery import process_lock
from ..naming import env
from ..operations.components import Component
from .service import Knowledge, PendingFailure

# Idle beats are throttled to this interval. The console treats WORKER_STALE (90s) as
# gone, so six misses in a row would be needed before a healthy worker looks dead.
BEAT_EVERY = 10.0


def _retry_write(component, once, action, kb=None):
    attempts = 0
    while not component.should_stop():
        try:
            return action()
        except ServiceError as exc:
            attempts += 1
            if exc.code != "BUSY" or not exc.retryable or (once and attempts >= 3):
                raise
            if isinstance(exc, PendingFailure) and kb is not None:
                # Retry only this exact failure record. Restarting the entire
                # queue could claim the next job or disrupt another importer.
                action = partial(kb.mark_failed, *exc.record)
            if component.wait(min(5., .25 * 2 ** min(attempts - 1, 5))):
                break
    return None


def run(root, *, once=False, poll=2, runtime_id=None, require_embeddings=True):
    from ..control.memory import Memory
    from ..control.store import Store

    if not math.isfinite(poll) or not .1 <= poll <= 60:
        raise ServiceError("INVALID_INPUT", "poll 须为 .1 至 60 秒")
    config = {"poll_seconds": poll, "once": once, "vault_mode": "production" if env("MASTER_KEY") else "development"}
    with Component(root, "knowledge_worker", config, instance=runtime_id) as component:
        with process_lock(Config(root / "private-knowledge")):
            if component.should_stop():
                return 0
            store = Store(root)
            Memory(store)
            kb = _retry_write(component, once, lambda: Knowledge(store, require_embeddings=require_embeddings))
            if kb is None or component.should_stop():
                return 0
            host, pid, started = socket.gethostname(), os.getpid(), utcnow().isoformat()
            counter, last = {"processed": 0}, {"at": 0.0, "state": None, "current": None}
            finished, beat_lock = threading.Event(), threading.Lock()

            def beat(state, current=None, force=False):
                with beat_lock:
                    write_beat(state, current, force)

            def write_beat(state, current, force):
                moment = time.monotonic()
                if not force and state == last["state"] and current == last["current"] and moment - last["at"] < BEAT_EVERY:
                    return
                last.update(at=moment, state=state, current=current)
                try:
                    kb.heartbeat(host, pid, state=state, current=current, processed=counter["processed"], started=started)
                except Exception:
                    # Display beats do not invalidate completed work. Component
                    # retains the authoritative identity and cooperative stop fence.
                    pass

            def refresh():
                # A large import can spend several heartbeat intervals inside a
                # single parser or model request. Keep the latest claim visible.
                while not finished.wait(BEAT_EVERY):
                    with beat_lock:
                        if last["state"] in ("idle", "busy"):
                            write_beat(last["state"], last["current"], True)

            reporter = threading.Thread(target=refresh, daemon=True, name="knowledge-heartbeat")
            reporter.start()
            try:
                _retry_write(component, once, kb.recover)
                failed = False
                beat("idle", force=True)
                component.phase("idle")
                while not component.should_stop():
                    component.phase("busy")
                    if component.should_stop():
                        break
                    result = _retry_write(component, once, lambda: kb.process_one(on_start=lambda did: beat("busy", did)), kb)
                    component.phase("idle")
                    if result is not None:
                        counter["processed"] += 1
                        failed = failed or result["status"] == "failed"
                    beat("idle")
                    if result is None:
                        if once:
                            return 2 if failed else 0
                        component.wait(poll)
                return 2 if failed else 0
            finally:
                finished.set()
                reporter.join()
                beat("stopped", force=True)
