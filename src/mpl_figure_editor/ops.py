"""Typed edit operations applied to matplotlib figures."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.legend import Legend
from matplotlib.text import Text

from .identity import ArtistPath, resolve_path


JsonValue = Union[None, bool, int, float, str, List[Any], Dict[str, Any]]


def _serialize_value(value: Any) -> JsonValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_serialize_value(v) for v in value]
    if hasattr(value, "tolist"):
        try:
            return _serialize_value(value.tolist())
        except Exception:
            pass
    return str(value)


def _python_literal(value: Any) -> str:
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, (list, tuple)):
        inner = ", ".join(_python_literal(v) for v in value)
        return f"({inner})" if isinstance(value, tuple) else f"[{inner}]"
    return repr(value)


@dataclass
class EditOperation:
    """Base: one reversible mutation keyed by artist path."""

    op: str
    path: ArtistPath
    old_value: Any = None
    new_value: Any = None
    prop: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "op": self.op,
            "path": self.path.to_key(),
            "prop": self.prop,
            "old_value": _serialize_value(self.old_value),
            "new_value": _serialize_value(self.new_value),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EditOperation":
        op = data["op"]
        path = ArtistPath.from_key(data["path"])
        if op == "set_prop":
            return SetProp(path=path, prop=data["prop"], old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_position":
            return SetPosition(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_axes_position":
            return SetAxesPosition(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_figure_size":
            return SetFigureSize(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_visible":
            return SetVisible(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_zorder":
            return SetZorder(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "delete_artist":
            return DeleteArtist(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        if op == "set_tick_labelsize":
            return SetTickLabelSize(path=path, old_value=data.get("old_value"), new_value=data.get("new_value"))
        return EditOperation(op=op, path=path, prop=data.get("prop"), old_value=data.get("old_value"), new_value=data.get("new_value"))

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        raise NotImplementedError

    def invert(self) -> "EditOperation":
        raise NotImplementedError

    def to_python_lines(self, root: str = "fig") -> List[str]:
        raise NotImplementedError


@dataclass
class SetProp(EditOperation):
    op: str = field(default="set_prop", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        artist = resolve_path(fig, self.path, strict=strict)
        if artist is None:
            return
        value = self.new_value if use_new else self.old_value
        setter = getattr(artist, f"set_{self.prop}", None)
        if setter is not None:
            setter(value)
            return
        # Special-cases
        if self.prop == "fontsize" and isinstance(artist, Text):
            artist.set_fontsize(value)
            return
        if self.prop == "text" and isinstance(artist, Text):
            artist.set_text(value)
            return
        if self.prop == "loc" and isinstance(artist, Legend):
            # Legend loc is not always a simple setter after creation; try set_loc if present
            if hasattr(artist, "_set_loc"):
                artist._set_loc(value)
            return
        raise AttributeError(f"No setter for prop {self.prop!r} on {type(artist).__name__}")

    def invert(self) -> "SetProp":
        return SetProp(path=self.path, prop=self.prop, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        prop = self.prop
        val = _python_literal(self.new_value)
        if prop == "text":
            return [f"{expr}.set_text({val})"]
        if prop == "fontsize":
            return [f"{expr}.set_fontsize({val})"]
        return [f"{expr}.set_{prop}({val})"]


@dataclass
class SetPosition(EditOperation):
    """set_position for Text / Annotation-like artists (data or axes coords as stored)."""

    op: str = field(default="set_position", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        artist = resolve_path(fig, self.path, strict=strict)
        if artist is None:
            return
        value = self.new_value if use_new else self.old_value
        if isinstance(artist, Legend):
            # Store as figure/axes fraction bbox; use set_bbox_to_anchor when tuple of 2 or 4
            if isinstance(value, (list, tuple)) and len(value) >= 2:
                artist.set_bbox_to_anchor(tuple(value[:2]))
            return
        artist.set_position(tuple(value))

    def invert(self) -> "SetPosition":
        return SetPosition(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        val = _python_literal(tuple(self.new_value) if isinstance(self.new_value, list) else self.new_value)
        # Legend vs Text
        if self.path.tokens and self.path.tokens[-1] == "legend":
            return [f"{expr}.set_bbox_to_anchor({val})"]
        return [f"{expr}.set_position({val})"]


@dataclass
class SetAxesPosition(EditOperation):
    op: str = field(default="set_axes_position", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        ax = resolve_path(fig, self.path, strict=strict)
        if ax is None:
            return
        value = self.new_value if use_new else self.old_value
        ax.set_position(value)

    def invert(self) -> "SetAxesPosition":
        return SetAxesPosition(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        val = _python_literal(self.new_value)
        return [f"{expr}.set_position({val})"]


@dataclass
class SetFigureSize(EditOperation):
    op: str = field(default="set_figure_size", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        value = self.new_value if use_new else self.old_value
        w, h = value[0], value[1]
        dpi = value[2] if len(value) > 2 else fig.dpi
        fig.set_size_inches(w, h, forward=True)
        fig.set_dpi(dpi)

    def invert(self) -> "SetFigureSize":
        return SetFigureSize(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        w, h = self.new_value[0], self.new_value[1]
        lines = [f"{root}.set_size_inches({_python_literal(w)}, {_python_literal(h)}, forward=True)"]
        if len(self.new_value) > 2:
            lines.append(f"{root}.set_dpi({_python_literal(self.new_value[2])})")
        return lines


@dataclass
class SetVisible(EditOperation):
    op: str = field(default="set_visible", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        artist = resolve_path(fig, self.path, strict=strict)
        if artist is None:
            return
        value = self.new_value if use_new else self.old_value
        artist.set_visible(bool(value))

    def invert(self) -> "SetVisible":
        return SetVisible(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        return [f"{expr}.set_visible({_python_literal(bool(self.new_value))})"]


@dataclass
class SetZorder(EditOperation):
    op: str = field(default="set_zorder", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        artist = resolve_path(fig, self.path, strict=strict)
        if artist is None:
            return
        value = self.new_value if use_new else self.old_value
        artist.set_zorder(value)

    def invert(self) -> "SetZorder":
        return SetZorder(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        return [f"{expr}.set_zorder({_python_literal(self.new_value)})"]


@dataclass
class DeleteArtist(EditOperation):
    """Remove artist via .remove(); replay only sets visible=False for safety on fresh figs."""

    op: str = field(default="delete_artist", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        artist = resolve_path(fig, self.path, strict=False)
        if artist is None:
            if strict and use_new:
                raise LookupError(f"Cannot delete missing artist {self.path.to_key()!r}")
            return
        if use_new:
            try:
                artist.remove()
            except NotImplementedError:
                artist.set_visible(False)
        else:
            # Undo of delete is not fully supported without storing the artist; restore visibility if still present
            artist.set_visible(True)

    def invert(self) -> "SetVisible":
        return SetVisible(path=self.path, old_value=False, new_value=True)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        return [
            f"_art = {expr}",
            "try:",
            "    _art.remove()",
            "except Exception:",
            "    _art.set_visible(False)",
        ]


@dataclass
class SetTickLabelSize(EditOperation):
    op: str = field(default="set_tick_labelsize", init=False)

    def apply(self, fig: Figure, *, use_new: bool = True, strict: bool = True) -> None:
        ax = resolve_path(fig, self.path, strict=strict)
        if ax is None:
            return
        value = self.new_value if use_new else self.old_value
        ax.tick_params(axis="both", labelsize=value)

    def invert(self) -> "SetTickLabelSize":
        return SetTickLabelSize(path=self.path, old_value=self.new_value, new_value=self.old_value)

    def to_python_lines(self, root: str = "fig") -> List[str]:
        expr = self.path.to_python_expr(root)
        return [f"{expr}.tick_params(axis='both', labelsize={_python_literal(self.new_value)})"]


def get_prop(artist: Artist, prop: str) -> Any:
    getter = getattr(artist, f"get_{prop}", None)
    if getter is not None:
        return getter()
    if prop == "fontsize" and isinstance(artist, Text):
        return artist.get_fontsize()
    if prop == "text" and isinstance(artist, Text):
        return artist.get_text()
    raise AttributeError(f"No getter for {prop!r} on {type(artist).__name__}")


def make_set_prop(fig: Figure, artist: Artist, prop: str, new_value: Any) -> SetProp:
    from .identity import path_for_artist
    path = path_for_artist(fig, artist)
    old = get_prop(artist, prop)
    return SetProp(path=path, prop=prop, old_value=_serialize_value(old), new_value=_serialize_value(new_value))
