# Setting up code CAD on macOS

The Python side (venv, pinned versions, the golem helper package) is installed by the golem
skill's `kit/setup.sh` into `~/.golem`, from the `requirements.txt` beside it, which holds the
versions known to work together. A session start refreshes the helpers and says when the pins
changed. build123d supports Python 3.11 to 3.14; the script picks a Homebrew 3.12 or 3.13 first.
FreeCAD is still installed by hand. FreeCAD 26.3 worked at the time of writing.

## FreeCAD

```bash
brew install --cask freecad
```

A freshly downloaded FreeCAD is quarantined. Until the app has been opened once from Finder and
the macOS "downloaded from the internet" prompt has been accepted, macOS kills both
`freecadcmd` and the app binary when run from a shell, with exit code 137 and no message. The
system log shows `Security policy would not allow process`. Ask the person to open FreeCAD once
and accept the prompt; do not strip the quarantine attribute for them.

## Models folder

Create `exports/`, a folder for model scripts, and a `README.md` for the person that covers:
starting the viewer, running a script, where exports land, opening a STEP in FreeCAD, and editing
the Params sheet of a parametric FCStd. Model scripts import from `golem` directly; FreeCAD
scripts put `~/.golem/lib` on `sys.path` first, as the FCStd template shows.
