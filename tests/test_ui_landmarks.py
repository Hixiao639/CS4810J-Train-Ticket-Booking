import unittest

from infrastructure.stages.frontend.ui.design import LandmarkError, apply_proposal, landmark_issues


class Tree:
    """Minimal tree stand-in: apply_proposal only reads requirement and step identities."""
    requirements = ['REQ-1']
    steps = ['STEP-1']


def design(elements, pages=None):
    return {'pages': pages or {'detail': {'root': 'root', 'route': '/books/:bookTitle'}},
            'elements': elements, 'bindings': {'book.title': {'initial': 'Book'}},
            'requirements': {}, 'steps': {}}


def proposal(elements):
    return {'bindings': {'book.title': {'initial': 'Book'}}, 'elements': elements,
            'pages': {'detail': {'root': 'root', 'route': '/books/:bookTitle'}},
            'requirement_ui': [], 'step_ui': {}}


ROOT = {'root': {'type': 'page', 'parent': None, 'data': []}}


class LandmarkTest(unittest.TestCase):
    def test_two_level_1_headings_with_one_text_are_rejected(self):
        elements = ROOT | {
            'card-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                             'prop': {'text': '{title}', 'level': 1}},
            'main-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                             'prop': {'text': '{title}', 'level': 1}}}
        self.assertEqual(landmark_issues(design(elements)),
                         {'detail': {'duplicate_level_1_headings': ['{title}']}})

    def test_same_title_at_two_levels_is_accepted(self):
        elements = ROOT | {
            'document-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                                 'prop': {'text': '{title}', 'level': 1}},
            'card-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                             'prop': {'text': '{title}', 'level': 2}}}
        self.assertEqual(landmark_issues(design(elements)), {})

    def test_repeated_section_headings_are_not_page_identity(self):
        elements = ROOT | {
            'actions': {'type': 'heading', 'parent': 'root', 'prop': {'text': 'Actions', 'level': 2}},
            'details': {'type': 'heading', 'parent': 'root', 'prop': {'text': 'Actions', 'level': 2}}}
        self.assertEqual(landmark_issues(design(elements)), {})

    def test_distinct_level_1_headings_on_one_page_are_accepted(self):
        elements = ROOT | {
            'brand': {'type': 'heading', 'parent': 'root', 'prop': {'text': 'BookStack Demo', 'level': 1}},
            'document-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                                 'prop': {'text': '{title}', 'level': 1}}}
        self.assertEqual(landmark_issues(design(elements)), {})

    def test_apply_proposal_rejects_the_duplicate_heading_design(self):
        elements = ROOT | {
            'card-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                             'prop': {'text': '{title}', 'level': 1}},
            'main-heading': {'type': 'heading', 'parent': 'root', 'data': ['book.title'],
                             'prop': {'text': '{title}', 'level': 1}}}
        with self.assertRaises(LandmarkError) as raised:
            apply_proposal(design(ROOT), proposal(elements), 'REQ-1', Tree())
        self.assertIn('repair', raised.exception.feedback)


if __name__ == '__main__':
    unittest.main()


class NavigationLandmarkTest(unittest.TestCase):
    def test_two_marked_navigation_containers_are_rejected(self):
        elements = ROOT | {
            'header-nav': {'type': 'container', 'parent': 'root', 'prop': {'role': 'navigation'}},
            'breadcrumb': {'type': 'container', 'parent': 'root', 'prop': {'role': 'navigation'}}}
        self.assertEqual(landmark_issues(design(elements)),
                         {'detail': {'navigation_containers': ['header-nav', 'breadcrumb']}})

    def test_one_marked_navigation_container_is_accepted(self):
        elements = ROOT | {
            'header-nav': {'type': 'container', 'parent': 'root', 'prop': {'role': 'navigation'}},
            'breadcrumb': {'type': 'container', 'parent': 'root', 'prop': {}}}
        self.assertEqual(landmark_issues(design(elements)), {})


class AuthorNamedRoleTest(unittest.TestCase):
    def test_a_status_without_a_label_is_rejected(self):
        elements = ROOT | {'notice': {'type': 'container', 'parent': 'root', 'prop': {'role': 'status'}}}
        self.assertEqual(landmark_issues(design(elements)), {'detail': {'unnamed_roles': ['notice']}})

    def test_a_labelled_dialog_and_templated_status_are_accepted(self):
        elements = ROOT | {
            'editor': {'type': 'container', 'parent': 'root', 'prop': {'role': 'dialog', 'label': 'Note editor'}},
            'notice': {'type': 'container', 'parent': 'root', 'data': ['book.title'],
                       'prop': {'role': 'status', 'label': '{title}'}}}
        self.assertEqual(landmark_issues(design(elements)), {})

    def test_an_unnamed_navigation_is_still_accepted(self):
        elements = ROOT | {'nav': {'type': 'container', 'parent': 'root', 'prop': {'role': 'navigation'}}}
        self.assertEqual(landmark_issues(design(elements)), {})


class ItemRoleAlignmentTest(unittest.TestCase):
    def elements(self, archived_prop):
        title = lambda parent: {'type': 'text', 'parent': parent, 'data': ['notes'], 'prop': {'text': '{title}'}}
        return {
            'other': {'type': 'item', 'parent': 'root', 'data': ['notes'], 'prop': {'role': 'region', 'label': '{title}'}},
            'other-title': title('other'),
            'archived': {'type': 'item', 'parent': 'root', 'data': ['archived'], 'prop': archived_prop},
            'archived-title': title('archived')}

    def test_an_item_showing_the_same_field_inherits_role_and_label(self):
        from infrastructure.stages.frontend.ui.design import align_item_roles
        ui = {'elements': self.elements({})}
        self.assertEqual(align_item_roles(ui), [{'element': 'archived', 'role': 'region', 'label': '{title}'}])
        self.assertEqual(ui['elements']['archived']['prop'], {'role': 'region', 'label': '{title}'})

    def test_an_item_with_its_own_role_is_left_alone(self):
        from infrastructure.stages.frontend.ui.design import align_item_roles
        ui = {'elements': self.elements({'role': 'article', 'label': '{title}'})}
        self.assertEqual(align_item_roles(ui), [])


class PageLandmarkTest(unittest.TestCase):
    def test_two_banners_on_one_page_are_rejected(self):
        elements = ROOT | {'top': {'type': 'container', 'parent': 'root', 'prop': {'role': 'banner'}},
                           'inner': {'type': 'container', 'parent': 'top', 'prop': {'role': 'banner'}}}
        self.assertEqual(landmark_issues(design(elements)), {'detail': {'repeated_landmarks': {'banner': ['top', 'inner']}}})

    def test_one_banner_needs_no_label(self):
        elements = ROOT | {'top': {'type': 'container', 'parent': 'root', 'prop': {'role': 'banner'}}}
        self.assertEqual(landmark_issues(design(elements)), {})


class DestinationAlignmentTest(unittest.TestCase):
    def test_header_copies_gain_the_destination_and_form_submits_do_not(self):
        from infrastructure.stages.frontend.ui.design import align_destinations
        ui = {'elements': {
            'home': {'type': 'page', 'parent': None}, 'list': {'type': 'page', 'parent': None},
            'login-page': {'type': 'page', 'parent': None},
            'home-login': {'type': 'button', 'parent': 'home', 'prop': {'text': 'Log in', 'destination': 'login-page'}},
            'list-login': {'type': 'button', 'parent': 'list', 'prop': {'text': 'Log in'}},
            'form': {'type': 'form', 'parent': 'login-page'},
            'submit': {'type': 'button', 'parent': 'form', 'prop': {'text': 'Log in'}}}}
        self.assertEqual(align_destinations(ui), [{'element': 'list-login', 'destination': 'login-page'}])


class RegionContentTest(unittest.TestCase):
    def ui(self):
        return {'pages': {'home': {'root': 'home'}, 'list': {'root': 'list'}}, 'elements': {
            'home': {'type': 'page', 'parent': None}, 'list': {'type': 'page', 'parent': None},
            'home-feed': {'type': 'container', 'parent': 'home', 'prop': {'role': 'region', 'label': 'Question feed'}},
            'list-feed': {'type': 'container', 'parent': 'list', 'prop': {'role': 'region', 'label': 'Question feed'}},
            'ask': {'type': 'button', 'parent': 'list-feed', 'prop': {'text': 'Ask Question'}},
            'sort': {'type': 'button', 'parent': 'list-feed', 'prop': {'text': 'Newest'}}}}

    def test_a_control_the_requirement_places_in_the_region_must_be_on_every_page(self):
        from infrastructure.stages.frontend.ui.design import region_content_issues
        text = "Question feed exposes Ask Question and published question summaries."
        self.assertEqual(region_content_issues(self.ui(), text), {'Question feed': {'home': ['Ask Question']}})

    def test_unmentioned_differences_are_allowed(self):
        from infrastructure.stages.frontend.ui.design import region_content_issues
        self.assertEqual(region_content_issues(self.ui(), "Open the feed."), {})


class RegionDestinationTest(unittest.TestCase):
    def test_a_control_inside_a_named_region_still_gains_the_destination(self):
        from infrastructure.stages.frontend.ui.design import align_destinations
        ui = {'elements': {
            'home': {'type': 'page', 'parent': None}, 'list': {'type': 'page', 'parent': None}, 'ask': {'type': 'page', 'parent': None},
            'home-feed': {'type': 'container', 'parent': 'home', 'prop': {'role': 'region', 'label': 'Question feed'}},
            'list-ask': {'type': 'button', 'parent': 'list', 'prop': {'text': 'Ask Question', 'destination': 'ask'}},
            'home-ask': {'type': 'button', 'parent': 'home-feed', 'prop': {'text': 'Ask Question'}}}}
        self.assertEqual(align_destinations(ui), [{'element': 'home-ask', 'destination': 'ask'}])


class ContainedControlTest(unittest.TestCase):
    TEXT = 'displays "Note archived"(role=status) with "Undo"(role=button). Undo restores it.'

    def design(self, undo_parent):
        from infrastructure.stages.frontend.ui.design import contained_control_issues
        design = {"pages": {"home": {"root": "UI-root"}}, "elements": {
            "UI-root": {"type": "container", "parent": None, "prop": {}},
            "UI-status": {"type": "text", "parent": "UI-root",
                "prop": {"role": "status", "label": "{status}", "text": "{status}"}},
            "UI-undo": {"type": "button", "parent": undo_parent, "prop": {"text": "Undo"}}}}
        return contained_control_issues(design, self.TEXT)

    def test_control_beside_the_named_container_is_reported(self):
        issues = self.design("UI-root")
        self.assertEqual(issues["home"][0]["control_elements"], ["UI-undo"])

    def test_control_inside_the_container_passes(self):
        self.assertEqual(self.design("UI-status"), {})


class PlaceholderHintTest(unittest.TestCase):
    def test_field_labelled_with_another_fields_placeholder_gets_it(self):
        from infrastructure.stages.frontend.ui.design import align_field_placeholders
        hint = "Write your page content here..."
        design = {"elements": {
            "UI-create-body": {"type": "input", "prop": {"label": "Page content", "placeholder": hint}},
            "UI-edit-body": {"type": "input", "prop": {"label": hint}},
            "UI-other": {"type": "input", "prop": {"label": "Tags"}}}}
        changes = align_field_placeholders(design)
        self.assertEqual(design["elements"]["UI-edit-body"]["prop"]["placeholder"], hint)
        self.assertNotIn("placeholder", design["elements"]["UI-other"]["prop"])
        self.assertEqual([change["element"] for change in changes], ["UI-edit-body"])


class NavigationNamesakeTest(unittest.TestCase):
    def design(self, submit_text):
        return {"pages": {"signin": {"root": "UI-page"}}, "elements": {
            "UI-page": {"type": "page", "parent": None, "prop": {}},
            "UI-nav": {"type": "container", "parent": "UI-page", "prop": {"role": "navigation"}},
            "UI-nav-signin": {"type": "button", "parent": "UI-nav",
                "prop": {"text": "Sign in", "destination": "UI-page"}},
            "UI-form": {"type": "form", "parent": "UI-page", "prop": {}},
            "UI-submit": {"type": "button", "parent": "UI-form", "prop": {"text": submit_text}}}}

    def test_navigation_button_sharing_a_page_buttons_name_becomes_a_link(self):
        from infrastructure.stages.frontend.ui.design import disambiguate_navigation_buttons
        design = self.design("Sign in")
        self.assertEqual(disambiguate_navigation_buttons(design),
            [{"page": "signin", "element": "UI-nav-signin", "text": "Sign in"}])
        self.assertEqual(design["elements"]["UI-nav-signin"]["type"], "link")
        self.assertEqual(design["elements"]["UI-submit"]["type"], "button")

    def test_navigation_button_without_a_namesake_stays_a_button(self):
        from infrastructure.stages.frontend.ui.design import disambiguate_navigation_buttons
        design = self.design("Log in")
        self.assertEqual(disambiguate_navigation_buttons(design), [])
        self.assertEqual(design["elements"]["UI-nav-signin"]["type"], "button")
