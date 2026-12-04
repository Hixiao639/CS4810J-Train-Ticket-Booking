"""Exercise in-process pass composition and the unified CLI without model requests."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from importlib import import_module
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import sys
from unittest.mock import patch

from infrastructure.compiler import Compiler
from infrastructure.utils.presentation.logging import session_info


PASSES = [
    ("00_project_initialization", "project_initialization"),
    ("01_explore_requirement", "explore_requirement"),
    ("02_build_db_schema", "build_db_schema"),
    ("03_infer_db_obligations", "infer_db_obligations"),
    ("04_check_db_obligations", "check_db_obligations"),
    ("05_implement_db", "implement_db"),
    ("06_design_backend_apis", "design_backend_apis"),
    ("07_check_backend_apis", "check_backend_apis"),
    ("08_implement_backend_tdd", "implement_backend_tdd"),
    ("09_design_ui", "design_frontend_ui"),
    ("10_implement_ui", "implement_frontend_ui"),
    ("11_design_frontend_triggers", "design_frontend_triggers"),
    ("12_implement_frontend_tdd", "implement_frontend_triggers"),
]


class CompilerPipeline(unittest.TestCase):
    def test_full_order_arguments_state_and_real_stage_log_context(self):
        calls = []
        original_argv = sys.argv[:]
        with TemporaryDirectory(prefix="compiler 中文 ") as temporary:
            root = Path(temporary)
            compiler = Compiler(root / "input", root / "application with spaces", model_log=True, port=33042)

            def load(module):
                function = next(function for name, function in PASSES if name == module)
                def execute(*arguments, **options):
                    session = session_info()
                    self.assertTrue(session['model_log'])
                    self.assertTrue(session['debug_model_io'])
                    self.assertTrue(session['stage'].startswith('Stage ' + module[:2]))
                    calls.append((module, arguments))
                    self.assertEqual(options, {"port": 33042} if module.startswith("00") else {})
                    return {"pass": module}
                return SimpleNamespace(**{function: execute})

            with patch('infrastructure.compiler.import_module', side_effect=load), redirect_stdout(StringIO()):
                self.assertEqual(compiler.compile(), compiler.output_dir)
            self.assertEqual([name for name, _ in calls], [name for name, _ in PASSES])
            self.assertEqual(calls[0][1], (compiler.output_dir,))
            for module, arguments in calls[1:]:
                expected = (compiler.input_dir, compiler.arc_dir) if module[:2] in {'01', '09', '10', '11', '12'} else (compiler.arc_dir,)
                self.assertEqual(arguments, expected)
            self.assertEqual(compiler.artifacts['frontend_e2e']['pass'], '12_implement_frontend_tdd')
            self.assertIsNone(compiler.current_stage)
            self.assertIsNone(session_info())
            self.assertEqual(sys.argv, original_argv)
            log = (compiler.output_dir / 'compiler.log').read_text(encoding='utf-8')
            self.assertIn('Stage 00', log)
            self.assertIn('Stage 12', log)

    def test_failure_stops_later_passes_and_preserves_completed_results(self):
        def load(module):
            if module == '00_project_initialization':
                return SimpleNamespace(project_initialization=lambda output, port: ['package.json'])
            raise ValueError('Invalid requirement JSON')
        with TemporaryDirectory() as temporary:
            compiler = Compiler(Path(temporary) / 'input', Path(temporary) / 'output')
            with patch('infrastructure.compiler.import_module', side_effect=load) as loader, redirect_stdout(StringIO()):
                with self.assertRaisesRegex(ValueError, 'Invalid requirement JSON'):
                    compiler.compile()
            self.assertEqual(loader.call_count, 2)
            self.assertEqual(compiler.current_stage, '01_explore_requirement.py')
            self.assertEqual(compiler.artifacts, {'project_files': ['package.json']})
            self.assertIsNone(session_info())

    def test_numbered_modules_expose_the_composed_pass_functions(self):
        for module, function in PASSES:
            self.assertTrue(callable(getattr(import_module(module), function)))

    def test_real_initialization_and_requirement_pass_compose_without_models(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'input'
            source.mkdir()
            (source / 'requirements.yaml').write_text('id: ROOT\nname: Empty application\nchildren: []\n')
            compiler = Compiler(source, root / 'output')
            with redirect_stdout(StringIO()):
                compiler._run('00_project_initialization', 'project_initialization', compiler.output_dir)
                result = compiler._run('01_explore_requirement', 'explore_requirement', source, compiler.arc_dir)
            self.assertEqual(result['id'], 'ROOT')
            self.assertTrue((compiler.output_dir / 'package.json').is_file())
            self.assertTrue((compiler.arc_dir / 'requirements.json').is_file())
            self.assertFalse((compiler.output_dir / 'model_calls.jsonl').exists())

    def test_all_real_passes_compose_for_a_no_operations_requirement(self):
        """Exercise artifact handoffs through all passes with no remote calls or npm installation."""
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'input'
            source.mkdir()
            (source / 'requirements.yaml').write_text('id: ROOT\nname: Empty module\ndescription:\n  text: No business operations, data or pages.\nscenarios: []\nchildren: []\n')
            compiler = Compiler(source, root / 'application')
            proposals = {
                '02_build_db_schema': {'entities': {}, 'related_fields': []},
                '03_infer_db_obligations': {'requirement': {'read': [], 'write': []}, 'steps': {}},
                '06_design_backend_apis': {'apis': {}, 'requirement_apis': []},
                '09_design_ui': {'pages': {}, 'elements': {}, 'bindings': {}, 'requirement_ui': [], 'step_ui': {}},
            }
            with ExitStack() as stack, redirect_stdout(StringIO()):
                models = []
                for module, proposal in proposals.items():
                    model = stack.enter_context(patch.object(import_module(module), 'TextModel'))
                    model.return_value.generate_json.return_value = proposal
                    models.append(model)
                install = stack.enter_context(patch.object(import_module('08_implement_backend_tdd'), 'install_dependencies'))
                compiler.compile()
            install.assert_called_once_with(compiler.output_dir)
            self.assertEqual(sum(model.return_value.generate_json.call_count for model in models), 4)
            self.assertEqual(compiler.artifacts['backend_checks']['status'], 'NO_APIS')
            self.assertEqual(compiler.artifacts['frontend_e2e']['status'], 'NO_UI')
            for name in ('requirements', 'db_schema', 'db_obligations', 'backend_apis',
                    'backend_tdd', 'ui_design', 'ui_checks', 'frontend_triggers', 'frontend_e2e'):
                self.assertTrue((compiler.arc_dir / (name + '.json')).is_file(), name)
            self.assertIsNone(compiler.current_stage)


if __name__ == '__main__':
    unittest.main()
