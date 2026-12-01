import unittest
from types import SimpleNamespace
from unittest.mock import patch

from code_editor.app import TerminalCodeEditorApp


class AppLayoutTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
