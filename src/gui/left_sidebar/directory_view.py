from PySide6.QtWidgets import (QTreeView, QFileSystemModel, QFrame, QWidget, QVBoxLayout, 
                               QHBoxLayout, QFileDialog, QLabel, QLineEdit,
                               QMessageBox, QMenu, QFileIconProvider)
from PySide6.QtCore import QPoint, QModelIndex, Qt, QEvent, QTimer, Signal
from PySide6.QtGui import QAction

from pathlib import Path

from src.gui.widgets import ElidedLabel, IconButton
from src.resources.icons import Icons
from src.core.signals import signals
from src.utils.config_manager import ConfigManager
from src.utils.file_manager import (
    FileOperationError,
    bind_file_signals,
    delete_path,
    rename_path,
    set_creation_base,
)
from src.utils.security import (
    validate_filename,
    safe_path,
    PathTraversalError,
    get_project_root,
)


class DirectoryTreeViewWidget(QFrame):
    def __init__(self, parent: QWidget | None = None, root_path: str | None = None):
        super().__init__(parent)

        self._project_selected = bool(root_path) and Path(root_path).is_dir()
        self._confirm_project_switch = None
        self._rename_source: Path | None = None
        self._edit_index = QModelIndex()
        self._suppress_focus_cancel = False

        ConfigManager.set("selected_file", ConfigManager.get("last_viewed_file"))
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.project_path = root_path
        self.dir_view = DirectoryTreeView(root_path=self.project_path)
        self.dir_view.rename_requested.connect(self._start_inline_rename)
        self.dir_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.dir_view.customContextMenuRequested.connect(self.on_tree_context_menu)
        self.dir_view.clicked.connect(self.on_selection_changed)
        self.dir_view.doubleClicked.connect(self.on_double_clicked)

        self.project_manage_layout = QVBoxLayout()
        self.project_manage_layout.setContentsMargins(8, 6, 8, 6)
        self.project_manage_layout.setSpacing(4)
        self.project_struct_manage_layout = QHBoxLayout()
        self.project_struct_manage_layout.setSpacing(4)
        self.project_manage_layout.addLayout(self.project_struct_manage_layout)

        self.project_dir_label = ElidedLabel(text=root_path or "")
        self.project_dir_label.setObjectName("TransparentLabel")
        
        self.select_project_dir_btn = IconButton(
            Icons.folder_search(), "Select project folder"
        )
        self.select_project_dir_btn.clicked.connect(self.select_project)
        
        self.project_struct_manage_layout.addWidget(self.select_project_dir_btn)

        self.project_manage_layout.addWidget(self.project_dir_label)

        self.project_empty_label = QLabel(
            "Project not selected — open a folder to start"
        )
        self.project_empty_label.setObjectName("TransparentLabel")
        self.project_empty_label.setWordWrap(True)
        self.project_empty_label.hide()
        self.project_manage_layout.addWidget(self.project_empty_label)

        self.main_layout.addLayout(self.project_manage_layout)
        self.main_layout.addWidget(self.dir_view)

        #------------------------------------------------------------------------------
        # Inline creation row: a line edit overlaid on the tree
        #------------------------------------------------------------------------------
        
        self.mk_dir_btn = IconButton(Icons.folder_add(), "New folder")
        self.project_struct_manage_layout.addWidget(self.mk_dir_btn)
        self.mk_dir_btn.clicked.connect(self.make_new_dir)

        self.mk_file_btn = IconButton(Icons.file_add(), "New file")
        self.project_struct_manage_layout.addWidget(self.mk_file_btn)
        self.mk_file_btn.clicked.connect(self.make_new_file)

        signals.theme_changed.connect(self._refresh_icons)

        self.name_edit = QLineEdit(self.dir_view.viewport())
        self.name_edit.setObjectName("inlineNameEdit")
        self.name_edit_status = False
        self.name_edit.hide()
        self.name_edit.returnPressed.connect(self.create_file_or_dir)
        self.name_edit.installEventFilter(self)
        self.creation_mode = None
        self._creation_base_path: Path | None = None
        self._context_target_index = QModelIndex()

        self.dir_view.viewport().installEventFilter(self)
        self.dir_view.verticalScrollBar().valueChanged.connect(
            self._position_name_edit
        )
        self.dir_view.horizontalScrollBar().valueChanged.connect(
            self._position_name_edit
        )
        self.dir_view.expanded.connect(lambda _index: self._position_name_edit())
        self.dir_view.collapsed.connect(lambda _index: self._position_name_edit())

        self.project_struct_manage_layout.addStretch(1)

        signals.create_file_act.connect(self.make_new_file)
        signals.create_dir_act.connect(self.make_new_dir)
        signals.select_project_requested.connect(self.select_project)
        bind_file_signals(signals)
        self._apply_project_state()

    def _refresh_icons(self, _theme: str) -> None:
        self.select_project_dir_btn.setIcon(Icons.folder_search())
        self.mk_dir_btn.setIcon(Icons.folder_add())
        self.mk_file_btn.setIcon(Icons.file_add())

    def on_tree_context_menu(self, point: QPoint):
        if not self._project_selected:
            return
        index = self.dir_view.indexAt(point)
        if index.isValid():
            item_path = Path(self.dir_view.tree_model.filePath(index))
            selected_dir = (
                item_path
                if self.dir_view.tree_model.isDir(index)
                else item_path.parent
            )
        else:
            try:
                selected_dir = get_project_root()
            except ValueError:
                return
        ConfigManager.set("selected_dir", str(selected_dir))
        self._context_target_index = index

        menu = ProjectContextMenu(tree = self.dir_view, index=index)

        menu.exec(self.dir_view.mapToGlobal(point))
        self._context_target_index = QModelIndex()

    def on_selection_changed(self, index) -> None:
        if not self.dir_view.tree_model.isDir(index):
            selected_file = Path(self.dir_view.tree_model.filePath(index))
            ConfigManager.set("selected_file", str(selected_file))
            ConfigManager.set("selected_dir", str(selected_file.parent))
        else:
            ConfigManager.set("selected_dir", self.dir_view.tree_model.filePath(index))

    def on_double_clicked(self, index) -> None:
        if not self.dir_view.tree_model.isDir(index):
            path = self.dir_view.tree_model.filePath(index)
            signals.selected_new_file.emit(path)
            ConfigManager.set("last_viewed_file", path)
            
    def set_project_switch_handler(self, handler) -> None:
        """Install a callback returning False to cancel a project switch."""
        self._confirm_project_switch = handler

    def _apply_project_state(self) -> None:
        self._project_selected = bool(self.project_path) and Path(
            self.project_path
        ).is_dir()
        self.mk_file_btn.setEnabled(self._project_selected)
        self.mk_dir_btn.setEnabled(self._project_selected)
        self.project_empty_label.setVisible(not self._project_selected)
        if self._project_selected:
            self.project_dir_label.setText(self.project_path)
        else:
            self.project_dir_label.setText("Project not selected")

    def select_project(self) -> None:
        new_folder = QFileDialog.getExistingDirectory(
            self,
            caption="Select project folder",
            dir=".",
            options=QFileDialog.Option.ShowDirsOnly
        )
        if not new_folder:
            return
        new_folder = str(Path(new_folder).resolve())
        current = (
            str(Path(self.project_path).resolve()) if self.project_path else ""
        )
        if new_folder == current:
            return
        if (
            self._confirm_project_switch is not None
            and not self._confirm_project_switch()
        ):
            return
        ConfigManager.set("project_dir", new_folder)
        ConfigManager.set("selected_dir", "")
        ConfigManager.set("selected_file", "")
        self.project_path = new_folder
        self._apply_project_state()
        signals.selected_new_project_folder.emit(new_folder)
        signals.project_files_changed.emit()

    def make_new_file(self) -> None:
        self._start_inline_creation("file", "New file name…")

    def make_new_dir(self) -> None:
        self._start_inline_creation("folder", "New folder name…")

    def _start_inline_creation(self, mode: str, placeholder: str) -> None:
        """Show the inline name row below the selected folder."""
        if not self._project_selected:
            self.select_project()
            if not self._project_selected:
                return
        base = self._target_dir_for_creation()
        if base is None:
            return
        self.creation_mode = mode
        self._rename_source = None
        self._edit_index = QModelIndex()
        target = self._target_index_for_creation()
        self._context_target_index = QModelIndex()
        if target.isValid():
            self.dir_view.setCurrentIndex(target)
        self._creation_base_path = base
        self.name_edit_status = True
        self.name_edit.clear()
        self.name_edit.setPlaceholderText(placeholder)
        self.name_edit.setToolTip("Enter to create · Esc to cancel")
        self._position_name_edit()
        self.name_edit.show()
        self.name_edit.raise_()
        self.name_edit.setFocus()

    def _target_index_for_creation(self) -> QModelIndex:
        """Return the folder row that new items should be created in."""
        index = self._context_target_index
        if not index.isValid():
            index = self.dir_view.currentIndex()
        if not index.isValid():
            return self.dir_view.rootIndex()
        if self.dir_view.tree_model.isDir(index):
            return index
        parent = index.parent()
        return parent if parent.isValid() else self.dir_view.rootIndex()

    def _target_dir_for_creation(self) -> Path | None:
        try:
            root = get_project_root()
        except ValueError:
            return None
        index = self._target_index_for_creation()
        if index.isValid():
            try:
                path = Path(self.dir_view.tree_model.filePath(index))
                path.resolve().relative_to(root)
                if path.is_dir():
                    return path
            except (OSError, ValueError):
                pass
        return root

    def _edit_target_index(self) -> QModelIndex:
        """Row the inline editor is attached to (creation or rename)."""
        if self._edit_index.isValid():
            return self._edit_index
        return self._target_index_for_creation()

    def _position_name_edit(self) -> None:
        """Keep the inline row attached to its folder while the tree moves."""
        if not self.name_edit_status or not self._project_selected:
            return

        view = self.dir_view
        index = self._edit_target_index()
        if index.isValid() and view.tree_model.isDir(index) and index != view.rootIndex():
            if not view.isExpanded(index):
                view.expand(index)
        view.scrollTo(index)

        rect = view.visualRect(index)
        viewport = view.viewport()
        indent = view.indentation() if index.isValid() else 0
        x = 0
        y = rect.bottom() + 1 if rect.height() else 0
        width = viewport.width()
        height = max(view.sizeHintForRow(0), 24)
        self.name_edit.setTextMargins(indent, 0, 0, 0)
        self.name_edit.setGeometry(x, y, width, height)
        self.name_edit.raise_()

    def _cancel_inline_creation(self) -> None:
        self.name_edit_status = False
        self._creation_base_path = None
        self._context_target_index = QModelIndex()
        self._rename_source = None
        self._edit_index = QModelIndex()
        self.name_edit.hide()

    def create_file_or_dir(self) -> None:
        if self.creation_mode == "rename":
            self._commit_rename()
            return
        name = self.name_edit.text()
        error = self._new_name_error(name, self._creation_base_path)
        if error is not None:
            self._show_inline_error(error)
            return
        self.name_edit_status = False
        self.name_edit.hide()
        set_creation_base(self._creation_base_path)
        if self.creation_mode == "folder":
            signals.execute_create_dir.emit(name)
        elif self.creation_mode == "file":
            signals.execute_create_file.emit(name)
        set_creation_base(None)
        self._creation_base_path = None
        self._context_target_index = QModelIndex()

    def _new_name_error(self, name: str, base: Path | None) -> str | None:
        """Return a message when the inline name cannot be created."""
        kind = "folder" if self.creation_mode == "folder" else "file"
        stripped = name.strip()
        if not stripped:
            return f"Enter a name for the new {kind}."
        if not validate_filename(stripped):
            return f"“{stripped}” is not a valid {kind} name."
        try:
            destination = safe_path(base or get_project_root(), stripped)
        except (PathTraversalError, ValueError):
            return f"“{stripped}” is not a valid {kind} name."
        if destination.exists():
            return f"“{stripped}” already exists in this folder."
        return None

    def _show_inline_error(self, message: str) -> None:
        """Report a validation error without closing the inline name row."""
        kind = "folder" if self.creation_mode == "folder" else "file"
        # The dialog steals focus; do not let the focus-out handler cancel the
        # row while it is open.
        self._suppress_focus_cancel = True
        try:
            QMessageBox.warning(self, f"Create {kind}", message)
        finally:
            self._suppress_focus_cancel = False
        self.name_edit.show()
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _start_inline_rename(self, index) -> None:
        """Rename through the same inline row used for creation."""
        if not self._project_selected or not index.isValid():
            return
        model = self.dir_view.tree_model
        if index == self.dir_view.rootIndex():
            return
        source = Path(model.filePath(index))
        try:
            source.resolve().relative_to(get_project_root())
        except (OSError, ValueError):
            return
        self.creation_mode = "rename"
        self._rename_source = source
        self._edit_index = index
        self._creation_base_path = None
        self.name_edit_status = True
        self.name_edit.setText(source.name)
        self.name_edit.setPlaceholderText("New name…")
        self.name_edit.setToolTip("Enter to rename · Esc to cancel")
        self._position_name_edit()
        self.name_edit.show()
        self.name_edit.raise_()
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _commit_rename(self) -> None:
        source = self._rename_source
        if source is None:
            self._cancel_inline_creation()
            return
        new_name = self.name_edit.text().strip()
        if not new_name or new_name == source.name:
            self._cancel_inline_creation()
            return
        try:
            new_path = rename_path(source, new_name)
        except (FileOperationError, PathTraversalError, OSError, ValueError) as error:
            self._suppress_focus_cancel = True
            try:
                QMessageBox.warning(self, "Rename failed", str(error))
            finally:
                self._suppress_focus_cancel = False
            self.name_edit.setFocus()
            self.name_edit.selectAll()
            return
        self._cancel_inline_creation()
        signals.project_path_renamed.emit(str(source), str(new_path))
        signals.status_message.emit(
            f"Renamed “{source.name}” to “{new_path.name}”"
        )
        signals.project_files_changed.emit()

    def eventFilter(self, obj, event):
        if obj is self.name_edit:
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self._cancel_inline_creation()
                return True
            if (
                event.type() == QEvent.Type.FocusOut
                and self.name_edit_status
                and not self._suppress_focus_cancel
            ):
                # Enter already finishes creation; a click elsewhere cancels.
                QTimer.singleShot(0, self._cancel_after_focus_out)
        elif obj is self.dir_view.viewport():
            if event.type() == QEvent.Type.Resize:
                self._position_name_edit()
        return super().eventFilter(obj, event)

    def _cancel_after_focus_out(self) -> None:
        if self._suppress_focus_cancel:
            return
        if self.name_edit_status and not self.name_edit.hasFocus():
            self._cancel_inline_creation()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.name_edit_status:
            self._cancel_inline_creation()
            
        super().keyPressEvent(event)


class DirectoryTreeView(QTreeView):
    rename_requested = Signal(QModelIndex)

    def __init__(self, root_path: str | None = None):
        super().__init__()
        self.root_path = root_path
        self.tree_model = QFileSystemModel()
        self.tree_model.setIconProvider(QFileIconProvider())
        self.tree_model.setReadOnly(True)
        self.tree_model.fileRenamed.connect(
            lambda *_args: signals.project_files_changed.emit()
        )

        self.setModel(self.tree_model)
        if root_path:
            self.tree_model.setRootPath(root_path)
            self.setRootIndex(self.tree_model.index(root_path))
        else:
            self.setRootIndex(QModelIndex())
        for column in range(1, self.model().columnCount()):
            self.setColumnHidden(column, True)
        self.setHeaderHidden(True)
        self.setAnimated(True)
        self.setMouseTracking(True)
        self.setToolTip("Double-click a file to open it")
        signals.selected_new_project_folder.connect(self.update_project_dir)

    def update_project_dir(self, new_path):
        self.clearSelection()
        if not new_path:
            self.root_path = ""
            self.setRootIndex(QModelIndex())
            return
        self.tree_model.setRootPath(new_path)
        self.setRootIndex(self.tree_model.index(new_path))
        self.root_path = new_path
        # Clear selection to avoid stale indices
        self.setCurrentIndex(self.model().index(new_path))

    def mouseMoveEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            path = self.tree_model.filePath(index)
            kind = "Folder" if self.tree_model.isDir(index) else "File"
            self.setToolTip(f"{kind}: {path}")
        else:
            self.setToolTip("Double-click a file to open it")
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F2:
            current_index = self.currentIndex()
            if current_index.isValid():
                self.rename_requested.emit(current_index)

        if event.key() == Qt.Key.Key_Delete:
            current_index = self.currentIndex()
            if current_index.isValid():
                self._delete_index(current_index)

        super().keyPressEvent(event)

    def _delete_index(self, index: QModelIndex) -> None:
        path_str = self.tree_model.filePath(index)
        try:
            path = safe_path(get_project_root(), path_str)
        except (PathTraversalError, ValueError) as e:
            QMessageBox.critical(self.window(), "Security error", str(e))
            return

        reply = QMessageBox.question(
            self.window(),
            "Delete",
            f"Delete “{Path(path_str).name}”?\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_path(path)
        except FileOperationError as e:
            QMessageBox.critical(
                self.window(),
                "Delete failed",
                str(e),
            )
        else:
            signals.project_path_deleted.emit(str(path))
            signals.status_message.emit(f"Deleted “{Path(path_str).name}”")
            signals.project_files_changed.emit()

    def mouseDoubleClickEvent(self, event):
            index = self.indexAt(event.position().toPoint())
            if not index.isValid():
                return
            
            if self.tree_model.isDir(index):
                if self.isExpanded(index):
                    self.collapse(index)
                else:
                    self.expand(index)
            else:
                self.doubleClicked.emit(index)
    

class ProjectContextMenu(QMenu):
    def __init__(self, tree: DirectoryTreeView, index: QModelIndex):
        super().__init__()
        self.tree = tree
        self.index = index
        self.model = tree.tree_model

        self.target_path = self.model.filePath(index) if self.index.isValid() else None
        self.is_directory = self.model.isDir(index) if self.index.isValid() else False

        self.setObjectName("ContextMenu")
        self._build_menu()

    def _build_menu(self):
        create_file_act = QAction("New File", self)
        create_file_act.setToolTip("Create a file in the selected folder")
        create_file_act.triggered.connect(self._create_file_act)
        self.addAction(create_file_act)

        create_dir_act = QAction("New Folder", self)
        create_dir_act.setToolTip("Create a folder in the selected folder")
        create_dir_act.triggered.connect(self._create_dir_act)
        self.addAction(create_dir_act)

        if self.target_path:
            self.addSeparator()

            if not self.is_directory:
                add_file_to_context = self.addAction(
                    "Add file to conversation"
                )
                add_file_to_context.triggered.connect(
                    lambda: signals.add_file_to_context.emit(
                        str(self.target_path)
                    )
                )
                self.addSeparator()
            delete_act = QAction("Delete", self)
            delete_act.setShortcut("Del")
            delete_act.triggered.connect(self._delete_act)
            self.addAction(delete_act)

            rename_act = QAction("Rename", self)
            rename_act.setShortcut("F2")
            rename_act.triggered.connect(self._rename_act)
            self.addAction(rename_act)


    def _create_file_act(self):
        signals.create_file_act.emit()

    def _create_dir_act(self):
        signals.create_dir_act.emit()

    def _rename_act(self):
        if self.index.isValid():
            self.tree.rename_requested.emit(self.index)

    def _delete_act(self):
        path_str = self.target_path
        try:
            path = safe_path(get_project_root(), path_str)
        except (PathTraversalError, ValueError) as e:
            QMessageBox.critical(self.window(), "Security error", str(e))
            return
        
        reply = QMessageBox.question(
            self.window(),
            "Delete",
            f"Delete “{Path(path_str).name}”?\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_path(path)
        except FileOperationError as e:
            QMessageBox.critical(
                self.window(),
                "Delete failed",
                str(e),
            )
        else:
            signals.project_path_deleted.emit(str(path))
            signals.status_message.emit(f"Deleted “{Path(path_str).name}”")
            signals.project_files_changed.emit()
