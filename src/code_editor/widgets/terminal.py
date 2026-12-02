"""PTY-based terminal widget for an integrated interactive shell."""

from __future__ import annotations

import errno
import fcntl
import os
import pty
import signal
import struct
import subprocess
import threading
import termios
from pathlib import Path
from typing import TYPE_CHECKING

import pyte
from rich.color import Color
from rich.style import Style
from rich.text import Text
from textual import events
from textual.widgets import Static

if TYPE_CHECKING:
    from textual.app import App


ANSI_COLOR_INDEX = {
    "black": 0,
    "red": 1,
    "green": 2,
    "brown": 3,
    "blue": 4,
    "magenta": 5,
    "cyan": 6,
    "white": 7,
    "brightblack": 8,
    "brightred": 9,
    "brightgreen": 10,
    "brightbrown": 11,
    "brightyellow": 11,
    "brightblue": 12,
    "brightmagenta": 13,
    "bfightmagenta": 13,
    "brightcyan": 14,
    "brightwhite": 15,
}


class PTYTerminal(Static):
    """Render a shell running in a pseudo-terminal and forward keyboard input."""

    can_focus = True

    def __init__(
        self,
        app: App[object] | None = None,
        *,
        cwd: Path | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._app = app
        self._cwd = cwd
        self._master_fd: int | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._screen: pyte.HistoryScreen | None = None
        self._stream: pyte.Stream | None = None
        self._reader_thread: threading.Thread | None = None

    def on_mount(self) -> None:
        """Start the user's shell and its PTY output reader."""
        self.start()

    def start(self, cwd: Path | None = None) -> None:
        """Start the shell once a project directory is available."""
        if cwd is not None:
            self._cwd = cwd
        if self._cwd is None or self._master_fd is not None:
            return

        columns, rows = self._terminal_dimensions()
        self._screen = pyte.HistoryScreen(columns, rows, history=1000, ratio=0.2)
        self._stream = pyte.Stream(self._screen)

        master_fd, slave_fd = pty.openpty()
        shell_path = os.environ.get("SHELL") or "/bin/bash"
        environment = os.environ.copy()
        environment.setdefault("TERM", "xterm-256color")
        environment.setdefault("COLORTERM", "truecolor")

        try:
            self._process = subprocess.Popen(
                [shell_path, "-i"],
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=self._cwd,
                env=environment,
                start_new_session=True,
                close_fds=True,
            )
        except OSError as error:
            os.close(master_fd)
            os.close(slave_fd)
            self.log.error("Could not start shell %s: %s", shell_path, error)
            self.app.notify(f"Could not start shell {shell_path}: {error}", severity="error")
            return

        os.close(slave_fd)
        self._master_fd = master_fd
        self._set_terminal_size(columns, rows)
        self._reader_thread = threading.Thread(target=self._read_output, daemon=True)
        self._reader_thread.start()

    def on_resize(self, _event: events.Resize) -> None:
        """Keep the PTY and terminal emulator in sync with the widget size."""
        if not _event.size.width or not _event.size.height:
            return
        columns, rows = self._terminal_dimensions()
        if self._screen is not None:
            self._screen.resize(lines=rows, columns=columns)
            self._render_screen()
        self._set_terminal_size(columns, rows)

    def on_unmount(self) -> None:
        """Stop the shell process group and close the PTY."""
        if self._process is not None and self._process.poll() is None:
            try:
                os.killpg(self._process.pid, signal.SIGTERM)
                self._process.wait(timeout=1)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(self._process.pid, signal.SIGKILL)
                self._process.wait()

        if self._master_fd is not None:
            os.close(self._master_fd)
            self._master_fd = None

    def on_key(self, event: events.Key) -> None:
        """Forward terminal keys while leaving application shortcuts available."""
        key = event.key.lower()
        shortcuts = {"ctrl+b", "ctrl+e", "ctrl+q", "ctrl+s", "ctrl+t"}
        if key in shortcuts:
            return

        control_keys = {
            "ctrl+c": "\x03",
            "ctrl+d": "\x04",
            "ctrl+l": "\x0c",
            "ctrl+z": "\x1a",
        }
        special_keys = {
            "enter": "\r",
            "return": "\r",
            "backspace": "\x7f",
            "tab": "\t",
            "escape": "\x1b",
            "up": "\x1b[A",
            "down": "\x1b[B",
            "right": "\x1b[C",
            "left": "\x1b[D",
            "home": "\x1b[H",
            "end": "\x1b[F",
            "delete": "\x1b[3~",
            "pageup": "\x1b[5~",
            "pagedown": "\x1b[6~",
        }

        data = control_keys.get(key) or special_keys.get(key) or event.character
        if data:
            self.write(data)
            event.stop()

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        """Scroll back through terminal output."""
        if self._screen is not None:
            self._screen.prev_page()
            self._render_screen()
        event.stop()

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        """Scroll forward toward the live terminal output."""
        if self._screen is not None:
            self._screen.next_page()
            self._render_screen()
        event.stop()

    def write(self, data: str) -> None:
        """Send keyboard input to the shell."""
        if self._master_fd is None:
            return
        try:
            os.write(self._master_fd, data.encode("utf-8"))
        except OSError as error:
            self.log.error("Could not write to terminal: %s", error)
            self.app.notify(f"Could not write to terminal: {error}", severity="error")

    def _read_output(self) -> None:
        """Read PTY output off the UI thread and schedule screen updates."""
        while self._master_fd is not None:
            try:
                output = os.read(self._master_fd, 4096)
            except OSError as error:
                if error.errno in (errno.EIO, errno.EBADF):
                    return
                self.app.call_from_thread(
                    self.app.notify,
                    f"Could not read terminal output: {error}",
                    severity="error",
                )
                return

            if not output:
                return
            try:
                self.app.call_from_thread(
                    self._feed_output, output.decode("utf-8", errors="replace")
                )
            except RuntimeError:
                return

    def _feed_output(self, output: str) -> None:
        if self._stream is not None:
            self._stream.feed(output)
            self._render_screen()

    def _render_screen(self) -> None:
        if self._screen is None:
            return

        rendered = Text()
        style_cache: dict[tuple[str | bool, ...], Style] = {}
        cursor = self._screen.cursor
        cursor_visible = not cursor.hidden

        for row_index in range(self._screen.lines):
            if row_index:
                rendered.append("\n")

            row = self._screen.buffer[row_index]
            run: list[str] = []
            run_style: Style | None = None
            for column in range(self._screen.columns):
                cell = row[column]
                if not cell.data:
                    continue

                at_cursor = (
                    cursor_visible
                    and row_index == cursor.y
                    and column == cursor.x
                )
                style_key = (
                    cell.fg,
                    cell.bg,
                    cell.bold,
                    cell.italics,
                    cell.underscore,
                    cell.strikethrough,
                    cell.reverse,
                    cell.blink,
                    at_cursor,
                )
                style = style_cache.get(style_key)
                if style is None:
                    style = Style(
                        color=self._rich_color(cell.fg),
                        bgcolor=self._rich_color(cell.bg),
                        bold=cell.bold,
                        italic=cell.italics,
                        underline=cell.underscore,
                        strike=cell.strikethrough,
                        blink=cell.blink,
                        reverse=cell.reverse ^ at_cursor,
                    )
                    style_cache[style_key] = style

                if run and style != run_style:
                    rendered.append("".join(run), style=run_style)
                    run.clear()
                run.append(cell.data)
                run_style = style

            if run:
                rendered.append("".join(run), style=run_style)

        self.update(rendered)

    @staticmethod
    def _rich_color(color: str) -> Color | None:
        if color == "default":
            return None

        if color in ANSI_COLOR_INDEX:
            return Color.from_ansi(ANSI_COLOR_INDEX[color])

        return Color.parse(f"#{color.lstrip('#')}")

    def _terminal_dimensions(self) -> tuple[int, int]:
        return max(1, self.content_size.width), max(1, self.content_size.height)

    def _set_terminal_size(self, columns: int, rows: int) -> None:
        if self._master_fd is not None:
            size = struct.pack("HHHH", rows, columns, 0, 0)
            fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, size)
