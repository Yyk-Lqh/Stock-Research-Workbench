"""Bounded, JSON-valued expressions for workflow computation nodes."""
from __future__ import annotations

import ast
import json
import operator

from ..agent_service.contracts import ServiceError

ARITHMETIC = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.Mod: operator.mod}
COMPARISONS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
               ast.Gt: operator.gt, ast.GtE: operator.ge}
ALLOWED = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.List, ast.Dict, ast.Subscript, ast.Slice, ast.IfExp,
           ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.USub, ast.Not, ast.And, ast.Or,
           *ARITHMETIC, *COMPARISONS)


def compile_expression(text, names, node, field):
    def invalid(message):
        return ServiceError("INVALID_WORKFLOW", f"{node} · {field}：{message}")

    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1000:
        raise invalid("请输入 1 至 1000 字的表达式")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise invalid("表达式语法无效") from None
    return check_expression(tree.body, names, node, field)


def check_expression(body, names, node, field=None):
    """Check the original AST, retaining source locations inside multi-line programs."""
    def invalid(message, part):
        location = field or f"第 {getattr(part, 'lineno', body.lineno)} 行"
        return ServiceError("INVALID_WORKFLOW", f"{node} · {location}：{message}")

    tree = ast.Expression(body=body)
    for count, part in enumerate(ast.walk(tree), 1):
        if count > 120:
            raise invalid("每条表达式最多包含 120 个语法节点", body)
        if not isinstance(part, ALLOWED):
            raise invalid("仅支持 JSON 字面量、索引、算术、比较和条件表达式", part)
        if isinstance(part, ast.Name) and part.id not in names:
            raise invalid(f"未声明变量 {part.id[:40]}", part)
        if isinstance(part, ast.Constant) and type(part.value) not in (str, int, float, bool, type(None)):
            raise invalid("仅支持 JSON 值", part)
        if isinstance(part, ast.Dict) and any(key is None for key in part.keys):
            raise invalid("对象不支持展开语法", part)
    if field is None:
        # Programs historically limit the normalized expression, including literal escapes.
        # Check the node budget first so a very deep expression never reaches unparse.
        try:
            length = len(ast.unparse(body))
        except (ValueError, RecursionError, OverflowError):
            raise invalid("表达式超出大小或数值范围", body) from None
        if length > 1000:
            raise invalid("请输入 1 至 1000 字的表达式", body)
    return body


class _SizeLimit(ValueError):
    pass


def ensure_size(value):
    if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > 16_384:
        raise _SizeLimit("计算结果超过 16 KiB")
    return value


def evaluate(tree, variables, node, *, program=False):
    def visit(part):
        try:
            value = compute(part)
            return ensure_size(value) if part is tree else value
        except KeyError:
            # The lookup key can itself come from a private upstream input.
            message = "字段不存在，请核对上游对象和字段名"
        except IndexError:
            message = "索引超出范围"
        except ZeroDivisionError:
            message = "除数不能为零"
        except _SizeLimit:
            message = "计算结果超过 16 KiB"
        except (ValueError, TypeError, OverflowError, RecursionError):
            message = "类型不匹配，或表达式结果超出大小与数值范围"
        where = f"第 {part.lineno} 行 · " if program else ""
        raise ServiceError("WORKFLOW_EXPRESSION", f"{node} · {where}{message}")

    def compute(part):
        if isinstance(part, ast.Constant):
            return ensure_size(part.value)
        if isinstance(part, ast.Name):
            return variables[part.id]
        if isinstance(part, ast.List):
            return ensure_size([visit(item) for item in part.elts])
        if isinstance(part, ast.Dict):
            result = {}
            for key, item in zip(part.keys, part.values, strict=True):
                name = visit(key)
                if not isinstance(name, str):
                    raise ValueError("对象字段名必须为文本")
                result[name] = visit(item)
            return ensure_size(result)
        if isinstance(part, ast.Subscript):
            if isinstance(part.slice, ast.Slice):
                value = visit(part.value)
                if type(value) not in (str, list):
                    raise ValueError("切片需要文本或列表")
                start, stop, step = (None if item is None else visit(item)
                                     for item in (part.slice.lower, part.slice.upper, part.slice.step))
                return ensure_size(value[start:stop:step])
            return visit(part.value)[visit(part.slice)]
        if isinstance(part, ast.IfExp):
            return visit(part.body if visit(part.test) else part.orelse)
        if isinstance(part, ast.BoolOp):
            return (all if isinstance(part.op, ast.And) else any)(visit(item) for item in part.values)
        if isinstance(part, ast.UnaryOp):
            value = visit(part.operand)
            if isinstance(part.op, ast.Not):
                return not value
            if type(value) in (int, float):
                return -value
            raise ValueError("负号需要数值")
        if isinstance(part, ast.BinOp):
            left, right = visit(part.left), visit(part.right)
            operation = type(part.op)
            if operation is ast.Add and type(left) is type(right) is str:
                return ensure_size(left + right)
            if type(left) in (int, float) and type(right) in (int, float):
                return ensure_size(ARITHMETIC[operation](left, right))
            raise ValueError("算术运算需要数值，加号也支持拼接文本")
        left = visit(part.left)
        for operation, right_part in zip(part.ops, part.comparators, strict=True):
            right = visit(right_part)
            if not COMPARISONS[type(operation)](left, right):
                return False
            left = right
        return True

    return visit(tree)
