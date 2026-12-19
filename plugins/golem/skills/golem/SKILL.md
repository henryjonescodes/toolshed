---
name: golem
description: "Start here for golem, the 3D toolkit: the viewer where the person reviews models and pins notes back to the agent, the route from an idea to a print across the model, blender and bambu skills, and setup of ~/.golem. Triggers on: '/golem', 'design and print', 'new design', 'I want to print', 'show it in the viewer', 'open the viewer', 'let me comment on the model', 'check my notes', 'set up golem', 'install the cad tools', 'golem is not installed', 'does it still match'."
---

# golem

A person and an agent work on a model together. The agent builds it as code; the person looks at it
in the golem viewer and pins notes; the agent changes it. Why the pieces are as they are:
`references/design.md`.

## Route the request

| The request | Skill |
|---|---|
| A precise part, gridfinity, a stylized multicolor scene, a FreeCAD file | model |
| Sculpted shapes, text and art, hand edits, plates and colors | blender |
| Time, grams, swaps, slicer settings, the Studio app | bambu |

One command drives all of it: `~/.golem/bin/golem`. A job usually runs: model, review in the viewer, slice,
report. The person presses Print.

## Review loop: how the person and the agent work on a model

Every model the person should look at goes through the golem viewer. It is the one place their
feedback comes from: they pin notes on the model and press **Send to agent**.

1. Build the model. Every path writes one: a model script (`emit()` or the scene kit), FreeCAD's
   `fp.save()`, or `golem show` for a STEP, STL or 3MF.
2. Start the viewer (below) and open the `review:` link the build printed.
3. Start this in the background, so sending the notes wakes the session:

   ```bash
   ~/.golem/bin/golem review wait <model.glb or project folder>
   ```

4. When it returns, read each note and open its screenshot: it shows what the person saw, with
   the pin on it. A note on a CAD model also names the face, the feature and the params that
   shape it, and the script that built it. `point` is in the script's Z-up coordinates.
   Params the person changed in the viewer are listed as not yet in the script: write them into
   the script's defaults before rebuilding, or the rebuild undoes them.
5. Make the changes, rebuild (the viewer reloads by itself), then answer every note with
   `golem review reply <model.glb> <n> "what changed"`. The person resolves notes; never
   resolve or edit them for the person.
6. Start the wait again. `review list` shows open notes without waiting, which is the first thing
   to run when picking up a model from an earlier session.

`~/.golem/bin/golem` lists every command.

## The viewer

Start it through the desktop app's preview with a launch entry that runs
`npm --prefix ~/.golem/viewer run dev` with `GOLEM_MODELS` set to the models folder, port 3940.
`http://localhost:3940/` lists every model as a card with a rendered thumbnail and its open notes. The page renders a missing or stale thumbnail once and the server keeps it as `<name>.thumb.png` beside the model, an image an agent can send as is.

What the person can do there, so point them at it rather than describing the model in chat:

- Click a face to measure it ("hole ⌀4 along Z") and pin a note on it, then **Send to agent**.
- Change a parameter in the Part tab: a live model rebuilds on the click, and a prebuilt variant
  swaps in at once.
- From the viewport toolbar: camera views, Outline, Edges, the Ruler (`r`) for overall size, and
  Section to cut the model open along an axis. The theme switch is there too (dark by default).
- The Print tab for thin walls (`k`), supports and color swaps (`s`).

Notes live in `<name>.comments.json` beside the model. Work them through `golem review`, never by
editing the file. From the browser tools, `golem.view("iso" | "front" | "top" | ...)`,
`golem.frame(part)`, `golem.look(eye, target)` and `await golem.snap(name)` drive the camera; the
page only draws while the browser pane is visible. Changing the viewer itself: `references/viewer.md`.

## Install and keep current

Everything machine-side lives in golem's home, `~/.golem` (or `$GOLEM_HOME`):

- `venv/`: the one Python for every model script and project tool. Run them with
  `~/.golem/venv/bin/python`; never build a second venv for one project.
- `lib/golem/`: all of golem's code, on the venv's path, copied from this skill's `kit/golem/`.
- `bin/golem`: the one command for all of it.
- `viewer/`: the review viewer, copied from `kit/viewer/` with its packages installed in place.
- `config.md`: machine values (models folder, projects folder, Blender and Studio paths,
  viewer port, and for printing the printer, its nozzles and the usual layer height). Written
  once from `kit/config.template.md`, then the person's. When a line is still a placeholder and
  the task needs it, ask once and write it in.

```bash
sh kit/setup.sh
```

Builds or repairs all of it. Packages download only when `kit/requirements.txt` changed; a venv
on other pins is moved to `venv.old`, never deleted. `--check` reports without changing
anything. The plugin's session hook runs `--quick`, which copies newer helpers in after a
plugin update and prints one line when the pins changed or golem is not installed yet: run the
full setup then, in the background, since it downloads about a gigabyte the first time.

**The pins move together.** build123d 0.12 and CadQuery 2.8 share the OCP 7.9 kernel; build123d
0.13 and later need OCP 8, which CadQuery cannot load, and the failure is an ImportError deep in
CadQuery (`TColgp_HArray1OfPnt`). Do not upgrade build123d alone.

## Manifests

Every built part leaves `<name>.cad.json`: its script, params, regen command and size. It is what
lets a part be rebuilt from Blender or a later session. A file another tool made gets one with
`~/.golem/bin/golem record <file.stl> --kind cadquery --source <script> --regen "<command with {out}>"`, run from
the folder that command expects.

Before replacing a part made another way, rebuild it into a scratch folder and run
`~/.golem/bin/golem compare <old.stl> <new.stl>`, which exits 1 when volume or bounding box differ. Never rebuild
into the folder that holds printed deliverables.

## Report back

What was made (file paths), its manifest params, the match check when something was rebuilt,
and the slicer's time and grams per plate. Name anything left at a default the person may want
to choose.
