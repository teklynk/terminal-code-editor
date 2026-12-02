import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.widgets import DirectoryTree

from code_editor.app import (
    DEFAULT_LAYOUT,
    DEFAULT_THEME,
    TerminalCodeEditorApp,
    _load_config,
    _save_config_setting,
)
from code_editor.widgets.code_editor import CodeEditor


class AppConfigTests(unittest.IsolatedAsyncioTestCase):
    async def open_editor(
        self, app: TerminalCodeEditorApp, pilot, path: Path
    ) -> CodeEditor:
        path.write_text("", encoding="utf-8")
        tree = app.query_one("#project-pane", DirectoryTree)
        app.on_directory_tree_file_selected(
            DirectoryTree.FileSelected(tree.root, path)
        )
        await pilot.pause()
        return app.open_tabs[path].editor

    def test_missing_config_creates_defaults_with_word_wrap_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"

            theme, word_wrap, layout, error = _load_config(config_path)

            self.assertEqual(
                (theme, word_wrap, layout, error),
                (DEFAULT_THEME, False, DEFAULT_LAYOUT, None),
            )
            self.assertEqual(
                json.loads(config_path.read_text(encoding="utf-8")),
                {
                    "default_theme": DEFAULT_THEME,
                    "word_wrap": False,
                    "layout": DEFAULT_LAYOUT,
                },
            )

    async def test_missing_config_leaves_editor_word_wrap_off(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(temporary_directory))

            self.enterContext(
                patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 3600)
            )
            async with app.run_test() as pilot:
                editor = await self.open_editor(
                    app, pilot, Path(temporary_directory) / "test.txt"
                )

                self.assertFalse(editor.soft_wrap)

    async def test_configured_word_wrap_is_applied_to_editor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"word_wrap": true}', encoding="utf-8")
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(temporary_directory))

            self.enterContext(
                patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 3600)
            )
            async with app.run_test() as pilot:
                editor = await self.open_editor(
                    app, pilot, Path(temporary_directory) / "test.txt"
                )

                self.assertTrue(editor.soft_wrap)

    def test_word_wrap_must_be_a_boolean(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"word_wrap": 1}', encoding="utf-8")

            theme, word_wrap, layout, error = _load_config(config_path)

        self.assertEqual(
            (theme, word_wrap, layout),
            (DEFAULT_THEME, False, DEFAULT_LAYOUT),
        )
        self.assertIn("'word_wrap' must be a boolean", error or "")

    def test_invalid_layout_uses_default_and_reports_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"layout": "diagonal"}', encoding="utf-8")

            theme, word_wrap, layout, error = _load_config(config_path)

        self.assertEqual(
            (theme, word_wrap, layout),
            (DEFAULT_THEME, False, DEFAULT_LAYOUT),
        )
        self.assertIn("'layout' must be one of", error or "")

    def test_saving_layout_preserves_other_config_values(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "default_theme": "tokyo-night",
                        "word_wrap": True,
                        "other_setting": "keep",
                    }
                ),
                encoding="utf-8",
            )

            error = _save_config_setting(
                config_path,
                "layout",
                "default-project-right",
            )
            config = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertIsNone(error)
        self.assertEqual(
            config,
            {
                "default_theme": "tokyo-night",
                "word_wrap": True,
                "other_setting": "keep",
                "layout": "default-project-right",
            },
        )

    async def test_configured_layout_is_applied_at_startup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text(
                '{"layout": "full-height-project-right"}',
                encoding="utf-8",
            )
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(temporary_directory))

            self.enterContext(
                patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 3600)
            )
            async with app.run_test():
                root = app.query_one("#main-layout")
                project = app.query_one("#project-pane")
                editor = app.query_one("#editor-container")
                terminal = app.query_one("#terminal-section")

                self.assertEqual(app.layout_mode, "full-height-project-right")
                self.assertGreater(project.region.x, editor.region.x)
                self.assertEqual(project.region.height, root.region.height)
                self.assertEqual(editor.region.width, terminal.region.width)


if __name__ == "__main__":
    unittest.main()
