"""Hierarchical artist layer tree."""
from __future__ import annotations

from typing import Dict, Optional

from matplotlib.artist import Artist
from matplotlib.figure import Figure
from qtpy import QtCore, QtWidgets

from ..identity import ArtistPath, build_layer_entries, resolve_path


class LayerTree(QtWidgets.QTreeWidget):
    artistSelected = QtCore.Signal(object)  # Optional[Artist]
    visibilityToggled = QtCore.Signal(object, bool)  # Artist, visible
    zorderChanged = QtCore.Signal(object, float)  # Artist, zorder

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["Artist", "Vis", "z"])
        self.setColumnWidth(0, 220)
        self.setColumnWidth(1, 36)
        self.setColumnWidth(2, 48)
        self._fig: Optional[Figure] = None
        self._item_by_path_key: Dict[str, QtWidgets.QTreeWidgetItem] = {}
        self.itemSelectionChanged.connect(self._on_selection)
        self.itemChanged.connect(self._on_item_changed)
        self._block = False


    def set_figure(self, fig: Figure) -> None:
        self._fig = fig
        self.rebuild()


    def rebuild(self) -> None:
        if self._fig is None:
            self.clear()
            return
        self._block = True
        self.clear()
        self._item_by_path_key.clear()
        parent_stack: Dict[int, QtWidgets.QTreeWidgetItem] = {}
        for path, artist, label, depth in build_layer_entries(self._fig):
            item = QtWidgets.QTreeWidgetItem([label, "", str(int(artist.get_zorder()) if hasattr(artist, "get_zorder") else 0)])
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
            visible = artist.get_visible() if hasattr(artist, "get_visible") else True
            item.setCheckState(1, QtCore.Qt.Checked if visible else QtCore.Qt.Unchecked)
            item.setData(0, QtCore.Qt.UserRole, path.to_key())
            if depth == 0:
                self.addTopLevelItem(item)
            else:
                parent = parent_stack.get(depth - 1)
                if parent is None:
                    self.addTopLevelItem(item)
                else:
                    parent.addChild(item)
            parent_stack[depth] = item
            # Clear deeper parents
            for d in list(parent_stack.keys()):
                if d > depth:
                    del parent_stack[d]
            ## END for d in list(parent_stack.keys())...
            self._item_by_path_key[path.to_key()] = item
        ## END for path, artist, label, depth in build_layer_entries(self._fig)...
        self.expandToDepth(1)
        self._block = False


    def select_path(self, path: Optional[ArtistPath]) -> None:
        if path is None:
            self.clearSelection()
            return
        item = self._item_by_path_key.get(path.to_key())
        if item is None:
            return
        self._block = True
        self.setCurrentItem(item)
        self._block = False


    def _path_from_item(self, item: QtWidgets.QTreeWidgetItem) -> Optional[ArtistPath]:
        key = item.data(0, QtCore.Qt.UserRole)
        if not key:
            return None
        return ArtistPath.from_key(str(key))


    def _on_selection(self) -> None:
        if self._block or self._fig is None:
            return
        items = self.selectedItems()
        if not items:
            self.artistSelected.emit(None)
            return
        path = self._path_from_item(items[0])
        if path is None:
            return
        try:
            artist = resolve_path(self._fig, path, strict=False)
        except Exception:
            artist = None
        self.artistSelected.emit(artist)


    def _on_item_changed(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if self._block or self._fig is None or column != 1:
            return
        path = self._path_from_item(item)
        if path is None:
            return
        artist = resolve_path(self._fig, path, strict=False)
        if artist is None:
            return
        visible = item.checkState(1) == QtCore.Qt.Checked
        self.visibilityToggled.emit(artist, visible)
