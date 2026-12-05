# Changelog

## [Unreleased]

### Added

- Added a navigable Problems list. Each diagnostic shows its location,
  includes the source context in a tooltip, and moves the cursor to the
  reported position when clicked or activated.
- The status bar now shows the real number of problems and opens the
  Problems panel when its indicator is clicked.
- The Problems button displays the current problem count.

### Changed

- Improved SCs syntax-error reporting. Errors now underline the whole
  offending token (or the last token for an unexpected end of input), use
  readable terminal names instead of grammar token names, and include the
  source line with a caret in the message.
- Syntax error markers are drawn as editor extra selections, so they no
  longer replace syntax highlighting and disappear as soon as the text is
  edited.
- The Problems panel uses a monospaced font, keeping the caret in the error
  context aligned with the code above it.

### Fixed

- Brackets and SCs delimiters keep their syntax colours while a document has
  a syntax error.
- A missing sentence end is reported as `Unexpected end of input` instead of
  `unexpected token ''`.

## [1.6] - 2026-12-04

### Added

- Added a shared status bar at the bottom of the main window. It shows the
  active document path, editor kind, cursor position, save state, syntax
  problems and graph zoom, and surfaces short-lived notifications such as
  created, deleted or saved files.
- Added a new theme selection interface in Settings with a three-column card
  grid and live previews of the main palette colors.
- Added the following application themes:
  - Nord;
  - Solarized Light;
  - Лаванда-графит (Lavender Graphite);
  - Moccha;
  - Мята-эспрессо (Mint Espresso).
- Added theme palette lookup for rendering theme previews without applying
  the selected theme.
- Added a unified quick-search field in the top bar. It searches project file
  names, text inside project files, SCg graph nodes, current-file symbols and
  application commands, with prefix-based modes (`%` for text or nodes,
  `#` for node classes, `@` for symbols, `>` for commands) and a suggestions
  popup when the field is empty.
- Added an in-editor find and replace bar for SCs and SCg documents with
  case-sensitive, whole-word and regular-expression options, match counters,
  next/previous navigation with wrap-around, replace and replace-all, and
  inline regular-expression errors.
- Added a single tab bar shared by the SCs and SCg editors: a `.gwf` opens in
  the graph editor and any other file in the text editor, the same file never
  opens twice, open tabs and the active document are restored on startup, and
  the Problems panel hides while a graph tab is active.
- Added an empty-editor card shown while no tab is open, with New graph, New
  file and Open folder actions that reuse the existing flows.
- Added a context menu for editor tabs: Close, Close other, Close all tabs,
  Copy Path and Add file to conversation, with the path-based actions disabled
  for untitled documents.
- Added inline file and folder creation in the project tree: a name field is
  overlaid under the selected folder instead of a toolbar field at the top of
  the panel, and the tree header is hidden.
- Added standard Edit menu actions (undo, redo, cut, copy, paste and select
  all) that follow the focused editor or input, and a Help → About entry.
- Added "Add file to conversation" to the project tree context menu (files
  only, hidden for folders).
- Added auto-save to the SCg graph editor: it reuses the text editor's
  auto-save setting, writes a modified graph after the debounce delay, and
  never rewrites a graph that was just loaded or has no path yet.
- Added a reworked AI chat panel: a header with clear history, an empty state,
  role-tagged message bubbles with adaptive width, an input that grows from 56
  to 160 px, links that open in the system browser, streaming that follows the
  output until the user scrolls up, and send/delete/clear actions disabled when
  they cannot run.
- Added a visible active state for graph tools and a model placeholder instead
  of a blank model selector.

### Changed

- Merged the former toolbar into the top menu bar, so application menus,
  editor-mode controls, settings and the new quick-search field share a single
  compact row.
- Consolidated all application themes onto the shared `base.qss` stylesheet;
  `dark.qss` and `light.qss` are no longer separate style sources.
- Theme JSON palettes now control shared widget styles and new themes can be
  added without duplicating the full stylesheet.
- Chevron and size-grip icons are selected automatically from shared
  `dark`/`light` icon variants instead of duplicating icons per theme.
- Updated the settings appearance section to show all available themes more
  clearly and keep the active theme visually highlighted.
- Long project paths in the directory sidebar are now shortened with an
  ellipsis; the full path remains available in the tooltip.
- Consolidated repeated icon-button setup into a shared `IconButton` widget
  used by the toolbar, sidebars, chat and settings.
- The SCg editor no longer fits a graph into view when its tab becomes active;
  fitting remains an explicit action.
- Grouped the graph editor toolbar into file, type, edit, search/history, zoom,
  arrange and drawing blocks with separators, and moved Save and Export next to
  New.
- Rasterised icons at every size the interface uses, drew the window size grip
  from a theme asset, added state-aware tooltips and accessible names to the
  sidebar toggles, and fixed the grammar and casing of visible messages, form
  labels and placeholders.
- Replaced the CSS border combo arrow with theme chevron icons, widened the
  splitter handles to 6 px with hover and pressed states, and rounded tab
  corners.
- The Problems panel toggle now collapses and restores the panel at its
  previous height, and the saved visibility is applied on startup.
- The application version is now defined once in `src/__init__.py`
  (`__version__ = "1.6.0"`), reported through
  `QApplication.applicationVersion()` and the window title, and stamped into
  Windows builds by `KB-Studio.spec`.

### Fixed

- Fixed inline file and folder creation losing the typed name when the name was
  invalid or already taken: the warning is shown while the inline row stays
  open with the name selected, so it can be corrected instead of retyped.
- Fixed opening files from the project tree when the wrong editor was active:
  a `.gwf` selected from a text tab switched the page without loading the
  graph, and a `.scs` selected from a graph tab did nothing. Explicit file
  opens now switch to the matching editor first, without the duplicate signal
  subscriptions that caused the ordering bug.
- Fixed path resolution for graph tabs in the tab context menu: Copy Path and
  Add file to conversation only read the text editor's path, so graph tabs
  copied nothing and attached the project folder.
- Fixed the model selector rendering a blank row because the default config
  contains an empty model record; empty models are filtered, "Add a model…" is
  an explicit entry, and adding a model now activates it and recreates the
  worker.
- Fixed the settings dialog drawing checkbox, radio and spin-box marks from
  data URIs Qt did not render; they now use theme SVG assets, and the option
  counters are spin boxes that save immediately.
- Fixed blurry icons on 30 px buttons, an invisible 5 px splitter drag area on
  a 1 px handle, and panel collapsing during splitter drags.
- Fixed the SCs parser accepting a bare element as a sentence: `concept;;`,
  `...;;`, `{ a; b };;`, `[text];;`, `@alias;;` and a standalone compound such
  as `(a -> b);;` are now rejected, because every SCs sentence needs a
  connector or an alias declaration. The editor marks these lines as syntax
  errors instead of silently accepting them.

### Build and resources

- `scripts/build-linux.sh` now uses host networking for the Docker build by
  default, because some Docker bridge setups cannot reach the Ubuntu mirrors;
  pass `--network default` to keep the build isolated.
- Updated theme resources to support the shared stylesheet and the new
  palettes in packaged builds.
- Expanded theme-manager tests to cover every discovered theme and the shared
  icon-variant resolution.
- `KB-Studio.spec` reads `src.__version__` and embeds it as a version resource
  in Windows executables.
- Fixed the packaged Linux build crashing at startup on Python 3.10 with
  `NameError: name 'TabContextMenu' is not defined`; modules that use forward
  references in annotations now enable postponed evaluation, and the build was
  verified with Python 3.10.

## [1.5] - 2026-11-01

### Added

- Added canvas notes in the SCg editor: comment "sticky note" blocks created
  from the canvas menu ("Note here…" opens a multiline text prompt), edited
  and deleted through their own context menu. Notes are selectable and
  movable canvas-only objects (`GraphNote`) — they never enter the GWF model
  (not serialized on save, not copied with fragments) and do not mark the
  document dirty on their own; creating, editing and removing them is
  undoable through dedicated commands.
- Added paste actions for the SCg editor contact points: "Paste here"
  (context menu paste at the click point), "Paste in place" (the fragment
  keeps its source coordinates — useful between documents), and Ctrl+V
  pastes into the viewport centre.
- Added the structured SCg editor context menu with divider-separated
  groups: the canvas menu offers a creation block (Add new node — a standard
  permanent node, Add nrel node and Add rrel node — relation nodes with
  matching `nrel_`/`rrel_` identifiers, Add var node, Note here…) plus
  Paste here, Paste in place and Save (enabled while there are unsaved
  changes); the connector menu offers Change connector type and Delete
  connector; the node menu offers Rename, Change node type, Add/Edit
  content, Select all incoming/outgoing nodes and Delete node, then
  Copy/Cut/Paste (plus Paste in place) and "Copy all incoming/outgoing
  nodes" — a whole linked-fragment copy (the node, its neighbours across
  connectors, nested connectors and buses) placed into the clipboard
  through `fragment_closure.py`, in the selection menu the closure anchor
  is a node picked from the active selection and the closure gets
  highlighted before copying; the selection menu also adds Delete and
  Wrap in contour — a contour built around the selection bounds.
  "Select all incoming/outgoing nodes" takes the buses of the node and its
  neighbours into the selection too, and Delete (the keyboard one included)
  removes selected canvas notes along with the graph objects.
- Made the SCg node identifier a caption rather than a handle: node
  hit-testing (`shape()`) covers the glyph only, so clicking, dragging or
  rubber-band selecting over the label no longer selects the node. The label
  still stays inside the item geometry (`boundingRect`), so painting and PNG
  export keep long identifiers unclipped.
- Added keyboard shortcuts for the SCg editor and showed them next to the
  matching context-menu items: Ctrl+C/Ctrl+X/Ctrl+V copy, cut and paste,
  Ctrl+Shift+V paste in place, Del delete, F2 rename a node or edit a note,
  Ctrl+E add/edit node content, Ctrl+Shift+A select the incoming/outgoing
  nodes, Ctrl+Shift+C copy the incoming/outgoing fragment, Ctrl+G wrap the
  selection in a contour, Ctrl+R reverse a pair connector, Ctrl+N /
  Ctrl+Shift+N / Ctrl+Alt+N / Ctrl+Alt+V create a general, nrel, rrel or var
  node at the last pointer position, Ctrl+Shift+M add a note there and
  Ctrl+S save. The creation shortcuts fall back to the viewport centre
  before the pointer enters the canvas.

- Added copy/paste of the selected graph objects (nodes, connectors, buses,
  contours) in the SCg editor: Ctrl+C/Ctrl+X/Ctrl+V shortcuts, context menu
  commands (Copy/Cut for the selection, "Paste here" for a canvas position,
  pasting from the clipboard lands at the drop/viewport-centre point), and
  the system clipboard carries a GWF document (custom
  `application/x-kbstudio-gwf` plus the same text as `text/plain`), so
  fragments copied from external GWF documents can be pasted too. Copy moves
  exactly the selected objects: relationships reaching outside the selection
  are ignored (a connector is kept only when both of its ends are selected,
  a bus only when its owner is), while relationships between the selected
  objects travel with them; the older whole-linked-fragment copy variant is
  preserved aside in `fragment_closure.py` for future use. Pasting produces
  fresh GWF ids (references rewritten consistently) and disambiguates
  identifiers (`name_1`, `name_2`, …) against the current graph; the whole
  fragment is shifted as a unit. Paste is undoable (Ctrl+Z/Ctrl+Shift+Z) and
  reselects the inserted objects on redo.

- Added live theme support for the SCg graph editor: the canvas, node glyphs
  (border colours for constant/variable/meta/undefined sides, the node
  interior), labels, content panels and markers, connectors (including the fat
  pair core and waypoint handles), buses and contours, creation previews and
  the PNG export background are resolved from a graph palette
  (`src/gui/graph_editor/graph_theme.py`) that follows the application theme
  (dark keeps the reference canvas values, light provides adjusted contrast);
  switching the theme in settings restyles the whole editor immediately
  (`theme_changed` → scene-wide refresh), including already created nodes.

- Added a content display toggle for node attachments on the `C` key: compact
  mode shows only the node glyph with the violet marker, expanded mode replaces
  the glyph with a square form carrying the content inside — string content as
  wrapped text, image attachments as a picture preview and other files as an
  independently sized file caption; connectors attach to the square edges. The
  toggle applies to the selected nodes when something is selected (one node if
  it is the only selection; mixed selections expand or collapse together), and
  to the whole graph when the selection is empty; display-only change, and
  connected connectors reroute to the new glyph shape right away (both on
  collapse and after changing content of an expanded node).
- Added node content (attachments/links) support in the graph editor, matching
  the KBE GWF conventions: string content (type 1, `content/term`) shows as a
  word-wrapped label under the node when `content_visibility` is true, file
  content (type 4) shows the file name with its size; the violet marker is
  drawn for any non-empty content. A context menu command
  ("Add content…"/"Edit content…") opens a content dialog with the text field,
  an "Attach file…" button (file data is stored base64 with `file_name` and a
  MIME type), a visibility checkbox and content removal. Content edits are
  undoable (Ctrl+Z/Ctrl+Shift+Z) and round-trip through GWF save/load.
- Added the SCg graph editor built with PySide6: typed constant, variable, and
  meta nodes; typed directed and undirected connectors attached to node borders
  or other connectors; editable buses and contours; GWF 1.6/2.0 load and save
  preserving unedited GWF metadata and route points; SCs round trip for simple
  statements; node search; zoom; fit-to-view; and PNG export.
- Added the editor selector in the top bar that switches between the SCs text
  editor and the SCg graph editor; opening a `.gwf` file now activates the
  graph editor automatically.
- Added full undo and redo in the graph editor (Ctrl+Z, Ctrl+Shift+Z, Ctrl+Y)
  covering node, connector, bus, and contour creation, deletion, moving,
  renaming, and type changes.
- Added inplace node renaming on double click with SCs identifier validation.
- Added connector route editing: waypoints can be added and removed with a
  double click and dragged with the mouse; changes are undoable and persisted
  in GWF route points.
- Added a canvas context menu for creating nodes, renaming, changing node and
  connector types, reversing pair direction, and deleting objects.
- Added graph arrangers: grid, vertical and horizontal lines, and a circle
  arrangement for the neighbours of the selected node.
- Added connector attachment to contour borders: arcs and pairs can start or
  end on a contour, the attachment point follows the contour while it moves,
  deleting the contour removes its connectors (undoable), and GWF load/save
  keeps contour references including accurate `b_x`/`b_y`/`e_x`/`e_y`.
- Added connector attachment to buses (as in the KBE reference): arcs and
  pairs can start or end on the bus polyline, the attach point is computed
  from the drop position and follows the bus when its owner node is moved or
  the bus itself is dragged (the bus start stays glued to the owner node
  border); deleting the bus or its owner removes the connectors attached to
  it (undoable); GWF files written by KBE (arcs with `id_b`/`id_e` pointing
  to a bus and bus dots in `dotBBalance`/`dotEBalance`) load with all such
  connectors attached, and saving keeps the bus reference and attach dots.
- Added toolbar icons (Lucide SVG assets embedded through the application
  resource bundle) with tooltips for every graph editor action.
- Added `Ctrl+S` in the graph editor to save the current graph without
  reaching for the toolbar save button.

### Changed

- The SCg editor is split into modules with single responsibilities under
  `src/gui/graph_editor/`: `graph_items.py` (scene item classes — node,
  connector, label, bus, contour), `graph_scene.py` (scene model, drag
  batching, GWF/SCs round trip), `content_dialog.py` (node content dialog);
  `graph_editor.py` keeps the editing widget and re-exports the classic names
  so existing imports keep working.

- The graph editor understands SCg 2.0 spelled GWF types: nodes
  (`node/const/perm/general`, `.../group`, `.../relation`, and any other
  `node/<side>/<permanence>/<structure>` form) and connectors
  (`pair/...orient/.../membership`, `pair/const/-/perm/noorien`, and similar
  arc/pair spellings). Such files open with all relations drawn, and saving
  keeps object types and the original element order.
- Connector attach points (GWF dot balances) are editable: when a connector
  that is attached to another connector is selected, circle handles appear at
  its endpoints and can be dragged along the parent connector; the change is
  undoable and is saved back through `dotBBalance`/`dotEBalance`.

- Connectors now attach radially: every connector end anchored to a node or a
  contour border aims at the actual attach point reached on the other side
  (the junction of the other endpoint for buses and parent connectors), so
  arcs and pairs approach the node centre instead of grazing the border
  tangentially. Routes drawn through waypoints keep the KBE behaviour.
- Smoother dragging of large selections: edges shared between several dragged
  nodes are refreshed once per mouse event (with all nodes already at their
  final positions) instead of once per moved node, and the connector anchor
  bisection was made ~3× cheaper (12 iterations instead of 32, about 0.7px
  accuracy at a 3000px offset); node glyphs are now built once and cached so
  repeated anchor lookups do not rebuild the shape. Dragging 31 selected nodes
  over the AI-Structure sample went from ~38 ms per frame (with a third of
  frames over the 40 ms budget) to ~21 ms with none over budget.
- New colour scheme for readability on the dark canvas: node interiors are
  filled dark while the bright border colour encodes the node kind (constants
  near-white, variables blue, meta violet); connectors and buses are a lighter
  grey (`#c9d1d9`) with a solid 2 px bus line and a dashed contour; selection
  is highlighted in orange (`#ffa657`) for nodes, connectors, and dot handles.
- Added an event-loop stall recorder behind `KB_CAPTURE_STALLS=1`: when the
  editor event loop freezes for 150 ms or longer, the current Python call
  stacks of all threads are dumped to stderr (faulthandler/SIGUSR2), so a
  hard-to-reproduce freeze can be captured with the exact offending code.
- The editor selector in the top bar switches between the SCs text editor and the
  SCg graph editor.
- Graph editor actions moved from text buttons to theme-aware toolbar icons.
- The contour tool now closes the shape by clicking anywhere near the first
  vertex instead of requiring an exact click on the preview line; the preview
  turns green when the click would close the contour. Double-click and Enter
  still finish the contour as before.
- Nodes and connectors follow the KBE reference visuals more closely: node
  glyphs are larger (30 px icons, 4 px borders, thicker glyph strokes,
  hatching) so node structures (rrel/nrel roles, relations, groups, abstract,
  ...) are clearly distinguishable; "atom" maps to the group glyph and
  `node/var/not_define` renders as a variable node like in KBE.
- Connector arrowheads are solid triangles drawn over lines that stop at the
  arrow base (KBE behaviour), so arrows never sink into the line; connectors
  attached to other connectors paint above their parents so their arrowheads
  are not covered.
- Nodes and connectors show tooltips with identifier/type info, and dragging
  no longer lags on large graphs (per-item repaint updates, deferred
  model-change notifications and cached pens/styles).
- Nodes and connectors are drawn with the canonical SCg visual alphabet
  (extracted into `scg_painter.py`, following the OSTIS KBE reference
  implementation): constant nodes are circles and variable nodes are rectangles
  with the structure glyph (dot, hatching, cross, ...) drawn inside; arcs and
  membership pairs are thin lines with filled arrowheads, dashes for
  variable/temporary connectors and tick marks for negative/fuzzy ones; binary
  pairs are thick hollow lines. Connector types without a distinct visual form
  are signed with their SCs token next to the line.

### Fixed

- Fixed role relations in the SCg editor: "Add rrel node" and Ctrl+Alt+N now
  create a role node (`node/const/attribute` → `sc_node_role_relation`)
  instead of a non-role relation node, so a knowledge base rebuild no longer
  fails with "Can't extend type `ConstNodeRole` to type `ConstNodeNonRole`
  for element `rrel_N`". Opening a document saved earlier with the wrong
  type migrates its `rrel_*` relation nodes to the matching role type
  (variable nodes stay variable) and flags the document for saving, so the
  corrected type reaches the .gwf file.
- Fixed a permanent one-stall-per-second loop in the SCs code editor: the
  syntax parse changed text formats with its own error/token highlighting,
  which fired `textChanged` and re-armed the 500 ms parse debounce timer, so
  every open editor re-parsed itself (a ~150 ms UI stall with large files,
  the whole UI thread burning CPU) forever, even while the app was idle or
  the graph editor was used. The parse now never re-arms its own timer; one
  parse runs per actual text change.
- Fixed GWF export compatibility with the ostis-ai sc-builder kb rebuild:
  legacy KBE spellings that the gwf→scs converter cannot resolve (three-part
  meta node types, `node/const/symmetry`, `atom`, undefined nodes, meta arcs
  and meta pairs) are rewritten on save onto the builder accepted spellings
  while the editor keeps the extended type vocabulary; saved knowledge bases
  no longer fail with "No matching sc.s-node type".
- Fixed several editor defects: meta connectors exported as `pair` keep a
  matching element tag and no longer disappear on save/reload; undo restores
  node/connector types that came from loaded documents; in-place label
  editing works again (double click, Backspace/Delete and typing during the
  edit no longer trigger canvas tools or delete the node); a plain click or
  rubber-band selection no longer marks the graph modified; contour closing
  by a snap click no longer leaves a stray vertex; deleting selection
  restores pruned unknown document elements on undo; connector ending on
  another connector exports real attach coordinates instead of (0, 0).
- Fixed SCs editor robustness: parse and auto-save timers are stopped with
  the tab (armed timers no longer fire into a deleted editor), opening a
  file does not schedule an auto-save of unchanged content, and a successful
  parse no longer parses the same text a second time for bracket tokens.
