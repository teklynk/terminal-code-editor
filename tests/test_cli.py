import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from code_editor.app import main


class MainTests(unittest.TestCase):
    def test_prompts_for_project_path_when_not_provided(self) -> None:
        with TemporaryDirectory() as directory:
            with (
                patch("sys.argv", ["terminal-code-editor"]),
                patch("builtins.input", return_value=directory) as prompt,
                patch("code_editor.app.TerminalCodeEditorApp") as app_class,
            ):
                main()

        prompt.assert_called_once_with(f"Project directory [{Path.cwd()}]: ")
        app_class.assert_called_once_with(project_path=Path(directory))
        app_class.return_value.run.assert_called_once_with()

    def test_blank_prompt_uses_current_directory(self) -> None:
        with (
            patch("sys.argv", ["terminal-code-editor"]),
            patch("builtins.input", return_value=""),
            patch("code_editor.app.TerminalCodeEditorApp") as app_class,
        ):
            main()

        app_class.assert_called_once_with(project_path=Path.cwd())

    def test_explicit_project_path_skips_prompt(self) -> None:
        with TemporaryDirectory() as directory:
            with (
                patch("sys.argv", ["terminal-code-editor", directory]),
                patch("builtins.input", side_effect=AssertionError("unexpected prompt")),
                patch("code_editor.app.TerminalCodeEditorApp") as app_class,
            ):
                main()

        app_class.assert_called_once_with(project_path=Path(directory))


if __name__ == "__main__":
    unittest.main()
