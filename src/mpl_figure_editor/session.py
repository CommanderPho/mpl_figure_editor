"""EditSession: ordered op log with undo/redo, JSON I/O, apply, and codegen."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from matplotlib.figure import Figure

from .codegen import operations_to_python
from .ops import EditOperation


class EditSession:
    """Tracks figure edits; can apply them to another figure and export Python."""

    VERSION = 1

    def __init__(self, operations: Optional[Sequence[EditOperation]] = None):
        self._ops: List[EditOperation] = list(operations or [])
        self._redo: List[EditOperation] = []
        self._listeners: List[Callable[[], None]] = []

    # ---- observers ---------------------------------------------------------

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()
        ## END for cb in list(self._listeners)...

    # ---- mutation ----------------------------------------------------------

    def record(self, op: EditOperation, *, apply_to: Optional[Figure] = None, strict: bool = True) -> None:
        if apply_to is not None:
            op.apply(apply_to, use_new=True, strict=strict)
        self._ops.append(op)
        self._redo.clear()
        self._notify()

    def undo(self, fig: Optional[Figure] = None, *, strict: bool = True) -> Optional[EditOperation]:
        if not self._ops:
            return None
        op = self._ops.pop()
        if fig is not None:
            op.invert().apply(fig, use_new=True, strict=strict)
        self._redo.append(op)
        self._notify()
        return op

    def redo(self, fig: Optional[Figure] = None, *, strict: bool = True) -> Optional[EditOperation]:
        if not self._redo:
            return None
        op = self._redo.pop()
        if fig is not None:
            op.apply(fig, use_new=True, strict=strict)
        self._ops.append(op)
        self._notify()
        return op

    def clear(self) -> None:
        self._ops.clear()
        self._redo.clear()
        self._notify()

    # ---- access ------------------------------------------------------------

    @property
    def operations(self) -> List[EditOperation]:
        return list(self._ops)

    @property
    def can_undo(self) -> bool:
        return bool(self._ops)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def __len__(self) -> int:
        return len(self._ops)

    # ---- apply / codegen ---------------------------------------------------

    def apply(self, fig: Figure, *, strict: bool = True) -> Figure:
        for op in self._ops:
            op.apply(fig, use_new=True, strict=strict)
        ## END for op in self._ops...
        fig.canvas.draw_idle()
        return fig

    def to_python(self, *, function_name: str = "apply_edits") -> str:
        return operations_to_python(self._ops, function_name=function_name)

    # ---- serialization -----------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "format": "mpl_figure_editor.session",
            "version": self.VERSION,
            "operations": [op.to_dict() for op in self._ops],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EditSession":
        if data.get("format") not in (None, "mpl_figure_editor.session"):
            raise ValueError(f"Unknown session format: {data.get('format')!r}")
        ops = [EditOperation.from_dict(d) for d in data.get("operations", [])]
        return cls(ops)

    def save(self, path: Union[str, Path]) -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Union[str, Path]) -> "EditSession":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)


def save_session(session: EditSession, path: Union[str, Path]) -> Path:
    return session.save(path)


def load_session(path: Union[str, Path]) -> EditSession:
    return EditSession.load(path)


def apply_edits(fig: Figure, session: Union[EditSession, str, Path, Dict[str, Any]], *, strict: bool = True) -> Figure:
    """Apply a session (object, .mfe.json path, or dict) to `fig`."""
    if isinstance(session, EditSession):
        sess = session
    elif isinstance(session, dict):
        sess = EditSession.from_dict(session)
    else:
        sess = EditSession.load(session)
    return sess.apply(fig, strict=strict)
