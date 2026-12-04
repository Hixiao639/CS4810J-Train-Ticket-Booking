"""CLI contract of main.py: path validation, exit codes and compatibility arguments."""

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import main
from appgen.harness import FatalProviderError


class CliTest(unittest.TestCase):
    def source(self, root: Path) -> Path:
        source = root / "input"
        source.mkdir()
        (source / "requirements.yaml").write_text("id: ROOT\nchildren: []\n", encoding="utf-8")
        return source

    def test_success_exits_zero_and_resolves_paths(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            output = root / "output"
            with patch("appgen.compiler.describe_environment"), \
                 patch("appgen.compiler.Compiler") as cls:
                cls.return_value.compile.return_value = 0
                with self.assertRaises(SystemExit) as exit_ctx:
                    main.main([str(source), "-o", str(output), "--model-log"])
            self.assertEqual(exit_ctx.exception.code, 0)
            cls.assert_called_once_with(source.resolve(), output.resolve())
            cls.return_value.compile.assert_called_once_with()

    def test_unbuildable_candidate_exits_one(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            with patch("appgen.compiler.describe_environment"), patch("appgen.compiler.Compiler") as cls:
                cls.return_value.compile.return_value = 1
                with self.assertRaises(SystemExit) as exit_ctx:
                    main.main([str(source), "-o", str(root / "output")])
            self.assertEqual(exit_ctx.exception.code, 1)

    def test_fatal_provider_error_exits_one_without_salvage(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            with patch("appgen.compiler.describe_environment"), patch("appgen.compiler.Compiler") as cls, \
                 patch("appgen.compiler.salvage") as salvage:
                cls.return_value.compile.side_effect = FatalProviderError("403 forbidden")
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exit_ctx:
                    main.main([str(source), "-o", str(root / "output")])
            self.assertEqual(exit_ctx.exception.code, 1)
            salvage.assert_not_called()

    def test_other_failure_salvages_the_partial_output(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            with patch("appgen.compiler.describe_environment"), patch("appgen.compiler.Compiler") as cls, \
                 patch("appgen.compiler.salvage", return_value=0) as salvage:
                cls.return_value.compile.side_effect = RuntimeError("boom")
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exit_ctx:
                    main.main([str(source), "-o", str(root / "output")])
            self.assertEqual(exit_ctx.exception.code, 0)
            salvage.assert_called_once_with((root / "output").resolve())

    def test_unknown_arguments_are_ignored(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            with patch("appgen.compiler.describe_environment"), patch("appgen.compiler.Compiler") as cls:
                cls.return_value.compile.return_value = 0
                with self.assertRaises(SystemExit) as exit_ctx:
                    main.main([str(source), "-o", str(root / "output"), "--type", "web"])
            self.assertEqual(exit_ctx.exception.code, 0)

    def test_invalid_locations_fail_before_compiling(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            empty = root / "empty"
            empty.mkdir()
            output_file = root / "file"
            output_file.write_text("preserve", encoding="utf-8")
            for inputs, output in [(root / "missing", root / "output"), (empty, root / "output"),
                                   (source, source), (source, source / "nested"), (source, output_file)]:
                with self.subTest(inputs=inputs, output=output), \
                     patch("appgen.compiler.Compiler") as cls, redirect_stderr(StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        main.main([str(inputs), "--output-dir", str(output)])
                    self.assertEqual(error.exception.code, 2)
                    cls.assert_not_called()
            self.assertFalse((root / "output").exists())
            self.assertEqual(output_file.read_text(encoding="utf-8"), "preserve")

    def test_resume_flags_are_gone(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.source(root)
            args = main.parse_args([str(source), "-o", str(root / "output"), "--resume-from", "10"])
            self.assertFalse(hasattr(args, "resume_from"))


if __name__ == "__main__":
    unittest.main()
