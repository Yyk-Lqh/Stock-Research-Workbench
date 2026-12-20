"""检查空画布首链发到回环模型的真实消息和结构。只记录匹配结果。"""
import json
import threading
from http.server import ThreadingHTTPServer

from test_workflow_llm import Provider

SAMPLES = (
    ("SYN001.SZ", "核对合成样本的收入来源"),
    ("SYN002.SZ", "校验错误类型"),
    ("SYN003.SZ", "复核修正后的样本"),
)
FIELDS = {"finding": "text", "score": "number", "reviewed": "boolean"}


def check_request(request, symbol, question):
    messages = request["messages"]
    user, marker, declarations = messages[-1]["content"].partition("\nReturn only a JSON object matching these fields: ")
    expected = [{"name": name, "type": kind, "required": True} for name, kind in FIELDS.items()]
    schema = {"type": "object", "required": list(FIELDS), "properties": {
        name: {"type": "string" if kind == "text" else kind} for name, kind in FIELDS.items()}}
    return (request["model"] == "fixture-node-chain" and not request.get("stream") and not request.get("tools")
            and request["temperature"] == 0.2 and request["max_tokens"] == 384
            and [item["role"] for item in messages] == ["system", "system", "user"]
            and messages[0]["content"].startswith("Return one JSON object.")
            and messages[1]["content"] == "只根据合成样本核对问题。"
            and user == f"证券代码 {symbol}\n研究问题 {question}" and bool(marker)
            and json.loads(declarations) == expected
            and request["response_format"] == {
                "type": "json_schema", "json_schema": {"name": "workflow_result", "schema": schema}})


def start_provider(server, port):
    provider = ThreadingHTTPServer(("127.0.0.1", port), Provider)
    provider.requests, provider.actions, provider.matched = [], [], []

    def reply(request):
        index = len(provider.matched)
        try:
            symbol, question = SAMPLES[index]
            matched = check_request(request, symbol, question)
        except (KeyError, IndexError, TypeError, ValueError):
            matched = False
        provider.matched.append(matched)
        if not matched:
            return 400
        return json.dumps({"finding": f"{symbol} · {question}", "score": "错误类型" if index == 1 else 0, "reviewed": False})

    provider.reply = reply
    server.store.put("models", {
        "name": "首链本地模型", "model": "fixture-node-chain", "provider": "openai_compatible",
        "api_key": "fixture-node-placeholder", "base_url": f"http://127.0.0.1:{provider.server_port}/v1",
        "workflow_capabilities": ["json_schema"], "parameters": {"max_tokens": 384},
        "input_usd_per_million": 0, "output_usd_per_million": 0, "retries": 0,
    })
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    return provider
