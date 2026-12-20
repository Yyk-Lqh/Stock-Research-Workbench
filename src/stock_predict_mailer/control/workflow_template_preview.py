"""Render a professional template from explicitly submitted JSON samples only."""
import re

from .models import Budget
from .workflow_llm import TemplateRenderError, check_template_size, render_jinja
from .workflow_tool_fields import secret_content, secret_name
from .workflow_values import REFERENCES, error, template_bindings
from .workflow_wiring import WiringError, issue

_CREDENTIAL = re.compile(
    r"""(?ix)\b(?:api[_-]?key|authorization|password|private[_-]?key|(?:client[_-]?)?secret|"""
    r"""(?:access[_-]?|refresh[_-]?)?token|cookie)\b['"]?\s*[:=]\s*\S"""
)


def _contains_credentials(value):
    if isinstance(value, dict):
        if "value" in value and secret_name(value.get("name", "")):
            return True
        return any(secret_name(key) or ("." in key and secret_name(key.rsplit(".", 1)[-1]))
                   or _contains_credentials(part) for key, part in value.items())
    if isinstance(value, list):
        return any(_contains_credentials(part) for part in value)
    return isinstance(value, str) and (_CREDENTIAL.search(value) is not None or secret_content(value, raw=True))


def _invalid(field, message):
    error("template", message, "INVALID_INPUT", field=field)


def preview(payload):
    if not isinstance(payload, dict) or payload.keys() - {"template", "bindings", "variables"}:
        _invalid("template", "仅可提交模板、绑定样例与上游字段样例")
    text, aliases, variables = payload.get("template"), payload.get("bindings", {}), payload.get("variables", {})
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        _invalid("template", "模板须为 1 至 4000 字")
    if not isinstance(aliases, dict) or len(aliases) > 12:
        _invalid("bindings", "绑定样例须为对象，最多 12 个输入变量")
    if not isinstance(variables, dict) or any(not REFERENCES.fullmatch(name) for name in variables):
        _invalid("variables", "上游样例须为以 节点ID.字段名 为键的对象")
    for field, sample in (("template", text), ("bindings", aliases), ("variables", variables)):
        try:
            if field == "template":
                sample.encode()
            else:
                check_template_size(sample)
            if _contains_credentials(sample):
                _invalid(field, "预览样例不能包含凭据，请改用不含敏感信息的示例")
        except TemplateRenderError as exc:
            _invalid(field, str(exc))
        except (TypeError, ValueError, RecursionError, OverflowError):
            _invalid(field, "样例需要层级合理、可编码为 UTF-8 的有限 JSON 值")

    # Validate alias names with the node's real contract. These sources are never resolved.
    template_bindings({"bindings": [{"name": name, "source": "sample." + name} for name in aliases]}, "template")
    try:
        # Count unused samples as well. Only referenced variables enter the actual render scope.
        check_template_size({**aliases, "vars": variables})
        result = render_jinja(text, variables, Budget({"timeout_seconds": 1}), bindings=aliases)
    except TemplateRenderError as exc:
        location = {"line": exc.line} if exc.line else {}
        raise WiringError([issue(exc.code, str(exc), node="template", field="template", **location)], exc.code) from None
    if _contains_credentials(result):
        _invalid("template", "预览结果疑似包含凭据，请检查模板和样例")
    return {"value": result}
