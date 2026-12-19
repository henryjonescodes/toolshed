# Changing the viewer

Source is `kit/viewer/`; `kit/setup.sh` copies it to `~/.golem/viewer`. The wiring between the
viewer, the scene files and the rebuild loop is drawn in the golem author README.

## Layout

The page follows a 3D tool's layout. The viewport carries one floating header: the file chip on
the left, the tool groups on the right (View menu, Outline, Edges, Ruler, Section, then Note,
Snapshot and the theme switch). Tools that change what the viewport shows live there, never in
the sidebar.

The sidebar is the Outliner on top (parts, role filters, the detail version picker) over a tabbed
properties area: Part, Colors, Print and Notes, one context at a time, with a badge on a tab that
needs attention. The open tab is remembered.

## Files

- `ui.jsx`: the shared blocks. Panel (a tab's title and tools), Section (collapsible, with a
  `summary` shown while closed and `tools` shown while open), Row (every list line), Seg, Choice,
  Check, Field and FieldGroups (editors), Stats (figures as a property sheet), StackBars (bars on one
  scale with a legend of what is present), Popover, Properties, Icon, Level, and the `usePolled` hook.
- `stage.jsx`: what is drawn in 3D, including note pins and the draft pin.
- `panels.jsx` and `cad.jsx`: each tab built only from those blocks. `cells.jsx` is the cells
  field (rows of weighted, named cells).
- `App.jsx`: state and layout, inside `MenuHost`, the page's one right-click menu. A component
  opens it with `useMenu()(items)` as its `onContextMenu`; items are `{ label, run, checked,
  disabled, danger }` or `"-"`. Options that most people never touch go behind it, not on the panel. `style.css`: two themes on one set of variables.

A new sidebar feature is a Section of Rows, Fields or StackBars, not new markup. One control height
(24 px), one row height (22 px). Every group is a property sheet: labels right-aligned in one
column (`--label-w`), every control starting on the same line in the next. Switches are checkboxes
in the value column, after the choices. A choice of up to three options is a segmented control,
more is a menu. Only a control that needs the width (the cells plan) spans both columns.

## Parameters

The Part tab draws `source` from `<name>.scene.json` with no knowledge of the model:

| Key | Meaning |
|---|---|
| `params`, `defaults` | Current values and defaults, in field order |
| `choices` | Options per param; `on`/`off` draws a checkbox, up to three a segmented control, more a menu |
| `fields` | Per param: `label`, `group` (a section), `hint`, `placeholder`, `kind` (`cells`, `dims`, `short`), `advanced` (hidden until shown from the right-click menu); for dims ("3x3x7"), `track` (the number drawn as a Track, a ruler with a fill), its `unit`, `min`, `max`, `mm` ([per unit, plus] for the mm readout) and `stops` ([{at, label}], the usual values, which grab the pointer within 8 px); for cells, `grid` (`{field, pitch, inset}`: the dims field whose first two numbers are drawn as cells along the plan's edges, each `pitch` mm, the inside smaller by `inset`), `ends` (edge names), `extent` (inside width and depth in mm, so the plan is to scale and each cell shows its size) and `gap` (wall mm) |
| `live` | Rebuild on every change instead of a Rebuild button |
| `rebuild`, `dirs` | The command with `{python}`, `{out}`, `{dirN}`, `{params}`, and the folders it writes |
| `prebuild` | Build every one-choice neighbour in the background so a toggle swaps at once |

A model that declares none of the gridfinity keys gets none of the gridfinity editor.

`golem.brep` writes a `_face` vertex attribute and `scene.json` carries the face table; the Part
tab's Selection section reads both.

Download (in the viewport header) lists the model's print files from `/api/files`: its STL, STEP
and 3MF and files named after it (a bin's label parts), in its own folder and its rebuild's `dirs`.
Each is a plain link, so anyone with the viewer open can take a model without an agent.
