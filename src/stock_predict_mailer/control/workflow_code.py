"""Compile a bounded Python main function into the workflow expression interpreter."""
from __future__ import annotations

import ast
import keyword

from ..agent_service.contracts import ServiceError
from . import workflow_expression


def compile_program(text, bindings, key):
    def invalid(message, part=None):
        where = f"第 {part.lineno} 行 · " if part is not None else ""
        return ServiceError("INVALID_WORKFLOW", f"{key} · {where}{message}")

    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise invalid("代码须为 1 至 4000 字")
    # Keep the editor's line numbers without changing the accepted outer whitespace.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    prefix = text[:len(text) - len(text.lstrip())]
    try:
        module = ast.parse("\n" * prefix.count("\n") + text.strip(), mode="exec")
    except (SyntaxError, ValueError, RecursionError) as exc:
        line = getattr(exc, "lineno", None)
        raise invalid(f"Python3 语法无效（第 {line} 行）" if line else "Python3 语法无效") from None
    if not module.body or not isinstance(module.body[0], ast.FunctionDef):
        raise invalid("代码必须定义一个 main 函数", module.body[0] if module.body else None)
    if len(module.body) > 1:
        raise invalid("main 函数外不允许其他语句", module.body[1])
    function = module.body[0]
    args = function.args
    if function.decorator_list:
        raise invalid("main 不支持装饰器", function.decorator_list[0])
    if function.name != "main" or getattr(function, "type_params", ()):
        raise invalid("请定义不带泛型参数的 main 函数", function)
    if args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults or args.kw_defaults:
        raise invalid("main 仅支持普通具名参数，不支持默认值、可变参数、/ 或 *", function)
    names = set()
    for arg in args.args:
        if arg.arg in names:
            raise invalid(f"main 的参数名重复 · {arg.arg[:40]}", arg)
        names.add(arg.arg)
    if names != set(bindings) or any(keyword.iskeyword(name) for name in bindings):
        raise invalid("main 的参数名必须与输入变量一致", function)
    for annotation in [function.returns, *(arg.annotation for arg in args.args)]:
        if annotation is not None and not (isinstance(annotation, ast.Name)
                                           and annotation.id in ("str", "int", "float", "bool", "dict", "list", "object")):
            raise invalid("仅支持常见的 JSON 类型标注", annotation)
    body = function.body
    if len(body) > 16:
        raise invalid("main 最多包含 16 条语句", body[16])
    if not isinstance(body[-1], ast.Return) or body[-1].value is None:
        raise invalid("main 最后须 return 一个对象", body[-1])
    assignments = []
    for statement in body[:-1]:
        if (not isinstance(statement, ast.Assign) or len(statement.targets) != 1
                or not isinstance(statement.targets[0], ast.Name)):
            raise invalid(f"第 {statement.lineno} 行只允许给局部变量赋值")
        name = statement.targets[0].id
        compiled = workflow_expression.check_expression(statement.value, names, key)
        assignments.append((name, compiled))
        names.add(name)
    returned = workflow_expression.check_expression(body[-1].value, names, key)
    return assignments, returned


def evaluate(compiled, inputs, key, budget):
    assignments, returned = compiled
    names = dict(inputs)
    for name, expression in assignments:
        budget.check()
        names[name] = workflow_expression.evaluate(expression, names, key, program=True)
    budget.check()
    return workflow_expression.evaluate(returned, names, key, program=True)
