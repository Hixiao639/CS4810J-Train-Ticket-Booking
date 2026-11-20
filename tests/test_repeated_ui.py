import unittest
from infrastructure.stages.frontend.ui.testing import existence_suite


class RepeatedUITest(unittest.TestCase):
    def design(self, items):
        return {'pages':{'books':{'root':'root','route':'/books','fixtures':{'default':{}}}},
                'bindings':{'books':{'initial':items}},
                'elements':{'root':{'type':'page','data':[]},
                            'list':{'type':'list','parent':'root','data':['books']},
                            'item':{'type':'item','parent':'list','data':['books']},
                            'title':{'type':'button','parent':'item','data':['books'],'prop':{'text':'{name}'}},
                            'description':{'type':'text','parent':'item','data':['books'],'prop':{'text':'{description}'}}}}

    def test_repeated_items_check_count_and_each_fixture_value(self):
        suite=existence_suite(self.design([{'name':'Alpha','description':'First'}, {'name':'Beta','description':'Second'}]),'books')
        self.assertIn('expect(page.getByTestId("title")).toHaveCount(2)',suite)
        self.assertIn('getByTestId("title").nth(0)).toContainText("Alpha")',suite)
        self.assertIn('getByTestId("title").nth(1)).toContainText("Beta")',suite)
        self.assertIn('getByTestId("description").nth(1)).toContainText("Second")',suite)
        self.assertNotIn('toContainText("{description}")',suite)

    def test_empty_collection_requires_zero_instances(self):
        suite=existence_suite(self.design([]),'books')
        self.assertIn('expect(page.getByTestId("title")).toHaveCount(0)',suite)
        self.assertNotIn('getByTestId("title")).toBeVisible()',suite)

    def test_scalar_template_resolves_qualified_binding_alias(self):
        design=self.design([])
        design['bindings']['book.created']={'initial':'just now'}
        design['elements']['meta']={'type':'text','parent':'root','data':['book.created'],'prop':{'text':'Created {created}'}}
        suite=existence_suite(design,'books')
        self.assertIn('toContainText("Created just now")',suite)
        self.assertNotIn('toContainText("Created {created}")',suite)

    def test_textarea_checks_element_instead_of_invalid_type_attribute(self):
        design=self.design([])
        design['elements']['description-input']={'type':'input','parent':'root','data':[],'prop':{'input_type':'textarea'}}
        suite=existence_suite(design,'books')
        self.assertIn('toHaveJSProperty("tagName", "TEXTAREA")',suite)
        self.assertNotIn('toHaveAttribute("type", "textarea")',suite)


class RoleContractTest(unittest.TestCase):
    """The design's role is what a role-based locator matches; the suite must check it."""

    def design(self, kind):
        return {'pages': {'p': {'root': 'root', 'route': '/p', 'fixtures': {'default': {}}}},
                'bindings': {}, 'elements': {
                    'root': {'type': 'page', 'data': []},
                    'action': {'type': kind, 'parent': 'root', 'data': [], 'prop': {'text': 'Edit'}}}}

    def test_button_must_render_as_a_button(self):
        self.assertIn('toHaveRole("button")', existence_suite(self.design('button'), 'p'))

    def test_link_must_render_as_a_link(self):
        self.assertIn('toHaveRole("link")', existence_suite(self.design('link'), 'p'))

    def test_a_text_element_carries_no_role_assertion(self):
        self.assertNotIn('toHaveRole', existence_suite(self.design('text'), 'p'))


class DesignedRoleAndStateTest(unittest.TestCase):
    """Containers with a designed role and controls with a designed state are checked too."""

    def design(self, elements, bindings=None):
        return {'pages': {'p': {'root': 'root', 'route': '/p', 'fixtures': {'default': {}}}},
                'bindings': bindings or {}, 'elements': {'root': {'type': 'page', 'data': []}} | elements}

    def test_a_status_container_asserts_role_and_resolved_name(self):
        suite = existence_suite(self.design(
            {'notice': {'type': 'container', 'parent': 'root', 'data': ['archive.status'],
                        'prop': {'role': 'status', 'label': '{status}'}}},
            {'archive.status': {'initial': 'Note archived'}}), 'p')
        self.assertIn('getByTestId("notice")).toHaveRole("status")', suite)
        self.assertIn('getByTestId("notice")).toHaveAccessibleName("Note archived")', suite)

    def test_a_container_without_role_is_still_skipped(self):
        suite = existence_suite(self.design({'box': {'type': 'container', 'parent': 'root', 'data': []}}), 'p')
        self.assertNotIn('getByTestId("box")', suite)

    def test_pressed_state_follows_its_variable_in_both_values(self):
        pin = {'pin': {'type': 'button', 'parent': 'root', 'data': ['note.pinned'],
                       'prop': {'text': 'Pin note', 'pressed': {'var': 'note.pinned'}}}}
        off = existence_suite(self.design(pin, {'note.pinned': {'initial': False}}), 'p')
        on = existence_suite(self.design(pin, {'note.pinned': {'initial': True}}), 'p')
        self.assertIn('toHaveAttribute("aria-pressed", "false")', off)
        self.assertIn('toHaveAttribute("aria-pressed", "true")', on)

    def test_current_is_only_asserted_when_true(self):
        nav = lambda value: {'notes': {'type': 'button', 'parent': 'root', 'data': [],
                                       'prop': {'text': 'Notes', 'current': value}}}
        self.assertIn('toHaveAttribute("aria-current", "true")', existence_suite(self.design(nav(True)), 'p'))
        self.assertNotIn('aria-current', existence_suite(self.design(nav(False)), 'p'))
