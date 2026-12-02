# Terminal Code Editor

A lightweight terminal IDE built with Python and Textual. It combines a project
file tree, a syntax-highlighted editor, and an interactive shell in one
resizable terminal interface. It runs locally or inside an SSH terminal and
does not require a graphical desktop.

**Rose-Pine-Moon Theme with Layout option 2**
![Terminal Code Editor showing the project tree, code editor, and terminal](<Screenshot from 2026-12-01 13-01-40.png>)

**Tokyo-Night Theme with Default Layout option**
![Terminal Code Editor showing the project tree, code editor, and terminal](<Screenshot from 2026-11-30 23-20-10.png>)

**ANSI-Dark Theme with Layout option 4** (minimal, supports native terminal transparancy)
![Terminal Code Editor showing the project tree, code editor, and terminal](<Screenshot from 2026-12-01 13-14-06.png>)

## Features

- Browse a project directory and open files from the tree in tabs.
- Edit files with line numbers, syntax highlighting, and an unsaved-change
  indicator.
- Jump to a line with `F2`.
- Find text with `F3`, including previous/next matches, and replace one or
  all occurrences with `F4`.
- Save with `Ctrl+S`. Close the active tab with `Ctrl+W`; if it has unsaved
  changes, choose **Save**, **Discard**, or **Cancel**. `Escape` cancels.
- Resize the project, editor, and terminal panes by dragging their dividers.
- Automatically refresh the project tree every five seconds, or refresh it
  immediately with `F5` after files are created or removed outside the editor.
- Use an interactive shell in the terminal pane, with ANSI colors and
  scrollback. The shell starts in the project directory.
- Change the application theme from the command palette or set the startup
  theme in the user configuration file.
- Choose from four pane layouts using **Layout** in the command palette,
  including left- or right-side project panes and full-height variants.
- Configure editor word wrapping in the user configuration file; it is off by
  default.

## Requirements

- Python 3.11 or newer.
- A POSIX-compatible system such as Linux, macOS, or WSL. The integrated shell
  uses a pseudo-terminal.

## Install

From the project checkout:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Run

Pass the project directory to open:

```bash
python3 -m code_editor.app /path/to/project
```

If you omit the path, the application opens with an empty workspace and prompts
you to enter a project directory. Press Enter without entering a path to use the
current working directory:

```bash
python3 -m code_editor.app
```

For a Linux desktop application menu entry, set `Terminal=true` so the prompt
opens in a terminal:

```ini
[Desktop Entry]
Type=Application
Name=Terminal Code Editor
Exec=/absolute/path/to/checkout/.venv/bin/terminal-code-editor
Terminal=true
```

For SSH use, run it in an interactive session with a pseudo-terminal:

```bash
ssh -t user@server '/path/to/venv/bin/python -m code_editor.app /path/to/project'
```

## Syntax highlighting

The editor includes line numbers and syntax highlighting for:

| Language | File extensions |
| --- | --- |
| Bash / shell | `.bash`, `.sh`, `.zsh` |
| CSS | `.css` |
| Go | `.go` |
| HTML | `.html`, `.htm` |
| Java | `.java` |
| JavaScript | `.js`, `.jsx`, `.mjs`, `.ts`, `.tsx` |
| JSON | `.json` |
| Markdown | `.md`, `.markdown` |
| PHP | `.php` |
| Pug | `.pug` |
| Python | `.py`, `.pyi` |
| Rust | `.rs` |
| SCSS | `.scss` |
| SQL | `.sql` |
| TOML | `.toml` |
| XML | `.xml` |
| YAML | `.yaml`, `.yml` |

Most languages use Textual's Tree-sitter highlighting. PHP, Pug, and SCSS use
Pygments lexers.

## Themes

`Ctrl+P` opens Textual's command palette, where you can change the theme for
the current session. The startup default is Dracula. To choose another theme
for startup, edit:

```text
~/.config/code-editor/config.json
```

If `XDG_CONFIG_HOME` is set, the file is instead located at
`$XDG_CONFIG_HOME/code-editor/config.json`. For example:

```json
{
  "default_theme": "tokyo-night",
  "word_wrap": false,
  "layout": "default"
}
```

The theme name must match an application theme available in the command
palette. Set `"word_wrap": true` to enable editor word wrapping. The `layout`
value can be `default`, `full-height-project-left`,
`default-project-right`, or `full-height-project-right`; choosing a layout
from the command palette saves it to this file automatically. Choosing a theme
also updates `"default_theme"` automatically.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+B` | Toggle the project tree and expand the editor when hidden |
| `Ctrl+E` | Focus the editor |
| `F2` | Go to line |
| `F3` | Find previous or next occurrence |
| `F4` | Replace one or all occurrences |
| `Ctrl+P` | Open the command palette |
| `Ctrl+Q` | Quit |
| `Ctrl+S` | Save the current file |
| `Ctrl+T` | Focus the terminal |
| `Ctrl+W` | Close the active tab |
| `F6` | Select the current editor line |
| `F8` | Cycle focus forward through the panes |
| `Tab` / `Shift+Tab` | Indent / unindent in the editor |
| `F5` | Refresh the project tree |

## Linux Desktop Menu Entry Examples
```bash
bash -c 'cd "$HOME/scripts/terminal-code-editor" && exec .venv/bin/terminal-code-editor'
```

```bash
tilix --working-directory=/home/rjones/scripts/terminal-code-editor --command=/home/rjones/scripts/terminal-code-editor/.venv/bin/terminal-code-editor
```