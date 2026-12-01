import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from code_editor.app import ProjectDirectoryTree, TerminalCodeEditorApp


class AppLayoutTests(unittest.TestCase):
    def test_project_tree_does_not_bind_expand_collapse_all(self) -> None:
        bound_keys = {key for key, _ in ProjectDirectoryTree._merged_bindings}

        self.assertNotIn("shift+space", bound_keys)
        self.assertIn("space", bound_keys)

    def test_project_pane_can_be_resized_back_to_ten_percent(self) -> None:
        with patch(
            "code_editor.app._load_default_theme",
            return_value=("dracula", None),
        ):
            app = TerminalCodeEditorApp()

        row = SimpleNamespace(
            content_size=SimpleNamespace(width=100),
            region=SimpleNamespace(x=0),
        )
        project_pane = SimpleNamespace(styles=SimpleNamespace())

        with patch.object(app, "query_one", side_effect=[row, project_pane]):
            app._resize_project_pane(10)

        self.assertEqual(app.project_width, 10.0)
        self.assertEqual(project_pane.styles.width, "10.0%")


class AppFocusTests(unittest.IsolatedAsyncioTestCase):
    async def test_f6_cycles_focus_through_main_panes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_default_theme",
                return_value=("dracula", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            async with app.run_test() as pilot:
                for expected_id in ("editor-pane", "terminal-section", "project-pane"):
                    await pilot.press("f6")
                    await pilot.pause()
                    self.assertEqual(app.screen.focused.id, expected_id)

    async def test_editor_tab_indents_and_shift_tab_unindents(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_default_theme",
                return_value=("dracula", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            async with app.run_test() as pilot:
                editor = app.query_one("#editor-pane")
                editor.focus()
                await pilot.pause()

                await pilot.press("tab")
                await pilot.pause()
                self.assertEqual(editor.text, "    ")
                self.assertIs(app.screen.focused, editor)

                await pilot.press("shift+tab")
                await pilot.pause()
                self.assertEqual(editor.text, "")
                self.assertIs(app.screen.focused, editor)


if __name__ == "__main__":
    unittest.main()
