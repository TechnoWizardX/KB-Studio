"""SCg graph editor widget: toolbar, tool wiring, undo stack and file I/O.

Scene model lives in graph_scene.py, item classes in graph_items.py, the
content dialog in content_dialog.py. This module also re-exports the classic
graph_editor names so existing import sites keep working.
"""
from __future__ import annotations

import math
import os
import signal
import sys
import threading
import time as _time
from pathlib import Path

from PySide6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Signal,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QKeySequence,
    QPainter,
    QShortcut,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.signals import signals
from src.resources.icons import Icons
from src.gui.graph_editor import graph_theme
from src.gui.graph_editor.graph_canvas import GraphCanvasView
from src.gui.graph_editor.graph_commands import (
    CommandConnectorDotsChange,
    CommandConnectorTypeChange,
    CommandCreateBus,
    CommandCreateContour,
    CommandCreateConnector,
    CommandCreateNode,
    CommandCreateNote,
    CommandDeleteNotes,
    CommandDeleteSelection,
    CommandMoveObjects,
    CommandNodeContentChange,
    CommandNodeTypeChange,
    CommandNoteTextChange,
    CommandPasteObjects,
    CommandRenameNode,
    CommandSwapConnectorOrientation,
    CommandWaypointsChange,
)
from src.gui.graph_editor.graph_items import (
    GraphAuxObject,
    GraphEdge,
    GraphNode,
    GraphNote,
)
from src.gui.graph_editor.graph_scene import GraphScene
from src.gui.graph_editor.content_dialog import _ContentDialog
from src.gui.graph_editor.fragment_closure import (
    copy_closure,
    copy_fragment_closure,
)
from src.gui.graph_editor.graph_types import (
    CONNECTOR_TYPES as _CONNECTOR_TYPES,
    EDGE_TYPES as _EDGE_TYPES,
    IDENTIFIER as _IDENTIFIER,
    NODE_TYPES as _NODE_TYPES,
    relation_for_gwf as _relation_for_gwf,
)
from src.gui.graph_editor.gwf_codec import (
    content_elements_equal,
    empty_content_element,
    parse_gwf_document,
)
from src.utils.config_manager import ConfigManager
from src.utils.security import get_project_root, safe_path

GRAPH_MIME = "application/x-kbstudio-gwf"

# One source of truth for the editor shortcuts: the same sequences are bound
# as widget shortcuts and shown next to the matching context-menu items.
# Plain strings keep the module importable before QApplication exists
# (QKeySequence(StandardKey) needs a running GUI application).
COPY_SHORTCUT = "Ctrl+C"
CUT_SHORTCUT = "Ctrl+X"
PASTE_SHORTCUT = "Ctrl+V"
SAVE_SHORTCUT = "Ctrl+S"
DELETE_SHORTCUT = "Del"
RENAME_SHORTCUT = "F2"
CONTENT_SHORTCUT = "Ctrl+E"
RELATED_SHORTCUT = "Ctrl+Shift+A"
CLOSURE_SHORTCUT = "Ctrl+Shift+C"
CONTOUR_SHORTCUT = "Ctrl+G"
REVERSE_SHORTCUT = "Ctrl+R"
NODE_SHORTCUT = "Ctrl+N"
NREL_SHORTCUT = "Ctrl+Shift+N"
RREL_SHORTCUT = "Ctrl+Alt+N"
VAR_SHORTCUT = "Ctrl+Alt+V"
NOTE_SHORTCUT = "Ctrl+Shift+M"
PASTE_IN_PLACE_SHORTCUT = "Ctrl+Shift+V"


def _install_stall_recorder(canvas: "GraphEditorWidget") -> None:
    """Opt-in stall profiler (``KB_CAPTURE_STALLS=1``).

    A background thread watches two concurrency signals:
    the timestamps of a UI-thread QTimer (catches stalls that block the
    event loop even in C code) and the watchdog's own scheduling (catches
    long GIL-holding handlers). When a signal shows a gap of 150 ms or
    more, ``faulthandler`` dumps the current call stacks of all threads
    (the C signal handler runs even while the main thread is stuck), so a
    freeze reproduces with the exact offending code printed to stderr.
    Only active with the environment variable set; normal runs unaffected.
    """
    import faulthandler

    if os.environ.get("KB_CAPTURE_STALLS") != "1":
        return

    probed = {"main": _time.perf_counter()}

    tick_timer = QTimer(canvas)
    tick_timer.setTimerType(Qt.TimerType.PreciseTimer)
    tick_timer.setInterval(10)

    def tick() -> None:
        probed["main"] = _time.perf_counter()

    tick_timer.timeout.connect(tick)
    tick_timer.start()

    signal_number = signal.SIGUSR2
    faulthandler.register(signal_number, file=sys.stderr, all_threads=True)

    def watch() -> None:
        last_own = _time.perf_counter()
        while True:
            _time.sleep(0.01)
            now = _time.perf_counter()
            own_gap = (now - last_own) * 1000
            main_gap = (now - probed["main"]) * 1000
            last_own = now
            if max(own_gap, main_gap) >= 150:
                print(
                    f"\n[stall] detected {max(own_gap, main_gap):.0f}ms "
                    f"(own={own_gap:.0f}ms main={main_gap:.0f}ms), "
                    f"dumping thread stacks:",
                    flush=True,
                )
                os.kill(os.getpid(), signal_number)
                probed["main"] = _time.perf_counter()
                last_own = _time.perf_counter()

    threading.Thread(target=watch, daemon=True).start()


class GraphEditorWidget(QFrame):
    modified_changed = Signal(bool)
    file_changed = Signal(str)
    new_graph_requested = Signal()
    find_requested = Signal()
    zoom_changed = Signal(int)  # canvas zoom in percent

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("graphEditorWidget")
        self.file_path: Path | None = None
        self.is_modified = False
        self.deleted_on_disk = False
    

        self.save_timer = QTimer(self)
        self.save_timer.timeout.connect(self._auto_save)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(400)
        signals.auto_save_changed.connect(self.on_auto_save_changed)

        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        tools_toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        layout.addLayout(tools_toolbar)

        def add_button(bar, icon_kind, tooltip, slot=None, checkable=False):
            button = QToolButton(self)
            button.setIcon(icon_kind)
            button.setIconSize(QSize(18, 18))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setToolTip(tooltip)
            button.setStatusTip(tooltip)
            button.setCheckable(checkable)
            if slot is not None:
                button.clicked.connect(slot)
            bar.addWidget(button)
            return button

        def add_separator(bar):
            separator = QFrame(self)
            separator.setObjectName("toolbarSeparator")
            separator.setFrameShape(QFrame.Shape.VLine)
            separator.setFrameShadow(QFrame.Shadow.Plain)
            separator.setFixedWidth(1)
            bar.addWidget(separator)
            return separator

        self.new_button = add_button(
            toolbar,
            Icons.new_graph(),
            "New graph",
            self.new_graph_requested.emit,
        )

        self.save_button = add_button(
            toolbar, Icons.save(), "Save graph (Ctrl+S)", self.save
        )

        self.export_button = add_button(
            toolbar,
            Icons.export_image(),
            "Export graph to PNG",
            self.export_image,
        )

        add_separator(toolbar)

        self.node_type_combo = QComboBox()
        self.node_type_combo.setMaximumWidth(190)
        for label, gwf_type in _NODE_TYPES:
            self.node_type_combo.addItem(label, gwf_type)
        default_node_type = self.node_type_combo.findData("node/const/general_node")
        if default_node_type >= 0:
            self.node_type_combo.setCurrentIndex(default_node_type)
        self.node_type_combo.setToolTip("Type of new nodes or the selected node")
        toolbar.addWidget(self.node_type_combo)

        self.edge_type_combo = QComboBox()
        self.edge_type_combo.setMaximumWidth(210)
        for label, gwf_type, gwf_tag, scs_token in _CONNECTOR_TYPES:
            self.edge_type_combo.addItem(label, (gwf_type, gwf_tag, scs_token))
        self.edge_type_combo.setToolTip(
            "Type of new connectors or the selected connector"
        )
        toolbar.addWidget(self.edge_type_combo)

        add_separator(toolbar)

        self.rename_edit = QLineEdit()
        self.rename_edit.setPlaceholderText("Selected node name")
        self.rename_edit.setToolTip(
            "New name for the selected node. Press Enter to rename."
        )
        self.rename_edit.returnPressed.connect(self.rename_selected)
        toolbar.addWidget(self.rename_edit)

        self.rename_button = add_button(
            toolbar, Icons.rename(), "Rename selected node", self.rename_selected
        )

        add_separator(toolbar)

        self.find_button = add_button(
            toolbar,
            Icons.find(),
            "Find nodes (Ctrl+F)",
            self.find_requested.emit,
        )

        add_separator(toolbar)

        self.remove_button = add_button(
            toolbar, Icons.delete(), "Delete selection (Del)", self.remove_selected
        )
        toolbar.addStretch()

        self.undo_stack = QUndoStack(self)
        self.undo_button = add_button(
            tools_toolbar, Icons.undo(), "Undo (Ctrl+Z)", self.undo_stack.undo
        )
        self.undo_button.setEnabled(False)
        self.redo_button = add_button(
            tools_toolbar, Icons.redo(), "Redo (Ctrl+Shift+Z)", self.undo_stack.redo
        )
        self.redo_button.setEnabled(False)
        self.undo_stack.canUndoChanged.connect(self.undo_button.setEnabled)
        self.undo_stack.canRedoChanged.connect(self.redo_button.setEnabled)
        undo_shortcut = QShortcut(QKeySequence.StandardKey.Undo, self)
        undo_shortcut.activated.connect(self._undo_if_not_editing)
        redo_shortcut = QShortcut(QKeySequence.StandardKey.Redo, self)
        redo_shortcut.activated.connect(self._redo_if_not_editing)
        save_shortcut = QShortcut(QKeySequence.StandardKey.Save, self)
        save_shortcut.activated.connect(self.save)

        add_separator(tools_toolbar)

        self.zoom_in_button = add_button(
            tools_toolbar, Icons.zoom_in(), "Zoom in", lambda: self.view.zoom_in()
        )

        self.zoom_out_button = add_button(
            tools_toolbar, Icons.zoom_out(), "Zoom out", lambda: self.view.zoom_out()
        )

        self.fit_button = add_button(
            tools_toolbar, Icons.fit(), "Fit graph to view", self.fit_graph
        )

        add_separator(tools_toolbar)

        for arrangement, icon_kind, label in (
            (self._arrange_grid, Icons.arrange_grid(), "Arrange as grid"),
            (self._arrange_vertical, Icons.arrange_vertical(), "Arrange in a vertical line"),
            (self._arrange_horizontal, Icons.arrange_horizontal(), "Arrange in a horizontal line"),
            (self._arrange_tuple, Icons.arrange_tuple(), "Arrange neighbours around the selected node"),
        ):
            add_button(tools_toolbar, icon_kind, label, arrangement)

        add_separator(tools_toolbar)

        self.scene = GraphScene(self)
        self.view = GraphCanvasView(
            self.scene,
            GraphNode,
            GraphEdge,
            self._create_node_at,
            self._create_connector,
            self._create_bus,
            self._create_contour,
            self._commit_move,
            self._show_context_menu,
            self.remove_selected,
            contour_class=GraphAuxObject,
            note_class=GraphNote,
        )
        self.view.tool_error.connect(self._show_tool_error)
        self.view.tool_changed.connect(self._show_tool)
        self.view.zoom_changed.connect(self._on_view_zoom_changed)
        layout.addWidget(self.view)
        layout.setContentsMargins(0, 0, 0, 0)
        _install_stall_recorder(self)

        self.shortcuts: list[QShortcut] = []
        for sequence, handler in (
            (COPY_SHORTCUT, self._copy_if_not_editing),
            (CUT_SHORTCUT, self._cut_if_not_editing),
            (PASTE_SHORTCUT, self._paste_if_not_editing),
            (PASTE_IN_PLACE_SHORTCUT, self._paste_in_place),
            (RENAME_SHORTCUT, self._edit_selected_object),
            (CONTENT_SHORTCUT, self._edit_selected_content),
            (RELATED_SHORTCUT, self._select_related_selected),
            (CLOSURE_SHORTCUT, self._copy_closure_of_selection),
            (CONTOUR_SHORTCUT, self._wrap_selection_shortcut),
            (REVERSE_SHORTCUT, self._reverse_selected_connector),
            (NODE_SHORTCUT, self._create_general_node_shortcut),
            (NREL_SHORTCUT, self._create_nrel_node_shortcut),
            (RREL_SHORTCUT, self._create_rrel_node_shortcut),
            (VAR_SHORTCUT, self._create_var_node_shortcut),
            (NOTE_SHORTCUT, self._add_note_shortcut),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self.view)
            shortcut.setContext(
                Qt.ShortcutContext.WidgetWithChildrenShortcut
            )
            shortcut.activated.connect(handler)
            self.shortcuts.append(shortcut)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_buttons: dict[str, QToolButton] = {}
        for tool, icon_kind, label in (
            (GraphCanvasView.SELECT, Icons.tool_select(), "Select and move (1)"),
            (GraphCanvasView.CONNECTOR, Icons.tool_connector(), "Create connectors (2)"),
            (GraphCanvasView.BUS, Icons.tool_bus(), "Create buses (3)"),
            (GraphCanvasView.CONTOUR, Icons.tool_contour(), "Create contours (4)"),
            (GraphCanvasView.NODE, Icons.tool_node(), "Create nodes (5)"),
        ):
            button = add_button(
                tools_toolbar, icon_kind, label, checkable=True
            )
            button.clicked.connect(
                lambda checked, selected_tool=tool: self.view.set_tool(selected_tool)
                if checked
                else None
            )
            self.tool_group.addButton(button)
            self.tool_buttons[tool] = button
        self.tool_buttons[GraphCanvasView.SELECT].setChecked(True)
        self.view.tool_changed.connect(self._sync_tool_button)

        # The shared window status bar reports messages now; the label is
        # kept as the graph editor's own record (and for tests).
        self.status_label = QLineEdit()
        self.status_label.setReadOnly(True)
        self.status_label.setObjectName("graphEditorStatus")
        self.status_label.hide()

        self.scene.model_changed.connect(self._mark_modified)
        self.scene.selectionChanged.connect(self._sync_type_selectors)
        self.scene.rename_requested.connect(self._on_rename_requested)
        self.scene.waypoints_changed.connect(self._on_waypoints_changed)
        self.scene.dots_changed.connect(self._on_dots_changed)
        signals.theme_changed.connect(self._on_theme_changed)
        self.node_type_combo.currentIndexChanged.connect(self._apply_selected_node_type)
        self.edge_type_combo.currentIndexChanged.connect(
            self._apply_selected_connector_type
        )
        self._mark_modified(False)
        self._set_status("Create a graph or open a .gwf file.")

    def zoom_percent(self) -> int:
        """Current canvas zoom as an integer percentage."""
        return round(self.view.transform().m11() * 100)

    def _on_view_zoom_changed(self, _scale: float) -> None:
        self.zoom_changed.emit(self.zoom_percent())

    def _set_status(self, message: str) -> None:
        """Keep the local record and surface the message in the status bar."""
        self.status_label.setText(message)
        signals.status_message.emit(message)

    def _on_theme_changed(self, theme_name: str) -> None:
        """Restyle the canvas: QSS covers the widgets, the scene paints
        itself from the graph palette."""
        self.scene.refresh_theme()
        self.view.viewport().update()

    def apply_file(self, file_path: str | Path) -> None:
        if not file_path or Path(file_path).suffix.lower() != ".gwf":
            return
        try:
            safe_file = safe_path(get_project_root(), str(file_path))
            if not safe_file.is_file():
                raise FileNotFoundError(f"Not a file: {safe_file}")
            source = safe_file.read_bytes()
        except (OSError, UnicodeError, ValueError) as error:
            QMessageBox.warning(self, "Cannot open graph", str(error))
            return

        if safe_file == self.file_path:
            return
        if not self._confirm_replace_current_graph():
            return
        try:
            self.scene.load_gwf(source)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot open graph", str(error))
            return
        self.file_path = safe_file
        self.file_changed.emit(str(safe_file))
        migrated = self.scene.migrated_role_nodes
        self._mark_modified(bool(migrated))
        # Loading must not rewrite the file behind the user's back, even if
        # the graph was migrated while opening it.
        self.save_timer.stop()
        self.undo_stack.clear()
        status = f"Opened {safe_file.name}."
        if migrated:
            status += (
                f" Converted {migrated} rrel node(s) from a relation type to"
                " the role type — save to apply."
            )
        self._set_status(status)

    def new_graph(self) -> None:
        if not self._confirm_replace_current_graph():
            return
        self.scene.load_scs("")
        self.file_path = None
        self.file_changed.emit("")
        self._mark_modified(True)
        self.undo_stack.clear()
        self._set_status("New graph — save it as a .gwf file.")

    def _create_node_at(
        self,
        position: QPointF,
        gwf_type: str | None = None,
        prefix: str = "node",
    ) -> None:
        if gwf_type is None:
            gwf_type = self.node_type_combo.currentData()
        index = 1
        identifier = f"{prefix}_{index}"
        while identifier in self.scene.nodes:
            index += 1
            identifier = f"{prefix}_{index}"
        try:
            self.undo_stack.push(
                CommandCreateNode(self.scene, identifier, position, gwf_type)
            )
        except ValueError as error:
            self._show_tool_error(str(error))

    def _create_connector(
        self,
        source: object,
        target: object,
        source_anchor: QPointF,
        target_anchor: QPointF,
    ) -> None:
        if (
            not isinstance(source, (GraphNode, GraphEdge, GraphAuxObject))
            or not isinstance(
                target, (GraphNode, GraphEdge, GraphAuxObject)
            )
        ):
            self._show_tool_error(
                "Connectors must join nodes, connectors, contours or buses."
            )
            return
        gwf_type, gwf_tag, token = self.edge_type_combo.currentData()
        try:
            self.undo_stack.push(
                CommandCreateConnector(
                    self.scene,
                    source,
                    target,
                    token,
                    gwf_type=gwf_type,
                    gwf_tag=gwf_tag,
                    source_anchor=source_anchor,
                    target_anchor=target_anchor,
                )
            )
            self._show_tool("connector")
        except ValueError as error:
            self._show_tool_error(str(error))

    def _create_bus(self, owner: object, endpoint: QPointF) -> None:
        if not isinstance(owner, GraphNode):
            self._show_tool_error("A bus must start on a node.")
            return
        try:
            self.undo_stack.push(CommandCreateBus(self.scene, owner, endpoint))
        except ValueError as error:
            self._show_tool_error(str(error))

    def _create_contour(self, points: list[QPointF]) -> None:
        try:
            self.undo_stack.push(
                CommandCreateContour(self.scene, points)
            )
        except ValueError as error:
            self._show_tool_error(str(error))

    def _commit_move(self, old_positions: dict) -> None:
        command = CommandMoveObjects(self.scene, old_positions)
        if not command.is_empty():
            self.undo_stack.push(command)

    def _apply_positions(self, positions: dict) -> None:
        old_positions = {
            node: QPointF(node.pos())
            for node, target in positions.items()
            if node.scene() is self.scene and node.pos() != target
        }
        for node, target in positions.items():
            node.setPos(target)
        self._commit_move(old_positions)

    def _arrange_grid(self) -> None:
        nodes = sorted(
            self.scene.nodes.values(),
            key=lambda node: (node.pos().y(), node.pos().x()),
        )
        if len(nodes) < 2:
            return
        columns = math.ceil(math.sqrt(len(nodes)))
        anchor_x = min(node.pos().x() for node in nodes)
        anchor_y = min(node.pos().y() for node in nodes)
        positions = {
            node: QPointF(
                anchor_x + (index % columns) * 150,
                anchor_y + (index // columns) * 120,
            )
            for index, node in enumerate(nodes)
        }
        self._apply_positions(positions)

    def _arrange_vertical(self) -> None:
        nodes = sorted(
            self.scene.nodes.values(), key=lambda node: node.pos().y()
        )
        if len(nodes) < 2:
            return
        anchor_x = sum(node.pos().x() for node in nodes) / len(nodes)
        anchor_y = min(node.pos().y() for node in nodes)
        positions = {
            node: QPointF(anchor_x, anchor_y + index * 130)
            for index, node in enumerate(nodes)
        }
        self._apply_positions(positions)

    def _arrange_horizontal(self) -> None:
        nodes = sorted(
            self.scene.nodes.values(), key=lambda node: node.pos().x()
        )
        if len(nodes) < 2:
            return
        anchor_y = sum(node.pos().y() for node in nodes) / len(nodes)
        anchor_x = min(node.pos().x() for node in nodes)
        positions = {
            node: QPointF(anchor_x + index * 170, anchor_y)
            for index, node in enumerate(nodes)
        }
        self._apply_positions(positions)

    def _arrange_tuple(self) -> None:
        roots = [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphNode)
        ]
        if len(roots) != 1:
            self._show_tool_error(
                "Select exactly one node to arrange its neighbours."
            )
            return
        root = roots[0]
        neighbours: list[GraphNode] = []
        for edge in self.scene.edges:
            if edge.source is root and isinstance(edge.target, GraphNode):
                if edge.target not in neighbours:
                    neighbours.append(edge.target)
            elif edge.target is root and isinstance(edge.source, GraphNode):
                if edge.source not in neighbours:
                    neighbours.append(edge.source)
        neighbours = [item for item in neighbours if item is not root]
        if not neighbours:
            self._show_tool_error("The selected node has no neighbours.")
            return
        center = root.scenePos()
        radius = 170.0
        positions = {
            neighbour: QPointF(
                center.x() + radius * math.cos(
                    -math.pi / 2
                    + 2 * math.pi * index / len(neighbours)
                ),
                center.y() + radius * math.sin(
                    -math.pi / 2
                    + 2 * math.pi * index / len(neighbours)
                ),
            )
            for index, neighbour in enumerate(neighbours)
        }
        self._apply_positions(positions)

    def _show_tool_error(self, message: str) -> None:
        self._set_status(message)

    def _on_waypoints_changed(self, edge, old_waypoints, new_waypoints) -> None:
        self.undo_stack.push(
            CommandWaypointsChange(self.scene, edge, old_waypoints, new_waypoints)
        )

    def _on_dots_changed(self, edge, old_dots, new_dots) -> None:
        self.undo_stack.push(
            CommandConnectorDotsChange(self.scene, edge, old_dots, new_dots)
        )

    def _on_rename_requested(self, node: GraphNode, identifier: str) -> None:
        if not _IDENTIFIER.fullmatch(identifier):
            node.label.restore_text(node.identifier)
            self._show_tool_error("Node names must be valid SCs identifiers.")
            return
        if identifier != node.identifier and identifier in self.scene.nodes:
            node.label.restore_text(node.identifier)
            self._show_tool_error(
                f"A node named '{identifier}' already exists."
            )
            return
        self.undo_stack.push(CommandRenameNode(self.scene, node, identifier))

    def _show_tool(self, tool: str) -> None:
        self._set_status(
            {
                GraphCanvasView.SELECT: "Select and move SCg objects.",
                GraphCanvasView.NODE: "Click the canvas to create a node.",
                GraphCanvasView.CONNECTOR:                 "Drag from a node, connector or contour to another graph object to create an arc.",
                GraphCanvasView.BUS: "Drag from an owner node to place a bus.",
                GraphCanvasView.CONTOUR: (
                    "Click contour vertices; to close, click the first "
                    "vertex again, double-click, or press Enter."
                ),
            }[tool]
        )

    def _sync_type_selectors(self) -> None:
        selected_nodes = [
            item for item in self.scene.selectedItems() if isinstance(item, GraphNode)
        ]
        if len(selected_nodes) == 1:
            index = self.node_type_combo.findData(selected_nodes[0].gwf_type)
            if index >= 0:
                self.node_type_combo.setCurrentIndex(index)

        selected_edges = [
            item for item in self.scene.selectedItems() if isinstance(item, GraphEdge)
        ]
        if len(selected_edges) == 1:
            edge = selected_edges[0]
            match = (edge.gwf_type, edge.gwf_tag, edge.edge_type)
            index = self.edge_type_combo.findData(match)
            if index >= 0:
                self.edge_type_combo.setCurrentIndex(index)
        selected_aux = [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphAuxObject)
        ]
        if len(selected_aux) == 1:
            self.rename_edit.setText(selected_aux[0].gwf_element.get("idtf", ""))

    def _sync_tool_button(self, tool: str) -> None:
        button = self.tool_buttons.get(tool)
        if button is not None:
            button.setChecked(True)

    def _apply_selected_node_type(self) -> None:
        nodes = [
            item for item in self.scene.selectedItems() if isinstance(item, GraphNode)
        ]
        if len(nodes) != 1:
            return
        self._set_node_type(nodes[0], self.node_type_combo.currentData())

    def _set_node_type(self, node: GraphNode, gwf_type: str) -> None:
        if node.gwf_type == gwf_type:
            return
        try:
            self.undo_stack.push(
                CommandNodeTypeChange(self.scene, node, gwf_type)
            )
        except ValueError as error:
            self._show_tool_error(str(error))

    def _apply_selected_connector_type(self) -> None:
        edges = [
            item for item in self.scene.selectedItems() if isinstance(item, GraphEdge)
        ]
        if len(edges) != 1:
            return
        gwf_type, gwf_tag, edge_type = self.edge_type_combo.currentData()
        self._set_connector_type(edges[0], gwf_type, gwf_tag, edge_type)

    def _set_connector_type(
        self, edge: GraphEdge, gwf_type: str, gwf_tag: str, edge_type: str
    ) -> None:
        if (edge.gwf_type, edge.gwf_tag, edge.edge_type) == (
            gwf_type,
            gwf_tag,
            edge_type,
        ):
            return
        try:
            self.undo_stack.push(
                CommandConnectorTypeChange(
                    self.scene, edge, gwf_type, gwf_tag, edge_type
                )
            )
        except ValueError as error:
            self._show_tool_error(str(error))

    @staticmethod
    def _add_menu_action(menu: QMenu, text: str, shortcut, slot):
        """Menu entry with the shortcut hint; the hint is also the real key."""
        action = menu.addAction(text)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        return action

    def _show_context_menu(self, scene_pos: QPointF, item, global_pos) -> None:
        if item is None:
            menu = QMenu(self)
            if self.scene.selectedItems():
                self._fill_selection_menu(menu, scene_pos)
            else:
                self._fill_canvas_menu(menu, scene_pos)
        elif isinstance(item, GraphNode):
            menu = QMenu(self)
            if not item.isSelected():
                self.scene.clearSelection()
                item.setSelected(True)
            self._fill_node_menu(menu, item, scene_pos)
        elif isinstance(item, GraphEdge):
            menu = QMenu(self)
            if not item.isSelected():
                self.scene.clearSelection()
                item.setSelected(True)
            self._fill_connector_menu(menu, item)
        elif isinstance(item, GraphNote):
            menu = QMenu(self)
            if not item.isSelected():
                self.scene.clearSelection()
                item.setSelected(True)
            self._fill_note_menu(menu, item)
        else:
            menu = QMenu(self)
            self._fill_selection_menu(menu, scene_pos)
        menu.exec(global_pos)

    def _fill_note_menu(self, menu: QMenu, note: GraphNote) -> None:
        self._add_menu_action(
            menu,
            "Edit note…",
            RENAME_SHORTCUT,
            lambda checked=False, target=note: self._edit_note(target),
        )
        menu.addSeparator()
        self._add_menu_action(
            menu,
            "Delete note",
            DELETE_SHORTCUT,
            lambda checked=False, target=note: self.undo_stack.push(
                CommandDeleteNotes(self.scene, [target])
            ),
        )

    def _fill_canvas_menu(self, menu: QMenu, scene_pos: QPointF) -> None:
        self._add_menu_action(
            menu,
            "Add new node",
            NODE_SHORTCUT,
            lambda checked=False, position=scene_pos: self._create_node_at(
                position, "node/const/perm/general"
            ),
        )
        self._add_menu_action(
            menu,
            "Add nrel node",
            NREL_SHORTCUT,
            lambda checked=False, position=scene_pos: self._create_node_at(
                position, "node/const/perm/relation", "nrel"
            ),
        )
        self._add_menu_action(
            menu,
            "Add rrel node",
            RREL_SHORTCUT,
            lambda checked=False, position=scene_pos: self._create_node_at(
                position, "node/const/attribute", "rrel"
            ),
        )
        self._add_menu_action(
            menu,
            "Add var node",
            VAR_SHORTCUT,
            lambda checked=False, position=scene_pos: self._create_node_at(
                position, "node/var/general_node"
            ),
        )
        menu.addSeparator()
        self._add_menu_action(
            menu,
            "Note here…",
            NOTE_SHORTCUT,
            lambda checked=False, position=scene_pos: self._add_note_at(position),
        )
        menu.addSeparator()
        self._add_menu_action(
            menu,
            "Paste here",
            PASTE_SHORTCUT,
            lambda checked=False, position=scene_pos: self.paste_at(position),
        )
        self._add_menu_action(
            menu,
            "Paste in place",
            PASTE_IN_PLACE_SHORTCUT,
            lambda checked=False: self.paste_at(in_place=True),
        )
        save_action = self._add_menu_action(
            menu, "Save", SAVE_SHORTCUT, self.save
        )
        save_action.setEnabled(self.is_modified)

    def _fill_node_menu(
        self, menu: QMenu, node: GraphNode, scene_pos: QPointF
    ) -> None:
        self._add_menu_action(
            menu,
            "Rename",
            RENAME_SHORTCUT,
            lambda checked=False: QTimer.singleShot(0, node.label.start_editing),
        )
        type_menu = menu.addMenu("Change node type")
        for label, gwf_type in _NODE_TYPES:
            type_action = type_menu.addAction(label)
            type_action.triggered.connect(
                lambda checked=False,
                node=node,
                node_type=gwf_type: self._set_node_type(node, node_type)
            )
        self._add_menu_action(
            menu,
            "Edit content…" if node.has_content() else "Add content…",
            CONTENT_SHORTCUT,
            lambda checked=False: QTimer.singleShot(
                0, lambda target=node: self._open_content_editor(target)
            ),
        )
        self._add_menu_action(
            menu,
            "Select all incoming/outgoing nodes",
            RELATED_SHORTCUT,
            lambda checked=False, node=node: self._select_related_nodes(node),
        )
        menu.addSeparator()
        self._add_menu_action(
            menu, "Delete node", DELETE_SHORTCUT, self.remove_selected
        )
        menu.addSeparator()
        self._add_menu_action(menu, "Copy", COPY_SHORTCUT, self.copy_selection)
        self._add_menu_action(menu, "Cut", CUT_SHORTCUT, self.cut_selection)
        self._add_menu_action(
            menu,
            "Paste",
            PASTE_SHORTCUT,
            lambda checked=False, position=scene_pos: self.paste_at(position),
        )
        self._add_menu_action(
            menu,
            "Paste in place",
            PASTE_IN_PLACE_SHORTCUT,
            lambda checked=False: self.paste_at(in_place=True),
        )
        self._add_menu_action(
            menu,
            "Copy all incoming/outgoing nodes",
            CLOSURE_SHORTCUT,
            lambda checked=False, node=node: self._copy_closed_fragment(node),
        )

    def _fill_connector_menu(self, menu: QMenu, connector: GraphEdge) -> None:
        type_menu = menu.addMenu("Change connector type")
        for label, gwf_type, gwf_tag, edge_type in _CONNECTOR_TYPES:
            type_action = type_menu.addAction(label)
            type_action.triggered.connect(
                lambda checked=False,
                connector=connector,
                connector_type=gwf_type,
                connector_tag=gwf_tag,
                connector_token=edge_type: self._set_connector_type(
                    connector, connector_type, connector_tag, connector_token
                )
            )
        if connector.gwf_tag == "pair":
            self._add_menu_action(
                menu,
                "Reverse direction",
                REVERSE_SHORTCUT,
                lambda checked=False, connector=connector: self._swap_connector(
                    connector
                ),
            )
        menu.addSeparator()
        self._add_menu_action(
            menu, "Delete connector", DELETE_SHORTCUT, self.remove_selected
        )

    def _fill_selection_menu(self, menu: QMenu, scene_pos: QPointF) -> None:
        self._add_menu_action(
            menu, "Delete", DELETE_SHORTCUT, self.remove_selected
        )
        menu.addSeparator()
        self._add_menu_action(
            menu,
            "Wrap in contour",
            CONTOUR_SHORTCUT,
            self._wrap_selection_in_contour,
        )
        menu.addSeparator()
        self._add_menu_action(menu, "Copy", COPY_SHORTCUT, self.copy_selection)
        self._add_menu_action(menu, "Cut", CUT_SHORTCUT, self.cut_selection)
        self._add_menu_action(
            menu,
            "Paste",
            PASTE_SHORTCUT,
            lambda checked=False, position=scene_pos: self.paste_at(position),
        )
        self._add_menu_action(
            menu,
            "Paste in place",
            PASTE_IN_PLACE_SHORTCUT,
            lambda checked=False: self.paste_at(in_place=True),
        )
        self._add_menu_action(
            menu,
            "Copy all incoming/outgoing nodes",
            CLOSURE_SHORTCUT,
            self._copy_closed_fragment_of_selection,
        )

    def _select_related_nodes(self, node: GraphNode) -> None:
        related = []
        for edge in self.scene.edges:
            if edge.source is node:
                candidate = edge.target
            elif edge.target is node:
                candidate = edge.source
            else:
                continue
            if isinstance(candidate, GraphNode) and candidate not in related:
                related.append(candidate)
        self.scene.clearSelection()
        for related_node in related:
            related_node.setSelected(True)
        node.setSelected(True)
        selected = {node, *related}
        buses = [
            item
            for item in self.scene.aux_objects
            if item.kind == "bus" and item.owner in selected
        ]
        for bus in buses:
            bus.setSelected(True)
        self._set_status(
            f"Selected {len(related)} incoming/outgoing nodes and {len(buses)} buses."
        )

    def _wrap_selection_in_contour(self) -> None:
        selected = self._selected_graph_objects()
        if not selected:
            return
        bounds = QRectF()
        for item in selected:
            bounds = bounds.united(item.sceneBoundingRect())
        margin = 30.0
        points = [
            bounds.topLeft() + QPointF(-margin, -margin),
            bounds.topRight() + QPointF(margin, -margin),
            bounds.bottomRight() + QPointF(margin, margin),
            bounds.bottomLeft() + QPointF(-margin, margin),
        ]
        try:
            self.undo_stack.push(CommandCreateContour(self.scene, points))
        except ValueError as error:
            self._show_tool_error(str(error))
            return
        self._set_status(f"Created a contour around {len(selected)} objects.")

    def _add_note_at(self, position: QPointF) -> None:
        text = QInputDialog.getMultiLineText(
            self, "Canvas note", "Note text:", ""
        )[0].strip()
        if not text:
            return
        self.undo_stack.push(CommandCreateNote(self.scene, position, text))
        self._set_status("Added a canvas note.")

    def _edit_note(self, note: GraphNote) -> None:
        text = QInputDialog.getMultiLineText(
            self, "Canvas note", "Note text:", note.note_text
        )[0].strip()
        if not text or text == note.note_text:
            return
        self.undo_stack.push(CommandNoteTextChange(self.scene, note, text))

    def _copy_closed_fragment(self, anchor: GraphNode) -> None:
        closure = copy_closure(self.scene, {anchor})
        fragment = copy_fragment_closure(self.scene, [anchor])
        if not fragment:
            self._set_status("Nothing to copy.")
            return
        self._put_fragment_in_clipboard(fragment)
        self._set_status(f"Copied {len(closure)} linked objects.")

    def _copy_closed_fragment_of_selection(self) -> None:
        anchor = next(
            (
                item
                for item in self.scene.selectedItems()
                if isinstance(item, GraphNode)
            ),
            None,
        )
        if anchor is None:
            self._set_status(
                "Select a node to copy its incoming/outgoing links."
            )
            return
        closure = copy_closure(self.scene, {anchor})
        self.scene.clearSelection()
        for item in closure:
            item.setSelected(True)
        fragment = copy_fragment_closure(self.scene, [anchor])
        if not fragment:
            self._set_status("Nothing to copy.")
            return
        self._put_fragment_in_clipboard(fragment)
        self._set_status(f"Copied {len(closure)} linked objects.")

    def _put_fragment_in_clipboard(self, fragment: str) -> None:
        QGuiApplication.clipboard().setText(fragment)

    def _open_content_editor(self, node: GraphNode) -> None:
        dialog = _ContentDialog(node, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        element = dialog.result_content()
        if element is None:
            if not node.has_content():
                return
            element = empty_content_element()
        elif content_elements_equal(element, node.content_element()):
            return
        self.undo_stack.push(CommandNodeContentChange(self.scene, node, element))

    def _swap_connector(self, edge: GraphEdge) -> None:
        if edge.gwf_tag != "pair":
            self._show_tool_error("Only pairs can swap their direction.")
            return
        try:
            self.undo_stack.push(
                CommandSwapConnectorOrientation(self.scene, edge)
            )
        except ValueError as error:
            self._show_tool_error(str(error))

    def search_nodes(
        self,
        text: str,
        *,
        case_sensitive: bool = False,
        visual_order: bool = True,
    ) -> list:
        """Return nodes whose identifier, label or content matches *text*.

        The shared find bar walks results in visual order (top-to-bottom,
        left-to-right) so repeated ``Enter`` presses feel predictable. Quick
        open uses the relevance-sorted engine from
        :mod:`src.gui.search.graph_search` instead.
        """
        from src.gui.search.graph_search import score_node

        query = text.strip()
        if not query:
            return []
        matches = [
            node
            for node in self.scene.nodes.values()
            if score_node(node, query, case_sensitive=case_sensitive) > 0
        ]
        if visual_order:
            matches.sort(
                key=lambda node: (
                    node.scenePos().y(),
                    node.scenePos().x(),
                    node.identifier.casefold(),
                )
            )
        return matches

    def activate_search_result(self, node, *, focus: bool = True) -> None:
        """Select and centre a node found by the shared find bar."""
        if node.scene() is not self.scene:
            return
        self.scene.clearSelection()
        node.setSelected(True)
        self.view.centerOn(node)
        if focus:
            self.view.setFocus()

    def fit_graph(self) -> None:
        bounds = self.scene.itemsBoundingRect()
        if bounds.isEmpty():
            bounds = self.scene.sceneRect()
        self.view.fitInView(
            bounds.adjusted(-24, -24, 24, 24),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        self.zoom_changed.emit(self.zoom_percent())

    def export_image(self) -> None:
        selected_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export graph image",
            "graph.png",
            "PNG images (*.png)",
        )
        if not selected_path:
            return
        output_path = Path(selected_path)
        if output_path.suffix.lower() != ".png":
            output_path = output_path.with_suffix(".png")
        bounds = self.scene.itemsBoundingRect().adjusted(-24, -24, 24, 24)
        if bounds.isEmpty():
            bounds = self.scene.sceneRect()
        image = QImage(
            max(1, math.ceil(bounds.width())),
            max(1, math.ceil(bounds.height())),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(graph_theme.color("canvas_bg"))
        painter = QPainter(image)
        self.scene.render(painter, QRectF(image.rect()), bounds)
        painter.end()
        if not image.save(str(output_path)):
            self._show_tool_error(f"Could not export image to {output_path}.")
            return
        self._set_status(f"Exported {output_path.name}.")

    def rename_selected(self) -> None:
        nodes = [
            item for item in self.scene.selectedItems() if isinstance(item, GraphNode)
        ]
        if len(nodes) != 1:
            QMessageBox.information(
                self, "Select a node", "Select exactly one node to rename."
            )
            return
        try:
            self.undo_stack.push(
                CommandRenameNode(
                    self.scene, nodes[0], self.rename_edit.text().strip()
                )
            )
        except ValueError as error:
            QMessageBox.warning(self, "Invalid node name", str(error))

    def remove_selected(self) -> None:
        notes = [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphNote)
        ]
        note_command = (
            CommandDeleteNotes(self.scene, notes) if notes else None
        )
        command = CommandDeleteSelection(
            self.scene,
            [
                item
                for item in self.scene.selectedItems()
                if not isinstance(item, GraphNote)
            ],
        )
        if command.is_empty() and note_command is None:
            return
        if note_command is None:
            self.undo_stack.push(command)
        elif command.is_empty():
            self.undo_stack.push(note_command)
        else:
            self.undo_stack.beginMacro("Delete selection")
            self.undo_stack.push(command)
            self.undo_stack.push(note_command)
            self.undo_stack.endMacro()

    def _selected_graph_objects(self) -> list:
        return [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, (GraphNode, GraphEdge, GraphAuxObject))
        ]

    def copy_selection(self) -> None:
        selected = self._selected_graph_objects()
        if not selected:
            self._set_status("Select objects to copy.")
            return
        fragment = self.scene.copy_fragment(selected)
        if not fragment:
            self._set_status(
                "Nothing to copy — a connector needs both ends in the selection."
            )
            return
        self._put_fragment_in_clipboard(fragment)
        self._set_status(f"Copied {len(selected)} objects.")

    def cut_selection(self) -> None:
        selected = self._selected_graph_objects()
        if not selected:
            self._set_status("Select objects to cut.")
            return
        fragment = self.scene.copy_fragment(selected)
        if not fragment:
            self._set_status(
                "Nothing to cut — a connector needs both ends in the selection."
            )
            return
        self._put_fragment_in_clipboard(fragment)
        self.remove_selected()
        self._set_status(f"Cut {len(selected)} objects.")

    def paste_at(
        self, scene_pos: QPointF | None = None, in_place: bool = False
    ) -> None:
        mime = QGuiApplication.clipboard().mimeData()
        source = ""
        if mime is not None:
            if mime.hasFormat(GRAPH_MIME):
                source = bytes(mime.data(GRAPH_MIME)).decode(
                    "utf-8", errors="replace"
                )
            elif mime.hasText():
                source = mime.text()
        if not source.strip():
            self._set_status("Clipboard has no graph fragment.")
            return
        try:
            _, sector, _ = parse_gwf_document(source)
        except ValueError as error:
            self._set_status(f"Cannot paste: {error}")
            return
        if in_place:
            # no geometry shift: the fragment keeps its source coordinates
            target = None
        else:
            if scene_pos is None:
                scene_pos = self.view.mapToScene(
                    self.view.viewport().rect().center()
                )
            target = scene_pos
        prepared = self.scene.prepare_paste_fragment(sector, target)
        count = len(prepared)
        if not count:
            self._set_status("Clipboard has no supported graph objects.")
            return
        self.undo_stack.push(CommandPasteObjects(self.scene, prepared))
        self._set_status(f"Pasted {count} objects.")

    def _copy_if_not_editing(self) -> None:
        if not self._label_editor_active():
            self.copy_selection()

    def _cut_if_not_editing(self) -> None:
        if not self._label_editor_active():
            self.cut_selection()

    def _paste_if_not_editing(self) -> None:
        if not self._label_editor_active():
            self.paste_at()

    def _paste_in_place(self) -> None:
        if not self._label_editor_active():
            self.paste_at(in_place=True)

    def _selected_nodes(self) -> list[GraphNode]:
        return [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphNode)
        ]

    def _edit_selected_object(self) -> None:
        if self._label_editor_active():
            return
        nodes = self._selected_nodes()
        if len(nodes) == 1:
            nodes[0].label.start_editing()
            return
        notes = [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphNote)
        ]
        if len(notes) == 1:
            self._edit_note(notes[0])
            return
        self._set_status("Select one node or note to edit.")

    def _edit_selected_content(self) -> None:
        if self._label_editor_active():
            return
        nodes = self._selected_nodes()
        if len(nodes) != 1:
            self._set_status("Select one node to edit its content.")
            return
        self._open_content_editor(nodes[0])

    def _select_related_selected(self) -> None:
        if self._label_editor_active():
            return
        nodes = self._selected_nodes()
        if len(nodes) != 1:
            self._set_status(
                "Select one node to select its incoming/outgoing nodes."
            )
            return
        self._select_related_nodes(nodes[0])

    def _copy_closure_of_selection(self) -> None:
        if not self._label_editor_active():
            self._copy_closed_fragment_of_selection()

    def _wrap_selection_shortcut(self) -> None:
        if self._label_editor_active():
            return
        if not self._selected_graph_objects():
            self._set_status("Select objects to wrap in a contour.")
            return
        self._wrap_selection_in_contour()

    def _reverse_selected_connector(self) -> None:
        if self._label_editor_active():
            return
        pairs = [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, GraphEdge) and item.gwf_tag == "pair"
        ]
        if len(pairs) != 1:
            self._set_status("Select one pair connector to reverse.")
            return
        self._swap_connector(pairs[0])

    def _creation_position(self) -> QPointF:
        position = self.view.last_scene_position()
        if position is None:
            position = self.view.mapToScene(self.view.viewport().rect().center())
        return position

    def _create_node_shortcut(self, gwf_type: str, prefix: str) -> None:
        if self._label_editor_active():
            return
        self._create_node_at(self._creation_position(), gwf_type, prefix)

    def _create_general_node_shortcut(self) -> None:
        self._create_node_shortcut("node/const/perm/general", "node")

    def _create_nrel_node_shortcut(self) -> None:
        self._create_node_shortcut("node/const/perm/relation", "nrel")

    def _create_rrel_node_shortcut(self) -> None:
        self._create_node_shortcut("node/const/attribute", "rrel")

    def _create_var_node_shortcut(self) -> None:
        self._create_node_shortcut("node/var/general_node", "node")

    def _add_note_shortcut(self) -> None:
        if self._label_editor_active():
            return
        self._add_note_at(self._creation_position())

    def save(self) -> None:
        if self.file_path is None:
            try:
                project_root = get_project_root()
            except ValueError as error:
                QMessageBox.warning(self, "Cannot save graph", str(error))
                return
            selected_path, _ = QFileDialog.getSaveFileName(
                self,
                "Save graph",
                str(project_root / "graph.gwf"),
                "GWF files (*.gwf)",
            )
            if not selected_path:
                return
            selected = Path(selected_path)
            if selected.suffix.lower() != ".gwf":
                selected = selected.with_suffix(".gwf")
            try:
                self.file_path = safe_path(project_root, str(selected))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Cannot save graph", str(error))
                return

        self._write_graph()

    def save_changes(self) -> bool:
        """Write the graph to its file without asking for a new path."""
        if self.file_path is None:
            return False
        return self._write_graph()

    def retarget_path(self, file_path: str | Path) -> None:
        """Follow a rename performed outside the editor."""
        self.file_path = Path(file_path)
        self.deleted_on_disk = False
        self.file_changed.emit(str(self.file_path))

    def detach_path(self) -> None:
        """The file disappeared; keep the content but forget the old path."""
        self.file_path = None
        self.deleted_on_disk = True
        self.file_changed.emit("")

    def _write_graph(self) -> bool:
        try:
            safe_file = safe_path(get_project_root(), str(self.file_path))
            content = self.scene.to_gwf()
            safe_file.write_text(content, encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as error:
            QMessageBox.warning(self, "Cannot save graph", str(error))
            return False
        self.file_path = safe_file
        self.deleted_on_disk = False
        self.file_changed.emit(str(safe_file))
        self._mark_modified(False)
        self._set_status(f"Saved {self.file_path.name}.")
        return True

    def _auto_save(self) -> None:
        if self._auto_save_pending():
            self._write_graph()

    def _auto_save_pending(self) -> bool:
        """True when the shared auto-save rule applies to this graph."""
        return (
            ConfigManager.get("auto_save")
            and self.file_path is not None
            and self.is_modified
        )

    def on_auto_save_changed(self, enabled: bool) -> None:
        """React to the shared text/graph auto-save setting."""
        if enabled and self._auto_save_pending():
            self.save_timer.start()
        else:
            self.save_timer.stop()

    def confirm_close(self) -> bool:
        """Ask to save pending changes before the tab is closed."""
        return self._confirm_unsaved("closing it")

    def _confirm_replace_current_graph(self) -> bool:
        return self._confirm_unsaved("replacing it")

    def _confirm_unsaved(self, action: str) -> bool:
        if not self.is_modified:
            return True
        answer = QMessageBox.warning(
            self,
            "Unsaved graph",
            f"Save changes to the current graph before {action}?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Save:
            self.save()
            return not self.is_modified
        return answer == QMessageBox.StandardButton.Discard

    def _label_editor_active(self) -> bool:
        """True, пока активно inplace-редактирование подписи узла."""
        focus_item = self.scene.focusItem()
        return bool(getattr(focus_item, "_editing", False))

    def _undo_if_not_editing(self) -> None:
        # Ctrl+Z внутри редактируемой подписи должен откатывать текст, а не
        # исполнения команд сцены.
        if self._label_editor_active():
            return
        self.undo_stack.undo()

    def _redo_if_not_editing(self) -> None:
        if self._label_editor_active():
            return
        self.undo_stack.redo()

    def _mark_modified(self, modified: bool = True) -> None:
        was_modified = self.is_modified
        self.is_modified = modified
        self.save_button.setEnabled(modified or self.file_path is None)
        title = "Save *" if modified else "Save"
        self.save_button.setText(title)
        if self._auto_save_pending():
            self.save_timer.start()
        else:
            self.save_timer.stop()
        if modified != was_modified:
            self.modified_changed.emit(modified)
