"""Check OpenAPI projections without sending any HTTP outside the loopback fixture."""
import asyncio
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

import test_openapi_get as local
from mcp_server import openapi_mock
from stock_predict_mailer.control.mcp_presets import open_api_mock
from test_openapi_mock import QUOTE


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()), "quote.json")
        self.doc = yaml.safe_load(openapi_mock.DEMO.read_text(encoding="utf8"))

    def preview(self, doc):
        self.path.write_text(json.dumps(doc), encoding="utf8")
        # A preview must not need a live Store or create a profile.
        return open_api_mock(None, {"path": str(self.path)})["operations"][0]

    def test_preview_describes_wire_types_and_field_paths_without_values(self):
        operation = self.preview(self.doc)
        self.assertEqual(operation["input_types"], {"symbol": "string", "days": "integer", "X-Region": "string"})
        self.assertEqual(operation["output_paths"], [
            {"path": "data", "types": ["object"]}, {"path": "data.symbol", "types": ["string"]},
            {"path": "data.close", "types": ["number"]}])
        self.assertEqual(operation["required"], ["symbol"])
        self.assertEqual(operation["parameters"], {"symbol": "path", "days": "query", "X-Region": "header"})
        for value in ("DEMO.SZ", "12.5"):
            self.assertNotIn(value, json.dumps(operation))

    def test_nested_object_and_list_paths_are_not_flattened_or_unbounded(self):
        content = self.doc["paths"]["/quotes/{symbol}"]["get"]["responses"]["200"]["content"]["application/json"]
        content["example"] = [{"symbol": "SAMPLE", "close": 12.2}]
        schema = content["schema"]
        schema["properties"].update({f"p{i}": {"type": "number"} for i in range(80)})
        content["schema"] = {"type": "array", "items": schema}
        paths = self.preview(self.doc)["output_paths"]
        self.assertEqual(len(paths), 64)
        self.assertEqual(paths[:4], [
            {"path": "data", "types": ["array"]}, {"path": "data[0]", "types": ["object"]},
            {"path": "data[0].symbol", "types": ["string"]}, {"path": "data[0].close", "types": ["number"]}])

    def test_impossible_contracts_and_unsupported_scalar_mapping_are_rejected_at_import(self):
        for variant in ("unknown_required", "enum", "reversed", "length", "items", "path_style", "query_style",
                        "reserved", "schema_and_content"):
            doc = deepcopy(self.doc)
            route = doc["paths"]["/quotes/{symbol}"]
            content = route["get"]["responses"]["200"]["content"]["application/json"]
            parameter = route["get"]["parameters"][0]
            if variant == "unknown_required":
                content["schema"]["properties"]["nested"] = {"type": "object", "properties": {}, "required": ["missing"]}
            elif variant == "enum":
                parameter["schema"]["enum"] = [0, 9]
            elif variant == "reversed":
                parameter["schema"]["minimum"] = 6
            elif variant == "length":
                parameter["schema"] = {"type": "string", "minLength": 5, "maxLength": 1}
            elif variant == "items":
                content["schema"]["properties"]["nested"] = {
                    "type": "array", "items": {"type": "boolean"}, "minItems": 3, "maxItems": 2}
            elif variant == "path_style":
                route["parameters"][0]["style"] = "matrix"
            elif variant == "query_style":
                parameter["style"] = "deepObject"
            elif variant == "reserved":
                parameter["allowReserved"] = True
            elif variant == "schema_and_content":
                parameter["content"] = {"text/plain": {"example": "private-fixture"}}
            with self.subTest(variant=variant):
                self.path.write_text(json.dumps(doc), encoding="utf8")
                with self.assertRaises(openapi_mock.SpecError) as caught:
                    openapi_mock.load(self.path)
                self.assertNotIn("private-fixture", str(caught.exception))

    def test_invalid_direct_inputs_are_sanitized_and_nonfinite_numbers_are_refused(self):
        self.doc["paths"]["/quotes/{symbol}"]["get"]["parameters"][0]["schema"] = {"type": "number"}
        self.path.write_text(json.dumps(self.doc), encoding="utf8")
        operation = openapi_mock.load(self.path)[1]["demo_quote"]
        for value in ("private-fixture", float("nan"), float("inf")):
            with self.subTest(kind=type(value).__name__):
                with self.assertRaises(openapi_mock.SpecError) as caught:
                    operation.run({**QUOTE, "days": value})
                self.assertNotIn("private-fixture", str(caught.exception))


class LocalWireTests(unittest.TestCase):
    setUp = local.LocalGetTests.setUp

    def test_integer_scalar_serializes_without_a_fraction_and_boolean_keeps_false(self):
        path = Path(self.enterContext(TemporaryDirectory()), "quote.json")
        doc = yaml.safe_load(openapi_mock.DEMO.read_text(encoding="utf8"))
        route = doc["paths"]["/quotes/{symbol}"]
        route["parameters"][0]["style"] = "simple"
        route["get"]["parameters"][0]["style"] = "form"
        route["get"]["parameters"].append({"name": "active", "in": "query", "schema": {"type": "boolean"}})
        path.write_text(json.dumps(doc), encoding="utf8")
        operation = openapi_mock.load(path, port=self.port)[1]["demo_quote"]
        result = asyncio.run(operation.get({**QUOTE, "days": 3.0, "active": False}))
        self.assertEqual(self.quotes.calls[0][0], "/quotes/DEMO.SZ?days=3&active=false")
        self.assertTrue(result["synthetic"])
        self.assertNotIn("request", result)
        with self.assertRaises(openapi_mock.SpecError):
            asyncio.run(operation.get({**QUOTE, "days": 3.1}))
        self.assertEqual(len(self.quotes.calls), 1)
