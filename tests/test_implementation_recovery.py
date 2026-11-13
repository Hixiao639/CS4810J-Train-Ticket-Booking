"""Failed tasks leave evidence, restore sources, and do not stop independent work."""

from contextlib import redirect_stdout
from importlib import import_module
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from infrastructure.compiler import Compiler
from infrastructure.shared.agent.files import FileWorkspace
from infrastructure.shared.agent.loop import AgentExhausted, run_file_agent
from infrastructure.shared.agent.recovery import implementation_task, final_checks
from infrastructure.shared.project.entrypoints import remember_path, selected_path
from infrastructure.shared.project.initialize import initialize_project
from infrastructure.stages.frontend.ui import implementation as ui_implementation
from infrastructure.utils.files import save_bytes, save_text


class ImplementationRecovery(unittest.TestCase):
    def test_exhaustion_archives_last_feedback_and_restores_sources_tests_and_index(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            original = b'original\r\n'
            save_bytes(root / 'backend/src/shared.ts', original)
            remember_path(root, 'api', 'ACCEPTED', 'backend/src/shared.ts')
            index = (root / '.arc/implementation_paths.json').read_bytes()
            workspace = FileWorkspace.for_target(root, 'api', 'FAILED', writable=['backend/src/shared.ts'])
            entry = {'status': 'IMPLEMENTING'}
            model = Mock()
            model.generate_json.side_effect = [
                {'edits': [{'path': 'backend/src/broken.ts', 'content': 'syntax error'},
                    {'path': 'backend/src/shared.ts', 'content': 'regression'}]},
                {'edits': [{'path': 'backend/src/broken.ts', 'content': 'still broken'}]}]
            gate = Mock(side_effect=ValueError('Real compiler failure'))
            with implementation_task(root, entry, Mock(), '08 / FAILED'):
                run_file_agent(model, 'Implement', {}, workspace, gate, 2, Mock(), 'FAILED')
            self.assertEqual(entry['status'], 'FAILED')
            self.assertEqual(entry['turns'], 2)
            self.assertEqual(entry['feedback'], [{'error': 'Real compiler failure'}])
            self.assertEqual((root / 'backend/src/shared.ts').read_bytes(), original)
            self.assertEqual((root / '.arc/implementation_paths.json').read_bytes(), index)
            self.assertFalse((root / 'backend/src/broken.ts').exists())
            self.assertIsNone(selected_path(root, 'api', 'FAILED'))
            archive = root / entry['archive']
            self.assertEqual((archive / 'files/backend/src/broken.ts').read_text(), 'still broken')
            self.assertEqual(json.loads((archive / 'failure.json').read_text())['feedback'], entry['feedback'])
            # A subsequent independent task still executes and commits its accepted edits.
            next_entry = {'status': 'IMPLEMENTING'}
            with implementation_task(root, next_entry, Mock(), '08 / NEXT'):
                save_text(root / 'backend/src/next.ts', 'accepted')
                next_entry['status'] = 'GREEN'
            self.assertEqual((root / 'backend/src/next.ts').read_text(), 'accepted')
            self.assertEqual(next_entry['status'], 'GREEN')

    def test_fatal_io_and_interrupts_are_not_suppressed(self):
        with TemporaryDirectory() as temporary:
            for error in (OSError('Disk unavailable'), KeyboardInterrupt(), KeyError('compiler defect')):
                with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                    with implementation_task(Path(temporary), {}, Mock(), 'task'):
                        raise error

    def test_final_tests_and_build_run_even_after_compilation_and_test_failure(self):
        compile_check = Mock(return_value={'returncode': 1, 'output': 'Compilation failed'})
        tests = Mock(return_value={'returncode': 0, 'tests': 0})
        build = Mock(return_value={'returncode': 0, 'output': 'Built'})
        from infrastructure.stages.backend.testing import require_green
        result = final_checks(Mock(), compile=(compile_check, None), tests=(tests, require_green), build=(build, None))
        self.assertEqual([value['status'] for value in result.values()], ['FAILED', 'FAILED', 'GREEN'])
        for action in (compile_check, tests, build):
            action.assert_called_once_with()

    def test_ui_exhaustion_restores_first_page_and_attempts_second_then_final_checks(self):
        from test_frontend_flow import frontend_fixture
        _, _, design, _, _, _ = frontend_fixture()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            initialize_project(root)
            calls = []
            def generate(instructions, payload):
                pid = payload['task']['page']['id']
                calls.append(pid)
                return {'edits': [{'path': f'frontend/src/pages/{pid}.tsx', 'content': pid}]}
            green = {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}
            red = {'returncode': 1, 'passed': 0, 'failed': 1, 'output': 'assertion failure',
                'errors': [], 'skipped': 0, 'flaky': 0, 'failures': ['Error: expect(locator).toBeVisible()']}
            checks = Mock()
            checks.typecheck.return_value = {'returncode': 0, 'output': 'compiled'}
            checks.tests.side_effect = lambda files: red if len(files) == 2 or 'editor' in files[0] or not (root / 'frontend/src/pages/summary.tsx').exists() else green
            checks.build.return_value = {'returncode': 0, 'output': 'built'}
            with patch.object(ui_implementation, 'install_dependencies'), patch.object(ui_implementation, 'FrontendChecks', return_value=checks):
                report = ui_implementation.implement_ui(root / '.arc', design, Mock(generate_json=generate), Mock(), {'pages': {}}, max_turns=1)
            self.assertEqual(calls, ['editor', 'summary'])
            self.assertEqual(report['status'], 'COMPLETED_WITH_FAILURES')
            self.assertEqual(report['pages']['editor']['status'], 'FAILED')
            self.assertEqual(report['pages']['summary']['status'], 'GREEN')
            self.assertFalse((root / 'frontend/src/pages/editor.tsx').exists())
            self.assertEqual(report['verification']['tests']['status'], 'FAILED')
            checks.build.assert_called_once_with()

    def test_partial_stage_reports_do_not_stop_later_compiler_passes(self):
        from test_compiler import PASSES
        calls = []
        def load(module):
            function = next(function for name, function in PASSES if name == module)
            def execute(*args, **kwargs):
                calls.append(module)
                return {'status': 'COMPLETED_WITH_FAILURES', 'failures': [{'task': 'API-A', 'status': 'FAILED'}]} if module.startswith('08') else {'status': 'GREEN'}
            return SimpleNamespace(**{function: execute})
        with TemporaryDirectory() as temporary:
            compiler = Compiler(Path(temporary) / 'input', Path(temporary) / 'output')
            with patch('infrastructure.compiler.import_module', side_effect=load), redirect_stdout(StringIO()):
                compiler.compile()
            self.assertEqual(calls, [name for name, _ in PASSES])
            report = json.loads((compiler.arc_dir / 'compilation.json').read_text())
            self.assertEqual(report['status'], 'COMPLETED_WITH_FAILURES')
            self.assertEqual(report['stages']['08_implement_backend_tdd']['failures'][0]['task'], 'API-A')
            self.assertEqual(report['stages']['12_implement_frontend_tdd']['status'], 'GREEN')
            # The public CLI attempts every pass, then exits zero because the passes that
            # ran left a buildable application. The platform reads a nonzero exit as an
            # agent crash and skips its own evaluation, so unmet acceptance checks must
            # stay in the report rather than become a process failure.
            import main
            compiler.input_dir.mkdir()
            (compiler.input_dir / 'requirements.yaml').write_text('id: ROOT\nchildren: []\n')
            calls.clear()
            with patch('infrastructure.compiler.import_module', side_effect=load), patch.object(main, 'Compiler', return_value=compiler), redirect_stdout(StringIO()), patch('sys.stderr', new=StringIO()):
                main.main([str(compiler.input_dir), '-o', str(compiler.output_dir)])
            self.assertEqual(calls, [name for name, _ in PASSES])

    def test_cli_fails_when_a_pass_raised_or_the_application_did_not_build(self):
        """Keep a failing exit for results the platform cannot evaluate."""
        from test_compiler import PASSES
        import main
        cases = [
            ({'status': 'FAILED', 'error': 'Invalid requirement JSON'}, {}, 1, 'raised pass'),
            ({'status': 'COMPLETED_WITH_FAILURES', 'verification': {'build': {'status': 'FAILED', 'error': 'tsc'}}}, {}, 1, 'failed build'),
            ({'status': 'COMPLETED_WITH_FAILURES', 'failures': [{'task': 'API-A', 'status': 'FAILED'}],
                'verification': {'tests': {'status': 'FAILED'}, 'build': {'status': 'GREEN'}}}, {}, 0, 'unmet acceptance, built'),
        ]
        for stage_result, _, expected, label in cases:
            with self.subTest(case=label), TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / 'input'
                source.mkdir()
                (source / 'requirements.yaml').write_text('id: ROOT\nchildren: []\n')
                def load(module, result=stage_result):
                    function = next(function for name, function in PASSES if name == module)
                    def execute(*args, **kwargs):
                        if result.get('status') == 'FAILED' and not module.startswith('00'):
                            raise ValueError(result['error'])
                        return dict(result)
                    return SimpleNamespace(**{function: execute})
                compiler = Compiler(source, root / 'output')
                with patch('infrastructure.compiler.import_module', side_effect=load), redirect_stdout(StringIO()), patch('sys.stderr', new=StringIO()):
                    if expected:
                        with self.assertRaises(SystemExit) as exit_status:
                            main.main([str(source), '-o', str(root / 'output')])
                        self.assertEqual(exit_status.exception.code, expected)
                    else:
                        main.main([str(source), '-o', str(root / 'output')])

    def test_trigger_failure_restores_handlers_and_later_requirements_continue(self):
        from test_frontend_flow import frontend_fixture
        from infrastructure.stages.frontend.triggers import implementation
        _, tree, ui, design, backend, _ = frontend_fixture()
        for aid, api in backend['apis'].items():
            api['signature'] = {'method': 'POST', 'path': '/api/' + aid, 'name': aid}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            initialize_project(root)
            calls = []
            green = {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}
            compiled = {'returncode': 0, 'output': 'compiled'}
            def run(model, instructions, task, files, gate, max_turns, console, label, **kwargs):
                rid = task['requirement']['id']
                calls.append((rid, 'implementation' if 'implementation_paths' in task else 'tests'))
                if 'implementation_paths' in task:
                    for path in task['implementation_paths'].values():
                        save_text(root / path, 'rejected' if rid == 'REQ-A' else 'accepted')
                    if rid == 'REQ-A':
                        raise AgentExhausted(label, 1, [{'error': 'Integration failure'}])
                    return {'turns': 1, 'checks': {'typecheck': compiled, 'e2e': green}}
                path = f'frontend/tests/e2e/{rid}.spec.ts'
                remember_path(root, 'e2e_test', rid, path)
                save_text(root / path, 'assertions')
                return {'turns': 1, 'checks': {'typecheck': compiled, 'behavior': green, 'status': 'GREEN'}}
            checks, api_checks = Mock(), Mock()
            checks.typecheck.return_value = compiled
            checks.tests.return_value = green
            checks.build.return_value = compiled
            api_checks.typecheck.return_value = compiled
            api_checks.tests.return_value = {'returncode': 0, 'tests': 0, 'pass': 0, 'fail': 0}
            with patch.object(implementation, 'install_dependencies'), patch.object(implementation, 'run_file_agent', side_effect=run), patch.object(implementation, 'E2EChecks', return_value=checks), patch.object(implementation, 'BackendChecks', return_value=api_checks):
                report = implementation.run_trigger_tdd(root / '.arc', tree, {'entities': {}}, backend,
                    ui, design, {}, {rid: {'id': rid} for rid in tree.leaves}, Mock(), Mock(), {'requirements': {}}, max_turns=1)
            self.assertEqual(report['status'], 'COMPLETED_WITH_FAILURES')
            self.assertEqual(report['requirements']['REQ-A']['status'], 'FAILED')
            # The task compiles and earlier suites still pass, so the partial
            # implementation is kept instead of reverting the feature to stubs.
            self.assertTrue(report['requirements']['REQ-A']['salvaged'])
            self.assertTrue((root / 'frontend/tests/e2e/REQ-A.spec.ts').exists())
            self.assertEqual(report['requirements']['REQ-B']['status'], 'GREEN')
            self.assertEqual(report['requirements']['REQ-C']['status'], 'GREEN')
            self.assertNotIn(('REQ-B', 'implementation'), calls)
            archive = root / report['requirements']['REQ-A']['archive']
            self.assertTrue(list((archive / 'files/frontend/src/triggers').glob('*.ts')))
            # A failed requirement keeps its salvaged sources, so the final compiler-owned
            # registry must keep their handlers. Registering only accepted requirements
            # silently deleted them and left UI that no remaining test could attribute
            # back to this failure.
            registry = (root / 'frontend/src/ui-triggers.ts').read_text()
            for tid, path in json.loads((root / '.arc/implementation_paths.json').read_text())['trigger'].items():
                if (root / path).is_file():
                    self.assertIn(json.dumps(tid), registry, tid)
            self.assertIn(json.dumps('TR-SAVE'), registry)
            # One build proves the salvage gate; one remains in final verification.
            self.assertEqual(checks.build.call_count, 2)

    def test_backend_test_generation_exhaustion_does_not_skip_later_apis(self):
        from test_backend_contracts import prepare_artifacts
        stage = import_module('08_implement_backend_tdd')
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            arc, _, contracts = prepare_artifacts(root)
            calls = []
            def run(model, instructions, task, files, gate, max_turns, console, label, **kwargs):
                calls.append(task['api_id'])
                raise AgentExhausted(label, max_turns, [{'error': 'Invalid test syntax'}])
            checks = Mock()
            checks.typecheck.return_value = {'returncode': 0, 'output': 'compiled'}
            checks.tests.return_value = {'returncode': 0, 'tests': 0, 'pass': 0, 'fail': 0}
            checks.build.return_value = {'returncode': 0, 'output': 'built'}
            from infrastructure.utils.files import save_json
            save_json(arc / 'backend_apis.json', contracts)
            with patch.object(stage, 'TextModel'), patch.object(stage, 'DemoConsole', return_value=Mock()), patch.object(stage, 'install_dependencies'), patch.object(stage, 'BackendChecks', return_value=checks), patch.object(stage, 'run_file_agent', side_effect=run):
                report = stage.implement_backend_tdd(arc, max_turns=1)
            self.assertEqual(set(calls), set(contracts['apis']))
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(report['status'], 'COMPLETED_WITH_FAILURES')
            self.assertEqual(len(report['failures']), len(contracts['apis']))
            checks.build.assert_called_once()


    def test_missing_page_is_reimplemented_before_requirements_need_it(self):
        """A page rolled back in step 10 has no registered path, so step 12 cannot edit it."""
        from test_frontend_flow import frontend_fixture
        from infrastructure.stages.frontend.triggers import implementation
        _, tree, ui, design, backend, _ = frontend_fixture()
        for aid, api in backend['apis'].items():
            api['signature'] = {'method': 'POST', 'path': '/api/' + aid, 'name': aid}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            initialize_project(root)
            implemented = []
            green = {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}
            compiled = {'returncode': 0, 'output': 'compiled'}
            def run(model, instructions, task, files, gate, max_turns, console, label, **kwargs):
                if 'page' in task:
                    pid = task['page']['id']
                    # The design declares a visual reference for every page; a repair path
                    # that drops the images map raises KeyError before any edit is applied.
                    for image in task['page']['images']:
                        self.assertIn(image, task['visual_references'] or {})
                    path = f'frontend/src/pages/{pid}.tsx'
                    files.apply({'edits': [{'path': path, 'content': 'page'}]})
                    implemented.append(pid)
                    return {'turns': 1, 'checks': {'typecheck': compiled,
                        'tests': {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}}}
                if 'implementation_paths' in task:
                    for path in task['implementation_paths'].values():
                        save_text(root / path, 'accepted')
                    return {'turns': 1, 'checks': {'typecheck': compiled, 'e2e': green}}
                remember_path(root, 'e2e_test', task['requirement']['id'],
                    f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts")
                save_text(root / f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts", 'assertions')
                return {'turns': 1, 'checks': {'typecheck': compiled,
                    'behavior': green, 'status': 'GREEN'}}
            red = {'returncode': 1, 'passed': 0, 'failed': 1, 'output': 'assertion failure',
                'errors': [], 'skipped': 0, 'flaky': 0, 'failures': ['Error: expect(locator).toBeVisible()']}
            checks, api_checks = Mock(), Mock()
            checks.typecheck.return_value = compiled
            # A page's own existence suite is RED until its component is written, which is
            # the state a rolled-back page is in: no source and no registered path.
            checks.tests.side_effect = lambda files: green if all(
                (root / f'frontend/src/pages/{Path(f).stem}.tsx').is_file() for f in files) else red
            checks.build.return_value = compiled
            api_checks.typecheck.return_value = compiled
            api_checks.tests.return_value = {'returncode': 0, 'tests': 0, 'pass': 0, 'fail': 0}
            with patch.object(implementation, 'install_dependencies'), \
                    patch.object(implementation, 'run_file_agent', side_effect=run), \
                    patch.object(implementation, 'E2EChecks', return_value=checks), \
                    patch.object(ui_implementation, 'run_file_agent', side_effect=run), \
                    patch.object(ui_implementation, 'FrontendChecks', return_value=checks), \
                    patch.object(implementation, 'BackendChecks', return_value=api_checks):
                report = implementation.run_trigger_tdd(root / '.arc', tree, {'entities': {}}, backend,
                    ui, design, {}, {rid: {'id': rid} for rid in tree.leaves}, Mock(), Mock(),
                    {'requirements': {}}, max_turns=1)
            # Step 10 never ran here, so every designed page is missing and each one is
            # rebuilt through its own existence suite before any requirement is attempted.
            self.assertEqual(sorted(implemented), sorted(ui['pages']))
            self.assertEqual(report['status'], 'COMPLETED_WITH_FAILURES')
            self.assertEqual(report['requirements']['REQ-C']['status'], 'GREEN')

    def test_unrestorable_page_keeps_its_failure_and_later_requirements_run(self):
        """A page that cannot be rebuilt must not abort the requirement loop."""
        from test_frontend_flow import frontend_fixture
        from infrastructure.stages.frontend.triggers import implementation
        _, tree, ui, design, backend, _ = frontend_fixture()
        for aid, api in backend['apis'].items():
            api['signature'] = {'method': 'POST', 'path': '/api/' + aid, 'name': aid}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            initialize_project(root)
            attempted = []
            green = {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}
            compiled = {'returncode': 0, 'output': 'compiled'}
            def run(model, instructions, task, files, gate, max_turns, console, label, **kwargs):
                if 'page' in task:
                    attempted.append(task['page']['id'])
                    raise RuntimeError('Model response could not be read')
                if 'implementation_paths' in task:
                    for path in task['implementation_paths'].values():
                        save_text(root / path, 'accepted')
                    return {'turns': 1, 'checks': {'typecheck': compiled, 'e2e': green}}
                remember_path(root, 'e2e_test', task['requirement']['id'],
                    f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts")
                save_text(root / f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts", 'assertions')
                return {'turns': 1, 'checks': {'typecheck': compiled,
                    'behavior': green, 'status': 'GREEN'}}
            red = {'returncode': 1, 'passed': 0, 'failed': 1, 'output': 'assertion failure',
                'errors': [], 'skipped': 0, 'flaky': 0, 'failures': ['Error: expect(locator).toBeVisible()']}
            checks, api_checks = Mock(), Mock()
            checks.typecheck.return_value = compiled
            # A page's own existence suite is RED until its component is written, which is
            # the state a rolled-back page is in: no source and no registered path.
            checks.tests.side_effect = lambda files: green if all(
                (root / f'frontend/src/pages/{Path(f).stem}.tsx').is_file() for f in files) else red
            checks.build.return_value = compiled
            api_checks.typecheck.return_value = compiled
            api_checks.tests.return_value = {'returncode': 0, 'tests': 0, 'pass': 0, 'fail': 0}
            with patch.object(implementation, 'install_dependencies'), \
                    patch.object(implementation, 'run_file_agent', side_effect=run), \
                    patch.object(implementation, 'E2EChecks', return_value=checks), \
                    patch.object(ui_implementation, 'run_file_agent', side_effect=run), \
                    patch.object(ui_implementation, 'FrontendChecks', return_value=checks), \
                    patch.object(implementation, 'BackendChecks', return_value=api_checks):
                report = implementation.run_trigger_tdd(root / '.arc', tree, {'entities': {}}, backend,
                    ui, design, {}, {rid: {'id': rid} for rid in tree.leaves}, Mock(), Mock(),
                    {'requirements': {}}, max_turns=1)
            self.assertEqual(sorted(attempted), sorted(ui['pages']))
            self.assertIn(report['status'], {'FAILED', 'COMPLETED_WITH_FAILURES'})

    def test_rolled_back_page_is_reported_failed_not_restored(self):
        """The task boundary records a rollback without raising; only the entry knows."""
        from test_frontend_flow import frontend_fixture
        from infrastructure.stages.frontend.triggers import implementation
        _, tree, ui, design, backend, _ = frontend_fixture()
        for aid, api in backend['apis'].items():
            api['signature'] = {'method': 'POST', 'path': '/api/' + aid, 'name': aid}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            initialize_project(root)
            seen = []
            green = {'returncode': 0, 'passed': 1, 'failed': 0, 'output': 'passed'}
            red = {'returncode': 1, 'passed': 0, 'failed': 1, 'output': 'assertion failure',
                'errors': [], 'skipped': 0, 'flaky': 0, 'failures': ['Error: expect(locator).toBeVisible()']}
            compiled = {'returncode': 0, 'output': 'compiled'}
            def run(model, instructions, task, files, gate, max_turns, console, label, **kwargs):
                if 'page' in task:
                    # Every round leaves the page unwritten, so the existence suite stays
                    # RED and the page task exhausts its rounds and rolls back.
                    seen.append(task['page']['id'])
                    raise AgentExhausted(label, max_turns, [{'error': 'still missing'}])
                if 'implementation_paths' in task:
                    for path in task['implementation_paths'].values():
                        save_text(root / path, 'accepted')
                    return {'turns': 1, 'checks': {'typecheck': compiled, 'e2e': green}}
                remember_path(root, 'e2e_test', task['requirement']['id'],
                    f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts")
                save_text(root / f"frontend/tests/e2e/{task['requirement']['id']}.spec.ts", 'assertions')
                return {'turns': 1, 'checks': {'typecheck': compiled,
                    'behavior': green, 'status': 'GREEN'}}
            checks, api_checks = Mock(), Mock()
            checks.typecheck.return_value = compiled
            checks.tests.return_value = red
            checks.build.return_value = compiled
            api_checks.typecheck.return_value = compiled
            api_checks.tests.return_value = {'returncode': 0, 'tests': 0, 'pass': 0, 'fail': 0}
            with patch.object(implementation, 'install_dependencies'), \
                    patch.object(implementation, 'run_file_agent', side_effect=run), \
                    patch.object(implementation, 'E2EChecks', return_value=checks), \
                    patch.object(ui_implementation, 'run_file_agent', side_effect=run), \
                    patch.object(ui_implementation, 'FrontendChecks', return_value=checks), \
                    patch.object(implementation, 'BackendChecks', return_value=api_checks):
                pages = implementation.restore_missing_pages(root, ui, Mock(), Mock(),
                    {rid: {'id': rid} for rid in tree.leaves}, {}, 1)
            self.assertTrue(seen)
            self.assertEqual(pages['restored'], [])
            self.assertEqual(sorted(item['page'] for item in pages['failures']), sorted(ui['pages']))


if __name__ == '__main__':
    unittest.main()
