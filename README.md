# mpl_figure_editor

Qt graphic editor for live matplotlib `Figure`s. Reposition elements, edit fonts and styles, inspect layers, then **copy a replayable `apply_edits(fig)` function** (or save a `.mfe.json` session) so the same tweaks apply to a fresh figure later.

Does **not** rewrite your plotting scripts (unlike pylustrator).

## Install

From `Spike3DWorkEnv`:

```bash
cd mpl_figure_editor
uv sync
```

Or add as an editable sibling from Spike3D:

```bash
uv add --editable ../mpl_figure_editor
```

## Quickstart

```python
import matplotlib.pyplot as plt
from mpl_figure_editor import edit, apply_edits, save_session

fig, ax = plt.subplots()
ax.plot([1, 2, 3], [1, 4, 9])
ax.set_title("Demo")
ax.set_xlabel("x")

session = edit(fig)  # opens the editor (blocking); returns EditSession

# Copy Python from the toolbar, or:
print(session.to_python())

# Replay on a rebuilt figure:
fig2, ax2 = plt.subplots()
ax2.plot([1, 2, 3], [1, 4, 9])
ax2.set_title("Demo")
ax2.set_xlabel("x")
apply_edits(fig2, session)
# or: exec(session.to_python()); apply_edits(fig2)

save_session(session, "demo.mfe.json")
```

`edit()` with no argument uses the most recent figure (`plt.gcf()`).

## Example notebook

See [`examples/example_edit_and_replay.ipynb`](examples/example_edit_and_replay.ipynb) for a walkthrough: build a multi-panel figure, open the editor, replay edits, and save/load a `.mfe.json` session.

## Features (v1)

- Layer tree (figure → axes → artists); click to select
- Drag text / legend; axes position handles; arrow-key nudge
- Property panel: fonts, colors, line styles, visibility, zorder, figure size
- Figure size: **fit to window** by default; **Lock figure size** (View menu / toolbar / Properties) keeps a fixed W×H×DPI with scrollbars; editing figure size auto-locks so the size sticks
- Undo / redo of every recorded edit
- Export: clipboard Python `apply_edits`, `.mfe.json`, PNG/PDF/SVG
