import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.run_official_tests import install, main, summarize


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


class NestedSuiteFileTest(unittest.TestCase):
    def test_install_creates_subdirectories_for_fixture_files(self):
        payload = {"files": [{"path": "fixtures/data.ts", "content": "// data"}]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            install(output, payload)
            self.assertEqual((output / "frontend/tests/official/fixtures/data.ts").read_text(), "// data")


class OfficialSuiteReportTest(unittest.TestCase):
    def test_runner_failure_cannot_reuse_stale_report(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "package.json").write_text("{}")
            suite = output / "suite.json"
            suite.write_text('{"files": []}')
            report = output / "test-results/official/report.json"
            report.parent.mkdir(parents=True)
            report.write_text('{"suites": []}')
            with patch.object(sys, "argv", ["runner", str(output), "--suite", str(suite), "--no-build"]), \
                 patch("scripts.run_official_tests.subprocess.run") as run:
                run.return_value.returncode = 1
                with self.assertRaisesRegex(SystemExit, "produced no report"):
                    main()
            self.assertFalse(report.exists())

    def test_expected_count_rejects_incomplete_report(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "package.json").write_text("{}")
            suite = output / "suite.json"
            suite.write_text('{"files": []}')
            report = output / "test-results/official/report.json"
            report.parent.mkdir(parents=True)

            def run_suite(*args, **kwargs):
                report.write_text(json.dumps({"suites": [{"specs": [
                    {"title": "one case", "tests": [{"results": [{"status": "passed"}]}]}]}]}))

            argv = ["runner", str(output), "--suite", str(suite), "--no-build", "--expected-count", "2"]
            with patch.object(sys, "argv", argv), patch("scripts.run_official_tests.subprocess.run", side_effect=run_suite):
                with self.assertRaisesRegex(SystemExit, "Expected 2 cases, but Playwright reported 1"):
                    main()


if __name__ == "__main__":
    unittest.main()
