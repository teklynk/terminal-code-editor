import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import DirectoryTree, Label, TabbedContent

from code_editor.app import TerminalCodeEditorApp


class DirtyStateTestApp(TerminalCodeEditorApp):
    CSS_PATH = Path(__file__).resolve().parents[1] / "src/code_editor/layout.css"

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield DirectoryTree(str(self.project_path), id="project-pane")
            yield Vertical(
                Label("No file open", id="file-status"),
                TabbedContent(id="editor-tabs"),
                id="editor-container",
            )


class AppDirtyStateTests(unittest.IsolatedAsyncioTestCase):
    async def test_open_tabs_preserve_dirty_contents_and_close_decisions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project_path = Path(temporary_directory)
            first_file = project_path / "first.txt"
            first_file.write_text("first", encoding="utf-8")
            second_file = project_path / "second.txt"
            second_file.write_text("second", encoding="utf-8")
            with patch(
                "code_editor.app._load_config",
                return_value=("tokyo-night", False, "default", None),
            ):
                app = DirtyStateTestApp(project_path=project_path)

            async with app.run_test() as pilot:
                tree = app.query_one("#project-pane", DirectoryTree)
                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, first_file)
                )
                await pilot.pause()

                status = app.query_one("#file-status", Label)
                first_tab = app.open_tabs[first_file]
                first_tab.editor.text = "first unsaved"
                await pilot.pause()
                self.assertEqual(status.render().plain, "first.txt *")

                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, second_file)
                )
                await pilot.pause()
                second_tab = app.open_tabs[second_file]
                self.assertEqual(app.current_file, second_file)
                self.assertEqual(first_tab.editor.text, "first unsaved")
                self.assertEqual(status.render().plain, "second.txt")

                tabs = app.query_one("#editor-tabs", TabbedContent)
                tabs.active = first_tab.tab_id
                await pilot.pause()
                self.assertEqual(app.current_file, first_file)
                self.assertEqual(status.render().plain, "first.txt *")
                tabs.active = second_tab.tab_id
                await pilot.pause()
                self.assertEqual(app.current_file, second_file)

                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, first_file)
                )
                await pilot.pause()
                self.assertEqual(app.current_file, first_file)
                self.assertEqual(status.render().plain, "first.txt *")

                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, second_file)
                )
                await pilot.pause()
                self.assertEqual(len(app.open_tabs), 2)
                self.assertIs(app.open_tabs[second_file], second_tab)

                second_tab.editor.text = "second unsaved"
                await pilot.pause()
                self.assertEqual(status.render().plain, "second.txt *")

                await pilot.press("ctrl+w")
                await pilot.pause()
                await pilot.press("escape")
                await pilot.pause()

                self.assertIn(second_file, app.open_tabs)
                self.assertEqual(app.current_file, second_file)
                self.assertEqual(second_tab.editor.text, "second unsaved")

                await pilot.press("ctrl+w")
                await pilot.pause()
                await pilot.click("#save")
                await pilot.pause()

                self.assertEqual(
                    second_file.read_text(encoding="utf-8"),
                    "second unsaved",
                )
                self.assertNotIn(second_file, app.open_tabs)
                self.assertEqual(app.current_file, first_file)
                self.assertEqual(first_tab.editor.text, "first unsaved")
                self.assertEqual(status.render().plain, "first.txt *")

                await pilot.press("ctrl+w")
                await pilot.pause()
                await pilot.click("#discard")
                await pilot.pause()

                self.assertEqual(app.open_tabs, {})
                self.assertIsNone(app.current_file)
                self.assertEqual(status.render().plain, "No file open")
                self.assertEqual(first_file.read_text(encoding="utf-8"), "first")

    async def test_failed_save_keeps_dirty_tab_open(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project_path = Path(temporary_directory)
            file_path = project_path / "test.txt"
            file_path.write_text("saved", encoding="utf-8")
            with patch(
                "code_editor.app._load_config",
                return_value=("tokyo-night", False, "default", None),
            ):
                app = DirtyStateTestApp(project_path=project_path)

            async with app.run_test() as pilot:
                tree = app.query_one("#project-pane", DirectoryTree)
                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, file_path)
                )
                await pilot.pause()

                open_tab = app.open_tabs[file_path]
                open_tab.editor.text = "unsaved"
                await pilot.pause()
                await pilot.press("ctrl+w")
                await pilot.pause()

                with patch.object(
                    Path,
                    "write_text",
                    side_effect=OSError("read-only"),
                ):
                    await pilot.click("#save")
                    await pilot.pause()

                self.assertIn(file_path, app.open_tabs)
                self.assertEqual(app.current_file, file_path)
                self.assertEqual(open_tab.editor.text, "unsaved")


if __name__ == "__main__":
    unittest.main()
