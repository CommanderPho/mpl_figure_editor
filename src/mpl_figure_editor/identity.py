"""Stable structural paths for matplotlib artists (replay-safe addressing)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple, Union

from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.colorbar import Colorbar
from matplotlib.figure import Figure
from matplotlib.legend import Legend
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text


PathToken = Union[str, int]


@dataclass(frozen=True)
class ArtistPath:
    """Path from a Figure root to an artist, e.g. axes[0] / texts[1]."""

    tokens: Tuple[PathToken, ...]

    def to_key(self) -> str:
        parts: List[str] = []
        for t in self.tokens:
            if isinstance(t, int):
                parts.append(f"[{t}]")
            else:
                if parts and not parts[-1].endswith("]"):
                    parts.append(".")
                elif parts and parts[-1].endswith("]"):
                    parts.append(".")
                parts.append(str(t))
        ## END for t in self.tokens...
        return "".join(parts).lstrip(".")

    def to_python_expr(self, root: str = "fig") -> str:
        expr = root
        i = 0
        while i < len(self.tokens):
            tok = self.tokens[i]
            if isinstance(tok, str) and i + 1 < len(self.tokens) and isinstance(self.tokens[i + 1], int):
                expr = f"{expr}.{tok}[{self.tokens[i + 1]}]"
                i += 2
            elif isinstance(tok, str):
                if tok == "legend":
                    expr = f"{expr}.get_legend()"
                elif tok == "title":
                    expr = f"{expr}.title"
                elif tok == "xaxis":
                    expr = f"{expr}.xaxis"
                elif tok == "yaxis":
                    expr = f"{expr}.yaxis"
                elif tok == "label":
                    expr = f"{expr}.label"
                elif tok.startswith("spine:"):
                    name = tok.split(":", 1)[1]
                    expr = f"{expr}.spines[{name!r}]"
                else:
                    expr = f"{expr}.{tok}"
                i += 1
            else:
                expr = f"{expr}[{tok}]"
                i += 1
        ## END while i < len(self.tokens)...
        return expr

    @classmethod
    def from_key(cls, key: str) -> "ArtistPath":
        """Parse a simplified key like 'axes[0].texts[1]' or 'axes[0].legend'."""
        tokens: List[PathToken] = []
        buf = ""
        i = 0
        while i < len(key):
            ch = key[i]
            if ch == ".":
                if buf:
                    tokens.append(buf)
                    buf = ""
                i += 1
            elif ch == "[":
                if buf:
                    tokens.append(buf)
                    buf = ""
                j = key.index("]", i)
                tokens.append(int(key[i + 1 : j]))
                i = j + 1
            else:
                buf += ch
                i += 1
        ## END while i < len(key)...
        if buf:
            tokens.append(buf)
        return cls(tuple(tokens))


def _label_or_gid(artist: Artist) -> Optional[str]:
    gid = artist.get_gid()
    if gid:
        return f"gid:{gid}"
    label = artist.get_label()
    if label and not str(label).startswith("_"):
        return f"label:{label}"
    return None


def resolve_path(fig: Figure, path: ArtistPath, *, strict: bool = True) -> Any:
    """Walk `path` from `fig` and return the artist (or intermediate)."""
    obj: Any = fig
    i = 0
    tokens = path.tokens
    while i < len(tokens):
        tok = tokens[i]
        try:
            if isinstance(tok, str) and i + 1 < len(tokens) and isinstance(tokens[i + 1], int):
                name, idx = tok, tokens[i + 1]
                if name == "axes":
                    obj = fig.axes[idx] if obj is fig else obj.axes[idx]
                elif name == "lines":
                    obj = obj.lines[idx]
                elif name == "texts":
                    obj = obj.texts[idx]
                elif name == "patches":
                    obj = obj.patches[idx]
                elif name == "collections":
                    obj = obj.collections[idx]
                elif name == "images":
                    obj = obj.images[idx]
                elif name == "artists":
                    obj = obj.artists[idx]
                elif name == "tables":
                    obj = obj.tables[idx]
                else:
                    seq = getattr(obj, name)
                    obj = seq[idx]
                i += 2
            elif isinstance(tok, str):
                if tok == "legend":
                    obj = obj.get_legend()
                    if obj is None:
                        raise LookupError("legend is None")
                elif tok == "title":
                    obj = obj.title
                elif tok == "xaxis":
                    obj = obj.xaxis
                elif tok == "yaxis":
                    obj = obj.yaxis
                elif tok == "label":
                    obj = obj.label
                elif tok.startswith("spine:"):
                    obj = obj.spines[tok.split(":", 1)[1]]
                elif tok.startswith("gid:"):
                    obj = _find_by_gid(fig, tok[4:])
                    i = len(tokens)
                    break
                elif tok.startswith("label:"):
                    obj = _find_by_label(fig, tok[6:])
                    i = len(tokens)
                    break
                else:
                    obj = getattr(obj, tok)
                i += 1
            else:
                obj = obj[tok]
                i += 1
        except Exception as exc:
            if strict:
                raise LookupError(f"Failed to resolve path {path.to_key()!r} at token {tok!r}: {exc}") from exc
            return None
        ## END try...
    ## END while i < len(tokens)...
    if obj is None and strict:
        raise LookupError(f"Path {path.to_key()!r} resolved to None")
    return obj


def _find_by_gid(fig: Figure, gid: str) -> Artist:
    for artist in _iter_all_artists(fig):
        if artist.get_gid() == gid:
            return artist
    ## END for artist in _iter_all_artists(fig)...
    raise LookupError(f"No artist with gid={gid!r}")


def _find_by_label(fig: Figure, label: str) -> Artist:
    for artist in _iter_all_artists(fig):
        if artist.get_label() == label:
            return artist
    ## END for artist in _iter_all_artists(fig)...
    raise LookupError(f"No artist with label={label!r}")


def _iter_all_artists(fig: Figure) -> List[Artist]:
    out: List[Artist] = [fig]
    out.extend(fig.axes)
    for ax in fig.axes:
        out.extend(ax.lines)
        out.extend(ax.texts)
        out.extend(ax.patches)
        out.extend(ax.collections)
        out.extend(ax.images)
        out.extend(ax.artists)
        leg = ax.get_legend()
        if leg is not None:
            out.append(leg)
        out.append(ax.title)
        out.append(ax.xaxis.label)
        out.append(ax.yaxis.label)
        for spine in ax.spines.values():
            out.append(spine)
        ## END for spine in ax.spines.values()...
    ## END for ax in fig.axes...
    out.extend(fig.texts)
    out.extend(fig.legends)
    out.extend(fig.patches)
    return out


def path_for_artist(fig: Figure, artist: Artist) -> ArtistPath:
    """Best-effort structural path for `artist` relative to `fig`."""
    if artist is fig:
        return ArtistPath(())

    tag = _label_or_gid(artist)
    # Prefer structural paths for standard containers; fall back to gid/label only when unique helpers are set and structural fails.
    if isinstance(artist, Axes):
        try:
            return ArtistPath(("axes", fig.axes.index(artist)))
        except ValueError:
            pass

    for ax_i, ax in enumerate(fig.axes):
        if artist is ax:
            return ArtistPath(("axes", ax_i))
        if artist is ax.title:
            return ArtistPath(("axes", ax_i, "title"))
        if artist is ax.xaxis.label:
            return ArtistPath(("axes", ax_i, "xaxis", "label"))
        if artist is ax.yaxis.label:
            return ArtistPath(("axes", ax_i, "yaxis", "label"))
        leg = ax.get_legend()
        if artist is leg:
            return ArtistPath(("axes", ax_i, "legend"))
        for name, seq in (
            ("lines", ax.lines),
            ("texts", ax.texts),
            ("patches", ax.patches),
            ("collections", ax.collections),
            ("images", ax.images),
            ("artists", ax.artists),
        ):
            try:
                return ArtistPath(("axes", ax_i, name, list(seq).index(artist)))
            except ValueError:
                continue
        ## END for name, seq in ...
        for spine_name, spine in ax.spines.items():
            if artist is spine:
                return ArtistPath(("axes", ax_i, f"spine:{spine_name}"))
        ## END for spine_name, spine in ax.spines.items()...
    ## END for ax_i, ax in enumerate(fig.axes)...

    try:
        return ArtistPath(("texts", list(fig.texts).index(artist)))
    except ValueError:
        pass
    try:
        return ArtistPath(("legends", list(fig.legends).index(artist)))
    except ValueError:
        pass
    try:
        return ArtistPath(("patches", list(fig.patches).index(artist)))
    except ValueError:
        pass

    if tag:
        return ArtistPath((tag,))

    raise LookupError(f"Cannot build path for artist {artist!r}")


def describe_artist(artist: Artist) -> str:
    """Short human label for layer tree."""
    cls = type(artist).__name__
    if isinstance(artist, Axes):
        title = artist.get_title() or ""
        return f"Axes[{_safe_index(artist)}] {title}".strip()
    if isinstance(artist, Text):
        s = (artist.get_text() or "").replace("\n", " ")
        if len(s) > 40:
            s = s[:37] + "..."
        return f"Text: {s!r}" if s else "Text"
    if isinstance(artist, Legend):
        return "Legend"
    if isinstance(artist, Line2D):
        lab = artist.get_label()
        return f"Line: {lab}" if lab and not str(lab).startswith("_") else "Line"
    if isinstance(artist, Patch):
        return f"Patch({cls})"
    return cls


def _safe_index(ax: Axes) -> str:
    fig = ax.figure
    if fig is None:
        return "?"
    try:
        return str(fig.axes.index(ax))
    except ValueError:
        return "?"


def build_layer_entries(fig: Figure) -> List[Tuple[ArtistPath, Artist, str, int]]:
    """Flat list of (path, artist, label, depth) for the layer tree."""
    entries: List[Tuple[ArtistPath, Artist, str, int]] = []
    entries.append((ArtistPath(()), fig, "Figure", 0))

    for ax_i, ax in enumerate(fig.axes):
        ax_path = ArtistPath(("axes", ax_i))
        entries.append((ax_path, ax, describe_artist(ax), 1))
        entries.append((ArtistPath(("axes", ax_i, "title")), ax.title, "title", 2))
        entries.append((ArtistPath(("axes", ax_i, "xaxis", "label")), ax.xaxis.label, "xlabel", 2))
        entries.append((ArtistPath(("axes", ax_i, "yaxis", "label")), ax.yaxis.label, "ylabel", 2))
        for name, seq in (
            ("lines", ax.lines),
            ("texts", ax.texts),
            ("patches", ax.patches),
            ("collections", ax.collections),
            ("images", ax.images),
        ):
            for j, art in enumerate(seq):
                entries.append((ArtistPath(("axes", ax_i, name, j)), art, f"{name}[{j}] {describe_artist(art)}", 2))
            ## END for j, art in enumerate(seq)...
        ## END for name, seq in ...
        leg = ax.get_legend()
        if leg is not None:
            entries.append((ArtistPath(("axes", ax_i, "legend")), leg, "Legend", 2))
        for spine_name, spine in ax.spines.items():
            entries.append((ArtistPath(("axes", ax_i, f"spine:{spine_name}")), spine, f"spine:{spine_name}", 2))
        ## END for spine_name, spine in ax.spines.items()...
    ## END for ax_i, ax in enumerate(fig.axes)...

    for j, art in enumerate(fig.texts):
        entries.append((ArtistPath(("texts", j)), art, f"fig.texts[{j}] {describe_artist(art)}", 1))
    ## END for j, art in enumerate(fig.texts)...
    for j, art in enumerate(fig.legends):
        entries.append((ArtistPath(("legends", j)), art, f"fig.legends[{j}]", 1))
    ## END for j, art in enumerate(fig.legends)...
    return entries
