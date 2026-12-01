"""Code editor widget with Pug-specific syntax highlighting."""

from __future__ import annotations

from pathlib import Path

from pygments import lex
from pygments.lexer import Lexer
from pygments.lexers import get_lexer_by_name
from pygments.token import Comment, Keyword, Literal, Name, Number, Operator, Punctuation
from textual.widgets import TextArea


LANGUAGE_BY_EXTENSION = {
    ".bash": "bash",
    ".css": "css",
    ".go": "go",
    ".html": "html",
    ".htm": "html",
    ".java": "java",
    ".js": "javascript",
    ".jsx": "javascript",
    ".json": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".mjs": "javascript",
    ".py": "python",
    ".pyi": "python",
    ".rs": "rust",
    ".scss": "css",
    ".sh": "bash",
    ".sql": "sql",
    ".toml": "toml",
    ".ts": "javascript",
    ".tsx": "javascript",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".zsh": "bash",
}

PYGMENTS_LEXER_BY_EXTENSION: dict[str, Lexer] = {
    ".pug": get_lexer_by_name("pug"),
    ".scss": get_lexer_by_name("scss"),
}


class CodeEditor(TextArea):
    """Textual editor with Pygments highlighting for Pug and SCSS files."""

    def __init__(self, **kwargs: object) -> None:
        self._pygments_lexer: Lexer | None = None
        super().__init__(**kwargs)

    def load_file(self, path: Path, contents: str) -> None:
        extension = path.suffix.lower()
        self._pygments_lexer = PYGMENTS_LEXER_BY_EXTENSION.get(extension)
        self.language = (
            None
            if self._pygments_lexer is not None
            else LANGUAGE_BY_EXTENSION.get(extension)
        )
        self.text = contents
        self._build_highlight_map()

    def _build_highlight_map(self) -> None:
        if self._pygments_lexer is None:
            super()._build_highlight_map()
            return

        self._line_cache.clear()
        self._highlights.clear()
        line_index = 0
        column = 0

        for token, value in lex(self.document.text, self._pygments_lexer):
            style = self._pygments_style(token)
            for fragment in value.splitlines(keepends=True):
                line = fragment.rstrip("\r\n")
                if style and line:
                    self._highlights[line_index].append(
                        (column, column + len(line.encode("utf-8")), style)
                    )

                if "\n" in fragment:
                    line_index += fragment.count("\n")
                    column = len(fragment.rsplit("\n", 1)[-1].encode("utf-8"))
                else:
                    column += len(fragment.encode("utf-8"))

    @staticmethod
    def _pygments_style(token: object) -> str | None:
        if token in Comment:
            return "comment"
        if token in Keyword:
            return "keyword"
        if token in Name.Tag:
            return "tag"
        if token in Name.Class:
            return "class"
        if token in Name.Function:
            return "function"
        if token in Name.Decorator:
            return "type"
        if token in Name.Attribute:
            return "type"
        if token in Name:
            return "variable.builtin"
        if token in Literal.String:
            return "string"
        if token in Number:
            return "number"
        if token in Operator or token in Punctuation:
            return "operator"
        return None
