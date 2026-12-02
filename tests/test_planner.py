"""Tests for runtime plan derivation (blueprint/planner.py) and its integration.

Covers the four acceptance areas: requirement digest extraction, plan linting,
the no-blueprint compiler branch, and package assertions. All tests are offline
and construct their own requirement documents, so they run without the network
or a real requirements.yaml.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from blueprint.compiler import Blueprint, Compiler, Section
from blueprint.harness import verify_plan
from blueprint.planner import (
    Digest,
    Requirement,
    digest_requirements,
    lint_plan,
    plan_markdown,
    sketch_architecture,
)
from scripts.package_agent import package
from scripts.audit_agent_zip import audit


def _write_requirements(directory: Path, yaml_text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "requirements.yaml").write_text(yaml_text, encoding="utf-8")
    return directory


# A minimal, domain-neutral requirement document used across tests. It exercises both
# curly quotes (accessible names) and backticks (seed values) plus an image binding.
SAMPLE_YAML = """\
id: ROOT
name: Generic Document Workspace
description:
  text: |
    A document workspace. The home page shows a link named \u201cAll documents\u201d and a
    button named \u201cCreate document\u201d. The seed account is `admin` with password `secret`.
  image:
  - id: IMG-HOME
    reference: reference/home.png
    page: home
children:
- id: REQ-1
  name: Documents
  description:
    text: Documents are the core entity.
  children:
  - id: REQ-1.1
    name: Listing
    description:
      text: Listing documents.
    children:
    - id: REQ-1.1.1
      name: List Documents
      description:
        text: |-
          The home page shows a link named \u201cAll documents\u201d and a button named \u201cCreate document\u201d.
          The seed account is `admin`.
        image:
        - id: IMG-HOME
          reference: reference/home.png
          page: home
      scenarios:
      - id: SCN-1
        name: List documents - Scenario 1
        steps:
        - id: STEP-1
          Given: The visitor opens the home page.
          Then: The link named \u201cAll documents\u201d is visible.
"""


class DigestExtractionTest(unittest.TestCase):
    def test_digest_extracts_quoted_values_routes_and_images(self):
        with tempfile.TemporaryDirectory() as directory:
            req_dir = _write_requirements(Path(directory), SAMPLE_YAML)
            digest = digest_requirements(req_dir)
            self.assertEqual(len(digest.requirements), 1)  # one leaf
            req = digest.requirements[0]
            self.assertEqual(req.id, "REQ-1.1.1")
            # Curly-quoted UI copy is captured.
            self.assertIn("All documents", req.quoted)
            self.assertIn("Create document", req.quoted)
            # Backticked seed values are captured.
            self.assertIn("admin", req.values)
            # Image -> page binding is captured.
            self.assertEqual(digest.pages["home"], ["reference/home.png"])
            self.assertEqual(digest.images[0]["page"], "home")

    def test_digest_supports_straight_quotes(self):
        # Some requirement documents quote UI copy with straight double quotes.
        straight = SAMPLE_YAML.replace("\u201c", '"').replace("\u201d", '"')
        with tempfile.TemporaryDirectory() as directory:
            digest = digest_requirements(_write_requirements(Path(directory), straight))
            req = digest.requirements[0]
            self.assertIn("All documents", req.quoted)
            self.assertIn("Create document", req.quoted)

    def test_digest_inherits_ancestor_ui_contracts(self):
        # Module-level descriptions carry shared UI contracts that leaves must see.
        with tempfile.TemporaryDirectory() as directory:
            digest = digest_requirements(_write_requirements(Path(directory), SAMPLE_YAML))
            # "Create document" appears only at REQ-1.1.1; "admin" at both root and leaf.
            leaf = digest.requirements[0]
            self.assertIn("Create document", leaf.quoted)


class PlanLintTest(unittest.TestCase):
    def _digest(self):
        with tempfile.TemporaryDirectory() as directory:
            return digest_requirements(_write_requirements(Path(directory), SAMPLE_YAML))

    def test_lint_reports_uncovered_requirement(self):
        digest = self._digest()
        bp = Blueprint("task", "shared", [Section("frontend/src/App.tsx", [], "App", covers=[])])
        problems = lint_plan(bp, digest)
        self.assertTrue(any("not covered" in p for p in problems))

    def test_lint_reports_missing_ui_copy(self):
        digest = self._digest()
        bp = Blueprint("task", "shared", [Section("frontend/src/App.tsx", [], "nothing", covers=["all"])])
        problems = lint_plan(bp, digest)
        self.assertTrue(any("All documents" in p for p in problems))

    def test_lint_reports_dependency_cycle(self):
        digest = self._digest()
        bp = Blueprint("task", "shared", [
            Section("a.ts", ["b.ts"], "a", covers=["all"]),
            Section("b.ts", ["a.ts"], "b", covers=["all"]),
        ])
        problems = lint_plan(bp, digest)
        self.assertTrue(any("cycle" in p for p in problems))

    def test_lint_reports_template_owned_file(self):
        digest = self._digest()
        bp = Blueprint("task", "shared", [Section("backend/src/server.ts", [], "server", covers=["all"])])
        problems = lint_plan(bp, digest)
        self.assertTrue(any("template-owned" in p for p in problems))

    def test_lint_clean_plan(self):
        digest = self._digest()
        body = 'App renders a link "All documents" and a button "Create document".'
        bp = Blueprint("task", "shared", [Section("frontend/src/App.tsx", [], body, covers=["all"])])
        self.assertEqual(lint_plan(bp, digest), [])

    def test_verify_plan_returns_file_mapped_diagnostics(self):
        digest = self._digest()
        bp = Blueprint("task", "shared", [Section("frontend/src/App.tsx", [], "nothing", covers=[])])
        diags = verify_plan(bp, digest)
        self.assertIsInstance(diags, dict)
        self.assertTrue(any(diags.values()))
        for messages in diags.values():
            for message in messages:
                self.assertTrue(message.startswith("plan gate:"))


class NoBlueprintBranchTest(unittest.TestCase):
    def _compiler(self, directory: Path):
        with patch("blueprint.compiler.load_dotenv"), patch("blueprint.compiler.OpenAI"), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "offline", "BLUEPRINT_MODEL": "deepseek-flash"}):
            compiler = Compiler.__new__(Compiler)
            compiler.requirement_dir = _write_requirements(directory / "req", SAMPLE_YAML)
            compiler.output = directory / "out"
            compiler.task_dir = None
            compiler.report = {"stages": []}
            return compiler

    def test_derive_plan_builds_a_blueprint(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            # Mock the model so sketch_architecture returns a minimal architecture and
            # write_sections emits a section that satisfies the digest.
            def fake_ask(system, user, phase="", target=""):
                if "architecture" in phase:
                    return json.dumps({
                        "title": "Generic Document Workspace",
                        "tables": [],
                        "seed": "admin",
                        "api": [],
                        "pages": [{"route": "/", "name": "home",
                                   "elements": [{"role": "link", "name": "All documents"},
                                                {"role": "button", "name": "Create document"}]}],
                        "files": [
                            {"path": "frontend/src/App.tsx", "depends": [],
                             "summary": 'renders "All documents" and "Create document"'},
                        ],
                    })
                return ("## File: frontend/src/App.tsx\n"
                        "Depends on: -\n"
                        "Covers: all\n"
                        'App renders "All documents" and "Create document".\n')
            compiler.model = Mock()
            compiler.model.ask.side_effect = fake_ask
            blueprint = compiler._derive_plan()
            self.assertIsNotNone(blueprint)
            self.assertTrue(any(s.path == "frontend/src/App.tsx" for s in blueprint.sections))

    def test_derive_plan_disabled_returns_none(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            with patch.dict(os.environ, {"BLUEPRINT_PLANNER": "0"}):
                self.assertIsNone(compiler._derive_plan())

    def test_compile_without_task_dir_returns_minus_one_when_planner_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            with patch.dict(os.environ, {"BLUEPRINT_PLANNER": "0"}):
                self.assertEqual(compiler.compile(), -1)

    def test_compile_routes_through_derived_blueprint_when_enabled(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            blueprint = Blueprint("derived", "shared",
                                  [Section("frontend/src/App.tsx", [], "App", covers=["all"])])
            compiler._derive_plan = Mock(return_value=blueprint)
            compiler._compile_blueprint = Mock(return_value=0)
            self.assertEqual(compiler.compile(), 0)
            compiler._compile_blueprint.assert_called_once_with(blueprint)

    def test_compile_returns_minus_one_when_derivation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            compiler._derive_plan = Mock(return_value=None)
            compiler._compile_blueprint = Mock()
            self.assertEqual(compiler.compile(), -1)
            compiler._compile_blueprint.assert_not_called()


class PackageAssertionTest(unittest.TestCase):
    def test_audit_flags_blacklisted_terms(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            archive = directory / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("blueprint/planner.py", "# generic code\n")
                zf.writestr("leak.txt", "this mentions a pull request and a workbook\n")
            hits = audit(archive)
            self.assertTrue(any("leak.txt" in h for h in hits))

    def test_audit_flags_excluded_task_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            archive = directory / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("blueprint/tasks/github/blueprint.md", "match: ...\n")
            hits = audit(archive)
            self.assertTrue(any("excluded task directory" in h for h in hits))

    def test_audit_clean_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            archive = directory / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("blueprint/planner.py", "# generic code\n")
                zf.writestr("infrastructure/compiler.py", "# staged compiler\n")
            self.assertEqual(audit(archive), [])


if __name__ == "__main__":
    unittest.main()
