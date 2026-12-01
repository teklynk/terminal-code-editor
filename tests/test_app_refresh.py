import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.app import ComposeResult
from textual.widgets import DirectoryTree

from code_editor.app import TerminalCodeEditorApp
from code_editor.widgets.code_editor import CodeEditor


class ProjectTreeTestApp(TerminalCodeEditorApp):
    CSS_PATH = Path(__file__).resolve().parents[1] / "src/code_editor/layout.css"

    def compose(self) -> ComposeResult:
        yield DirectoryTree(str(self.project_path), id="project-pane")
        yield CodeEditor(id="editor-pane")


class ProjectTreeRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_tree_automatically_refreshes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project_path = Path(temporary_directory)
            with (
                patch(
                    "code_editor.app._load_config",
                    return_value=("tokyo-night", False, "default", None),
                ),
                patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 0.05),
            ):
                app = ProjectTreeTestApp(project_path=project_path)

                async with app.run_test() as pilot:
                    tree = app.query_one("#project-pane", DirectoryTree)
                    await tree.reload()
                    new_file = project_path / "test.txt"
                    new_file.touch()
                    await pilot.pause(0.15)

                    self.assertIn(
                        new_file,
                        [child.data.path for child in tree.root.children if child.data],
                    )

    async def test_f5_shows_files_created_after_startup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project_path = Path(temporary_directory)
            with patch(
                "code_editor.app._load_config",
                return_value=("tokyo-night", False, "default", None),
            ):
                app = ProjectTreeTestApp(project_path=project_path)

            async with app.run_test() as pilot:
                tree = app.query_one("#project-pane", DirectoryTree)
                await tree.reload()
                new_file = project_path / "test.txt"
                new_file.touch()

                await pilot.press("f5")
                await pilot.pause()

                self.assertIn(
                    new_file,
                    [child.data.path for child in tree.root.children if child.data],
                )


if __name__ == "__main__":
    unittest.main()
