import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from textual.widgets import DirectoryTree, Input, Label, TabbedContent, TabPane

from code_editor.app import (
    GoToLineScreen,
    LayoutChooserScreen,
    ProjectPathScreen,
    ProjectDirectoryTree,
    ReplaceScreen,
    TerminalCodeEditorApp,
)
from code_editor.widgets.code_editor import CodeEditor


class AppLayoutTests(unittest.TestCase):
    def test_project_tree_does_not_bind_expand_collapse_all(self) -> None:
        bound_keys = {key for key, _ in ProjectDirectoryTree._merged_bindings}

        self.assertNotIn("shift+space", bound_keys)
        self.assertIn("space", bound_keys)

    def test_project_pane_can_be_resized_back_to_ten_percent(self) -> None:
        with patch(
            "code_editor.app._load_config",
            return_value=("dracula", False, "default", None),
        ):
            app = TerminalCodeEditorApp()

        layout = SimpleNamespace(
            content_size=SimpleNamespace(width=100),
            region=SimpleNamespace(x=0),
            styles=SimpleNamespace(),
        )

        with patch.object(app, "query_one", return_value=layout):
            app._resize_project_pane(10)

        self.assertEqual(app.project_width, 10.0)
        self.assertEqual(layout.styles.grid_columns, "10.0% 2 1fr")

    def test_right_project_pane_resizing_uses_the_right_edge(self) -> None:
        with patch(
            "code_editor.app._load_config",
            return_value=("dracula", False, "default", None),
        ):
            app = TerminalCodeEditorApp()
        app.layout_mode = "default-project-right"

        layout = SimpleNamespace(
            content_size=SimpleNamespace(width=100),
            region=SimpleNamespace(x=0, right=100),
            styles=SimpleNamespace(),
        )

        with patch.object(app, "query_one", return_value=layout):
            app._resize_project_pane(90)

        self.assertEqual(app.project_width, 10.0)
        self.assertEqual(layout.styles.grid_columns, "1fr 2 10.0%")


class AppFocusTests(unittest.IsolatedAsyncioTestCase):
    def disable_periodic_tree_refresh(self) -> None:
        self.enterContext(patch("code_editor.app.PROJECT_TREE_REFRESH_INTERVAL", 3600))

    async def open_editor(
        self, app: TerminalCodeEditorApp, pilot, content: str
    ) -> CodeEditor:
        assert app.project_path is not None
        path = app.project_path / "test.txt"
        path.write_text(content, encoding="utf-8")
        tree = app.query_one("#project-pane", DirectoryTree)
        app.on_directory_tree_file_selected(
            DirectoryTree.FileSelected(tree.root, path)
        )
        await pilot.pause()
        return app.open_tabs[path].editor

    async def test_all_layouts_place_panes_in_the_expected_regions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                root = app.query_one("#main-layout")
                project = app.query_one("#project-pane")
                editor = app.query_one("#editor-container")
                terminal = app.query_one("#terminal-section")

                layouts = (
                    ("default", False, False),
                    ("full-height-project-left", False, True),
                    ("default-project-right", True, False),
                    ("full-height-project-right", True, True),
                )
                for mode, project_on_right, full_height in layouts:
                    app._set_layout_mode(mode)
                    await pilot.pause()

                    if project_on_right:
                        self.assertGreater(project.region.x, editor.region.x)
                    else:
                        self.assertLess(project.region.x, editor.region.x)

                    if full_height:
                        self.assertEqual(project.region.y, root.region.y)
                        self.assertEqual(project.region.height, root.region.height)
                        self.assertEqual(editor.region.x, terminal.region.x)
                        self.assertEqual(editor.region.width, terminal.region.width)
                        self.assertLess(editor.region.y, terminal.region.y)
                    else:
                        self.assertEqual(project.region.y, editor.region.y)
                        self.assertLessEqual(editor.region.bottom, terminal.region.y)
                        self.assertEqual(terminal.region.x, root.region.x)
                        self.assertEqual(terminal.region.width, root.region.width)

    async def test_missing_project_path_shows_empty_ui_then_loads_selected_project(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project_path = Path(directory)
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp()

            self.disable_periodic_tree_refresh()
            with patch(
                "code_editor.app.PTYTerminal.start",
                autospec=True,
            ) as start_terminal:
                async with app.run_test() as pilot:
                    placeholder = app.query_one("#project-pane", Label)
                    terminal = app.query_one("#terminal-section")
                    tabs = app.query_one("#editor-tabs", TabbedContent)

                    self.assertIn(
                        "Choose a project directory",
                        placeholder.render().plain,
                    )
                    self.assertEqual(list(tabs.query(TabPane)), [])
                    self.assertEqual(terminal.render().plain, "")
                    self.assertIsInstance(app.screen, ProjectPathScreen)
                    start_terminal.assert_called_once_with(terminal)

                    app.screen.query_one("#project-path-input", Input).value = str(
                        project_path / "missing"
                    )
                    await pilot.press("enter")
                    await pilot.pause()

                    self.assertIsInstance(app.screen, ProjectPathScreen)
                    self.assertIn(
                        "is not a directory",
                        app.screen.query_one(
                            "#project-path-error",
                            Label,
                        ).render().plain,
                    )
                    self.assertIsNone(app.project_path)

                    app.screen.query_one("#project-path-input", Input).value = str(
                        project_path
                    )
                    await pilot.press("enter")
                    await pilot.pause()

                    self.assertEqual(app.project_path, project_path)
                    self.assertIsInstance(
                        app.query_one("#project-pane"),
                        DirectoryTree,
                    )
                    start_terminal.assert_called_with(terminal, project_path)

    async def test_layout_command_opens_chooser_and_applies_selection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            config_path.write_text(
                json.dumps({"default_theme": "dracula", "word_wrap": False}),
                encoding="utf-8",
            )
            with patch("code_editor.app._user_config_path", return_value=config_path):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                layout_command = next(
                    command
                    for command in app.get_system_commands(app.screen)
                    if command.title == "Layout"
                )
                layout_command.callback()
                await pilot.pause()

                self.assertIsInstance(app.screen, LayoutChooserScreen)
                await app._refresh_project_tree()
                await pilot.press("down", "down", "down", "enter")
                await pilot.pause()

                self.assertEqual(app.layout_mode, "full-height-project-right")
                self.assertNotIsInstance(app.screen, LayoutChooserScreen)
                self.assertEqual(
                    json.loads(config_path.read_text(encoding="utf-8"))["layout"],
                    "full-height-project-right",
                )

    async def test_f8_cycles_focus_through_main_panes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "")
                for expected_id in ("terminal-section", "project-pane", editor.id):
                    await pilot.press("f8")
                    await pilot.pause()
                    self.assertEqual(app.screen.focused.id, expected_id)

    async def test_f6_selects_the_current_editor_line(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "first\nsecond")
                editor.cursor_location = (1, 3)
                editor.focus()

                await pilot.press("f6")
                await pilot.pause()

                self.assertIs(app.screen.focused, editor)
                self.assertIn("second", editor.selected_text)

    async def test_f2_moves_cursor_to_requested_line(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "first\nsecond\nthird")
                editor.focus()

                await pilot.press("f2")
                await pilot.pause()
                self.assertIsInstance(app.screen, GoToLineScreen)

                await pilot.press("3", "enter")
                await pilot.pause()

                self.assertEqual(editor.cursor_location, (2, 0))
                self.assertIs(app.screen.focused, editor)

    async def test_ctrl_b_hides_project_pane_without_collapsing_other_panes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test(size=(120, 40)) as pilot:
                editor_widget = await self.open_editor(app, pilot, "")
                root = app.query_one("#main-layout")
                project = app.query_one("#project-pane")
                project_handle = app.query_one("#project-resize-handle")
                editor = app.query_one("#editor-container")
                terminal = app.query_one("#terminal-section")

                for mode in (
                    "default",
                    "full-height-project-left",
                    "default-project-right",
                    "full-height-project-right",
                ):
                    app._set_layout_mode(mode)
                    editor_widget.focus()
                    await pilot.press("ctrl+b")
                    await pilot.pause()

                    self.assertFalse(project.display)
                    self.assertFalse(project_handle.display)
                    self.assertEqual(editor.region.x, root.region.x)
                    self.assertEqual(editor.region.width, root.region.width)
                    self.assertEqual(terminal.region.x, root.region.x)
                    self.assertEqual(terminal.region.width, root.region.width)
                    self.assertLessEqual(editor.region.bottom, terminal.region.y)

                    await pilot.press("ctrl+b")
                    await pilot.pause()
                    self.assertTrue(project.display)
                    self.assertTrue(project_handle.display)
                    self.assertFalse(root.has_class("project-hidden"))

    async def test_ctrl_f_finds_next_match_and_wraps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "one two one")
                editor.cursor_location = (0, 5)
                editor.focus()

                await pilot.press("f3")
                await pilot.press("o", "n", "e", "enter")
                await pilot.pause()

                self.assertEqual(editor.selection, ((0, 8), (0, 11)))

                await pilot.press("f3")
                await pilot.press("enter")
                await pilot.pause()

                self.assertEqual(editor.selection, ((0, 0), (0, 3)))

    async def test_find_previous_and_replace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "one two one")
                editor.cursor_location = (0, 0)
                editor.focus()

                await pilot.press("f3")
                await pilot.press("o", "n", "e")
                await pilot.click("#previous")
                await pilot.pause()

                self.assertEqual(editor.selection, ((0, 11), (0, 8)))

                await pilot.press("f4")
                await pilot.pause()
                self.assertIsInstance(app.screen, ReplaceScreen)
                self.assertEqual(editor.text, "one two one")

                await pilot.press("tab", "O", "N", "E", "enter")
                await pilot.pause()

                self.assertEqual(editor.text, "one two ONE")

                await pilot.press("f4")
                await pilot.press("tab", "x")
                await pilot.click("#replace-all")
                await pilot.pause()

                self.assertEqual(editor.text, "x two ONE")

    async def test_f4_opens_replace_without_changing_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "leave this unchanged")
                editor.focus()

                await pilot.press("f4")
                await pilot.pause()

                self.assertIsInstance(app.screen, ReplaceScreen)
                self.assertEqual(editor.text, "leave this unchanged")

    async def test_editor_tab_indents_and_shift_tab_unindents(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "code_editor.app._load_config",
                return_value=("dracula", False, "default", None),
            ):
                app = TerminalCodeEditorApp(Path(directory))

            self.disable_periodic_tree_refresh()
            async with app.run_test() as pilot:
                editor = await self.open_editor(app, pilot, "")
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
