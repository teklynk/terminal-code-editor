import unittest

from rich.color import Color

from code_editor.widgets.terminal import PTYTerminal


class TerminalColorTests(unittest.TestCase):
    def test_pyte_bright_brown_maps_to_bright_yellow(self) -> None:
        self.assertEqual(
            PTYTerminal._rich_color("brightbrown"),
            Color.from_ansi(11),
        )

    def test_pyte_bright_magenta_background_alias_maps_to_ansi_13(self) -> None:
        self.assertEqual(
            PTYTerminal._rich_color("bfightmagenta"),
            Color.from_ansi(13),
        )


if __name__ == "__main__":
    unittest.main()
