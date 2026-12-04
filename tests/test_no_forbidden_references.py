"""The shipped runtime surface contains no task-specific or evaluator-derived material."""

from pathlib import Path
import re
import unittest

REPO = Path(__file__).resolve().parents[1]
RUNTIME = [REPO / "main.py", *(REPO / "appgen").rglob("*")]

FORBIDDEN = re.compile(
    r"blueprint|BLUEPRINT|input/official|run_official_tests|tests\.json|playwright\.official|VISUAL_|api\.openai\.com",
)
FORBIDDEN_NAMES = re.compile(r"TASKS|parse_blueprint|match_task|task_dir")


def _text_files():
    for path in RUNTIME:
        if path.is_file() and path.suffix in {".py", ".md", ".ts", ".tsx", ".json", ".css", ".html", ".gitignore"}:
            yield path


class NoForbiddenReferencesTest(unittest.TestCase):
    def test_runtime_source_has_no_forbidden_terms(self):
        for path in _text_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            with self.subTest(path=str(path.relative_to(REPO))):
                self.assertIsNone(FORBIDDEN.search(text), f"forbidden term in {path}")
                self.assertIsNone(FORBIDDEN_NAMES.search(text), f"forbidden symbol in {path}")

    def test_no_task_blueprint_directory(self):
        self.assertFalse((REPO / "appgen" / "tasks").exists())
        self.assertFalse((REPO / "blueprint").exists())

    def test_evaluator_tooling_is_not_in_the_repository(self):
        self.assertFalse((REPO / "input" / "official").exists())
        self.assertFalse((REPO / "scripts" / "run_official_tests.py").exists())
        self.assertFalse((REPO / "tests" / "test_official_suite.py").exists())


if __name__ == "__main__":
    unittest.main()
