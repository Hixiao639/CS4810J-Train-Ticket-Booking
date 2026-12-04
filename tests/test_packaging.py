"""Packaging selector: only the runtime surface ships, whatever else the tree contains."""

import unittest

from scripts.package_agent import select


class PackagingTest(unittest.TestCase):
    def test_selects_only_the_runtime_surface(self):
        names = [
            "main.py", "requirements.txt", "pyproject.toml", "uv.lock", ".env",
            "appgen/compiler.py", "appgen/template/frontend/src/App.tsx",
            "appgen/__pycache__/compiler.pyc",
            "blueprint/compiler.py", "infrastructure/compiler.py", "infrastructure/stages/foo.py",
            "input/github/requirements.yaml", "input/official/x.tests.json",
            "tests/test_plan_model.py", "scripts/package_agent.py", "docs/notes.md",
            "00_project_initialization.py",
        ]
        selected = select(names)
        self.assertEqual(selected, [
            "appgen/compiler.py",
            "appgen/template/frontend/src/App.tsx",
            "main.py",
            "pyproject.toml",
            "requirements.txt",
            "uv.lock",
        ])

    def test_select_keeps_main_and_metadata_even_when_alone(self):
        self.assertEqual(select(["main.py", "requirements.txt"]), ["main.py", "requirements.txt"])


if __name__ == "__main__":
    unittest.main()
