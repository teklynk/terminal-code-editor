"""Terminal Code Editor - a TUI text editor with a project pane and bash terminal."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual import events, work
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import (
    Button,
    DirectoryTree,
    Input,
    Label,
    OptionList,
    TabbedContent,
    TabPane,
    TextArea,
    Tab
)
from textual.widgets.option_list import Option
from .widgets.code_editor import CodeEditor
from .widgets.terminal import PTYTerminal


DEFAULT_THEME = "dracula"
MIN_PROJECT_WIDTH = 10.0
MAX_PROJECT_WIDTH = 60.0
PROJECT_TREE_REFRESH_INTERVAL = 5.0
LayoutMode = Literal[
    "default",
    "full-height-project-left",
    "default-project-right",
    "full-height-project-right",
]
DEFAULT_LAYOUT: LayoutMode = "default"
LAYOUT_CHOICES: tuple[tuple[LayoutMode, str], ...] = (
    ("default", "Default - project pane on the left"),
    ("full-height-project-left", "Full-height project pane on the left"),
    ("default-project-right", "Default - project pane on the right"),
    ("full-height-project-right", "Full-height project pane on the right"),
)


@dataclass
class OpenFileTab:
    path: Path
    tab_id: str
    editor: CodeEditor
    saved_contents: str


def _user_config_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base_path = Path(config_home).expanduser() if config_home else Path.home() / ".config"
    return base_path / "code-editor" / "config.json"


def _load_config(
    config_path: Path,
) -> tuple[str, bool, LayoutMode, str | None]:
    try:
        contents = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(
                json.dumps(
                    {
                        "default_theme": DEFAULT_THEME,
                        "word_wrap": False,
                        "layout": DEFAULT_LAYOUT,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError as error:
            return (
                DEFAULT_THEME,
                False,
                DEFAULT_LAYOUT,
                f"Could not create {config_path}: {error}",
            )
        return DEFAULT_THEME, False, DEFAULT_LAYOUT, None
    except (OSError, UnicodeError) as error:
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"Could not read {config_path}: {error}",
        )

    try:
        config = json.loads(contents)
    except json.JSONDecodeError as error:
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"Invalid JSON in {config_path}: {error}",
        )

    if not isinstance(config, dict):
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"Expected a JSON object in {config_path}.",
        )

    theme = config.get("default_theme", DEFAULT_THEME)
    if not isinstance(theme, str):
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"'default_theme' must be a string in {config_path}.",
        )

    word_wrap = config.get("word_wrap", False)
    if not isinstance(word_wrap, bool):
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"'word_wrap' must be a boolean in {config_path}.",
        )

    configured_layout = config.get("layout", DEFAULT_LAYOUT)
    layout = next(
        (mode for mode, _ in LAYOUT_CHOICES if configured_layout == mode),
        None,
    )
    if layout is None:
        allowed_layouts = ", ".join(mode for mode, _ in LAYOUT_CHOICES)
        return (
            DEFAULT_THEME,
            False,
            DEFAULT_LAYOUT,
            f"'layout' must be one of {allowed_layouts} in {config_path}.",
        )

    return theme, word_wrap, layout, None


def _save_config_setting(
    config_path: Path,
    key: Literal["default_theme", "layout"],
    value: str,
) -> str | None:
    try:
        contents = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        config = {
            "default_theme": DEFAULT_THEME,
            "word_wrap": False,
            "layout": DEFAULT_LAYOUT,
        }
    except (OSError, UnicodeError) as error:
        return f"Could not read {config_path}: {error}"
    else:
        try:
            config = json.loads(contents)
        except json.JSONDecodeError as error:
            return f"Invalid JSON in {config_path}: {error}"
        if not isinstance(config, dict):
            return f"Expected a JSON object in {config_path}."

    config[key] = value
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            json.dumps(config, indent=2) + "\n",
            encoding="utf-8",
        )
    except (OSError, UnicodeError) as error:
        return f"Could not write {config_path}: {error}"
    return None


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
    """Offer save, discard, or cancel before closing a dirty editor buffer."""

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
                f"Save changes to {self.filename} before closing it?",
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


class LayoutChooserScreen(ModalScreen[LayoutMode | None]):
    """Choose one of the available pane layouts."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    CSS = """
    LayoutChooserScreen {
        align: center middle;
        background: $background 60%;
    }

    #layout-dialog {
        width: 72;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #layout-title {
        width: 100%;
        height: 1;
        margin-bottom: 1;
        text-style: bold;
    }

    #layout-options {
        width: 100%;
        height: auto;
        max-height: 12;
    }
    """

    def __init__(self, current_layout: LayoutMode) -> None:
        super().__init__()
        self.current_layout = current_layout

    def compose(self) -> ComposeResult:
        with Vertical(id="layout-dialog"):
            yield Label("Choose a layout", id="layout-title")
            yield OptionList(
                *(
                    Option(
                        f"{label}{' (current)' if mode == self.current_layout else ''}",
                        id=mode,
                    )
                    for mode, label in LAYOUT_CHOICES
                ),
                id="layout-options",
            )

    def on_mount(self) -> None:
        options = self.query_one("#layout-options", OptionList)
        options.highlighted = next(
            index
            for index, (mode, _) in enumerate(LAYOUT_CHOICES)
            if mode == self.current_layout
        )
        options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        layout_mode = next(
            (mode for mode, _ in LAYOUT_CHOICES if mode == event.option.id),
            None,
        )
        self.dismiss(layout_mode)

    def action_cancel(self) -> None:
        self.dismiss(None)


class FindScreen(ModalScreen[tuple[str, bool] | None]):
    """Prompt for text and search forward or backward."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    CSS = """
    FindScreen {
        align: center middle;
        background: $background 60%;
    }

    #find-dialog {
        width: 60;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #find-input {
        width: 100%;
    }

    #find-buttons {
        width: 100%;
        height: auto;
        margin-top: 1;
        align-horizontal: center;
    }

    #find-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, query: str = "") -> None:
        super().__init__()
        self.initial_query = query

    def compose(self) -> ComposeResult:
        with Vertical(id="find-dialog"):
            yield Input(value=self.initial_query, placeholder="Find", id="find-input")
            with Horizontal(id="find-buttons"):
                yield Button("Previous", id="previous")
                yield Button("Next", variant="primary", id="next")

    def on_mount(self) -> None:
        self.query_one("#find-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss((event.value, False))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id in {"previous", "next"}:
            query = self.query_one("#find-input", Input).value
            self.dismiss((query, event.button.id == "previous"))

    def action_cancel(self) -> None:
        self.dismiss(None)


class ReplaceScreen(ModalScreen[tuple[str, str, bool] | None]):
    """Prompt for text to find and replace."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    CSS = """
    ReplaceScreen {
        align: center middle;
        background: $background 60%;
    }

    #replace-dialog {
        width: 60;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #replace-inputs {
        height: auto;
    }

    #replace-inputs Input {
        width: 100%;
        margin-bottom: 1;
    }

    #replace-buttons {
        width: 100%;
        height: auto;
        align-horizontal: center;
    }

    #replace-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, query: str = "") -> None:
        super().__init__()
        self.initial_query = query

    def compose(self) -> ComposeResult:
        with Vertical(id="replace-dialog"):
            with Vertical(id="replace-inputs"):
                yield Input(
                    value=self.initial_query,
                    placeholder="Find",
                    id="find-input",
                )
                yield Input(placeholder="Replace with", id="replacement-input")
            with Horizontal(id="replace-buttons"):
                yield Button("Replace", id="replace-one")
                yield Button("Replace All", variant="primary", id="replace-all")

    def on_mount(self) -> None:
        self.query_one("#find-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(
            (
                self.query_one("#find-input", Input).value,
                self.query_one("#replacement-input", Input).value,
                False,
            )
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id in {"replace-one", "replace-all"}:
            self.dismiss(
                (
                    self.query_one("#find-input", Input).value,
                    self.query_one("#replacement-input", Input).value,
                    event.button.id == "replace-all",
                )
            )

    def action_cancel(self) -> None:
        self.dismiss(None)


class GoToLineScreen(ModalScreen[str | None]):
    """Prompt for a line number in the editor."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    CSS = """
    GoToLineScreen {
        align: center middle;
        background: $background 60%;
    }

    #go-to-line-dialog {
        width: 40;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #line-number-input {
        width: 100%;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="go-to-line-dialog"):
            yield Label("Go to line")
            yield Input(placeholder="Line number", id="line-number-input")

    def on_mount(self) -> None:
        self.query_one("#line-number-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ProjectPathScreen(ModalScreen[Path | None]):
    """Prompt for the project directory used to initialize the workspace."""

    CSS = """
    ProjectPathScreen {
        align: center middle;
        background: $background 60%;
    }

    #project-path-dialog {
        width: 70;
        max-width: 90%;
        height: auto;
        border: round $primary;
        background: $surface;
        padding: 1 2;
    }

    #project-path-input {
        width: 100%;
    }

    #project-path-error {
        width: 100%;
        height: auto;
        color: $error;
    }
    """

    def __init__(self, default_path: Path) -> None:
        super().__init__()
        self.default_path = default_path

    def compose(self) -> ComposeResult:
        with Vertical(id="project-path-dialog"):
            yield Label("Enter a project directory (blank uses the current directory)")
            yield Input(
                placeholder=str(self.default_path),
                id="project-path-input",
            )
            yield Label("", id="project-path-error")

    def on_mount(self) -> None:
        self.query_one("#project-path-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        entered_path = event.value.strip()
        project_path = (
            Path(entered_path).expanduser() if entered_path else self.default_path
        )
        project_path = project_path.resolve()
        if not project_path.is_dir():
            self.query_one("#project-path-error", Label).update(
                f"Project path is not a directory: {project_path}"
            )
            self.query_one("#project-path-input", Input).focus()
            return

        self.dismiss(project_path)


class TerminalCodeEditorApp(App[None]):
    """Main application class for the terminal code editor."""

    CSS_PATH = "layout.css"

    BINDINGS = [
        Binding("ctrl+b", "toggle_sidebar", "Toggle Sidebar"),
        Binding("f8", "cycle_panes", "Cycle Pane Focus"),
        Binding("ctrl+t", "focus_terminal", "Focus Terminal"),
        Binding("ctrl+e", "focus_editor", "Focus Editor"),
        Binding("ctrl+s", "save_file", "Save File"),
        Binding("ctrl+w", "close_tab", "Close Tab", priority=True),
        Binding("f2", "go_to_line", "Go to Line"),
        Binding("f3", "find_text", "Find"),
        Binding("f5", "refresh_project_tree", "Refresh Project Tree"),
        Binding("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, project_path: Path | None = None) -> None:
        super().__init__()
        self.project_path = (
            project_path.expanduser().resolve() if project_path is not None else None
        )
        self.current_file: Path | None = None
        self.open_tabs: dict[Path, OpenFileTab] = {}
        self._next_tab_id = 0
        self._find_query = ""
        self.project_width = MIN_PROJECT_WIDTH
        self.terminal_height = 15.0
        self.layout_mode: LayoutMode = "default"
        self._theme_initialized = False
        self.config_path = _user_config_path()
        (
            self.default_theme,
            self.word_wrap,
            self.default_layout,
            self._config_error,
        ) = _load_config(self.config_path)

    def compose(self) -> ComposeResult:
        """Compose the project tree, editor, and interactive terminal."""
        with Vertical(id="main-layout"):
            if self.project_path is None:
                yield Label(
                    "Choose a project directory to get started",
                    id="project-pane",
                )
            else:
                yield ProjectDirectoryTree(
                    str(self.project_path),
                    id="project-pane",
                )
            yield ResizeHandle(
                "vertical",
                self._resize_project_pane,
                id="project-resize-handle",
            )
            yield Vertical(
                TabbedContent(id="editor-tabs"),
                id="editor-container",
            )
            yield ResizeHandle(
                "horizontal",
                self._resize_terminal_pane,
                id="terminal-resize-handle",
            )
            yield PTYTerminal(
                self,
                cwd=self.project_path,
                id="terminal-section",
            )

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
        self._theme_initialized = True
        self._sync_editor_theme(theme)
        if self.default_layout != DEFAULT_LAYOUT:
            self._set_layout_mode(self.default_layout)
        self.set_interval(
            PROJECT_TREE_REFRESH_INTERVAL,
            self._auto_refresh_project_tree,
        )
        if self.project_path is None:
            self.push_screen(
                ProjectPathScreen(Path.cwd().resolve()),
                self._set_project_path,
            )

    async def _set_project_path(self, project_path: Path | None) -> None:
        if project_path is None:
            return

        self.project_path = project_path
        placeholder = self.query_one("#project-pane", Label)
        await placeholder.remove()
        await self.mount(
            ProjectDirectoryTree(str(project_path), id="project-pane"),
            before=self.query_one("#project-resize-handle"),
        )
        self.query_one("#terminal-section", PTYTerminal).start(project_path)

    def watch_theme(self, theme: str) -> None:
        if self.is_mounted:
            self._sync_editor_theme(theme)
            if self._theme_initialized:
                self._persist_config_setting("default_theme", theme)

    def _persist_config_setting(
        self,
        key: Literal["default_theme", "layout"],
        value: str,
    ) -> None:
        error = _save_config_setting(self.config_path, key, value)
        if error:
            self.log.error("Could not save configuration: %s", error)
            self.notify(error, severity="error")

    def _sync_editor_theme(self, theme: str) -> None:
        for editor in self.query(CodeEditor):
            editor.theme = theme if theme in editor.available_themes else "css"

    def _resize_project_pane(self, screen_x: float) -> None:
        layout = self.query_one("#main-layout")
        layout_width = layout.content_size.width
        if layout_width:
            distance_from_edge = (
                layout.region.right - screen_x
                if self.layout_mode
                in {"default-project-right", "full-height-project-right"}
                else screen_x - layout.region.x
            )
            self.project_width = min(
                MAX_PROJECT_WIDTH,
                max(
                    MIN_PROJECT_WIDTH,
                    distance_from_edge * 100 / layout_width,
                ),
            )
            self._set_grid_columns(layout)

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
            layout.styles.grid_rows = f"1fr 1 {self.terminal_height:.1f}%"

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        yield from super().get_system_commands(screen)
        yield SystemCommand(
            "Layout",
            "Choose the positions of the project, editor, and terminal panes",
            self.action_choose_layout,
        )

    def _set_grid_columns(self, layout: Widget) -> None:
        if self.layout_mode in {
            "default-project-right",
            "full-height-project-right",
        }:
            layout.styles.grid_columns = f"1fr 2 {self.project_width:.1f}%"
        else:
            layout.styles.grid_columns = f"{self.project_width:.1f}% 2 1fr"

    def _set_layout_mode(self, layout_mode: LayoutMode) -> None:
        project_was_on_right = self.layout_mode in {
            "default-project-right",
            "full-height-project-right",
        }
        project_on_right = layout_mode in {
            "default-project-right",
            "full-height-project-right",
        }
        self.layout_mode = layout_mode
        if self.is_mounted:
            layout = self.query_one("#main-layout")
            if project_was_on_right != project_on_right:
                project = self.query_one("#project-pane")
                project_handle = self.query_one("#project-resize-handle")
                editor = self.query_one("#editor-container")
                if project_on_right:
                    layout.move_child(editor, before=project)
                    layout.move_child(project_handle, before=project)
                else:
                    layout.move_child(project, before=editor)
                    layout.move_child(project_handle, before=editor)
            layout.set_class(
                layout_mode
                in {"full-height-project-left", "full-height-project-right"},
                "full-height-project",
            )
            layout.set_class(project_on_right, "project-right")
            self._set_grid_columns(layout)

    def action_choose_layout(self) -> None:
        self.push_screen(
            LayoutChooserScreen(self.layout_mode),
            self._apply_chosen_layout,
        )

    def _apply_chosen_layout(self, layout_mode: LayoutMode | None) -> None:
        if layout_mode is not None:
            self._set_layout_mode(layout_mode)
            self._persist_config_setting("layout", layout_mode)

    def on_directory_tree_file_selected(
        self, event: DirectoryTree.FileSelected
    ) -> None:
        self._open_selected_file(event)

    @work(exclusive=True, group="file-open")
    async def _open_selected_file(
        self, event: DirectoryTree.FileSelected
    ) -> None:
        """Open a selected file in a tab, or activate its existing tab."""
        path = event.path.resolve()
        open_tab = self.open_tabs.get(path)
        if open_tab is not None:
            self.query_one("#editor-tabs", TabbedContent).active = open_tab.tab_id
            self.current_file = path
            self._update_file_status(
                open_tab.editor.text != open_tab.saved_contents
            )
            open_tab.editor.focus()
            return

        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            self.log.error("Could not open %s: %s", path, error)
            self.notify(f"Could not open {path}: {error}", severity="error")
            return

        tab_id = f"file-tab-{self._next_tab_id}"
        editor = CodeEditor(
            classes="code",
            id=f"editor-{self._next_tab_id}",
            show_line_numbers=True,
            soft_wrap=self.word_wrap,
        )
        editor.load_file(path, content)
        await self.query_one("#editor-tabs", TabbedContent).add_pane(
            TabPane(path.name, editor, id=tab_id)
        )

        self._next_tab_id += 1
        open_tab = OpenFileTab(path, tab_id, editor, content)
        self.open_tabs[path] = open_tab
        self.current_file = path
        self.query_one("#editor-tabs", TabbedContent).active = tab_id
        self._update_file_status()
        self._sync_editor_theme(self.theme)
        editor.focus()

    def on_tabbed_content_tab_activated(
        self, event: TabbedContent.TabActivated
    ) -> None:
        if event.tabbed_content.id != "editor-tabs":
            return

        open_tab = next(
            (
                tab
                for tab in self.open_tabs.values()
                if tab.tab_id == event.pane.id
            ),
            None,
        )
        if open_tab is None:
            return

        self.current_file = open_tab.path
        self._update_file_status(
            open_tab.editor.text != open_tab.saved_contents
        )

    def _active_tab(self) -> OpenFileTab | None:
        if self.current_file is None:
            return None
        return self.open_tabs.get(self.current_file)

    def _active_editor(self) -> CodeEditor | None:
        open_tab = self._active_tab()
        return open_tab.editor if open_tab is not None else None

    def _has_unsaved_changes(self) -> bool:
        open_tab = self._active_tab()
        return (
            open_tab is not None
            and open_tab.editor.text != open_tab.saved_contents
        )

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        open_tab = next(
            (
                tab
                for tab in self.open_tabs.values()
                if tab.editor is event.text_area
            ),
            None,
        )
        if open_tab is None:
            return
        is_dirty = event.text_area.text != open_tab.saved_contents
        self._set_tab_dirty(open_tab, is_dirty)
        if open_tab.path == self.current_file:
            self._update_file_status(is_dirty)

    def _set_tab_dirty(
        self, open_tab: OpenFileTab, is_dirty: bool | None = None
    ) -> None:
        """Show or hide the '*' marker in the tab title."""
        if is_dirty is None:
            is_dirty = open_tab.editor.text != open_tab.saved_contents
        marker = " *" if is_dirty else ""
        tabbed_content = self.query_one("#editor-tabs", TabbedContent)
        for tab in tabbed_content.query(Tab):
            if tab.id and tab.id.endswith(open_tab.tab_id):
                tab.label = f"{open_tab.path.name}{marker}"
                tab.title = f"{open_tab.path.name}{marker}"
                break

    def _update_file_status(self, is_dirty: bool = False) -> None:
        open_tab = self._active_tab()
        if open_tab is not None:
            self._set_tab_dirty(open_tab, is_dirty)

    def action_toggle_sidebar(self) -> None:
        """Toggle the project tree visibility."""
        pane = self.query_one("#project-pane", DirectoryTree)
        is_visible = not pane.display
        pane.display = is_visible
        self.query_one("#project-resize-handle").display = is_visible
        self.query_one("#main-layout").set_class(not is_visible, "project-hidden")

    def action_cycle_panes(self) -> None:
        """Cycle focus through the project tree, editor, and terminal."""
        self.screen.focus_next(
            "#project-pane, #editor-tabs CodeEditor, #terminal-section"
        )

    async def action_refresh_project_tree(self) -> None:
        """Reload the project tree from the filesystem."""
        await self._refresh_project_tree()
        self.notify("Project tree refreshed.")

    async def _refresh_project_tree(self) -> None:
        if self.project_path is None:
            return
        tree = self.screen_stack[0].query_one("#project-pane", DirectoryTree)
        await tree.reload()

    async def _auto_refresh_project_tree(self) -> None:
        if not self.screen_stack:
            return
        project_tree = self.screen_stack[0].query("#project-pane")
        if project_tree:
            tree = project_tree.first()
            if isinstance(tree, DirectoryTree):
                await tree.reload()

    def action_focus_terminal(self) -> None:
        """Focus the integrated terminal."""
        self.query_one("#terminal-section", PTYTerminal).focus()

    def action_focus_editor(self) -> None:
        """Focus the text editor."""
        editor = self._active_editor()
        if editor is not None:
            editor.focus()

    def action_go_to_line(self) -> None:
        """Prompt for a line number and move the editor cursor there."""
        self.push_screen(GoToLineScreen(), self._go_to_line)

    def _go_to_line(self, value: str | None) -> None:
        if value is None:
            return

        try:
            line_number = int(value)
        except ValueError:
            self.notify("Enter a valid line number.", severity="warning")
            return

        editor = self._active_editor()
        if editor is None:
            return
        line_count = len(editor.text.split("\n"))
        if not 1 <= line_number <= line_count:
            self.notify(
                f"Line number must be between 1 and {line_count}.",
                severity="warning",
            )
            return

        editor.focus()
        editor.move_cursor((line_number - 1, 0), center=True)

    def action_find_text(self) -> None:
        """Prompt for text and select its next occurrence in the editor."""
        self.push_screen(FindScreen(self._find_query), self._find_text)

    def _find_text(self, result: tuple[str, bool] | None) -> None:
        if result is None:
            return

        query, backwards = result
        if not query:
            return
        self._find_query = query
        self._select_match(query, backwards)

    def _select_match(self, query: str, backwards: bool = False) -> bool:
        editor = self._active_editor()
        if editor is None:
            return False
        text = editor.text
        cursor_row, cursor_column = editor.cursor_location
        cursor_offset = sum(
            len(line) + 1 for line in text.split("\n")[:cursor_row]
        ) + cursor_column

        if backwards:
            match_start = text.rfind(query, 0, cursor_offset)
        else:
            match_start = text.find(query, cursor_offset)
        if match_start == -1:
            match_start = text.rfind(query) if backwards else text.find(query)
        if match_start == -1:
            self.notify(f"No matches found for {query!r}.", severity="warning")
            return False

        match_end = match_start + len(query)
        before_match = text[:match_start]
        through_match = text[:match_end]
        start = (before_match.count("\n"), len(before_match.rsplit("\n", 1)[-1]))
        end = (through_match.count("\n"), len(through_match.rsplit("\n", 1)[-1]))
        editor.selection = (
            (end, start) if backwards else (start, end)
        )
        return True

    def action_replace_text(self) -> None:
        """Prompt for text to replace in the editor."""
        self.push_screen(ReplaceScreen(self._find_query), self._replace_text)

    def _replace_text(self, result: tuple[str, str, bool] | None) -> None:
        if result is None:
            return

        query, replacement, replace_all = result
        if not query:
            return

        self._find_query = query
        editor = self._active_editor()
        if editor is None:
            return
        if replace_all:
            count = editor.text.count(query)
            if not count:
                self.notify(f"No matches found for {query!r}.", severity="warning")
                return

            editor.replace(
                editor.text.replace(query, replacement),
                (0, 0),
                editor.document.end,
                maintain_selection_offset=False,
            )
            occurrence = "occurrence" if count == 1 else "occurrences"
            self.notify(f"Replaced {count} {occurrence}.")
            return

        if editor.selected_text != query and not self._select_match(query):
            return
        selection_start, selection_end = editor.selection
        start, end = sorted((selection_start, selection_end))
        editor.replace(
            replacement,
            start,
            end,
            maintain_selection_offset=False,
        )
        self.notify("Replaced one occurrence.")

    def action_save_file(self) -> None:
        """Save the current editor contents to the selected file."""
        self._save_current_file()

    def _save_current_file(self) -> bool:
        open_tab = self._active_tab()
        if open_tab is None:
            self.notify("Select a file before saving.", severity="warning")
            return False

        contents = open_tab.editor.text
        try:
            open_tab.path.write_text(contents, encoding="utf-8")
        except (OSError, UnicodeError) as error:
            self.log.error("Could not save %s: %s", open_tab.path, error)
            self.notify(f"Could not save {open_tab.path}: {error}", severity="error")
            return False

        open_tab.saved_contents = contents
        self._update_file_status()
        return True

    @work(exclusive=True, group="close-tab")
    async def action_close_tab(self) -> None:
        """Close the active tab, prompting before discarding unsaved changes."""
        open_tab = self._active_tab()
        if open_tab is None:
            return

        if self._has_unsaved_changes():
            choice = await self.push_screen_wait(
                UnsavedChangesScreen(open_tab.path.name)
            )
            if choice not in {"save", "discard"}:
                return
            if choice == "save" and not self._save_current_file():
                return

        tabs = self.query_one("#editor-tabs", TabbedContent)
        remaining_tabs = [
            tab for tab in self.open_tabs.values() if tab is not open_tab
        ]
        next_tab = None
        if remaining_tabs:
            active_index = next(
                (
                    index
                    for index, tab in enumerate(self.open_tabs.values())
                    if tab is open_tab
                ),
                0,
            )
            next_tab = remaining_tabs[min(active_index, len(remaining_tabs) - 1)]

        await tabs.remove_pane(open_tab.tab_id)
        del self.open_tabs[open_tab.path]

        if next_tab is None:
            self.current_file = None
            self._update_file_status()
            return

        tabs.active = next_tab.tab_id
        self.current_file = next_tab.path
        self._update_file_status(
            next_tab.editor.text != next_tab.saved_contents
        )
        next_tab.editor.focus()


def main() -> None:
    """Parse command-line arguments and start the application."""
    parser = argparse.ArgumentParser(description="Terminal Code Editor")
    parser.add_argument("path", nargs="?", default=None, help="Project directory path")
    args = parser.parse_args()

    if args.path is None:
        TerminalCodeEditorApp().run()
        return

    project_path = Path(args.path).expanduser()
    if not project_path.is_dir():
        parser.error(f"project path is not a directory: {project_path}")

    TerminalCodeEditorApp(project_path=project_path).run()


if __name__ == "__main__":
    main()
