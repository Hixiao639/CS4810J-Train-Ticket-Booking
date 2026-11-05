"""API obligation coverage is the only additional design acceptance gate."""

from copy import deepcopy
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from infrastructure.stages.backend.primitives import validate_design, ObligationCoverageError
from infrastructure.stages.database.obligations.records import (normalize_inference,
    require_step_write_support, StepWriteSupportError)
from infrastructure.stages.backend.testing import require_green as backend_green
from infrastructure.stages.frontend.ui.testing import require_green as browser_green


class ValidationPolicy(unittest.TestCase):
    def test_api_coverage_uses_only_read_write_sets(self):
        api = {"read": ["Table.a"], "write": [], "signature": "arbitrary metadata"}
        design = {"apis": {"A": api, "a": deepcopy(api)}, "requirements": {"REQ": ["A", "A"]}}
        obligations = {"requirements": {"REQ": {"read": ["Table.a"], "write": []}}}
        validate_design(design, obligations)
        design["apis"]["A"]["read"] = []
        with self.assertRaises(ObligationCoverageError): validate_design(design, obligations)
        design["apis"]["A"].update(read=[], write=["Table.a"])
        with self.assertRaises(ObligationCoverageError): validate_design(design, obligations)

    def test_obligation_inference_has_no_symbol_or_related_field_gate(self):
        result = normalize_inference({"requirement": {"read": ["Unknown.field"], "write": []}}, [])
        self.assertEqual(result["requirement"]["read"], ["Unknown.field"])

    def test_stage03_does_not_require_all_related_fields_to_be_classified(self):
        from test_backend_contracts import prepare_artifacts
        stage = import_module("03_infer_db_obligations")
        proposal = {"requirement": {"read": [], "write": []}, "steps": {}}
        with TemporaryDirectory() as temporary:
            arc, _, _ = prepare_artifacts(Path(temporary))
            with patch.object(stage, "TextModel", return_value=Mock(generate_json=Mock(return_value=proposal))), \
                    patch.object(stage, "DemoConsole", return_value=Mock()):
                result = stage.infer_db_obligations(arc)
        self.assertEqual(result["requirements"]["REQ-A"], {"read": [], "write": []})

    def test_requirement_writes_need_an_own_step_write(self):
        inferred = normalize_inference({"requirement": {"write": ["Book.id", "Book.title"]},
            "steps": {"S1": {"write": ["Book.id"]}, "S2": {"write": ["Book.title"]}}}, ["S1", "S2"])
        require_step_write_support("REQ", inferred)
        inferred["steps"]["S2"]["write"] = []
        with self.assertRaises(StepWriteSupportError) as caught:
            require_step_write_support("REQ", inferred)
        self.assertEqual(caught.exception.feedback["requirement_writes_without_step_write"], ["Book.title"])
        require_step_write_support("REQ", normalize_inference({"requirement": {"write": ["Book.id"]}}, []))

    def test_stage03_repairs_requirement_writes_that_no_step_performs(self):
        from test_backend_contracts import prepare_artifacts
        stage = import_module("03_infer_db_obligations")
        requests = []
        def generate(instructions, payload):
            requests.append(deepcopy(payload))
            sid = payload["steps"][0]["id"]
            step_write = [] if len(requests) == 1 else ["Note.text"]
            return {"requirement": {"read": [], "write": ["Note.text"]},
                "steps": {sid: {"read": [], "write": step_write}}}
        with TemporaryDirectory() as temporary:
            arc, _, _ = prepare_artifacts(Path(temporary))
            with patch.object(stage, "TextModel", return_value=Mock(generate_json=generate)), \
                    patch.object(stage, "DemoConsole", return_value=Mock()):
                result = stage.infer_db_obligations(arc)
        details = requests[1]["correction"]["details"]
        self.assertEqual(details["requirement_writes_without_step_write"], ["Note.text"])
        self.assertEqual(result["requirements"]["REQ-A"]["write"], ["Note.text"])
        self.assertEqual(result["steps"]["STEP-REQ-A"]["write"], ["Note.text"])

    def test_stage02_repairs_related_fields_missing_from_schema(self):
        from test_backend_contracts import prepare_artifacts
        stage = import_module("02_build_db_schema")
        field = {"description": "key", "type": "uuid", "nullable": False, "primary_key": True,
            "unique": True, "references": None, "constraints": []}
        misplaced = {"related_fields": ["Note.id", "Session.id"],
            "entities": {"Note": {"description": "n", "fields": {"id": field}}},
            "Session": {"description": "s", "fields": {"id": field}}}
        fixed = {"related_fields": ["Note.id", "Session.id"],
            "entities": {key: misplaced.get(key) or misplaced["entities"][key] for key in ("Note", "Session")}}
        requests = []
        def generate(instructions, payload):
            requests.append(deepcopy(payload))
            return misplaced if len(requests) == 1 else fixed
        with TemporaryDirectory() as temporary:
            arc, _, _ = prepare_artifacts(Path(temporary))
            with patch.object(stage, "TextModel", return_value=Mock(generate_json=generate)), \
                    patch.object(stage, "DemoConsole", return_value=Mock()):
                result = stage.build_db_schema(arc)
        details = requests[1]["correction"]["details"]
        self.assertEqual(details["related_fields_not_in_schema"], ["Session.id"])
        self.assertIn("Session", details["response_top_level_keys"])
        self.assertEqual(result["requirements"]["REQ-A"], ["Note.id", "Session.id"])

    def test_actual_test_failures_still_block_acceptance(self):
        backend_green({"returncode": 0, "tests": 1, "pass": 1, "fail": 0})
        browser_green({"returncode": 0, "passed": 1, "failed": 0})
        with self.assertRaises(ValueError): backend_green({"returncode": 1, "tests": 1, "pass": 0, "fail": 1})
        with self.assertRaises(ValueError): browser_green({"returncode": 1, "passed": 0, "failed": 1})
