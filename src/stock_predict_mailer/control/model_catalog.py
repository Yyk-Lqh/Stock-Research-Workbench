"""Configured model readiness and revision-bound connection receipts."""

import asyncio
import json

from ..agent_service.contracts import ServiceError, utcnow
from . import workflow_deepseek


def receipt(store, profile):
    with store.db() as con:
        row = con.execute("SELECT body FROM state WHERE id=?", ("model-test:" + profile["id"],)).fetchone()
    value = json.loads(row[0]) if row else None
    if value and value["config_revision"] == profile.get("config_revision"):
        return value
    return None


def save_receipt(store, profile, result=None, error=None):
    """Preserve the last completed diagnostic for exactly the tested revision."""
    value = {
        "config_revision": profile.get("config_revision"),
        "tested_at": utcnow().isoformat(),
        "status": "failed" if error else result["status"],
        "code": error.code if error else None,
        "message": error.message if error else result["message"],
        "capabilities": [] if error else result.get("verified_capabilities", []),
        "checks": {} if error else result.get("checks", {}),
    }
    with store.lock, store.db() as con:
        current = con.execute("SELECT body FROM profiles WHERE kind='models' AND id=?", (profile["id"],)).fetchone()
        if not current or json.loads(current[0]).get("config_revision") != profile.get("config_revision"):
            raise ServiceError("CONFIG_CONFLICT", "测试期间模型配置已有更新，请刷新后重试")
        con.execute("INSERT OR REPLACE INTO state VALUES (?,?)", ("model-test:" + profile["id"], json.dumps(value)))
    return value


def issue(profile, test=None, *, purpose="chat"):
    if not profile["enabled"]:
        return "SERVICE_DISABLED", "模型已停用，请重新选择或在模型服务启用"
    if profile["provider"] == "openai_compatible":
        if not profile["has_secret"]:
            return "AUTH_FAILED", "缺少模型 API Key，请在模型服务配置"
        if any(profile.get(field) is None for field in ("input_usd_per_million", "output_usd_per_million")):
            return "PRICE_REQUIRED", "缺少输入或输出报价，无法计算预算"
        if test and test["code"] in ("AUTH_FAILED", "MODEL_NOT_FOUND"):
            return test["code"], test["message"]
    if profile["provider"] == "ollama":
        if not test:
            return "MODEL_UNVERIFIED", "请先测试本机模型的连接与能力"
        if test["status"] == "failed":
            return test["code"], test["message"]
        if purpose == "knowledge_answer":
            # Receipts from before the dedicated probe allowed an analysis model
            # to answer. A fresh result, including a failure, replaces that grant.
            capabilities = test["capabilities"]
            checks = test.get("checks", {})
            if "knowledge_answer" not in checks and {"analysis", "chat"}.issubset(capabilities):
                return None
            if (checks.get("knowledge_answer", {}).get("status") != "ok"
                    or not {"knowledge_answer", "chat"}.issubset(capabilities)):
                return "PARAMETER_UNSUPPORTED", "该模型尚未通过带引用的知识库问答测试，请在模型服务中测试连接"
        if purpose not in test["capabilities"]:
            return "PARAMETER_UNSUPPORTED", "该模型尚未通过普通分析的结构化输出测试"
    return None


def effective(store, profile, *, purpose="chat", testing=False):
    test = receipt(store, profile) if not testing and profile["provider"] != "mock" else None
    unavailable = issue(profile, test, purpose=purpose) if not testing else None
    if unavailable:
        raise ServiceError(*unavailable)
    if "workflow_capabilities" not in profile:
        profile = {**profile, "workflow_capabilities": []}
    if purpose == "knowledge_answer" and profile["provider"] == "ollama":
        # The answer format is scoped to this adapter and revision. It never
        # enables native schema generation on a workflow or ordinary chat.
        answer = (test or {}).get("checks", {}).get("knowledge_answer", {})
        if testing or "format" in answer:
            use_schema = testing or answer["format"] == "json_schema"
            return {**profile, "workflow_capabilities": ["json_schema"] if use_schema else []}
    if test and profile["provider"] == "ollama":
        return {**profile, "workflow_capabilities": [
            cap for cap in profile["workflow_capabilities"] if cap in test["capabilities"]
        ]}
    return profile


async def analysis_entries(store):
    from .ollama_models import discover

    profiles = store.list("models")
    urls = {profile["base_url"] for profile in profiles if profile["provider"] == "ollama" and profile["enabled"]}
    async def check(url):
        try:
            result = await discover(url)
        except ServiceError as exc:
            return exc.message
        return {item["model"] for item in result["models"]}

    health = dict(zip(urls, await asyncio.gather(*(check(url) for url in urls)), strict=True))
    entries = []
    for profile in profiles:
        test = receipt(store, profile)
        chat = issue(profile, test)
        analysis = issue(profile, test, purpose="analysis")
        answer = issue(profile, test, purpose="knowledge_answer")
        if profile["provider"] == "ollama" and profile["enabled"]:
            live = health[profile["base_url"]]
            name = profile["model"]
            if isinstance(live, str):
                chat = analysis = answer = ("OLLAMA_UNAVAILABLE", live)
            elif name not in live and name + ":latest" not in live:
                chat = analysis = answer = ("MODEL_NOT_FOUND", "本机 Ollama 未提供该模型，请重新发现")
        capabilities = profile.get("workflow_capabilities", [])
        rules = workflow_deepseek.rules(profile)
        if profile["provider"] == "ollama":
            capabilities = [cap for cap in capabilities if test and cap in test["capabilities"]]
        entries.append({
            "id": profile["id"], "name": profile["name"], "model": profile["model"], "source": profile["provider"],
            "purpose": "chat", "enabled": profile["enabled"], "available": chat is None,
            "reason": chat[1] if chat else None, "analysis_available": analysis is None,
            "analysis_reason": analysis[1] if analysis else None, "capabilities": capabilities,
            "knowledge_answer_available": answer is None, "knowledge_answer_reason": answer[1] if answer else None,
            **({"workflow_rules": rules} if rules else {}),
            "config_revision": profile.get("config_revision"), "test": test,
        })
    return entries
