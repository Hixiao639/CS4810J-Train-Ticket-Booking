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
