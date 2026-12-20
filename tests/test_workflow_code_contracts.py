"""Guard the restricted main contract, including diagnostics returned by the error port."""
import unittest
from unittest.mock import Mock

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_code, workflow_expression, workflow_values


def config(source, *names, kind="number"):
    return {
        "bindings": [{"name": name, "source": f"start.{name}"} for name in names],
        "program": source,
        "fields": [{"name": "result", "type": kind, "required": True}],
    }


class RestrictedMainTests(unittest.TestCase):
    def invalid(self, program, *names):
        with self.assertRaises(workflow_values.FieldError) as caught:
            workflow_values.validate_config("code", config(program, *names), "calculate")
        error = caught.exception
        self.assertEqual((error.code, error.node, error.field), ("INVALID_WORKFLOW", "calculate", "program"))
        return error.message

    def test_duplicate_parameters_cannot_hide_behind_the_binding_set(self):
        message = self.invalid("\n\ndef main(\n    a: int,\n    a: int,\n):\n    return {'result': a}", "a")
        self.assertIn("重复", message)
        self.assertIn("第 5 行", message)

    def test_signature_is_positional_and_names_match_regardless_of_order(self):
        source = "def main(b: float, a: int) -> dict:\n    value = a - b\n    return {'result': value}"
        workflow_values.validate_config("code", config(source, "a", "b"), "calculate")
        compiled = workflow_code.compile_program(source, {"a", "b"}, "calculate")
        self.assertEqual(workflow_code.evaluate(compiled, {"a": 4, "b": 3}, "calculate", Mock()), {"result": 1})
        for signature in ("other(a)", "main(b)", "main(a=0)", "main(a, /)", "main(*, a)",
                          "main(*a)", "main(**a)", "main(a: tuple)", "main[T](a)"):
            with self.subTest(signature=signature):
                self.assertIn("第 2 行", self.invalid(f"\ndef {signature}:\n    return {{'result': a}}", "a"))

    def test_original_editor_line_is_kept_for_multiline_statements(self):
        for source, line in (
            ("\r\n\r\ndef main():\r\n    return {'result': }\r\n", 4),
            ("def main():\n    return {\n        'result': undeclared,\n    }", 3),
            ("\n@decorator\ndef main():\n    return {}", 2),
            ("def main():\n    result = 1\n    return", 3),
            ("def main():\n    return {}\nsecret = 'private text'", 3),
        ):
            with self.subTest(line=line, source=source):
                message = self.invalid(source)
                self.assertIn(f"第 {line} 行", message)
                self.assertNotIn("private text", message)

    def test_host_operations_remain_unavailable(self):
        for body in ("import math\n    return {}", "return open('private text')", "return (1).__class__",
                     "return {**{}}", "return [x for x in []]", "return lambda: 1", "return 2 ** 10"):
            with self.subTest(body=body):
                message = self.invalid(f"def main():\n    {body}")
                self.assertIn("第 2 行", message)
                self.assertNotIn("private text", message)

    def test_limits_report_validation_errors_before_normalizing_deep_expressions(self):
        for expression in ("-" * 900 + "1", "+".join(["1"] * 45), repr("x" * 1_000)):
            with self.subTest(length=len(expression)):
                self.assertIn("第 2 行", self.invalid(f"def main():\n    return {expression}"))
        self.assertIn("16", self.invalid("def main():\n" + "    a = 1\n" * 16 + "    return {}"))
        self.assertIn("4000", self.invalid("def main():\n    return {}\n#" + "x" * 4000))

    def test_legacy_expression_keeps_its_existing_scope_and_single_value(self):
        tree = workflow_expression.compile_expression("value[0] + 1", {"value"}, "calculate", "计算表达式")
        self.assertEqual(workflow_expression.evaluate(tree, {"value": [3]}, "calculate"), 4)
        with self.assertRaisesRegex(ServiceError, "计算表达式"):
            workflow_expression.compile_expression("unknown", {"value"}, "calculate", "计算表达式")


class CodeExitTests(unittest.IsolatedAsyncioTestCase):
    async def execute(self, cfg, values, budget=None):
        workflow_values.validate_config("code", cfg, "calculate")
        return await workflow_values.execute_code(
            {**cfg, "on_error": {"mode": "branch"}}, values, budget or Mock(), Mock(retries={}), "calculate"
        )

    async def test_error_route_reports_the_failing_line_without_upstream_values(self):
        cfg = config("def main(row, key):\n    return {\n        'result': row[key],\n    }", "row", "key")
        output, route = await self.execute(cfg, {"start.row": {}, "start.key": "sensitive-input"})
        self.assertEqual((route, output["error"]["code"]), ("error", "WORKFLOW_EXPRESSION"))
        self.assertNotIn("sensitive-input", output["error"]["message"])
        self.assertIn("第 3 行", output["error"]["message"])
        cfg = config("\ndef main(a):\n    b = 1 / a\n    return {'result': b}", "a")
        output, _ = await self.execute(cfg, {"start.a": 0})
        self.assertIn("第 3 行", output["error"]["message"])
        self.assertIn("除数不能为零", output["error"]["message"])

    async def test_return_shape_field_type_and_combined_size_are_enforced(self):
        cfg = config("def main(a):\n    return a", "a")
        for value in (3, {}, {"result": True}, {"result": "3"}, {"result": 3, "other": 4}):
            with self.subTest(value=value):
                output, route = await self.execute(cfg, {"start.a": value})
                self.assertEqual((route, output["error"]["code"]), ("error", "WORKFLOW_VALUE"))
        output, route = await self.execute(cfg, {"start.a": {"result": 0}})
        self.assertEqual((route, output), ("value", {"value": {"result": 0}, "result": 0}))
        cfg["fields"][0]["type"] = "text"
        output, _ = await self.execute(cfg, {"start.a": {"result": "文" * 3000}})
        self.assertIn("16 KiB", output["error"]["message"])

    async def test_intermediate_size_and_cancellation_cannot_be_bypassed(self):
        cfg = config("def main(a):\n    b = a + a\n    return {'result': 1}", "a")
        output, _ = await self.execute(cfg, {"start.a": "文" * 3000})
        self.assertIn("16 KiB", output["error"]["message"])
        self.assertIn("第 2 行", output["error"]["message"])
        budget = Mock()
        budget.check.side_effect = [None, None, ServiceError("CANCELLED", "已取消")]
        with self.assertRaises(ServiceError) as caught:
            await self.execute({**cfg, "retry": {"count": 1, "delay_ms": 0}}, {"start.a": "short"}, budget)
        self.assertEqual(caught.exception.code, "CANCELLED")
        self.assertEqual(budget.check.call_count, 3)
