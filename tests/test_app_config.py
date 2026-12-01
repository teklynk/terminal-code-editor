import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from code_editor.app import DEFAULT_THEME, TerminalCodeEditorApp, _load_config
from code_editor.widgets.code_editor import CodeEditor


class AppConfigTests(unittest.IsolatedAsyncioTestCase):
    def test_missing_config_creates_defaults_with_word_wrap_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"

            theme, word_wrap, error = _load_config(config_path)

            self.assertEqual((theme, word_wrap, error), (DEFAULT_THEME, False, None))
            self.assertEqual(
                json.loads(config_path.read_text(encoding="utf-8")),
                {"default_theme": DEFAULT_THEME, "word_wrap": False},
            )

    async def test_missing_config_leaves_editor_word_wrap_off(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(temporary_directory))

            async with app.run_test():
                editor = app.query_one("#editor-pane", CodeEditor)

                self.assertFalse(editor.soft_wrap)

    async def test_configured_word_wrap_is_applied_to_editor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"word_wrap": true}', encoding="utf-8")
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(temporary_directory))

            async with app.run_test():
                editor = app.query_one("#editor-pane", CodeEditor)

                self.assertTrue(editor.soft_wrap)

    def test_word_wrap_must_be_a_boolean(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"word_wrap": 1}', encoding="utf-8")

            theme, word_wrap, error = _load_config(config_path)

        self.assertEqual((theme, word_wrap), (DEFAULT_THEME, False))
        self.assertIn("'word_wrap' must be a boolean", error or "")


if __name__ == "__main__":
    unittest.main()
