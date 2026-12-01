"""Terminal Code Editor - Main package."""

from typing import TYPE_CHECKING

__version__ = "0.1.0"

if TYPE_CHECKING:
    from .app import TerminalCodeEditorApp

__all__ = ["TerminalCodeEditorApp"]


def __getattr__(name: str):
    if name == "TerminalCodeEditorApp":
        from .app import TerminalCodeEditorApp

        return TerminalCodeEditorApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
