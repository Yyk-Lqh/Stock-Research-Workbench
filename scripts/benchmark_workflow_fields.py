"""Measure saved MCP field summaries in a disposable workspace without starting any service."""
import json
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from cryptography.fernet import Fernet

from stock_predict_mailer.control import analysis_tools, workflow_contract_history
from stock_predict_mailer.control.orchestrator import Orchestrator
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.control.workflow_chat import WorkflowChat


def measure(root, count, versions=20):
    store = Store(root, Fernet.generate_key())
    engine = Orchestrator(store)
    owner = engine.memory.create_owner()["owner"]
    chat = WorkflowChat(engine)
    service = store.put("mcp", {"name": "Fixture", "transport": "stdio", "command": sys.executable,
                                "args": ["-m", "stock_predict_mailer.control.mock_services"],
                                "allowed_tools": ["get_context"], "effects": {"get_context": "read"}})
    binding = service["id"] + ":get_context"
    settings = store.settings()
    settings["agents"]["main"]["tools"] = [binding]
    store.save_settings(settings)
    schema = {"type": "object", "properties": {f"field_{i:02}": {"type": "string", "default": "PRIVATE"}
                                               for i in range(count)}}
    tool = {"name": "get_context", "inputSchema": schema, "outputSchema": schema}
    token = analysis_tools.record_discovery(store, service, {"tools": [tool]})
    analysis_tools.review(store, service["id"], {"tools": ["get_context"], "discovery_token": token})
    graph = {"version": 2, "nodes": [
        {"id": "start", "data": {"type": "input", "label": "标的输入", "config": {"fields": [{"name": "args", "type": "object", "required": True}]}}},
        {"id": "read", "data": {"type": "tool", "label": "资料查询", "config": {"binding": binding, "source": "start.args"}}},
        {"id": "out", "data": {"type": "output", "label": "研究结果", "config": {"source": "read.value", "format": "json"}}}],
        "edges": [{"source": "start", "target": "read"}, {"source": "read", "target": "out"}]}
    saved, times = {}, []
    for i in range(versions):
        body = {"name": f"资料查询 {i}", "graph": graph, "base_revision": saved.get("revision")}
        start = perf_counter()
        saved = chat.save(owner, body, flow_id=saved.get("id"))
        times.append((perf_counter() - start) * 1000)
    with store.db() as con:
        rows = [body for (body,) in con.execute("SELECT body FROM state WHERE id GLOB 'workflow-fields-v1:*'")]
    sizes = [len(body.encode()) for body in rows]
    assert len(rows) == versions and max(sizes) <= workflow_contract_history.MAX_BYTES
    assert all("PRIVATE" not in body for body in rows)
    for body in rows:
        item, = json.loads(body).values()
        for side in ("input", "output"):
            assert len(item[side]["fields"]) == min(count, workflow_contract_history.MAX_FIELDS)
            assert item[side]["limited"] == (count > workflow_contract_history.MAX_FIELDS)
    return {"fields_per_side": count, "versions": versions, "total_json_bytes": sum(sizes),
            "max_json_bytes": max(sizes), "median_save_ms": round(statistics.median(times), 2)}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps([measure(Path(directory) / str(n), n) for n in (1, 20, 40)], indent=2))
