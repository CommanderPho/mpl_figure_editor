"""Public entry points: edit(), resolve current figure, run Qt editor."""
from __future__ import annotations

from typing import Optional

import matplotlib.pyplot as plt
from matplotlib import _pylab_helpers
from matplotlib.figure import Figure

from .session import EditSession


def resolve_figure(fig: Optional[Figure] = None) -> Figure:
    """Return `fig`, else the most recent pyplot figure."""
    if fig is not None:
        return fig
    manager = _pylab_helpers.Gcf.get_active()
    if manager is not None:
        return manager.canvas.figure
    fig = plt.gcf()
    if fig is None:
        raise RuntimeError("No matplotlib figure available; pass fig=... to edit().")
    return fig


def _ensure_qapp():
    from qtpy import QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


def edit(fig: Optional[Figure] = None, *, session: Optional[EditSession] = None, block: bool = True) -> EditSession:
    """Open the graphic editor on `fig` (or the most recent figure).

    Parameters
    ----------
    fig :
        Figure to edit. If None, uses the active / most recent pyplot figure.
    session :
        Existing EditSession to continue; otherwise a new empty session.
    block :
        If True (default), run until the editor window closes, then return.
        If False, show the window and return the session immediately (caller
        keeps the QApplication alive).

    Returns
    -------
    EditSession
        Recorded edits (also accessible via session.to_python() / save).
    """
    from qtpy import QtCore, QtGui
    from .gui.main_window import FigureEditorWindow

    figure = resolve_figure(fig)
    sess = session or EditSession()
    app = _ensure_qapp()
    window = FigureEditorWindow(figure, sess)
    window.show()
    window.raise_()
    window.activateWindow()

    if block:
        loop = QtCore.QEventLoop()

        def _quit_loop(*_args):
            if loop.isRunning():
                loop.quit()

        class _Closer(QtCore.QObject):
            def eventFilter(self, obj, event):
                if obj is window and event.type() == QtCore.QEvent.Close:
                    _quit_loop()
                return False

        closer = _Closer(window)
        window.installEventFilter(closer)
        window.destroyed.connect(_quit_loop)
        loop.exec_()

    return sess
