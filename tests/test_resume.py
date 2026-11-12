import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from infrastructure.compiler import Compiler
from infrastructure.utils import snapshots


class StageIndexTest(unittest.TestCase):
    def test_accepts_number_module_and_script_name(self):
        for value in ('10', '010', '10_implement_ui', '10_implement_ui.py'):
            self.assertEqual(snapshots.stage_index(Compiler.STAGES, value), 10, value)

    def test_zero_is_pass_zero_and_not_a_wildcard(self):
        self.assertEqual(snapshots.stage_index(Compiler.STAGES, '00'), 0)
        self.assertEqual(snapshots.stage_index(Compiler.STAGES, '0'), 0)

    def test_unknown_pass_is_rejected(self):
        for value in ('13', 'ui', '10_wrong'):
            with self.assertRaises(ValueError):
                snapshots.stage_index(Compiler.STAGES, value)


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.output = self.root / 'run'
        (self.output / '.arc').mkdir(parents=True)
        (self.output / 'backend').mkdir()
        (self.output / 'backend/app.ts').write_text('app')
        (self.output / 'node_modules/pkg').mkdir(parents=True)
        (self.output / 'node_modules/pkg/index.js').write_text('dependency')
        (self.output / '.arc/compilation.json').write_text('{"stages": {}}')

    def tearDown(self):
        self.directory.cleanup()

    def test_snapshot_sits_beside_the_output_and_skips_dependencies(self):
        target = snapshots.save_snapshot(self.output, snapshots.snapshot_root(self.output), '09_design_ui')
        self.assertEqual(target, self.root / 'run.snapshots/09_design_ui')
        self.assertEqual((target / 'backend/app.ts').read_text(), 'app')
        self.assertFalse((target / 'node_modules').exists())
        self.assertEqual(json.loads((target / snapshots.MANIFEST).read_text())['stage'], '09_design_ui')

    def test_restore_copies_into_an_empty_directory_and_drops_the_old_report(self):
        target = snapshots.save_snapshot(self.output, snapshots.snapshot_root(self.output), '09_design_ui')
        resumed = self.root / 'resumed'
        snapshots.restore_snapshot(target, resumed)
        self.assertEqual((resumed / 'backend/app.ts').read_text(), 'app')
        self.assertFalse((resumed / snapshots.MANIFEST).exists())
        self.assertFalse((resumed / '.arc/compilation.json').exists())

    def test_restore_never_overwrites_existing_work(self):
        target = snapshots.save_snapshot(self.output, snapshots.snapshot_root(self.output), '09_design_ui')
        busy = self.root / 'busy'
        busy.mkdir()
        (busy / 'keep.txt').write_text('mine')
        with self.assertRaises(ValueError):
            snapshots.restore_snapshot(target, busy)
        self.assertEqual((busy / 'keep.txt').read_text(), 'mine')


class ResumeTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.source = self.root / 'source'
        (self.source / '.arc').mkdir(parents=True)
        (self.source / '.arc/compilation.json').write_text(json.dumps(
            {'stages': {'09_design_ui': {'status': 'GREEN'}, '08_implement_backend_tdd': {'status': 'GREEN'}}}))
        snapshots.save_snapshot(self.source, snapshots.snapshot_root(self.source), '09_design_ui')
        (self.root / 'input').mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def run_resume(self, stage='10'):
        compiler = Compiler(self.root / 'input', self.root / 'resumed', snapshots=True)
        ran = []

        def fake_run(module, function, *arguments, **options):
            ran.append(module)
            compiler.report['stages'][module] = {'status': 'GREEN'}
            return {'status': 'GREEN'}
        with mock.patch.object(compiler, '_run', side_effect=fake_run), \
                mock.patch('infrastructure.compiler.show_panel'):
            compiler.resume(self.source, stage)
        return compiler, ran

    def test_only_the_passes_from_the_restart_point_run(self):
        compiler, ran = self.run_resume('10')
        self.assertEqual(ran, ['10_implement_ui', '11_design_frontend_triggers', '12_implement_frontend_tdd'])

    def test_report_keeps_all_13_passes_and_names_its_source(self):
        compiler, _ = self.run_resume('10')
        self.assertEqual(len(compiler.report['stages']), 13)
        self.assertEqual(compiler.report['resumed_from']['stage'], '10_implement_ui')
        self.assertTrue(compiler.report['resumed_from']['source'].endswith('09_design_ui'))
        self.assertEqual(compiler.report['status'], 'GREEN')

    def test_each_resumed_pass_snapshots_for_the_next_run(self):
        compiler, _ = self.run_resume('10')
        root = snapshots.snapshot_root(self.root / 'resumed')
        self.assertEqual(sorted(path.name for path in root.iterdir()),
                         ['10_implement_ui', '11_design_frontend_triggers', '12_implement_frontend_tdd'])

    def test_missing_snapshot_explains_how_to_get_one(self):
        with self.assertRaises(ValueError) as raised:
            self.run_resume('11')
        self.assertIn('10_implement_ui', str(raised.exception))

    def test_a_default_compiler_writes_no_snapshots(self):
        # The platform calls main.py without flags; it must see the same output as before.
        self.assertFalse(Compiler(self.root / 'input', self.root / 'plain').snapshots)

    def test_resume_from_pass_zero_is_refused(self):
        with self.assertRaises(ValueError):
            self.run_resume('0')


if __name__ == '__main__':
    unittest.main()
