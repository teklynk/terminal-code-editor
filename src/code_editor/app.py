"""Terminal Code Editor - a TUI text editor with a project pane and bash terminal."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual import events, work
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, DirectoryTree, Label, TextArea

from .widgets.code_editor import CodeEditor
from .widgets.terminal import PTYTerminal


DEFAULT_THEME = "dracula"
MIN_PROJECT_WIDTH = 10.0
MAX_PROJECT_WIDTH = 60.0
PROJECT_TREE_REFRESH_INTERVAL = 5.0


def _user_config_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base_path = Path(config_home).expanduser() if config_home else Path.home() / ".config"
    return base_path / "code-editor" / "config.json"


def _load_config(config_path: Path) -> tuple[str, bool, str | None]:
    try:
        contents = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(
                json.dumps(
                    {"default_theme": DEFAULT_THEME, "word_wrap": False},
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError as error:
            return DEFAULT_THEME, False, f"Could not create {config_path}: {error}"
        return DEFAULT_THEME, False, None
    except (OSError, UnicodeError) as error:
        return DEFAULT_THEME, False, f"Could not read {config_path}: {error}"

    try:
        config = json.loads(contents)
    except json.JSONDecodeError as error:
        return DEFAULT_THEME, False, f"Invalid JSON in {config_path}: {error}"

    if not isinstance(config, dict):
        return DEFAULT_THEME, False, f"Expected a JSON object in {config_path}."

    theme = config.get("default_theme", DEFAULT_THEME)
    if not isinstance(theme, str):
        return (
            DEFAULT_THEME,
            False,
            f"'default_theme' must be a string in {config_path}.",
        )

    word_wrap = config.get("word_wrap", False)
    if not isinstance(word_wrap, bool):
        return (
            DEFAULT_THEME,
            False,
            f"'word_wrap' must be a boolean in {config_path}.",
        )

    return theme, word_wrap, None


# Keep Textual's tree navigation bindings but omit its bulk expand/collapse shortcut.
class ProjectDirectoryTree(DirectoryTree, inherit_bindings=False):
    BINDINGS = [
        binding
        for key, binding in DirectoryTree._merged_bindings
        if key != "shift+space"
    ]


class ResizeHandle(Widget):
    """Mouse-draggable divider for adjacent panes."""

    can_focus = False

    def __init__(
        self,
        orientation: Literal["vertical", "horizontal"],
        on_drag: Callable[[float], None],
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self.orientation = orientation
        self.on_drag = on_drag
        self._dragging = False

    def render(self) -> str:
        return ""

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 1:
            self._dragging = True
            self.capture_mouse()
            event.stop()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if not self._dragging:
            return

        position = (
            event.pointer_screen_x
            if self.orientation == "vertical"
            else event.pointer_screen_y
        )
        if position is not None:
            self.on_drag(position)
            event.stop()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._dragging:
            self._dragging = False
            self.release_mouse()
            event.stop()


class UnsavedChangesScreen(ModalScreen[str]):
    """Offer save, discard, or cancel before replacing a dirty editor buffer."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    CSS = """
    UnsavedChangesScreen {
        align: center middle;
        background: $background 60%;
    }

    #unsaved-dialog {
        width: 70;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #unsaved-message {
        width: 100%;
        content-align: center middle;
    }

    #unsaved-buttons {
        width: 100%;
        height: auto;
        margin-top: 1;
        align-horizontal: center;
    }

    #unsaved-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, filename: str) -> None:
        super().__init__()
        self.filename = filename

    def compose(self) -> ComposeResult:
        with Vertical(id="unsaved-dialog"):
            yield Label(
                f"Save changes to {self.filename} before opening another file?",
                id="unsaved-message",
            )
            with Horizontal(id="unsaved-buttons"):
                yield Button("Save", variant="primary", id="save")
                yield Button("Discard", id="discard")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#save", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id in {"save", "discard", "cancel"}:
            self.dismiss(event.button.id)

    def action_cancel(self) -> None:
        self.dismiss("cancel")


class TerminalCodeEditorApp(App[None]):
    """Main application class for the terminal code editor."""

    CSS_PATH = "layout.css"

    BINDINGS = [
        Binding("ctrl+b", "toggle_sidebar", "Toggle Sidebar"),
        Binding("f6", "cycle_panes", "Cycle Pane Focus", priority=True),
        Binding("ctrl+t", "focus_terminal", "Focus Terminal"),
        Binding("ctrl+e", "focus_editor", "Focus Editor"),
        Binding("ctrl+s", "save_file", "Save File"),
        Binding("f5", "refresh_project_tree", "Refresh Project Tree"),
        Binding("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, project_path: Path | None = None) -> None:
        super().__init__()
        self.project_path = (project_path or Path.cwd()).expanduser().resolve()
        self.current_file: Path | None = None
        self._saved_contents: str | None = None
        self.project_width = MIN_PROJECT_WIDTH
        self.terminal_height = 15.0
        self.config_path = _user_config_path()
        self.default_theme, self.word_wrap, self._config_error = _load_config(
            self.config_path
        )

    def compose(self) -> ComposeResult:
        """Compose the project tree, editor, and interactive terminal."""
        with Vertical(id="main-layout"):
            yield Horizontal(
                ProjectDirectoryTree(str(self.project_path), id="project-pane"),
                ResizeHandle(
                    "vertical",
                    self._resize_project_pane,
                    id="project-resize-handle",
                ),
                Vertical(
                    Label("No file open", id="file-status"),
                    CodeEditor(
                        classes="code",
                        id="editor-pane",
                        show_line_numbers=True,
                        soft_wrap=self.word_wrap,
                    ),
                    id="editor-container",
                ),
                id="top-section",
            )
            yield ResizeHandle(
                "horizontal",
                self._resize_terminal_pane,
                id="terminal-resize-handle",
            )
            yield PTYTerminal(self, cwd=self.project_path, id="terminal-section")

    def on_mount(self) -> None:
        if self._config_error:
            self.log.warning(self._config_error)
            self.notify(self._config_error, severity="warning")

        theme = self.default_theme
        if theme not in self.available_themes:
            fallback = (
                DEFAULT_THEME if DEFAULT_THEME in self.available_themes else self.theme
            )
            message = (
                f"Unknown application theme {theme!r} in {self.config_path}; "
                f"using {fallback!r}."
            )
            self.log.warning(message)
            self.notify(message, severity="warning")
            theme = fallback

        self.theme = theme
        self._sync_editor_theme(theme)
        self.set_interval(
            PROJECT_TREE_REFRESH_INTERVAL,
            self._refresh_project_tree,
        )

    def watch_theme(self, theme: str) -> None:
        if self.is_mounted:
            self._sync_editor_theme(theme)

    def _sync_editor_theme(self, theme: str) -> None:
        editor = self.query_one("#editor-pane", CodeEditor)
        editor.theme = theme if theme in editor.available_themes else "css"

    def _resize_project_pane(self, screen_x: float) -> None:
        row = self.query_one("#top-section")
        row_width = row.content_size.width
        if row_width:
            self.project_width = min(
                MAX_PROJECT_WIDTH,
                max(
                    MIN_PROJECT_WIDTH,
                    (screen_x - row.region.x) * 100 / row_width,
                ),
            )
            self.query_one("#project-pane").styles.width = (
                f"{self.project_width:.1f}%"
            )

    def _resize_terminal_pane(self, screen_y: float) -> None:
        layout = self.query_one("#main-layout")
        layout_height = layout.content_size.height
        if layout_height:
            self.terminal_height = min(
                45.0,
                max(
                    10.0,
                    (layout.region.bottom - screen_y - 1) * 100 / layout_height,
                ),
            )
            self.query_one("#terminal-section").styles.height = (
                f"{self.terminal_height:.1f}%"
            )

    def on_directory_tree_file_selected(
        self, event: DirectoryTree.FileSelected
    ) -> None:
        self._open_selected_file(event)

    @work(exclusive=True, group="file-open")
    async def _open_selected_file(
        self, event: DirectoryTree.FileSelected
    ) -> None:
        """Load a selected file into the editor."""
        if event.path == self.current_file:
            self.query_one("#editor-pane", CodeEditor).focus()
            return

        if self._has_unsaved_changes():
            current_file = self.current_file
            assert current_file is not None
            choice = await self.push_screen_wait(
                UnsavedChangesScreen(current_file.name)
            )
            if choice == "cancel" or (
                choice == "save" and not self._save_current_file()
            ):
                self._restore_current_file_selection()
                self.query_one("#editor-pane", CodeEditor).focus()
                return

        try:
            content = event.path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            self.log.error("Could not open %s: %s", event.path, error)
            self.notify(f"Could not open {event.path}: {error}", severity="error")
            return

        editor = self.query_one("#editor-pane", CodeEditor)
        self.current_file = event.path
        self._saved_contents = content
        editor.load_file(event.path, content)
        self._update_file_status()
        editor.focus()

    def _has_unsaved_changes(self) -> bool:
        if self.current_file is None or self._saved_contents is None:
            return False
        editor = self.query_one("#editor-pane", CodeEditor)
        return editor.text != self._saved_contents

    def _restore_current_file_selection(self) -> None:
        if self.current_file is None:
            return

        tree = self.query_one("#project-pane", DirectoryTree)
        pending = [tree.root]
        while pending:
            node = pending.pop()
            if node.data is not None and node.data.path == self.current_file:
                tree.select_node(node)
                return
            pending.extend(node.children)

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if event.text_area.id != "editor-pane" or self.current_file is None:
            return
        self._update_file_status(event.text_area.text != self._saved_contents)

    def _update_file_status(self, is_dirty: bool = False) -> None:
        filename = self.current_file.name if self.current_file else "No file open"
        marker = " *" if is_dirty else ""
        self.query_one("#file-status", Label).update(f"{filename}{marker}")

    def action_toggle_sidebar(self) -> None:
        """Toggle the project tree visibility."""
        pane = self.query_one("#project-pane", DirectoryTree)
        pane.display = not pane.display

    def action_cycle_panes(self) -> None:
        """Cycle focus through the project tree, editor, and terminal."""
        self.screen.focus_next("#project-pane, #editor-pane, #terminal-section")

    async def action_refresh_project_tree(self) -> None:
        """Reload the project tree from the filesystem."""
        await self._refresh_project_tree()
        self.notify("Project tree refreshed.")

    async def _refresh_project_tree(self) -> None:
        tree = self.query_one("#project-pane", DirectoryTree)
        await tree.reload()

    def action_focus_terminal(self) -> None:
        """Focus the integrated terminal."""
        self.query_one("#terminal-section", PTYTerminal).focus()

    def action_focus_editor(self) -> None:
        """Focus the text editor."""
        self.query_one("#editor-pane", CodeEditor).focus()

    def action_save_file(self) -> None:
        """Save the current editor contents to the selected file."""
        self._save_current_file()

    def _save_current_file(self) -> bool:
        if self.current_file is None:
            self.notify("Select a file before saving.", severity="warning")
            return False

        editor = self.query_one("#editor-pane", CodeEditor)
        contents = editor.text
        try:
            self.current_file.write_text(contents, encoding="utf-8")
        except (OSError, UnicodeError) as error:
            self.log.error("Could not save %s: %s", self.current_file, error)
            self.notify(f"Could not save {self.current_file}: {error}", severity="error")
            return False

        self._saved_contents = contents
        self._update_file_status()
        return True


def main() -> None:
    """Parse command-line arguments and start the application."""
    parser = argparse.ArgumentParser(description="Terminal Code Editor")
    parser.add_argument("path", nargs="?", default=None, help="Project directory path")
    args = parser.parse_args()

    if args.path is None:
        default_path = Path.cwd()
        try:
            entered_path = input(f"Project directory [{default_path}]: ").strip()
        except EOFError:
            parser.error(
                "no project path provided and no interactive terminal is available"
            )
        project_path = Path(entered_path).expanduser() if entered_path else default_path
    else:
        project_path = Path(args.path).expanduser()

    if not project_path.is_dir():
        parser.error(f"project path is not a directory: {project_path}")

    TerminalCodeEditorApp(project_path=project_path).run()


if __name__ == "__main__":
    main()
