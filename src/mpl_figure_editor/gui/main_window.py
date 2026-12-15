"""Main Qt window for the matplotlib figure editor."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from matplotlib.artist import Artist
from matplotlib.figure import Figure
from qtpy import QtCore, QtGui, QtWidgets

from ..identity import path_for_artist
from ..ops import SetVisible
from ..session import EditSession
from .canvas_host import CanvasHost
from .layer_tree import LayerTree
from .property_panel import PropertyPanel


class FigureEditorWindow(QtWidgets.QMainWindow):
    """Graphic editor: canvas + layers + properties + export actions."""

    def __init__(self, fig: Figure, session: Optional[EditSession] = None, parent=None):
        super().__init__(parent)
        self.fig = fig
        self.session = session or EditSession()
        self.setWindowTitle("mpl_figure_editor")
        self.resize(1280, 800)

        self._canvas_host = CanvasHost(fig, self.session)
        self.setCentralWidget(self._canvas_host)

        self._layer_tree = LayerTree()
        self._layer_dock = QtWidgets.QDockWidget("Layers", self)
        self._layer_dock.setWidget(self._layer_tree)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self._layer_dock)

        self._props = PropertyPanel(fig, self.session)
        self._prop_dock = QtWidgets.QDockWidget("Properties", self)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._props)
        self._prop_dock.setWidget(scroll)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self._prop_dock)

        self._op_list = QtWidgets.QListWidget()
        self._op_dock = QtWidgets.QDockWidget("Edit history", self)
        self._op_dock.setWidget(self._op_list)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self._op_dock)

        self._build_menus()
        self._build_toolbar()
        self._wire()
        self._layer_tree.set_figure(fig)
        self._refresh_history()
        self.session.add_listener(self._on_session_changed)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction("Save session…", self._save_session, "Ctrl+S")
        file_menu.addAction("Load session…", self._load_session, "Ctrl+O")
        file_menu.addSeparator()
        file_menu.addAction("Export figure…", self._export_figure, "Ctrl+E")
        file_menu.addSeparator()
        file_menu.addAction("Copy apply_edits Python", self._copy_python, "Ctrl+Shift+C")
        file_menu.addAction("Save apply_edits.py…", self._save_python)
        file_menu.addSeparator()
        file_menu.addAction("Close", self.close, "Ctrl+W")

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction("Undo", self._undo, "Ctrl+Z")
        edit_menu.addAction("Redo", self._redo, "Ctrl+Y")
        edit_menu.addSeparator()
        edit_menu.addAction("Delete selected", self._delete_selected, "Delete")

        view_menu = self.menuBar().addMenu("&View")
        self._lock_size_action = QtWidgets.QAction("Lock figure size", self)
        self._lock_size_action.setCheckable(True)
        self._lock_size_action.setToolTip("When locked, figsize stays fixed and the canvas scrolls; when unlocked, the figure fits the editor window.")
        self._lock_size_action.toggled.connect(self._on_lock_size_action)
        view_menu.addAction(self._lock_size_action)

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("Main")
        tb.addAction("Undo", self._undo)
        tb.addAction("Redo", self._redo)
        tb.addSeparator()
        tb.addAction(self._lock_size_action)
        tb.addSeparator()
        tb.addAction("Copy Python", self._copy_python)
        tb.addAction("Save session", self._save_session)
        tb.addAction("Export figure", self._export_figure)

    def _wire(self) -> None:
        self._canvas_host.selectionChanged.connect(self._on_canvas_selection)
        self._canvas_host.sizeLockChanged.connect(self._on_canvas_size_lock_changed)
        self._canvas_host.figureGeometryChanged.connect(self._props.refresh_fig_size_field)
        self._layer_tree.artistSelected.connect(self._on_tree_selection)
        self._layer_tree.visibilityToggled.connect(self._on_visibility_toggled)
        self._props.sizeLockToggled.connect(self._on_props_size_lock_toggled)
        self._props.figureSizeEdited.connect(self._on_figure_size_edited)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        step = 4.0
        if event.modifiers() & QtCore.Qt.ShiftModifier:
            step = 12.0
        key = event.key()
        if key == QtCore.Qt.Key_Left:
            self._canvas_host.nudge_selected(-step, 0)
            return
        if key == QtCore.Qt.Key_Right:
            self._canvas_host.nudge_selected(step, 0)
            return
        if key == QtCore.Qt.Key_Up:
            self._canvas_host.nudge_selected(0, step)
            return
        if key == QtCore.Qt.Key_Down:
            self._canvas_host.nudge_selected(0, -step)
            return
        super().keyPressEvent(event)

    def _on_canvas_selection(self, artist: Optional[Artist]) -> None:
        self._props.set_artist(artist)
        if artist is None:
            self._layer_tree.select_path(None)
            return
        try:
            self._layer_tree.select_path(path_for_artist(self.fig, artist))
        except Exception:
            pass

    def _on_tree_selection(self, artist: Optional[Artist]) -> None:
        self._canvas_host.select_artist(artist)
        self._props.set_artist(artist)

    def _on_visibility_toggled(self, artist: Artist, visible: bool) -> None:
        old = bool(artist.get_visible())
        if old == visible:
            return
        path = path_for_artist(self.fig, artist)
        self.session.record(SetVisible(path=path, old_value=old, new_value=visible), apply_to=self.fig)
        self.fig.canvas.draw_idle()

    def _on_session_changed(self) -> None:
        self._refresh_history()
        self._layer_tree.rebuild()
        self._canvas_host.sync_locked_canvas_size()
        self._props.refresh_fig_size_field()
        self.statusBar().showMessage(f"{len(self.session)} edit(s)", 2000)


    def _set_size_locked(self, locked: bool) -> None:
        self._canvas_host.set_size_locked(locked)
        self._sync_lock_ui(self._canvas_host.is_size_locked())
        if not locked:
            self._props.refresh_fig_size_field()


    def _sync_lock_ui(self, locked: bool) -> None:
        self._lock_size_action.blockSignals(True)
        self._lock_size_action.setChecked(locked)
        self._lock_size_action.blockSignals(False)
        self._props.set_size_locked(locked)


    def _on_lock_size_action(self, checked: bool) -> None:
        self._set_size_locked(bool(checked))


    def _on_props_size_lock_toggled(self, locked: bool) -> None:
        self._set_size_locked(bool(locked))


    def _on_canvas_size_lock_changed(self, locked: bool) -> None:
        self._sync_lock_ui(bool(locked))
        if not locked:
            self._props.refresh_fig_size_field()


    def _on_figure_size_edited(self) -> None:
        self._canvas_host.sync_locked_canvas_size()
        self._props.refresh_fig_size_field()


    def _refresh_history(self) -> None:
        self._op_list.clear()
        for i, op in enumerate(self.session.operations):
            prop = f".{op.prop}" if op.prop else ""
            self._op_list.addItem(f"{i+1}. {op.op}{prop}  {op.path.to_key()}")
        ## END for i, op in enumerate(self.session.operations)...

    def _undo(self) -> None:
        self.session.undo(self.fig)
        self.fig.canvas.draw_idle()
        self._canvas_host.sync_locked_canvas_size()
        self._props.set_artist(self._canvas_host.selected)
        self._props.refresh_fig_size_field()

    def _redo(self) -> None:
        self.session.redo(self.fig)
        self.fig.canvas.draw_idle()
        self._canvas_host.sync_locked_canvas_size()
        self._props.set_artist(self._canvas_host.selected)
        self._props.refresh_fig_size_field()

    def _delete_selected(self) -> None:
        from ..ops import DeleteArtist
        artist = self._canvas_host.selected
        if artist is None or artist is self.fig:
            return
        path = path_for_artist(self.fig, artist)
        self.session.record(DeleteArtist(path=path), apply_to=self.fig)
        self._canvas_host.select_artist(None)
        self._layer_tree.rebuild()
        self.fig.canvas.draw_idle()

    def _copy_python(self) -> None:
        code = self.session.to_python()
        QtWidgets.QApplication.clipboard().setText(code)
        self.statusBar().showMessage("Copied apply_edits() to clipboard", 3000)

    def _save_python(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save apply_edits.py", "apply_edits.py", "Python (*.py)")
        if not path:
            return
        Path(path).write_text(self.session.to_python(), encoding="utf-8")
        self.statusBar().showMessage(f"Wrote {path}", 3000)

    def _save_session(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save session", "edits.mfe.json", "MFE session (*.mfe.json *.json)")
        if not path:
            return
        self.session.save(path)
        self.statusBar().showMessage(f"Saved session {path}", 3000)

    def _load_session(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load session", "", "MFE session (*.mfe.json *.json)")
        if not path:
            return
        loaded = EditSession.load(path)
        # Replace ops and apply
        self.session.clear()
        for op in loaded.operations:
            self.session.record(op, apply_to=self.fig)
        ## END for op in loaded.operations...
        self._layer_tree.rebuild()
        self.fig.canvas.draw_idle()

    def _export_figure(self) -> None:
        path, selected = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export figure", "figure.png",
            "PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;All (*.*)",
        )
        if not path:
            return
        self.fig.savefig(path, bbox_inches="tight")
        self.statusBar().showMessage(f"Exported {path}", 3000)
