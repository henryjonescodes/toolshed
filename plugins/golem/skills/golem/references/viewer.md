# Changing the viewer

Source is `kit/viewer/`; `kit/setup.sh` copies it to `~/.golem/viewer`.

The viewer (`~/.golem/viewer`, Vite with React Three Fiber) is split into `ui.jsx` (the shared
sidebar blocks: Panel, Section, Row, Seg, Pills, Stats, Level, and the `usePolled` hook),
`stage.jsx` (what is drawn in 3D), `panels.jsx` and `cad.jsx` (each panel built only from those blocks) and
`App.jsx` (state and layout). A new sidebar feature is a Section of Rows, not new markup. Every
Section collapses and passes a `summary`: the one line its heading shows while closed, so a
collapsed section still says where things stand. The Outliner's Versions list is the base detail
level, and a part's level tag overrides it.

`golem.brep` writes a `_face` vertex attribute and `scene.json` carries the face table and the
script; the viewer's Part panel reads both.
