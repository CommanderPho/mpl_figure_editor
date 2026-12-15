"""Embed a matplotlib Figure in Qt with pick, drag, and selection highlight."""
from __future__ import annotations

from typing import Callable, Optional, Tuple

from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.backend_bases import MouseEvent
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.legend import Legend
from matplotlib.patches import Rectangle
from matplotlib.text import Text
from qtpy import QtCore, QtWidgets

from ..identity import path_for_artist
from ..ops import SetAxesPosition, SetPosition
from ..session import EditSession


class CanvasHost(QtWidgets.QWidget):
    """Hosts the figure canvas and handles selection / drag interactions."""

    selectionChanged = QtCore.Signal(object)  # Optional[Artist]
    sizeLockChanged = QtCore.Signal(bool)
    figureGeometryChanged = QtCore.Signal()

    def __init__(self, fig: Figure, session: EditSession, parent=None):
        super().__init__(parent)
        self.fig = fig
        self.session = session
        self._selected: Optional[Artist] = None
        self._drag_artist: Optional[Artist] = None
        self._drag_start_display: Optional[Tuple[float, float]] = None
        self._drag_start_pos: Optional[Tuple[float, ...]] = None
        self._highlight: Optional[Rectangle] = None
        self._recording = True
        self._size_locked = False

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = FigureCanvasQTAgg(fig)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setWidget(self.canvas)
        self._scroll.setAlignment(QtCore.Qt.AlignCenter)
        self._scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        layout.addWidget(self.toolbar)
        layout.addWidget(self._scroll)
        self._apply_size_mode()

        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("pick_event", self._on_pick)
        self.canvas.mpl_connect("resize_event", self._on_canvas_resize)
        self._enable_picks()


    def is_size_locked(self) -> bool:
        return self._size_locked


    def set_size_locked(self, locked: bool) -> None:
        locked = bool(locked)
        if locked == self._size_locked:
            return
        self._size_locked = locked
        self._apply_size_mode()
        self.sizeLockChanged.emit(locked)


    def sync_locked_canvas_size(self) -> None:
        """Match fixed canvas geometry to the current figure size (locked mode only)."""
        if not self._size_locked:
            return
        self._sync_locked_canvas_size()


    def _apply_size_mode(self) -> None:
        if self._size_locked:
            self._scroll.setWidgetResizable(False)
            self._sync_locked_canvas_size()
        else:
            self.canvas.setMinimumSize(0, 0)
            self.canvas.setMaximumSize(QtWidgets.QWIDGETSIZE_MAX, QtWidgets.QWIDGETSIZE_MAX)
            self.canvas.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
            self._scroll.setWidgetResizable(True)


    def _sync_locked_canvas_size(self) -> None:
        # get_width_height() returns logical pixels (HiDPI-aware)
        w, h = self.canvas.get_width_height()
        self.canvas.setFixedSize(max(1, int(w)), max(1, int(h)))
        self.canvas.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)


    def _on_canvas_resize(self, _event) -> None:
        if not self._size_locked:
            self.figureGeometryChanged.emit()


    def _enable_picks(self) -> None:
        for ax in self.fig.axes:
            ax.set_picker(True)
            ax.title.set_picker(5)
            ax.xaxis.label.set_picker(5)
            ax.yaxis.label.set_picker(5)
            for art in list(ax.texts) + list(ax.lines) + list(ax.patches):
                try:
                    art.set_picker(5)
                except Exception:
                    pass
            ## END for art in list(ax.texts) + ...
            leg = ax.get_legend()
            if leg is not None:
                try:
                    leg.set_picker(5)
                except Exception:
                    pass
        ## END for ax in self.fig.axes...
        for art in self.fig.texts:
            try:
                art.set_picker(5)
            except Exception:
                pass
        ## END for art in self.fig.texts...

    @property
    def selected(self) -> Optional[Artist]:
        return self._selected

    def select_artist(self, artist: Optional[Artist]) -> None:
        self._selected = artist
        self._update_highlight()
        self.selectionChanged.emit(artist)
        self.canvas.draw_idle()

    def _update_highlight(self) -> None:
        if self._highlight is not None:
            try:
                self._highlight.remove()
            except Exception:
                pass
            self._highlight = None
        if self._selected is None:
            return
        # Draw a simple figure-fraction box around axes; for text skip heavy bbox
        if isinstance(self._selected, Axes):
            pos = self._selected.get_position()
            self._highlight = Rectangle(
                (pos.x0, pos.y0), pos.width, pos.height,
                transform=self.fig.transFigure, fill=False,
                edgecolor="#00bcd4", linewidth=1.5, linestyle="--", zorder=10_000,
            )
            self.fig.add_artist(self._highlight)

    def _on_pick(self, event) -> None:
        artist = event.artist
        if artist is self._highlight:
            return
        self.select_artist(artist)

    def _on_press(self, event: MouseEvent) -> None:
        if event.button != 1 or event.inaxes is None and self._selected is None:
            # Still allow axes drag when clicking empty figure area on selected axes
            pass
        if event.button != 1:
            return
        artist = self._selected
        if artist is None:
            return
        if not self._is_draggable(artist):
            return
        self._drag_artist = artist
        self._drag_start_display = (event.x, event.y)
        self._drag_start_pos = self._read_pos(artist)

    def _on_motion(self, event: MouseEvent) -> None:
        if self._drag_artist is None or self._drag_start_display is None or self._drag_start_pos is None:
            return
        if event.x is None or event.y is None:
            return
        dx = event.x - self._drag_start_display[0]
        dy = event.y - self._drag_start_display[1]
        self._apply_drag_delta(self._drag_artist, dx, dy, preview=True)
        self.canvas.draw_idle()

    def _on_release(self, event: MouseEvent) -> None:
        if self._drag_artist is None or self._drag_start_pos is None:
            self._drag_artist = None
            return
        artist = self._drag_artist
        old_pos = self._drag_start_pos
        new_pos = self._read_pos(artist)
        self._drag_artist = None
        self._drag_start_display = None
        self._drag_start_pos = None
        if new_pos is None or old_pos is None:
            return
        if tuple(old_pos) == tuple(new_pos):
            return
        if not self._recording:
            return
        path = path_for_artist(self.fig, artist)
        if isinstance(artist, Axes):
            op = SetAxesPosition(path=path, old_value=list(old_pos), new_value=list(new_pos))
        else:
            op = SetPosition(path=path, old_value=list(old_pos), new_value=list(new_pos))
        # Position already applied during drag; only record
        self.session.record(op, apply_to=None)
        self._update_highlight()
        self.canvas.draw_idle()

    def nudge_selected(self, dx_px: float, dy_px: float) -> None:
        artist = self._selected
        if artist is None or not self._is_draggable(artist):
            return
        old_pos = self._read_pos(artist)
        if old_pos is None:
            return
        self._apply_drag_delta(artist, dx_px, dy_px, preview=True)
        new_pos = self._read_pos(artist)
        path = path_for_artist(self.fig, artist)
        if isinstance(artist, Axes):
            op = SetAxesPosition(path=path, old_value=list(old_pos), new_value=list(new_pos))
        else:
            op = SetPosition(path=path, old_value=list(old_pos), new_value=list(new_pos))
        self.session.record(op, apply_to=None)
        self._update_highlight()
        self.canvas.draw_idle()

    @staticmethod
    def _is_draggable(artist: Artist) -> bool:
        return isinstance(artist, (Text, Legend, Axes))


    @staticmethod
    def _legend_parent_transform(leg: Legend):
        """Return (parent, parent-normalized transform) for axes vs figure legends."""
        if leg.axes is not None:
            return leg.axes, leg.axes.transAxes
        return leg.figure, leg.figure.transFigure


    @classmethod
    def _loc_corner_frac(cls, leg: Legend) -> Tuple[float, float]:
        """Which corner of the legend box attaches to bbox_to_anchor, as (ox, oy) in {0, 0.5, 1}."""
        loc = getattr(leg, "_loc", 0)
        if isinstance(loc, (tuple, list)) and len(loc) == 2:
            # Float-tuple loc is lower-left of the legend in parent coords
            return (0.0, 0.0)
        # Matplotlib coded locs: 0=best, 1=UR … 10=center
        corners = {
            0: (1.0, 1.0),   # best — treat like upper right for attachment
            1: (1.0, 1.0),   # upper right
            2: (0.0, 1.0),   # upper left
            3: (0.0, 0.0),   # lower left
            4: (1.0, 0.0),   # lower right
            5: (1.0, 0.5),   # right
            6: (0.0, 0.5),   # center left
            7: (1.0, 0.5),   # center right
            8: (0.5, 0.0),   # lower center
            9: (0.5, 1.0),   # upper center
            10: (0.5, 0.5),  # center
        }
        try:
            code = int(loc)
        except (TypeError, ValueError):
            code = 0
        return corners.get(code, (1.0, 1.0))


    def _legend_anchor_frac(self, leg: Legend) -> Tuple[float, float]:
        """Legend bbox_to_anchor in parent-normalized coords (not display pixels)."""
        _parent, trans = self._legend_parent_transform(leg)
        raw = getattr(leg, "_bbox_to_anchor", None)
        if raw is not None and hasattr(raw, "_bbox"):
            b = raw._bbox
            return (float(b.x0), float(b.y0))
        # loc-only: attachment point from current window extent + loc corner → parent fraction
        ox, oy = self._loc_corner_frac(leg)
        try:
            renderer = self.fig.canvas.get_renderer()
            ext = leg.get_window_extent(renderer)
            anchor_disp = (ext.x0 + ox * ext.width, ext.y0 + oy * ext.height)
            x, y = trans.inverted().transform(anchor_disp)
            return (float(x), float(y))
        except Exception:
            # Fallback: coded-loc corner of the parent box
            return (ox, oy)


    def _read_pos(self, artist: Artist):
        if isinstance(artist, Axes):
            p = artist.get_position()
            return (p.x0, p.y0, p.width, p.height)
        if isinstance(artist, Legend):
            return self._legend_anchor_frac(artist)
        if isinstance(artist, Text):
            return tuple(artist.get_position())
        return None


    def _apply_drag_delta(self, artist: Artist, dx_px: float, dy_px: float, *, preview: bool) -> None:
        # Convert pixel delta to figure fraction for axes; for text use its transform inverse when possible
        fig_w, fig_h = self.fig.bbox.width, self.fig.bbox.height
        if fig_w <= 0 or fig_h <= 0:
            return
        dxf, dyf = dx_px / fig_w, dy_px / fig_h
        if isinstance(artist, Axes):
            if self._drag_start_pos is None:
                return
            x0, y0, w, h = self._drag_start_pos
            artist.set_position([x0 + dxf, y0 + dyf, w, h])
            return
        if isinstance(artist, Legend):
            if self._drag_start_pos is None:
                return
            parent, _trans = self._legend_parent_transform(artist)
            pw, ph = parent.bbox.width, parent.bbox.height
            if pw <= 0 or ph <= 0:
                return
            dxa, dya = dx_px / pw, dy_px / ph
            x0, y0 = self._drag_start_pos[0], self._drag_start_pos[1]
            # Default transform = parent-normalized; leave loc unchanged so the same corner stays glued
            artist.set_bbox_to_anchor((x0 + dxa, y0 + dya))
            return
        if isinstance(artist, Text):
            if self._drag_start_pos is None:
                return
            # Approximate: treat position as display-relative via axes/figure transform
            transform = artist.get_transform()
            x0, y0 = self._drag_start_pos[0], self._drag_start_pos[1]
            disp0 = transform.transform((x0, y0))
            disp1 = (disp0[0] + dx_px, disp0[1] + dy_px)
            data1 = transform.inverted().transform(disp1)
            artist.set_position((float(data1[0]), float(data1[1])))
