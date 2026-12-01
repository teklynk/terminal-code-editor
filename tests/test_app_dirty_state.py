import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import DirectoryTree, Label

from code_editor.app import TerminalCodeEditorApp
from code_editor.widgets.code_editor import CodeEditor


class DirtyStateTestApp(TerminalCodeEditorApp):
    CSS_PATH = Path(__file__).resolve().parents[1] / "src/code_editor/layout.css"

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield DirectoryTree(str(self.project_path), id="project-pane")
            yield Vertical(
                Label("No file open", id="file-status"),
                CodeEditor(id="editor-pane"),
                id="editor-container",
            )


class AppDirtyStateTests(unittest.IsolatedAsyncioTestCase):
    async def test_dirty_indicator_and_switch_decisions(self) -> None:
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

                editor = app.query_one("#editor-pane", CodeEditor)
                status = app.query_one("#file-status", Label)
                editor.text = "unsaved"
                await pilot.pause()
                self.assertEqual(status.render().plain, "test.txt *")

                app.action_save_file()
                self.assertEqual(status.render().plain, "test.txt")
                self.assertEqual(file_path.read_text(encoding="utf-8"), "unsaved")

                editor.text = "changed again"
                await pilot.pause()
                self.assertEqual(status.render().plain, "test.txt *")

                editor.text = "unsaved"
                await pilot.pause()
                self.assertEqual(status.render().plain, "test.txt")

                second_file = project_path / "second.txt"
                second_file.write_text("second", encoding="utf-8")
                editor.text = "unsaved second"
                await pilot.pause()

                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, second_file)
                )
                await pilot.pause()
                await pilot.press("escape")
                await pilot.pause()

                self.assertEqual(app.current_file, file_path)
                self.assertEqual(editor.text, "unsaved second")
                self.assertEqual(status.render().plain, "test.txt *")

                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, second_file)
                )
                await pilot.pause()
                await pilot.click("#save")
                await pilot.pause()

                self.assertEqual(
                    file_path.read_text(encoding="utf-8"),
                    "unsaved second",
                )
                self.assertEqual(app.current_file, second_file)
                self.assertEqual(status.render().plain, "second.txt")

                third_file = project_path / "third.txt"
                third_file.write_text("third", encoding="utf-8")
                editor.text = "discard this"
                await pilot.pause()
                app.on_directory_tree_file_selected(
                    DirectoryTree.FileSelected(tree.root, third_file)
                )
                await pilot.pause()
                await pilot.click("#discard")
                await pilot.pause()

                self.assertEqual(app.current_file, third_file)
                self.assertEqual(editor.text, "third")
                self.assertEqual(second_file.read_text(encoding="utf-8"), "second")


if __name__ == "__main__":
    unittest.main()
