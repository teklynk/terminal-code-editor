import json
import tempfile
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
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "default_theme": "tokyo-night",
                        "word_wrap": False,
                        "layout": "default",
                    }
                ),
                encoding="utf-8",
            )
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = ThemeTestApp(project_path=Path.cwd())

            self.enterContext(
                patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 3600)
            )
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

            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(
                config,
                {
                    "default_theme": "dracula",
                    "word_wrap": False,
                    "layout": "default",
                },
            )


if __name__ == "__main__":
    unittest.main()
