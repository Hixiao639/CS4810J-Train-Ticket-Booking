import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from infrastructure.compiler import Compiler
from infrastructure.utils import budget


class BudgetTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.env = mock.patch.dict(os.environ, {'ARC_BUDGET_DIR': str(self.root / 'budget'),
            'ARC_BUDGET_CNY_PER_MTOKEN': '2'})
        self.env.start()
        (self.root / 'budget').mkdir()
        self.cap(10)

    def tearDown(self):
        self.env.stop()
        self.directory.cleanup()

    def cap(self, value):
        (self.root / 'budget/cap_cny').write_text(str(value))

    def test_disabled_without_the_environment_variable(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            budget.before_call()
            budget.begin_pass('12_implement_frontend_tdd', 10**6)
            budget.charge({'total_tokens': 10**9}, 'Stage 12', 'run')
            self.assertIsNone(budget.status())

    def test_charges_accumulate_across_runs_and_stop_calls_at_the_cap(self):
        budget.charge({'total_tokens': 3_000_000}, 'Stage 08', 'keep')
        budget.before_call()
        budget.charge({'total_tokens': 2_000_000}, 'Stage 12', 'so')
        self.assertAlmostEqual(budget.status()['spent'], 10.0)
        with self.assertRaises(budget.BudgetStop):
            budget.before_call()
        self.cap(20)
        budget.before_call()

    def test_a_pass_that_does_not_fit_stops_before_it_starts(self):
        estimate = budget.pass_estimate('12_implement_frontend_tdd', budget.REFERENCE_REQUIREMENT_BYTES)
        self.assertAlmostEqual(estimate, 4_600_000 * 2 / 1e6)
        budget.charge({'total_tokens': 1_000_000}, 'Stage 11', 'so')
        with self.assertRaises(budget.BudgetStop):
            budget.begin_pass('12_implement_frontend_tdd', budget.REFERENCE_REQUIREMENT_BYTES)
        budget.begin_pass('10_implement_ui', budget.REFERENCE_REQUIREMENT_BYTES)
        budget.end_pass()

    def test_budget_stop_passes_through_except_exception(self):
        def pass_with_fallback():
            try:
                raise budget.BudgetStop('cap')
            except Exception:
                return 'degraded'
        with self.assertRaises(budget.BudgetStop):
            pass_with_fallback()

    def test_live_reservations_of_other_runs_count_and_dead_ones_are_dropped(self):
        folder = self.root / 'budget/reservations'
        folder.mkdir()
        (folder / f'{os.getppid()}.json').write_text(json.dumps({'stage': '12', 'cny': 9}))
        with self.assertRaises(budget.BudgetStop):
            budget.begin_pass('09_design_ui', budget.REFERENCE_REQUIREMENT_BYTES)
        (folder / f'{os.getppid()}.json').unlink()
        (folder / '999999.json').write_text(json.dumps({'stage': '12', 'cny': 9}))
        budget.begin_pass('09_design_ui', budget.REFERENCE_REQUIREMENT_BYTES)
        self.assertFalse((folder / '999999.json').exists())
        budget.end_pass()

    def test_compiler_stops_at_a_pass_boundary_and_reports_it(self):
        (self.root / 'input').mkdir()
        (self.root / 'input/requirements.yaml').write_text('x' * budget.REFERENCE_REQUIREMENT_BYTES)
        budget.charge({'total_tokens': 4_000_000}, 'Stage 07', 'so')
        compiler = Compiler(self.root / 'input', self.root / 'out')
        ran = []

        def fake_run(module, function, *arguments, **options):
            ran.append(module)
            compiler.report['stages'][module] = {'status': 'GREEN'}
            return {'status': 'GREEN'}
        with mock.patch.object(compiler, '_run', side_effect=fake_run), \
                mock.patch('infrastructure.compiler.show_panel'), \
                self.assertRaises(budget.BudgetStop):
            compiler.compile()
        self.assertEqual(ran[-1], '07_check_backend_apis')
        self.assertEqual(compiler.current_stage, '08_implement_backend_tdd.py')
        report = json.loads((self.root / 'out/.arc/compilation.json').read_text())
        self.assertEqual(report['stages']['08_implement_backend_tdd']['status'], 'BUDGET_STOPPED')
        self.assertFalse(compiler.deployable)


if __name__ == '__main__':
    unittest.main()
