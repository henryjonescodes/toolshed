# One path from a request to a print

Four skills, one environment, one command, one viewer. Each skill owns one tool; this file says how they
join up and why each choice was made.

```mermaid
flowchart LR
  R[Request] --> C{Source}
  C -->|precise part| B[build123d script]
  C -->|gridfinity bin| G[Gridfinity Extended through OpenSCAD]
  C -->|sculpted, text, art| N[Blender-native script or edit]
  B --> M[(STL + STEP + .cad.json)]
  G --> M
  N --> M
  M --> TB[to_blender: review and edit]
  TB -->|edit cad_ params| RG[regen_cad: rerun the generator]
  RG --> TB
  TB --> FB[from_blender: Studio 3MF + STLs + manifests]
  FB --> S[golem slice: time, grams, swaps]
  S -->|the person presses Print| P[Printer]
```

## The environment and the models folder

golem's tooling is the plugin; its machine side is `~/.golem`: one venv, the helper package and
the machine config. `kit/setup.sh` recreates it from `kit/requirements.txt`, so a wiped venv
costs one command and never a reconstruction from memory, and the session hook keeps the helper
package in step with the installed plugin version. The venv is never shipped in the plugin: it
is about two gigabytes of platform binaries.

The person's models live apart from both, in a models folder (ideally its own git repo) with
model scripts and their build folders. A project folder (a drawer of bins, a badge) keeps its own scripts
and deliverables and runs them with golem's Python; it does not grow a venv of its own.

## One engine, two libraries, one kernel

build123d is the engine for new parts. It is the more current API (builder and algebra modes,
proper selectors), and the model skill and the viewer are built on it.

CadQuery stays only as a library runtime, because cq-gridfinity (MIT, maintained, on PyPI) is
the most complete gridfinity generator for Python and porting it buys nothing. The two share the
OCP kernel when the versions line up: build123d 0.12 with CadQuery 2.8 both run on OCP 7.9.3.
build123d 0.13 and later moved to OCP 8, which CadQuery cannot load (`TColgp_HArray1OfPnt` is
gone), so the pins move together. With one kernel a CadQuery solid becomes a build123d solid in
memory (`Shape.cast(cq_shape.wrapped)`), so a bin from cq-gridfinity can be cut, filleted and
combined with build123d code before export.

Gridfinity bins themselves moved to Gridfinity Extended (OpenSCAD, GPL-3.0, widely used and
actively maintained), because it carries every standard bin feature as a documented switch: the
lip styles, scoop, efficient floor, magnets and a socket for each common label system. golem calls
it on the command line and treats the STL as a mesh, so its license does not reach golem's code,
and the switches pass through to the viewer for rebuilds. cq-gridfinity stays for baseplates,
trays and bins that need build123d cuts.

The decision holds until CadQuery ships on OCP 8. Then unpin both, rerun the gridfinity match
check (`golem.meshcheck` against the last known STLs), and keep whichever pair passes.

## The part manifest

Every generated part leaves `<name>.stl`, `<name>.step` when the source is a solid, and
`<name>.cad.json`: kind, source script, params, the regen command, output paths, volume and size,
filament slot when known. `golem.part` writes it: `emit()` from a model script, `record` for a
file another tool made (a project script that takes names, a Blender script). The schema is in
the module docstring.

The regen command is an argv template (`{python}`, `{out}`, `{params}`), which is what lets a
part be rebuilt from outside its own script: from Blender, from a batch, from a later session.

## Blender is the review and edit surface

`golem blender import` brings in an STL with its manifest: the full manifest on the object as
`bambu_cad`, and every param as its own `cad_<name>` custom property, editable in the N panel.
After editing a param, `golem blender regen` reruns the generator and swaps the mesh in place, keeping
position, plate, materials and modifiers. Mesh edits and modifiers are the person's; they ride
on top and are applied at export. `golem blender export --stl-dir` writes each STL with its manifest
back beside it, params as edited and a list of modifiers applied, so a part edited in Blender
still says where it came from.

Blender-native parts (a badge modeled in Blender Python, a sculpt) enter the same way: run the
script, then `golem record` the STL with `--kind blender` and a regen command that runs
Blender in the background.

## One viewer, one export

Every kind of model ends as `<name>.glb` plus `<name>.scene.json`, so one viewer serves them all
and a note always arrives the same way. CAD faces are tagged per vertex and described in the
scene record, which is what lets a note name a hole rather than a point in space.

## One exit to the printer

`golem blender export` writes a Studio 3MF against a template project, which carries the printer,
filaments and process. The command-line slicer then reports time, grams and swap time per plate
without touching the Studio window, which the person may be using. The app is for what needs
eyes: the final look in Preview, and Print.

## What was vendored, and what was not

| Candidate | License, upkeep | Decision |
|---|---|---|
| cq-gridfinity | MIT, on PyPI, active | Dependency, pinned. Not vendored. |
| MCP for Blender (formerly blender-mcp) | GPL 3 since 2.4 (MIT before), active | Optional, not wired in. Gives a live link to an open Blender (run Python, look at the viewport), which file round trips cannot. Costs: an unauthenticated local socket that runs any Python, anonymous telemetry unless `DISABLE_TELEMETRY=true`, and an addon the person installs. Turn it on per machine if live editing is wanted. |
| text-to-cad | MIT, build123d based | Not vendored. Its installer adds itself to every agent and auto-updates, and it slices with OrcaSlicer, which would be a second exit. Worth reading for ideas. |
| Community build123d skills | Unreviewed, mixed | Not vendored; the model skill already covers the API traps met in practice. |
| gflabel | build123d gridfinity labels | Dependency, pinned. Draws label art. |
| Gridfinity Extended | OpenSCAD, GPL-3.0, active | Vendored at a pinned commit in `~/.golem/vendor`, run as a command. Its STLs are data, so the license stays with it. |
