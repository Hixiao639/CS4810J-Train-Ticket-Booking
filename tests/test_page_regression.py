import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from infrastructure.stages.frontend.triggers import implementation


def design():
    return {'pages': {'home': {'root': 'home-root', 'route': '/', 'fixtures': {'default': {}}},
                      'books': {'root': 'books-root', 'route': '/books', 'fixtures': {'default': {}}}},
            'bindings': {},
            'elements': {'home-root': {'type': 'page', 'data': []},
                         'nav-books': {'type': 'link', 'parent': 'home-root', 'data': [],
                                       'prop': {'text': 'Books', 'href': '/books'}},
                         'books-root': {'type': 'page', 'data': []}}}


class ChangedPagesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.output = Path(self.directory.name)
        (self.output / '.arc').mkdir()
        (self.output / '.arc/implementation_paths.json').write_text(json.dumps(
            {'page': {'home': 'frontend/src/home.tsx', 'books': 'frontend/src/books.tsx'}}))

    def tearDown(self):
        self.directory.cleanup()

    def test_only_pages_whose_registered_source_changed_are_selected(self):
        changed = {'frontend/src/home.tsx', 'frontend/src/triggers/trigger-1.ts'}
        self.assertEqual(implementation.changed_pages(self.output, design(), changed), ['home'])

    def test_trigger_only_edits_select_no_page(self):
        self.assertEqual(implementation.changed_pages(self.output, design(), {'frontend/src/triggers/a.ts'}), [])

    def test_no_pages_runs_no_browser_check(self):
        with mock.patch.object(implementation, 'FrontendChecks') as checks:
            self.assertIsNone(implementation.page_regression(self.output, design(), []))
            checks.assert_not_called()

    def test_changed_page_regenerates_its_suite_from_the_design_and_runs_it(self):
        with mock.patch.object(implementation, 'FrontendChecks') as checks:
            checks.return_value.tests.return_value = {'returncode': 0, 'passed': 1}
            result = implementation.page_regression(self.output, design(), ['home'])
        suite = (self.output / 'frontend/tests/ui/home.spec.ts').read_text()
        # The regenerated suite carries the role the design assigned, so a rewrite
        # that turns the navigation link into a button fails here.
        self.assertIn('getByTestId("nav-books")).toHaveRole("link")', suite)
        checks.return_value.tests.assert_called_once_with(['frontend/tests/ui/home.spec.ts'])
        self.assertEqual(result['returncode'], 0)


if __name__ == '__main__':
    unittest.main()

