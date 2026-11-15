from pathlib import Path
import tempfile
import unittest

from infrastructure.stages.frontend.triggers.implementation import focus_moves


class TriggerFocusTest(unittest.TestCase):
    def write(self, root, name, text):
        path = root / "frontend/src/triggers" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return f"frontend/src/triggers/{name}"

    def test_a_deferred_focus_is_reported_and_plain_state_is_not(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            moving = self.write(root, "open.ts", "requestAnimationFrame(() => title.focus());")
            plain = self.write(root, "save.ts", "context.update({ 'note.open': false }); // onFocus handled elsewhere")
            self.assertEqual(focus_moves(root, {moving, plain, "frontend/src/missing.ts"}), [moving])


if __name__ == "__main__":
    unittest.main()


class UnreachableControlTest(unittest.TestCase):
    def ui(self):
        return {"bindings": {"session.state": {"initial": "unknown"}, "form.error": {"initial": ""}},
                "pages": {"home": {"root": "home", "route": "/"}, "login": {"root": "login", "route": "/login"}},
                "elements": {
                    "home": {"type": "page", "parent": None},
                    "home-login": {"type": "button", "parent": "home",
                                   "prop": {"visible": {"var": "session.state", "equals": "anonymous"}}},
                    "home-error": {"type": "alert", "parent": "home",
                                   "prop": {"visible": {"var": "form.error", "not_equals": ""}}},
                    "login": {"type": "page", "parent": None},
                    "login-submit": {"type": "button", "parent": "login"}}}

    def test_a_control_only_another_page_reveals_is_reported(self):
        from infrastructure.stages.frontend.triggers.design import unreachable_controls
        triggers = {"TR-login": {"source": "login-submit", "event": "click", "write": ["session.state", "form.error"]}}
        self.assertEqual(unreachable_controls(self.ui(), triggers), {"home": {"session.state": ["home-login"]}})

    def test_an_entry_trigger_writing_the_state_clears_it(self):
        from infrastructure.stages.frontend.triggers.design import unreachable_controls
        triggers = {"TR-login": {"source": "login-submit", "event": "click", "write": ["session.state"]},
                    "TR-home": {"source": "home", "event": "mount", "write": ["session.state"]}}
        self.assertEqual(unreachable_controls(self.ui(), triggers), {})


class MissingNavigationTest(unittest.TestCase):
    def test_a_destination_without_a_click_trigger_gets_compiler_navigation(self):
        from infrastructure.stages.frontend.triggers.design import missing_navigations
        ui = {"pages": {"home": {"root": "home"}, "login": {"root": "login-root"}},
              "elements": {"login-btn": {"type": "button", "prop": {"destination": "login-root"}},
                           "signup-btn": {"type": "button", "prop": {"destination": "login-root"}},
                           "plain-link": {"type": "link", "prop": {"destination": "login-root", "href": "/login"}}}}
        triggers = {"TR-signup": {"source": "signup-btn", "event": "click"}}
        created = missing_navigations(ui, triggers)
        self.assertEqual(list(created), ["TR-nav-login-btn"])
        self.assertEqual(created["TR-nav-login-btn"]["compiler_owned"], {"navigate": "login"})


class FormSubmitNavigationTest(unittest.TestCase):
    def test_a_submit_button_inside_a_form_gets_no_compiler_navigation(self):
        from infrastructure.stages.frontend.triggers.design import missing_navigations
        ui = {"pages": {"ask": {"root": "ask"}, "question": {"root": "question"}},
              "elements": {"form": {"type": "form", "parent": "ask"},
                           "post": {"type": "button", "parent": "form", "prop": {"destination": "question"}}}}
        self.assertEqual(missing_navigations(ui, {}), {})
