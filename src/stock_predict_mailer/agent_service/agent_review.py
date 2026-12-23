"""Cross-check structured local and remote decisions against the evidence each step saw."""
import re
from collections import Counter

from .analysis import INFERENCES, RECOMMENDATIONS
from .contracts import fail, instant, keys

ROLES = ("prediction", "risk", "advice")
RISK_TEXT = {"DATA_LIMITED": "现有事实不足以验证模型可靠性，应补充独立资料。", "MARKET_RISK": "市场波动、模型偏差及分布漂移可能导致损失。"}
UNCERTAINTY = {"NO_CONFIDENCE": "上游未提供置信度。", "NO_CONTEXT": "未提供可验证上下文。", "MODEL_UNVERIFIED": "模型输出尚未独立验证。"}
INSUFFICIENT_NOTE = "AGENT_INSUFFICIENT：有角色认为现有资料不足以评估可靠性，请核对报告中的数据来源和时点。"


def _entry(step, result, *, binding=None):
    row = {"step": step, "status": "degraded" if "error" in result else "completed"}
    if binding:
        row["binding"] = binding
    if "error" in result:
        return {**row, "error": result["error"]}
    return {**row, **{key: list(dict.fromkeys(result[key])) for key in ("conclusions", "evidence_ids", "uncertainty")}}


def _decision(prediction, code, ids):
    if code.startswith("MODEL_"):
        if code != "MODEL_" + prediction.get("direction", "").upper():
            return "excluded", "direction_conflict"
        if "prediction:" + prediction["prediction_id"] not in ids:
            return "excluded", "missing_prediction"
        return "included", "prediction_match"
    if code == "INSUFFICIENT":
        return "limited", "insufficient_evidence"
    return "included", "reviewed"


def _checks(prediction, entries):
    # The model contract supplies a reference set per response, never a causal
    # explanation per code. A second citation to one ID is not corroboration.
    groups = {}
    for row in entries:
        for code in row.get("conclusions", ()):
            key = (code, *_decision(prediction, code, row["evidence_ids"]))
            groups.setdefault(key, []).append(row)
    checks = []
    for (code, status, reason), rows in groups.items():
        counts = Counter(eid for row in rows for eid in row["evidence_ids"])
        checks.append({"code": code, "status": status, "reason": reason, "steps": [row["step"] for row in rows],
                       "evidence_ids": list(counts), "shared_evidence_ids": [eid for eid in counts if counts[eid] > 1]})
    return checks


def build(prediction, main, children, merge):
    entries = [_entry("main", main)]
    for child in children:
        binding = child["tools"][0] if child["tools"] else None
        entries.append(_entry(child["role"], child.get("result", child), binding=binding))
    entries.append(_entry("merge", merge))
    return {"entries": entries, "checks": _checks(prediction, entries)}


def workflow_review(prediction, outcomes):
    """Review a graph by stable step ID. All its analysis nodes use the main role."""
    entries = [_entry(step, result) for step, result in outcomes.items()]
    return {"entries": entries, "checks": _checks(prediction, entries)}


def conflicts(review, *, main_only=False):
    entries = {e["step"]: e for e in review["entries"]}
    for item in review["checks"]:
        if item["status"] == "excluded":
            for step in item["steps"]:
                yield {"role": "main" if main_only or step == "merge" else step, "step": step, "code": item["code"],
                       "evidence_ids": entries[step]["evidence_ids"],
                       "reason": "与上游预测方向冲突" if item["reason"] == "direction_conflict" else "未引用上游预测"}


def _subset(values, allowed, *, required=True):
    return (isinstance(values, list) and (values or not required) and len(values) <= 20
            and all(isinstance(v, str) and v in allowed for v in values) and len(values) == len(set(values)))


def validate(analysis):
    """Rebuild role scopes and decisions when a persisted report is opened."""
    review = analysis["agent_review"]
    keys(review, ("entries", "checks"))
    entries = review["entries"]
    if analysis["mode"] != "orchestrated_bounded" or not isinstance(entries, list) or not 3 <= len(entries) <= 5:
        fail("多角色复核步骤无效")
    prediction = analysis["prediction"]
    reference = "prediction:" + prediction["prediction_id"]
    by_id = {f["id"]: f for f in analysis["facts"]}
    facts = set(by_id)
    knowledge = analysis.get("knowledge_evidence", {})
    grants = knowledge.get("role_libraries", {})
    material = set(knowledge.get("used_ids", []))
    material.update(t["id"] for t in analysis.get("expert_tools", []) if t["status"] == "returned")
    if reference in facts | material or facts & material:
        fail("多角色证据编号存在歧义")

    receipts = {}
    contributed = set()
    for receipt in analysis.get("tool_receipts", ()):
        if "role" in receipt:
            role = receipt["role"]
            if role not in ROLES or role in receipts:
                fail("角色工具回执归属无效")
            if receipt["status"] == "returned":
                ids = receipt.get("evidence_ids", [])
                if (not ids or len(ids) != len(set(ids)) or receipt.get("synthetic") is not prediction["synthetic"]
                        or any(instant(by_id[eid]["available_at"]) > instant(prediction["generated_at"]) for eid in ids)
                        or receipt.get("as_of") != max(by_id[eid]["observed_at"] for eid in ids)):
                    fail("角色证据与工具回执的时间或资料类型不一致")
            receipts[role] = receipt
            contributed.update(receipt.get("evidence_ids", []))

    common = facts - contributed
    seen = set()
    for index, row in enumerate(entries):
        if not isinstance(row, dict):
            fail("多角色复核条目无效")
        step = row.get("step")
        allowed = ("main",) if index == 0 else ("merge",) if index == len(entries) - 1 else ROLES
        if step not in allowed or step in seen:
            fail("多角色复核顺序或身份无效")
        seen.add(step)
        receipt = receipts.get(step)
        required = ("step", "status", "binding") if receipt else ("step", "status")
        if receipt and row.get("binding") != receipt["binding"]:
            fail("角色与补查工具不一致")
        if row.get("status") == "degraded":
            keys(row, (*required, "error"))
            if (not isinstance(row["error"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", row["error"])
                    or receipt and (receipt["status"] != "failed" or receipt.get("code") != row["error"])):
                fail("角色失败回执无效")
            continue
        keys(row, (*required, "conclusions", "evidence_ids", "uncertainty"))
        if (row["status"] != "completed" or receipt and receipt["status"] not in ("returned", "empty")
                or not _subset(row["conclusions"], INFERENCES.keys() | RISK_TEXT.keys() | RECOMMENDATIONS.keys())
                or not _subset(row["uncertainty"], UNCERTAINTY, required=False)):
            fail("角色结论或不确定性无效")
        scoped = facts if step == "merge" else common
        if receipt:
            scoped = scoped | set(receipt.get("evidence_ids", ()))
        allowed_ids = {reference} | scoped
        if step in ("main", "merge"):
            allowed_ids.update(material)
        elif step in grants:
            allowed_ids.update(hit["citation_id"] for hit in knowledge["results"]
                               if hit.get("library_id", "default") in grants[step] and hit["citation_id"] in material)
        if (not _subset(row["evidence_ids"], allowed_ids)
                or ("NO_CONTEXT" in row["uncertainty"] and scoped)
                or ("NO_CONFIDENCE" in row["uncertainty"] and prediction["confidence"] is not None)):
            fail("角色引用超出本步骤的证据范围")
        if any(UNCERTAINTY[code] not in analysis["limitations"] for code in row["uncertainty"]):
            fail("报告遗漏了角色的不确定性")
    if not receipts.keys() <= seen or not grants.keys() <= seen or review["checks"] != _checks(prediction, entries):
        fail("报告中的交叉复核结果不一致")
    accepted = {c["code"] for c in review["checks"] if c["status"] == "included"}
    recommendations = [RECOMMENDATIONS[k] for k in sorted(accepted & RECOMMENDATIONS.keys())]
    if (recommendations and recommendations != analysis["recommendations"]
            or any(RISK_TEXT[k] not in analysis["risks"] for k in accepted & RISK_TEXT.keys())
            or any(c["status"] == "limited" for c in review["checks"]) and INSUFFICIENT_NOTE not in analysis["limitations"]):
        fail("报告遗漏了已采纳的角色结论")
