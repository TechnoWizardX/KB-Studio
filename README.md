# KB-Studio

**A desktop IDE for OSTIS knowledge bases.** Browse a project, edit SC-code as
text or as an SCg graph, and ask an AI assistant about the knowledge base — all
in one window.

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/PySide6-6.7%2B-41cd52" alt="PySide6 6.7+">
  <img src="https://img.shields.io/badge/release-1.6-blue" alt="Release 1.6">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license">
</p>

<p align="center">
  <img src="preview.png" width="900" alt="KB-Studio showing an SCg graph and the AI assistant">
</p>

<p align="center">
  KB-Studio with an SCg graph, the project tree and the AI assistant panel.
</p>

## What's new in 1.6

**1.6 is the navigation, workspace and diagnostics release.** Version 1.5
introduced the SCg graph editor; 1.6 makes a knowledge base quicker to move
around in and easier to fix:

- A unified quick-search field in the top bar for project files, text inside
  files, SCg nodes (including node classes), identifiers in the active
  document and application commands, with `%`, `#`, `@` and `>` prefixes.
- Find and replace inside SCs and SCg documents (`Ctrl+F` / `Ctrl+H`), with
  case-sensitive, whole-word and regular-expression modes.
- One tab bar for both editors, an empty-editor card when nothing is open, and
  a tab context menu (Close, Close other, Close all tabs, Copy Path, Add file
  to conversation).
- A window status bar with the active document, cursor position, save state,
  the real syntax problem count (click it to open the Problems panel) and
  graph zoom.
- Clearer SCs diagnostics: errors underline the whole offending token, use
  readable terminal names and show the source line with a caret. The Problems
  panel is now a navigable list with click-to-jump, and brackets keep their
  syntax colours even while the document has an error.
- The former toolbar merged into the menu bar, five new themes (Nord, Solarized
  Light, Lavender Graphite, Moccha, Mint Espresso) on a shared stylesheet,
  inline file and folder creation in the project tree, and auto-save for the
  graph editor.
- Working Edit and Help menus: standard undo, redo, cut, copy, paste and select
  all actions follow the focused editor, and Help opens an About dialog.
- A reworked AI chat panel: auto-growing input, role-tagged message bubbles,
  clear history, external links and streaming that follows the output until
  you scroll up.
- A stricter SCs parser: a sentence now needs a connector or an alias
  declaration, so bare `concept;;` and standalone `(a -> b);;` are reported as
  syntax errors.

The release also shares one auto-save rule between the text and graph editors,
fixes files opened from the project tree landing in the wrong editor, makes the
packaged Linux build start correctly on Python 3.10, and cleans up icons,
tooltips and UI copy across the window.

## Features

### Workspace

- Project tree with file and directory creation, rename and delete; new files
  and folders are named inline under the selected folder.
- A single tab bar for SCs and SCg documents, an empty-editor card with New
  graph / New file / Open folder when no tab is open, and a tab context menu
  (Close, Close other, Close all tabs, Copy Path, Add file to conversation).
- Quick search over project files, text inside project files, SCg nodes and
  node classes, symbols of the active document and application commands
  (`Ctrl+P`, `Ctrl+Shift+F`, `Ctrl+Shift+P`).
- A status bar with the active document path, editor kind, cursor position,
  save state, the number of syntax problems (click to open the Problems
  panel) and graph zoom, plus short notifications for created, deleted and
  saved files.
- Collapsible left, right and bottom panels, a menu bar holding all
  application actions, and seven themes that switch live without restarting.
- Settings for the theme, auto-save and AI chat behaviour.
- Path-traversal protection for every project file operation.

### SCs text editor

- Syntax highlighting and live error reporting based on the OSTIS SCs grammar
  (Lark). Errors underline the whole offending token, use readable terminal
  names, list the expected options and include the source line with a caret;
  syntax colours remain visible while the document is broken.
- A navigable Problems panel: every diagnostic shows its line and column,
  includes the source context in a tooltip, and moves the cursor to the error
  when clicked. The Problems button and status bar show the current count.
- Sentence validation follows the OSTIS grammar: a sentence must contain a
  connector or an alias declaration, so a bare `concept;;` is marked as an
  error.
- Line numbers, bracket auto-completion, zoom (`Ctrl++` / `Ctrl+-`) and
  optional auto-save.
- Find and replace with match counters, next/previous navigation with
  wrap-around, replace-all and inline regular-expression errors.
- Tabs keep unsaved changes and restore the last opened files on startup.

### SCg graph editor

- Typed constant, variable and meta nodes (general, role, relation, class,
  structure, tuple, …) and typed directed/undirected connectors, including
  membership arrows, meta connectors and dot balances.
- Buses and contours; connectors attach to node borders, other connectors and
  contour boundaries.
- Canvas notes for comments that never enter the saved GWF model.
- Copy, cut and paste of graph fragments through the system clipboard,
  including fragments copied from other GWF documents.
- Undo/redo for every edit, in-place rename, connector waypoints, node content
  attachments, node search, zoom, fit-to-graph and PNG export.
- Full GWF 1.6/2.0 round-trip: unedited metadata, element order, route points
  and unsupported elements are preserved.
- Auto-save reuses the text editor's setting: a modified graph is written
  after a short idle delay, while loaded and untitled graphs are never
  rewritten behind your back.
- Builder-safe export: types the ostis-ai `sc-builder` cannot resolve are
  rewritten on save, and `rrel_*` elements are stored as role relations
  (`node/const/attribute`) instead of non-role relations.

### AI assistant

- OpenAI-compatible providers and models, configured in the app.
- Auto-growing input, role-tagged message bubbles, an empty state and a clear
  history button; links open in the system browser and streaming follows the
  output until you scroll up.
- API keys are encrypted at rest; model settings are stored per model.
- Files explicitly attached by the user are sent as request context.
- Configurable startup history and context size; requests can be cancelled
  and the app waits for the worker before closing.

## Getting started

KB-Studio needs **Python 3.10+** and a desktop session with Qt 6. The current
release is **1.6**; the version is reported by the window title and
`src/__init__.py:__version__`.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

On Windows use `.venv\Scripts\activate` instead.

Prebuilt Linux binaries are available on the
[releases page](https://github.com/TechnoWizardX/KB-Studio/releases).

## Keyboard shortcuts

### Application

| Shortcut | Action |
| --- | --- |
| `Ctrl+P` | Quick search: project files |
| `Ctrl+Shift+F` | Quick search: text inside project files |
| `Ctrl+Shift+P` | Quick search: application commands |
| `Ctrl+F` | Find in the active document |
| `Ctrl+H` | Replace in the active document |
| `F3` / `Shift+F3` | Next / previous match |
| `Ctrl+S` | Save the active document |
| `Ctrl+W` | Close the active tab |

### Graph editor

| Shortcut | Action |
| --- | --- |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Copy, cut, paste the selection |
| `Ctrl+Shift+V` | Paste in place (keep source coordinates) |
| `Del` | Delete the selected nodes, connectors, buses, contours and notes |
| `F2` | Rename a node or edit a note |
| `Ctrl+E` | Add or edit node content |
| `Ctrl+Shift+A` | Select all incoming/outgoing nodes |
| `Ctrl+Shift+C` | Copy the incoming/outgoing fragment |
| `Ctrl+G` | Wrap the selection in a contour |
| `Ctrl+R` | Reverse a pair connector |
| `Ctrl+N` | Add a general node |
| `Ctrl+Shift+N` | Add an nrel node |
| `Ctrl+Alt+N` | Add an rrel (role) node |
| `Ctrl+Alt+V` | Add a variable node |
| `Ctrl+Shift+M` | Add a note at the pointer |
| `Ctrl+S` | Save the graph |
| `Ctrl+Z` / `Ctrl+Shift+Z` / `Ctrl+Y` | Undo / redo |

Creation shortcuts place objects at the last pointer position and fall back to
the viewport centre before the pointer enters the canvas. Middle-mouse drag or
`Space` + left drag pans the canvas.

## Building a standalone executable

PyInstaller produces a single-file executable for the current operating system
and architecture; it does not cross-compile. Build on the oldest OS version you
intend to support, because the executable inherits the build machine's C
library and other system dependencies.

### Linux

The repository includes `Dockerfile.build` and `scripts/build-linux.sh`, which
build on Ubuntu 22.04 (glibc 2.35). The result runs on Ubuntu 22.04+, Debian
12+, Ubuntu 24.04, Fedora, Arch and other distributions with glibc 2.35 or
newer.

```bash
scripts/build-linux.sh
./dist/KB-Studio
```

If your user is not in the `docker` group, run the script with `sudo`. The
script builds into a temporary directory, replaces `dist/KB-Studio` only
after a successful build, prints the SHA-256 and audits the bundled glibc
version. Use `--no-cache`, `--output DIR`, `--glibc-max VERSION` or
`--network MODE` as needed. The build container uses host networking by default
(`--network host`) because Docker's bridge network has no outbound connection
on some systems, which makes `apt-get update` time out; pass
`--network default` to keep the build isolated.
The image installs Python 3.10, the Qt runtime libraries (so PyInstaller can
collect the Qt plugins), `binutils` and PyInstaller, then runs
`pyinstaller --noconfirm --clean KB-Studio.spec` and the glibc check.

For a native build (the executable then requires the host's glibc):

```bash
python -m pip install -r requirements.txt pyinstaller
python build_assets.py          # only after changing files in src/resources/icons
pyinstaller --noconfirm KB-Studio.spec
./dist/KB-Studio
```

### Windows and macOS

Build on the oldest Windows or macOS version you intend to support, using the
same `pyinstaller --noconfirm KB-Studio.spec` command. PyInstaller must run on
the target OS; sign and notarize macOS builds before distributing them.

## Testing

```bash
python -m unittest discover tests
```

The suite covers the graph editor, the SCs parser and editor, structured
diagnostics and the Problems panel, the AI worker, history, security and syntax
highlighting. The GUI tests need a Qt platform
plugin; on a headless Linux machine run them under a virtual display, for
example `xvfb-run -a python -m unittest discover tests`.

## Project layout

```
main.py                     application entry point
Dockerfile.build            reproducible Ubuntu 22.04 build
scripts/build-linux.sh      Docker build wrapper
scripts/check-glibc.py      bundled glibc audit
src/
  __init__.py               __version__
  core/                     signals and the AI worker
  gui/
    code_editor/            SCs text editor
    graph_editor/           SCg canvas, items, commands, GWF codec, theme
    left_sidebar/           project tree with inline creation and rename
    right_sidebar/          AI chat
    search/                 quick search, find/replace, result providers
    widgets/                shared ElidedLabel and IconButton
    main_window.py          window, sidebars, status bar wiring
    editor_workspace.py     shared tab bar for both editors
    menu_bar.py             menus, quick-search field, panel toggles
    status_bar.py, empty_editor_state.py, settings.py
  lark_syntax/              SCs grammar and parser
  resources/                themes, icons, prompts
  utils/                    config, theme, security, file helpers
  utils/search/             Qt-free file, fuzzy and text search
tests/                      unittest suite
```

## Linux compatibility

The released Linux executable is built on Ubuntu 22.04 and requires **glibc
2.35 or newer**, together with the usual desktop libraries (`libGL`,
`libEGL`, `libxkbcommon`, fontconfig, ...). It does not start on Ubuntu 20.04
or Debian 11 (glibc 2.31).

fontconfig is deliberately taken from the system: the copy from the build
distribution is older than the configuration files shipped by newer
distributions, so bundling it produces parser warnings at startup.

Auditing only the top-level executable is misleading: it is the PyInstaller
bootloader and references just `GLIBC_2.14`. The real requirement comes from
the bundled native libraries, mainly `libpython3.10.so.1.0` and
`libgcc_s.so.1`. Inspect every ELF file in the bundle with:

```bash
python scripts/check-glibc.py dist/KB-Studio
```

The script reports the highest glibc version and the libraries that need it,
and `--max 2.35` turns it into a CI check. It requires `readelf` (binutils)
and PyInstaller.

The definitive test is to run the executable on each target distribution. For
a headless smoke test:

```bash
QT_QPA_PLATFORM=offscreen ./dist/KB-Studio
```

Build and test separately for each operating system and architecture.

## License

[MIT](LICENSE) © 2026 technowizardx

Toolbar icons use the [Lucide](https://lucide.dev) icon set (ISC license, see
`src/resources/icons/`).
