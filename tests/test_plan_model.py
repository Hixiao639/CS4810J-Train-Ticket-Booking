"""Plan model: shared context plus file sections, and the on-disk cache format."""

from pathlib import Path
import tempfile
import unittest

from appgen.compiler import Compiler
from appgen.planner import PLAN_CACHE_MARKER, Plan, Section, plan_markdown


class PlanModelTest(unittest.TestCase):
    def test_plan_and_section_are_plain_data(self):
        section = Section("backend/src/seed.ts", ["backend/src/schema.sql"], "creates the rows", ["REQ-1"])
        plan = Plan("Workspace", "shared context", [section])
        self.assertEqual(plan.title, "Workspace")
        self.assertEqual(plan.shared, "shared context")
        self.assertEqual(plan.sections[0].path, "backend/src/seed.ts")
        self.assertEqual(plan.sections[0].covers, ["REQ-1"])

    def test_markdown_round_trip_keeps_sections_and_title(self):
        plan = Plan("Workspace", "# Plan context\n\nkeep this context", [
            Section("backend/src/schema.sql", [], "CREATE TABLE T(id INTEGER);", ["all"]),
            Section("frontend/src/App.tsx", ["frontend/src/api.ts"], "App", ["REQ-1"]),
        ])
        text = plan_markdown(plan)
        self.assertTrue(text.startswith(PLAN_CACHE_MARKER + "Workspace"))
        restored = Compiler._plan_from_markdown(text)
        self.assertIsNotNone(restored)
        assert restored is not None
        self.assertEqual(restored.title, "Workspace")
        self.assertEqual([s.path for s in restored.sections], ["backend/src/schema.sql", "frontend/src/App.tsx"])
        self.assertEqual(restored.sections[1].depends, ["frontend/src/api.ts"])
        self.assertIn("keep this context", restored.shared)

    def test_older_cache_format_is_rejected(self):
        legacy = "# Derived plan: Workspace\n\n## File: frontend/src/App.tsx\nCovers: all\n\nApp\n"
        self.assertIsNone(Compiler._plan_from_markdown(legacy))

    def test_truncated_cache_is_rejected(self):
        self.assertIsNone(Compiler._plan_from_markdown(PLAN_CACHE_MARKER + "Workspace\n"))

    def test_cache_file_round_trips_through_the_compiler(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.output = Path(directory)
            compiler.report = {"stages": []}
            plan = Plan("Workspace", "# Plan context\n\ntext",
                        [Section("frontend/src/App.tsx", [], "App", ["all"])])
            compiler._save_plan_cache(plan, None)
            restored = compiler._load_plan_cache()
            self.assertIsNotNone(restored)
            assert restored is not None
            self.assertEqual(restored.sections[0].path, "frontend/src/App.tsx")


if __name__ == "__main__":
    unittest.main()
