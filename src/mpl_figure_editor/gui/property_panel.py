"""Property editors for the selected matplotlib artist."""
from __future__ import annotations

from typing import Any, Callable, Optional

from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.collections import Collection
from matplotlib.figure import Figure
from matplotlib.legend import Legend
from matplotlib.lines import Line2D
from matplotlib.text import Text
from qtpy import QtCore, QtGui, QtWidgets

from ..identity import path_for_artist
from ..ops import SetFigureSize, SetProp, SetVisible, SetZorder, get_prop
from ..session import EditSession


class PropertyPanel(QtWidgets.QWidget):
    """Form of editors bound to the current selection."""

    sizeLockToggled = QtCore.Signal(bool)
    figureSizeEdited = QtCore.Signal()

    def __init__(self, fig: Figure, session: EditSession, parent=None):
        super().__init__(parent)
        self.fig = fig
        self.session = session
        self._artist: Optional[Artist] = None
        self._block = False

        self._form = QtWidgets.QFormLayout(self)
        self._path_label = QtWidgets.QLabel("—")
        self._path_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self._form.addRow("Path", self._path_label)

        self._vis = QtWidgets.QCheckBox("Visible")
        self._vis.stateChanged.connect(self._on_visible)
        self._form.addRow(self._vis)

        self._zorder = QtWidgets.QDoubleSpinBox()
        self._zorder.setRange(-1e6, 1e6)
        self._zorder.setDecimals(1)
        self._zorder.valueChanged.connect(self._on_zorder)
        self._form.addRow("zorder", self._zorder)

        # Text props
        self._text = QtWidgets.QLineEdit()
        self._text.editingFinished.connect(lambda: self._commit_prop("text", self._text.text()))
        self._fontsize = QtWidgets.QDoubleSpinBox()
        self._fontsize.setRange(1, 200)
        self._fontsize.setDecimals(1)
        self._fontsize.valueChanged.connect(lambda v: self._commit_prop("fontsize", float(v)))
        self._fontweight = QtWidgets.QComboBox()
        self._fontweight.addItems(["normal", "bold", "light", "heavy"])
        self._fontweight.currentTextChanged.connect(lambda t: self._commit_prop("fontweight", t))
        self._color = QtWidgets.QLineEdit()
        self._color.editingFinished.connect(lambda: self._commit_prop("color", self._color.text()))
        self._ha = QtWidgets.QComboBox()
        self._ha.addItems(["left", "center", "right"])
        self._ha.currentTextChanged.connect(lambda t: self._commit_prop("ha", t))
        self._va = QtWidgets.QComboBox()
        self._va.addItems(["bottom", "center", "top", "baseline"])
        self._va.currentTextChanged.connect(lambda t: self._commit_prop("va", t))
        self._rotation = QtWidgets.QDoubleSpinBox()
        self._rotation.setRange(-360, 360)
        self._rotation.valueChanged.connect(lambda v: self._commit_prop("rotation", float(v)))

        self._form.addRow("text", self._text)
        self._form.addRow("fontsize", self._fontsize)
        self._form.addRow("fontweight", self._fontweight)
        self._form.addRow("color", self._color)
        self._form.addRow("ha", self._ha)
        self._form.addRow("va", self._va)
        self._form.addRow("rotation", self._rotation)

        # Line props
        self._linewidth = QtWidgets.QDoubleSpinBox()
        self._linewidth.setRange(0, 50)
        self._linewidth.setDecimals(2)
        self._linewidth.valueChanged.connect(lambda v: self._commit_prop("linewidth", float(v)))
        self._linestyle = QtWidgets.QComboBox()
        self._linestyle.addItems(["-", "--", "-.", ":", "None"])
        self._linestyle.currentTextChanged.connect(lambda t: self._commit_prop("linestyle", t))
        self._alpha = QtWidgets.QDoubleSpinBox()
        self._alpha.setRange(0, 1)
        self._alpha.setSingleStep(0.05)
        self._alpha.setDecimals(2)
        self._alpha.valueChanged.connect(lambda v: self._commit_prop("alpha", float(v)))
        self._form.addRow("linewidth", self._linewidth)
        self._form.addRow("linestyle", self._linestyle)
        self._form.addRow("alpha", self._alpha)

        # Axes / figure
        self._axes_pos = QtWidgets.QLineEdit()
        self._axes_pos.setPlaceholderText("x0, y0, w, h")
        self._axes_pos.editingFinished.connect(self._on_axes_pos)
        self._fig_size = QtWidgets.QLineEdit()
        self._fig_size.setPlaceholderText("width, height [, dpi]")
        self._fig_size.editingFinished.connect(self._on_fig_size)
        self._lock_size = QtWidgets.QCheckBox("Lock figure size")
        self._lock_size.setToolTip("When locked, figsize stays fixed and the canvas scrolls; when unlocked, the figure fits the editor window.")
        self._lock_size.toggled.connect(self._on_lock_size_toggled)
        self._form.addRow("axes position", self._axes_pos)
        self._form.addRow("figure size", self._fig_size)
        self._form.addRow(self._lock_size)

        self._tick_labelsize = QtWidgets.QDoubleSpinBox()
        self._tick_labelsize.setRange(1, 200)
        self._tick_labelsize.valueChanged.connect(self._on_tick_labelsize)
        self._form.addRow("tick labelsize", self._tick_labelsize)

        self._set_enabled_groups(None)

    def set_artist(self, artist: Optional[Artist]) -> None:
        self._artist = artist
        self._block = True
        if artist is None:
            self._path_label.setText("—")
            self._set_enabled_groups(None)
            self._block = False
            return
        try:
            path = path_for_artist(self.fig, artist)
            self._path_label.setText(path.to_key() or "(figure)")
        except Exception as exc:
            self._path_label.setText(f"<unresolved: {exc}>")

        self._vis.setChecked(bool(artist.get_visible()) if hasattr(artist, "get_visible") else True)
        if hasattr(artist, "get_zorder"):
            self._zorder.setValue(float(artist.get_zorder()))

        if isinstance(artist, Text):
            self._text.setText(artist.get_text() or "")
            self._fontsize.setValue(float(artist.get_fontsize()))
            fw = artist.get_fontweight()
            idx = self._fontweight.findText(str(fw))
            if idx >= 0:
                self._fontweight.setCurrentIndex(idx)
            self._color.setText(self._color_to_str(artist.get_color()))
            self._ha.setCurrentText(artist.get_ha())
            self._va.setCurrentText(artist.get_va())
            self._rotation.setValue(float(artist.get_rotation()))
        if isinstance(artist, (Line2D, Collection)):
            try:
                self._linewidth.setValue(float(artist.get_linewidth() if not callable(getattr(artist, "get_linewidth", None)) else (artist.get_linewidth()[0] if hasattr(artist.get_linewidth(), "__len__") else artist.get_linewidth())))
            except Exception:
                pass
            try:
                ls = artist.get_linestyle()
                if isinstance(ls, (list, tuple)):
                    ls = ls[0] if ls else "-"
                self._linestyle.setCurrentText(str(ls))
            except Exception:
                pass
            try:
                a = artist.get_alpha()
                if a is not None:
                    self._alpha.setValue(float(a))
            except Exception:
                pass
            try:
                self._color.setText(self._color_to_str(artist.get_color() if hasattr(artist, "get_color") else artist.get_facecolor()))
            except Exception:
                pass
        if isinstance(artist, Axes):
            p = artist.get_position()
            self._axes_pos.setText(f"{p.x0:.4f}, {p.y0:.4f}, {p.width:.4f}, {p.height:.4f}")
            self._tick_labelsize.setValue(float(artist.xaxis.get_ticklabels()[0].get_fontsize()) if artist.xaxis.get_ticklabels() else 10)
        self._refresh_fig_size_field()

        self._set_enabled_groups(artist)
        self._block = False


    def set_size_locked(self, locked: bool) -> None:
        """Sync the lock checkbox without emitting sizeLockToggled."""
        self._block = True
        self._lock_size.setChecked(bool(locked))
        self._block = False


    def refresh_fig_size_field(self) -> None:
        """Update the figure-size text from the live figure (e.g. after fit-mode resize)."""
        self._block = True
        self._refresh_fig_size_field()
        self._block = False


    def _refresh_fig_size_field(self) -> None:
        w, h = self.fig.get_size_inches()
        self._fig_size.setText(f"{w:.3f}, {h:.3f}, {self.fig.dpi:.0f}")

    def _set_enabled_groups(self, artist: Optional[Artist]) -> None:
        is_text = isinstance(artist, Text)
        is_line = isinstance(artist, (Line2D, Collection))
        is_ax = isinstance(artist, Axes)
        is_fig = artist is self.fig or isinstance(artist, Figure)
        for w in (self._text, self._fontsize, self._fontweight, self._ha, self._va, self._rotation):
            w.setEnabled(is_text)
        ## END for w in ...
        self._color.setEnabled(is_text or is_line)
        for w in (self._linewidth, self._linestyle, self._alpha):
            w.setEnabled(is_line)
        ## END for w in ...
        self._axes_pos.setEnabled(is_ax)
        self._tick_labelsize.setEnabled(is_ax)
        self._fig_size.setEnabled(True)
        self._lock_size.setEnabled(True)
        self._vis.setEnabled(artist is not None and not is_fig)
        self._zorder.setEnabled(artist is not None and not is_fig)

    @staticmethod
    def _color_to_str(c: Any) -> str:
        if isinstance(c, str):
            return c
        try:
            from matplotlib.colors import to_hex
            return to_hex(c)
        except Exception:
            return str(c)

    def _commit_prop(self, prop: str, value: Any) -> None:
        if self._block or self._artist is None:
            return
        try:
            old = get_prop(self._artist, prop)
        except Exception:
            return
        if old == value:
            return
        path = path_for_artist(self.fig, self._artist)
        op = SetProp(path=path, prop=prop, old_value=old, new_value=value)
        self.session.record(op, apply_to=self.fig)
        self.fig.canvas.draw_idle()

    def _on_visible(self, state: int) -> None:
        if self._block or self._artist is None:
            return
        visible = state == QtCore.Qt.Checked
        old = bool(self._artist.get_visible())
        if old == visible:
            return
        path = path_for_artist(self.fig, self._artist)
        self.session.record(SetVisible(path=path, old_value=old, new_value=visible), apply_to=self.fig)
        self.fig.canvas.draw_idle()

    def _on_zorder(self, value: float) -> None:
        if self._block or self._artist is None:
            return
        old = float(self._artist.get_zorder())
        if old == value:
            return
        path = path_for_artist(self.fig, self._artist)
        self.session.record(SetZorder(path=path, old_value=old, new_value=float(value)), apply_to=self.fig)
        self.fig.canvas.draw_idle()

    def _on_axes_pos(self) -> None:
        if self._block or not isinstance(self._artist, Axes):
            return
        from ..ops import SetAxesPosition
        try:
            parts = [float(x.strip()) for x in self._axes_pos.text().split(",")]
            if len(parts) != 4:
                return
        except ValueError:
            return
        p = self._artist.get_position()
        old = [p.x0, p.y0, p.width, p.height]
        path = path_for_artist(self.fig, self._artist)
        self.session.record(SetAxesPosition(path=path, old_value=old, new_value=parts), apply_to=self.fig)
        self.fig.canvas.draw_idle()

    def _on_lock_size_toggled(self, checked: bool) -> None:
        if self._block:
            return
        self.sizeLockToggled.emit(bool(checked))


    def _on_fig_size(self) -> None:
        if self._block:
            return
        try:
            parts = [float(x.strip()) for x in self._fig_size.text().split(",")]
            if len(parts) < 2:
                return
        except ValueError:
            return
        w, h = self.fig.get_size_inches()
        old = [float(w), float(h), float(self.fig.dpi)]
        new = parts if len(parts) >= 3 else [parts[0], parts[1], float(self.fig.dpi)]
        from ..identity import ArtistPath
        self.session.record(SetFigureSize(path=ArtistPath(()), old_value=old, new_value=new), apply_to=self.fig)
        self.fig.canvas.draw_idle()
        # Auto-lock so the committed size is not overwritten by the next window resize
        if not self._lock_size.isChecked():
            self._block = True
            self._lock_size.setChecked(True)
            self._block = False
            self.sizeLockToggled.emit(True)
        self.figureSizeEdited.emit()

    def _on_tick_labelsize(self, value: float) -> None:
        if self._block or not isinstance(self._artist, Axes):
            return
        from ..ops import SetTickLabelSize
        ax = self._artist
        old = float(ax.xaxis.get_ticklabels()[0].get_fontsize()) if ax.xaxis.get_ticklabels() else 10.0
        if abs(old - float(value)) < 1e-9:
            return
        path = path_for_artist(self.fig, ax)
        self.session.record(SetTickLabelSize(path=path, old_value=old, new_value=float(value)), apply_to=self.fig)
        self.fig.canvas.draw_idle()
