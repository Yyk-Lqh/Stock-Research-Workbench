"""同名节点和编辑期间生成任务的独立回环服务，日志只记录合成调用类别。"""
import json
import threading
from http.server import ThreadingHTTPServer

from browser_console_fixture import main
from test_workflow_llm import Provider


def generate(request):
    if request["model"] != "editor-model" or request.get("tools") or request.get("stream"):
        return 400
    text = request["messages"][-1]["content"]
    for part in ("甲", "乙"):
        if text.startswith(f"{part}段核对 同名来源核验\n"):
            return json.dumps({"rating": f"结论{part}"})
    if text.startswith("甲段核对 同名来源核验 · 第二版本\n"):
        return json.dumps({"rating": "第二版结论甲"})
    if text.startswith("Return a Draft 2020-12 JSON Schema") and "要求最新市场状态" in text:
        return json.dumps({"type": "object", "properties": {"market_state": {"type": "string"}}})
    if text.startswith("Rewrite the supplied prompt"):
        return "来自回环服务的旧版提示词"
    return 400


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 19781), Provider) as provider:
        provider.requests, provider.actions, provider.reply = [], [], generate
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        try:
            main()
        finally:
            provider.shutdown()
            thread.join(timeout=5)
        print(f"Editor loopback requests: {len(provider.requests)}")
        if len(provider.requests) != 13:
            raise RuntimeError("需收到三次整图各两次同名节点执行和七次编辑生成调用")
