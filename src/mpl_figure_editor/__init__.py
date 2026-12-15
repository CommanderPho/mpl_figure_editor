"""mpl_figure_editor — Qt graphic editor for matplotlib figures with replayable exports."""

from .api import edit, resolve_figure
from .session import EditSession, apply_edits, load_session, save_session

__version__ = "0.1.0"
__all__ = [
    "edit",
    "resolve_figure",
    "EditSession",
    "apply_edits",
    "load_session",
    "save_session",
]
