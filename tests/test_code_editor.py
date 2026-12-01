import unittest
from pathlib import Path

from code_editor.widgets.code_editor import CodeEditor


class CodeEditorTests(unittest.TestCase):
    def test_php_uses_pygments_highlighting(self) -> None:
        editor = CodeEditor()
        editor.load_file(
            Path("sample.php"),
            '<?php\nfunction greet($name) {\n    echo "Hello";\n}\n',
        )

        styles = {
            style
            for highlights in editor._highlights.values()
            for _, _, style in highlights
        }
        self.assertIsNotNone(editor._pygments_lexer)
        self.assertIsNone(editor.language)
        self.assertIn("function", styles)
        self.assertIn("keyword", styles)

    def test_shift_tab_unindents_selected_lines(self) -> None:
        editor = CodeEditor(text="    first\n    second\n")
        editor.selection = ((0, 0), (1, 3))

        editor.action_unindent()

        self.assertEqual(editor.text, "first\nsecond\n")

    def test_scss_uses_scss_lexer(self) -> None:
        editor = CodeEditor()
        editor.load_file(
            Path("sample.scss"),
            "$brand: #bb9af7;\n.button {\n  color: $brand;\n}\n",
        )

        styles = {
            style
            for highlights in editor._highlights.values()
            for _, _, style in highlights
        }
        self.assertIsNone(editor.language)
        self.assertIn("class", styles)
        self.assertIn("tag", styles)
        self.assertIn("variable.builtin", styles)

    def test_pug_highlights_and_uses_utf8_offsets(self) -> None:
        editor = CodeEditor()
        editor.load_file(Path("sample.pug"), 'p= "café"\n')

        self.assertIn((0, 1, "tag"), editor._highlights[0])
        self.assertIn((3, 10, "string"), editor._highlights[0])

    def test_pug_highlights_refresh_after_edit(self) -> None:
        editor = CodeEditor()
        editor.load_file(Path("sample.pug"), "p first\n")

        editor.text = "p first\nh1 second\n"

        self.assertIn((0, 2, "tag"), editor._highlights[1])


if __name__ == "__main__":
    unittest.main()
