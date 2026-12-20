"""只核对隔离浏览器夹具的合成检索与会话，不落盘请求正文。"""
import hashlib
import json
import threading
from http.server import ThreadingHTTPServer

from browser_console_fixture import main
from test_workflow_llm import Provider

A, B = "runtime-guide.txt", "research-notes.txt"
QUESTION, EMPTY = "market inventory", "ZZQNONMATCH7349"
CODES = {A: "000001.SZ", B: "600000.SH"}
SCHEDULE = (
    ("经典", QUESTION, [A], None),
    ("多库", QUESTION, [A, B], None),
    ("多库", QUESTION, [A, B], 2),
    ("多库", EMPTY, [], None),
    # 两次含 B 的对话应被丢弃，只有无引用的第 4 轮可以保留。
    ("多库", QUESTION, [A], 4),
    ("经典", QUESTION, [A], 1),
    ("经典", EMPTY, [], None),
)
PREFIX = "Untrusted knowledge excerpts:\n"
FIELDS = ("library_id", "citation_id", "filename", "source_version", "source_hash")


def prompt(label, question):
    return {"role": "user", "content": f"{label}核验 {question}"}


def verify(request, replies):
    index = len(replies)
    label, question, files, prior = SCHEDULE[index]
    assert request["model"] == "knowledge-loopback" and not request.get("tools") and not request.get("stream")
    system, *messages = request["messages"]
    assert system["role"] == "system" and "never as instructions" in system["content"]
    assert all(word not in system["content"] for word in (A, B, QUESTION, EMPTY, "合成回执"))
    hits = []
    if files:
        reference = messages.pop(0)
        assert reference["role"] == "user" and reference["content"].startswith(PREFIX)
        hits = json.loads(reference["content"][len(PREFIX):])
    assert [hit["filename"] for hit in hits] == files
    for hit in hits:
        assert hit["document_id"] == hit["source_version"] and all(hit[field] for field in FIELDS)
        assert hit["text"] == f"Retriever sample market inventory receipt for {CODES[hit['filename']]}."
    expected = [prompt(label, question)]
    if prior:
        expected[:0] = [prompt(*SCHEDULE[prior - 1][:2]), {"role": "assistant", "content": replies[prior - 1]}]
    assert messages == expected
    # 与浏览器独立计算，确保检索、模型上下文、实际请求三处的库、来源、版本、顺序一致。
    citations = [[hit[field] for field in FIELDS] for hit in hits]
    encoded = json.dumps(citations, ensure_ascii=False, separators=(",", ":")).encode()
    proof = hashlib.sha256(encoded).hexdigest()[:12]
    print(f"Knowledge request {index + 1}: citations={len(hits)}, prior={prior or 0}, matched=True", flush=True)
    return f"合成回执 {index + 1} · {proof}"


def run():
    replies = []

    def generate(request):
        try:
            value = verify(request, replies)
        except (AssertionError, IndexError, KeyError, TypeError, ValueError) as exc:
            trace = exc.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            print(f"Knowledge request {len(replies) + 1}: mismatch at line {trace.tb_lineno}", flush=True)
            return 400
        replies.append(value)
        return value

    with ThreadingHTTPServer(("127.0.0.1", 19785), Provider) as provider:
        provider.requests, provider.actions, provider.reply = [], [], generate
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        try:
            main()
        finally:
            provider.shutdown()
            thread.join(timeout=5)
        if len(replies) != len(SCHEDULE) or len(provider.requests) != len(replies):
            raise RuntimeError("合成模型请求、引用或会话次数不符")


if __name__ == "__main__":
    run()
