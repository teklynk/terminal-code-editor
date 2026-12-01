import unittest
from pathlib import Path
from unittest.mock import patch

from textual.app import ComposeResult

from code_editor.app import TerminalCodeEditorApp
from code_editor.widgets.code_editor import CodeEditor


class ThemeTestApp(TerminalCodeEditorApp):
    CSS_PATH = Path(__file__).resolve().parents[1] / "src/code_editor/layout.css"

    def compose(self) -> ComposeResult:
        yield CodeEditor(id="editor-pane")


class AppThemeTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_theme_and_runtime_theme_changes(self) -> None:
        with patch(
            "code_editor.app._load_config",
            return_value=("tokyo-night", False, None),
        ):
            app = ThemeTestApp()

        async with app.run_test() as pilot:
            editor = app.query_one("#editor-pane", CodeEditor)
            self.assertEqual(app.theme, "tokyo-night")
            self.assertEqual(editor.theme, "css")

            app.theme = "nord"
            await pilot.pause()
            self.assertEqual(editor.theme, "css")

            app.theme = "dracula"
            await pilot.pause()
            self.assertEqual(editor.theme, "dracula")


if __name__ == "__main__":
    unittest.main()
