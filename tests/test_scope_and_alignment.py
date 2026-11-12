import unittest

from infrastructure.stages.frontend.triggers.implementation import navigation_triggers, scenario_context
from infrastructure.stages.frontend.ui.design import align_field_placeholders


def ui():
    design = {
        'pages': {
            'books': {'root': 'books-root', 'route': '/books'},
            'book': {'root': 'book-root', 'route': '/books/:bookTitle'},
            'book-edit': {'root': 'edit-root', 'route': '/books/:bookTitle/edit'},
            'book-create': {'root': 'create-root', 'route': '/books/create'},
        },
        'elements': {
            'books-root': {'type': 'page', 'parent': None},
            'books-create': {'type': 'button', 'parent': 'books-root'},
            'book-root': {'type': 'page', 'parent': None},
            'book-edit-button': {'type': 'button', 'parent': 'book-root'},
            'edit-root': {'type': 'page', 'parent': None},
            'edit-save': {'type': 'button', 'parent': 'edit-root'},
            'create-root': {'type': 'page', 'parent': None},
            'create-save': {'type': 'button', 'parent': 'create-root'},
        },
        # REQ-2.3 works on create, the detail page and the editor; REQ-2.4 owns the editor.
        'requirements': {'REQ-2.3': ['create-save', 'book-root', 'edit-root'],
                         'REQ-2.4': ['book-edit-button', 'edit-save']},
        'bindings': {},
    }
    # Real designs always carry data and prop on every element.
    for node in design['elements'].values():
        node.setdefault('data', [])
        node.setdefault('prop', {})
    return design


def triggers():
    return {
        'triggers': {
            'TR-open-edit': {'source': 'book-edit-button', 'event': 'click',
                             'action': [{'kind': 'ui', 'ui': 'edit-root'}]},
            'TR-save-edit': {'source': 'edit-save', 'event': 'click',
                             'action': [{'kind': 'api', 'api': 'API-update'}, {'kind': 'ui', 'ui': 'book-root'}]},
            'TR-save-new': {'source': 'create-save', 'event': 'click',
                            'action': [{'kind': 'api', 'api': 'API-create'}, {'kind': 'ui', 'ui': 'book-root'}]},
            'TR-open-create': {'source': 'books-create', 'event': 'click',
                               'action': [{'kind': 'ui', 'ui': 'create-root'}]},
            'TR-load-edit': {'source': 'edit-root', 'event': 'mount', 'action': []},
        },
        'requirements': {'REQ-2.3': ['TR-save-new', 'TR-load-edit'],
                         'REQ-2.4': ['TR-open-edit', 'TR-save-edit', 'TR-load-edit']},
    }


class ScenarioScopeTest(unittest.TestCase):
    def test_transition_owned_by_another_requirement_is_supplied(self):
        # REQ-2.3's scenario reopens Edit; the trigger that does it belongs to REQ-2.4.
        context = scenario_context(ui(), triggers(), 'REQ-2.3')
        self.assertIn('TR-open-edit', context['triggers'])

    def test_a_transition_that_also_calls_an_api_stays_with_its_owner(self):
        # Saving an edit is REQ-2.4's business behavior even though it lands on a
        # page REQ-2.3 also uses; pulling it in would make REQ-2.3 implement it.
        self.assertNotIn('TR-save-edit', scenario_context(ui(), triggers(), 'REQ-2.3')['triggers'])

    def test_a_transition_from_a_page_outside_the_requirement_is_not_supplied(self):
        # books-create sits on the list page, which REQ-2.3 does not work on directly.
        self.assertNotIn('TR-open-create', navigation_triggers(ui(), triggers(), {'book', 'book-edit', 'book-create'}))

    def test_mount_triggers_are_not_transitions(self):
        self.assertNotIn('TR-load-edit', navigation_triggers(ui(), triggers(), {'book', 'book-edit'}))


def fields(edit_placeholder=None, create_placeholder='Page title'):
    create = {'type': 'input', 'parent': 'c', 'prop': {'label': 'Page title'}}
    edit = {'type': 'input', 'parent': 'e', 'prop': {'label': 'Page title'}}
    if create_placeholder is not None:
        create['prop']['placeholder'] = create_placeholder
    if edit_placeholder is not None:
        edit['prop']['placeholder'] = edit_placeholder
    return {'elements': {'create-title': create, 'edit-title': edit}}


class PlaceholderAlignmentTest(unittest.TestCase):
    def test_missing_placeholder_is_copied_from_the_same_labelled_field(self):
        design = fields()
        changes = align_field_placeholders(design)
        self.assertEqual(design['elements']['edit-title']['prop']['placeholder'], 'Page title')
        self.assertEqual(changes, [{'element': 'edit-title', 'label': 'Page title', 'placeholder': 'Page title'}])

    def test_empty_string_counts_as_missing(self):
        design = fields(edit_placeholder='')
        align_field_placeholders(design)
        self.assertEqual(design['elements']['edit-title']['prop']['placeholder'], 'Page title')

    def test_an_existing_placeholder_is_never_overwritten(self):
        design = fields(edit_placeholder='Title')
        self.assertEqual(align_field_placeholders(design), [])
        self.assertEqual(design['elements']['edit-title']['prop']['placeholder'], 'Title')

    def test_conflicting_placeholders_leave_the_missing_one_alone(self):
        design = fields(edit_placeholder='Title')
        design['elements']['third'] = {'type': 'input', 'parent': 'x', 'prop': {'label': 'Page title'}}
        self.assertEqual(align_field_placeholders(design), [])
        self.assertNotIn('placeholder', design['elements']['third']['prop'])

    def test_no_source_placeholder_changes_nothing(self):
        self.assertEqual(align_field_placeholders(fields(create_placeholder=None)), [])

    def test_unlabelled_and_non_field_elements_are_ignored(self):
        design = {'elements': {
            'a': {'type': 'input', 'prop': {'placeholder': 'Search'}},
            'b': {'type': 'input', 'prop': {}},
            'heading': {'type': 'heading', 'prop': {'label': 'Page title'}},
            'source': {'type': 'input', 'prop': {'label': 'Page title', 'placeholder': 'Page title'}}}}
        self.assertEqual(align_field_placeholders(design), [])
        self.assertNotIn('placeholder', design['elements']['heading']['prop'])


if __name__ == '__main__':
    unittest.main()
