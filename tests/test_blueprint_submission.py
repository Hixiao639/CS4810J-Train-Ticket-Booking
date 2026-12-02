from pathlib import Path
from types import SimpleNamespace
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from blueprint.compiler import Blueprint, Compiler, IncompleteReply, Model, REPAIR_RULES, Section, extract_code, repair_targets
from scripts.package_agent import package


class BlueprintSubmissionTest(unittest.TestCase):
    def test_incomplete_model_reply_is_recorded_and_rejected(self):
        with patch("blueprint.compiler.load_dotenv"), patch("blueprint.compiler.OpenAI"), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "offline", "MAX_OUTPUT_TOKENS": "8192",
                                     "BLUEPRINT_MODEL": "deepseek-flash", "BLUEPRINT_REASONING": "low"}):
            model = Model()
            for reason, content in [("length", "=== FILE: target.ts ===\n```ts\nexport const good = 1;\n```"),
                                    ("stop", "\n")]:
                with self.subTest(reason=reason):
                    model.client.chat.completions.create.return_value = SimpleNamespace(
                        usage=None, choices=[SimpleNamespace(finish_reason=reason, message=SimpleNamespace(content=content))])
                    with self.assertRaises(IncompleteReply):
                        model.ask("system", "user", phase="repair", target="target.ts")
                    self.assertEqual(model.requests[-1]["finish_reason"], reason)
                    self.assertEqual(model.requests[-1]["completion_limit"], 8192)
            model.client.chat.completions.create.return_value = SimpleNamespace(
                usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="source"))])
            self.assertEqual(model.ask("system", "user", phase="generation", target="target.ts", compact=True), "source")
            kwargs = model.client.chat.completions.create.call_args.kwargs
            self.assertEqual(kwargs["extra_body"], {"thinking": {"type": "disabled"}})
            self.assertNotIn("reasoning_effort", kwargs)
        self.assertEqual(model.usage["truncated"], 1)

    def test_generation_retries_without_writing_partial_source(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.output = Path(directory)
            compiler.model = Mock()
            compiler.report = {"stages": []}
            target = Section("app.ts", ["dep.ts"], "entry point")
            blueprint = Blueprint("task", "", [Section("dep.ts", [], "Export dependency."), target])
            output = compiler.output / target.path

            def reply(*args, **kwargs):
                self.assertFalse(output.exists())
                return "```ts\nexport const app = 1;" if compiler.model.ask.call_count == 1 else "```ts\nexport const app = 2;\n```"

            compiler.model.ask.side_effect = reply
            compiler.write_file(blueprint, target, {"dep.ts": "export const dep = 1;\n// implementation"})
            self.assertEqual(output.read_text(), "export const app = 2;\n")
            self.assertIn("Export dependency.", compiler.model.ask.call_args.args[1])
            self.assertNotIn("// implementation", compiler.model.ask.call_args.args[1])
            with self.assertRaises(IncompleteReply):
                extract_code("```ts\n \n```")
            with self.assertRaises(IncompleteReply):
                extract_code("```ts\nexport {}\n```\n\n```ts\nexport {}\n```")

    def test_missing_export_targets_provider_before_consumer(self):
        app = "frontend/src/App.tsx"
        editor = "frontend/src/Editor.tsx"
        blueprint = Blueprint("task", "", [Section(app, [editor], ""), Section(editor, [], "")])
        errors = "frontend/src/main.tsx(3,9): error TS2305: Module './App' has no exported member 'App'."
        self.assertEqual(list(repair_targets(blueprint, errors, "", set())), [app])
        errors = "frontend/src/App.tsx(1,9): error TS2305: Module '\"./Editor\"' has no exported member 'Editor'."
        self.assertEqual(list(repair_targets(blueprint, errors, "", {app, editor})), [editor, app])
        self.assertEqual(list(repair_targets(blueprint, errors, "", set())), [editor])
        build = ('src/App.tsx (1:9): "Editor" is not exported by "src/Editor.tsx"\n'
                 'file: /generated/frontend/src/App.tsx:1:9')
        self.assertEqual(list(repair_targets(blueprint, "", build, set())), [editor])
        unrelated = "backend/src/seed.ts"
        blueprint.sections.append(Section(unrelated, [], ""))
        errors = f"{unrelated}(1,1): error TS1005: expected ';'.\n{errors}"
        self.assertEqual(list(repair_targets(blueprint, errors, build, set())), [editor, unrelated])

    def test_repair_pass_continues_after_first_target_produces_no_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.task_dir = Path(directory)
            compiler.requirement_dir = Path(directory) / "input"
            compiler.output = Path(directory) / "output"
            compiler.report = {"stages": []}
            first, second = "backend/src/routes.ts", "frontend/src/App.tsx"
            compiler.model = SimpleNamespace(usage={}, name="offline", requests=[])
            compiler.generate = Mock()
            compiler.install = Mock()
            compiler.typecheck = Mock(side_effect=[f"{first}(1,1): error TS1005: expected ';'.\n"
                                                   f"{second}(1,1): error TS1005: expected ';'.", ""])
            compiler.check_candidate = Mock(side_effect=[(0, "build-failed", "vite failed"), (3, "ready", "")])
            compiler.repair = Mock(side_effect=[[], [second]])
            blueprint = Blueprint("task", "", [Section(first, [], ""), Section(second, [], "")])
            with patch("blueprint.compiler.parse_blueprint", return_value=blueprint), \
                 patch("blueprint.compiler.record_inputs"), patch("blueprint.compiler.shutil.copytree"), \
                 patch.dict(os.environ, {"BLUEPRINT_TYPE_ROUNDS": "1", "BLUEPRINT_REPAIR_CALLS": "2"}):
                self.assertEqual(compiler.compile(), 0)
            self.assertEqual([call.kwargs["only"] for call in compiler.repair.call_args_list], [first, second])

    def test_archive_only_contains_runtime_files_from_revision(self):
        task_dirs = ["12306", "bookstack", "ctrip", "keep", "prestashop", "stackoverflow"]
        files = ["main.py", "requirements.txt", "blueprint/compiler.py", "blueprint/harness.py", "blueprint/check.py",
                 "input/official/arc-bench-web--keep.tests.json", "scripts/run_official_tests.py", ".env"]
        files += [f"blueprint/tasks/{name}/blueprint.md" for name in task_dirs]
        # The mock returns one output per check_output call: rev-parse, ls-tree, then one
        # git-show per selected file (in sorted order). Provide enough byte blobs.
        selected = sorted(n for n in files if n.startswith(("infrastructure/", "blueprint/"))
                          and n != "blueprint/check.py" or ("/" not in n and n.endswith((".py", ".txt"))))
        blobs = [f"content-{name}".encode() for name in selected]
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "agent.zip"
            with patch("scripts.package_agent.subprocess.check_output",
                       side_effect=["abc\n", "\n".join(files), *blobs]):
                package("HEAD", destination)
            with zipfile.ZipFile(destination) as archive:
                names = archive.namelist()
                self.assertIn("main.py", names)
                self.assertIn("blueprint/compiler.py", names)
                self.assertNotIn("blueprint/check.py", names)
                self.assertNotIn("input/official/arc-bench-web--keep.tests.json", names)
                self.assertNotIn("scripts/run_official_tests.py", names)
                self.assertNotIn(".env", names)
                # All six task blueprints are packaged; the two excluded names are absent.
                for name in task_dirs:
                    self.assertIn(f"blueprint/tasks/{name}/blueprint.md", names)

    def test_repair_prompt_has_a_hard_character_cap_and_only_edits_target(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.output = Path(directory)
            (compiler.output / "target.ts").write_text("old")
            (compiler.output / "dep.ts").write_text("export const value = 1;\n" + "x" * 8000)
            compiler.model = Mock()
            compiler.model.ask.return_value = "=== FILE: dep.ts ===\nwrong\n=== FILE: target.ts ===\nfixed\n"
            blueprint = Blueprint("task", "x" * 8000, [Section("target.ts", ["dep.ts"], "description"),
                                                         Section("dep.ts", [], "dependency")])
            with patch.dict(os.environ, {"BLUEPRINT_PROMPT_CHARS": "1200"}):
                self.assertEqual(compiler.repair_once(blueprint, "error", only="target.ts"), ["target.ts"])
            system, user = compiler.model.ask.call_args.args
            self.assertEqual(system, REPAIR_RULES)
            self.assertLessEqual(len(system) + len(user), 1200)
            self.assertIn("export const value = 1;", user)
            self.assertTrue((compiler.output / "dep.ts").read_text().startswith("export"))

    def test_repair_leaves_source_unchanged_on_prose_or_invalid_syntax(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.output = Path(directory)
            target = compiler.output / "target.ts"
            target.write_text("export const original = true;\n")
            compiler.report = {"stages": []}
            compiler.model = Mock()
            blueprint = Blueprint("task", "", [Section("target.ts", [], "description")])
            compiler.model.ask.return_value = "=== FILE: target.ts ===\nHere is the fix:\n```ts\nexport {}\n```"
            self.assertEqual(compiler.repair_once(blueprint, "error", only="target.ts"), [])
            compiler.model.ask.return_value = "=== FILE: target.ts ===\n```ts\nfunction broken {\n```"
            with patch("blueprint.compiler.invalid_typescript", return_value={"target.ts"}):
                self.assertEqual(compiler.repair_once(blueprint, "error", only="target.ts"), [])
            self.assertEqual(target.read_text(), "export const original = true;\n")

    def test_failed_repair_restores_bootable_source(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.task_dir = Path(directory)
            compiler.requirement_dir = Path(directory) / "input"
            compiler.output = Path(directory) / "output"
            compiler.report = {"stages": []}
            compiler.model = SimpleNamespace(usage={}, name="offline", requests=[])
            target = compiler.output / "app.ts"
            compiler.generate = Mock(side_effect=lambda _: target.write_text("working"))
            compiler.install = Mock()
            compiler.typecheck = Mock(return_value="app.ts type warning")
            compiler.check_candidate = Mock(side_effect=[(3, "ready", ""), (0, "build-failed", "broken")])

            def break_candidate(*args, **kwargs):
                target.write_text("broken")
                return ["app.ts"]

            compiler.repair = Mock(side_effect=break_candidate)
            with patch("blueprint.compiler.parse_blueprint", return_value=Blueprint("task", "", [Section("app.ts", [], "")])), \
                 patch("blueprint.compiler.record_inputs"), patch("blueprint.compiler.shutil.copytree"), \
                 patch.dict(os.environ, {"BLUEPRINT_TYPE_ROUNDS": "2"}):
                self.assertEqual(compiler.compile(), 0)
            self.assertEqual(target.read_text(), "working")
            self.assertEqual(compiler.report["selected_status"], "ready")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_cold_start_distinguishes_seed_failure_from_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.output = Path(directory)
            dist = compiler.output / "backend/dist"
            dist.mkdir(parents=True)
            server = """
const { createServer } = require('node:http');
const server = createServer((request, response) => {
  const health = request.url === '/api/health';
  response.setHeader('Content-Type', health ? 'application/json' : 'text/html');
  response.end(health ? JSON.stringify({ status: 'ok' }) : '<html></html>');
});
server.listen(Number(process.env.PORT), () => {
  console.log('Application listening at http://localhost:' + server.address().port);
});
"""
            with patch("blueprint.compiler.run", return_value=subprocess.CompletedProcess([], 0, "", "")):
                for prefix, expected in [("", "ready"), ("console.error('Seeding failed; test');", "seed-failed")]:
                    with self.subTest(expected=expected):
                        (dist / "server.js").write_text(prefix + server)
                        self.assertEqual(compiler.check_candidate()[1], expected)

    def test_single_target_escalates_fast_to_deep_then_stalls_without_blocking_other_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Compiler.__new__(Compiler)
            compiler.task_dir = Path(directory)
            compiler.requirement_dir = Path(directory) / "input"
            compiler.output = Path(directory) / "output"
            compiler.output.mkdir(parents=True)
            compiler.report = {"stages": []}
            stalled_file = "backend/src/routes.ts"
            healthy_file = "frontend/src/App.tsx"
            compiler.model = SimpleNamespace(usage={}, name="offline", requests=[])

            def seed_files(_bp):
                for rel in (stalled_file, healthy_file):
                    p = compiler.output / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text("export const v = 0;\n", encoding="utf-8")

            compiler.generate = Mock(side_effect=seed_files)
            compiler.install = Mock()
            compiler.typecheck = Mock(
                side_effect=[
                    f"{stalled_file}(10,3): error TS2339: Property 'missing' does not exist.\n"
                    f"{healthy_file}(4,1): error TS1005: ';' expected.",
                    f"{stalled_file}(12,3): error TS2339: Property 'missing' does not exist.\n"
                    f"{healthy_file}(5,1): error TS2322: Type 'string' is not assignable to type 'number'.",
                    f"{stalled_file}(14,3): error TS2339: Property 'missing' does not exist.\n"
                    f"{healthy_file}(6,1): error TS2345: Argument of type 'null' is not assignable.",
                    "",
                ]
            )
            compiler.check_candidate = Mock(
                side_effect=[
                    (1, "health-failed", "err"),
                    (1, "health-failed", "err"),
                    (1, "health-failed", "err"),
                    (3, "ready", ""),
                ]
            )
            calls: list[tuple[str | None, str | None, bool]] = []

            def fake_repair(_bp, _ev, only=None, *, stubs=None, tier=None, force_full_file=False):
                calls.append((only, tier, force_full_file))
                if only == stalled_file:
                    return []
                (compiler.output / healthy_file).write_text(f"export const v = {len(calls)};\n", encoding="utf-8")
                return [healthy_file]

            compiler.repair = Mock(side_effect=fake_repair)
            bp = Blueprint("task", "", [Section(stalled_file, [], ""), Section(healthy_file, [], "")])
            with patch("blueprint.compiler.parse_blueprint", return_value=bp), patch(
                "blueprint.compiler.record_inputs"
            ), patch("blueprint.compiler.shutil.copytree"), patch.dict(
                os.environ, {"BLUEPRINT_TYPE_ROUNDS": "3", "BLUEPRINT_REPAIR_CALLS": "10"}
            ):
                self.assertEqual(compiler.compile(), 0)

            stalled_calls = [c for c in calls if c[0] == stalled_file]
            # Round 0: standard/patch -> Round 1: deep/full-file -> Round 2: skipped via stall fuse!
            self.assertEqual(stalled_calls, [(stalled_file, "standard", False), (stalled_file, "deep", True)])
            stalled_stages = [s for s in compiler.report["stages"] if s["stage"] == "repair-target-stalled"]
            self.assertEqual(len(stalled_stages), 1)
            self.assertEqual(stalled_stages[0]["file"], stalled_file)
            # Healthy file was still repaired in Round 2 despite stalled_file tripping the fuse
            self.assertEqual(len([c for c in calls if c[0] == healthy_file]), 3)
