import json
from pathlib import Path
import tempfile
import unittest

from scripts.run_official_tests import install, summarize


class OfficialSuiteTest(unittest.TestCase):
    def test_install_writes_specs_and_a_dedicated_config(self):
        payload = {"files": [{"path": "REQ-1.spec.ts", "content": "// spec"},
                             {"path": "helpers.ts", "content": "// helpers"}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "package.json").write_text("{}")
            install(output, payload)
            self.assertEqual((output / "frontend/tests/official/REQ-1.spec.ts").read_text(), "// spec")
            self.assertTrue((output / "frontend/playwright.official.config.ts").is_file())
            self.assertTrue((output / "frontend/scripts/run-official-tests.mjs").is_file())
            # The stage's own suite and config must survive: they are separate evidence.
            self.assertFalse((output / "frontend/playwright.e2e.config.ts").exists())

    def test_summarize_reports_one_row_per_spec(self):
        report = {"suites": [{"specs": [{"file": "REQ-1.spec.ts", "title": "a",
            "tests": [{"results": [{"status": "passed"}]}]}], "suites": [{"specs": [{"file": "REQ-2.spec.ts",
            "title": "b", "tests": [{"results": [{"status": "failed"}]}]}], "suites": []}]}]}
        self.assertEqual(summarize(report), [("REQ-1.spec.ts", "a", "passed", 0), ("REQ-2.spec.ts", "b", "failed", 0)])


if __name__ == "__main__":
    unittest.main()


class NestedSuiteFileTest(unittest.TestCase):
    def test_install_creates_subdirectories_for_fixture_files(self):
        payload = {"files": [{"path": "fixtures/data.ts", "content": "// data"}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            install(output, payload)
            self.assertEqual((output / "frontend/tests/official/fixtures/data.ts").read_text(), "// data")
