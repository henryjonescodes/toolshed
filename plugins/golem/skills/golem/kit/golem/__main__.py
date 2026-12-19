"""One command for golem: golem <command> [args] (the same as python -m golem)."""
import importlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# name: (module with a main(argv), help)
MODULES = {
    "review": ("golem.review", "notes pinned in the viewer: wait, list, reply"),
    "show": ("golem.show", "put a STEP, STL or 3MF into the viewer"),
    "rebuild": ("golem.rebuild", "rerun a model's script with params changed"),
    "check": ("golem.printcheck", "can it print: thin walls per nozzle"),
    "supports": ("golem.overhang", "overhangs and ceilings"),
    "swaps": ("golem.swaps", "color changes by layer"),
    "lod": ("golem.lod", "levels of detail"),
    "record": ("golem.part", "write a manifest for a file another tool made"),
    "compare": ("golem.meshcheck", "do two STLs match"),
    "gridfinity": ("golem.gridfinity", "bins, labels, baseplates"),
    "plate": ("golem.plate", "lay STLs onto one plate of a Studio project"),
}
# name: (script run as it is, help)
SCRIPTS = {
    "slice": ("bambu/slice.py", "slice a 3MF with Bambu Studio: time, grams, swaps"),
    "settings": ("bambu/settings.py", "show or copy a 3MF's settings"),
    "designer": ("bambu/designer.py", "carry downloads' print settings onto their own objects"),
    "layers": ("bambu/gcode_layers.py", "filament per layer in a sliced 3MF"),
    "topview": ("bambu/gcode_topview.py", "paint what prints, seen from above"),
    "support-audit": ("bambu/support_audit.py", "what each extrusion rests on"),
}
# golem blender <verb>: script run inside headless Blender
BLENDER = {"import": "to_blender.py", "export": "from_blender.py", "regen": "regen_cad.py", "testpiece": "testpieces.py"}
FREECAD = {"check": "check.py", "params": "param_check.py"}


def _app(key, default):
    from golem.scene import _config_value
    return _config_value(key) or default


def _blender(args):
    if not args or args[0] not in BLENDER:
        sys.exit("golem blender import <out.blend> <inputs...> | export <file.blend> <out.3mf> | "
                 "regen <file.blend> | testpiece <file.blend> band|fonttile ...")
    verb, rest = args[0], args[1:]
    cmd = [_app("Blender", "/Applications/Blender.app/Contents/MacOS/Blender"), "--background"]
    if verb == "import":
        cmd.append("--factory-startup")
        template = _app("Studio template project for exports", "")
        if "--template" not in rest and Path(template).is_file():
            rest = rest + ["--template", template]
    else:
        if not rest:
            sys.exit(f"golem blender {verb} needs the .blend file first")
        cmd.append(str(Path(rest[0]).resolve()))
        rest = rest[1:]
    return subprocess.call(cmd + ["--python-exit-code", "1", "--python", str(HERE / "blender" / BLENDER[verb]), "--"] + rest)


def _freecad(args):
    if not args or args[0] not in FREECAD:
        sys.exit("golem freecad check <file.step> | params <file.FCStd> alias=value ...")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    cmd = "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd"
    return subprocess.call([cmd, str(HERE / "freecad" / FREECAD[args[0]]), "--pass"] + args[1:], env=env)


def main():
    name, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if name == "blender":
        return _blender(args)
    if name == "freecad":
        return _freecad(args)
    if name in SCRIPTS:
        return subprocess.call([sys.executable, "-I", str(HERE / SCRIPTS[name][0])] + args)
    if name not in MODULES:
        print(__doc__)
        listed = [(c, t) for c, (_, t) in {**MODULES, **SCRIPTS}.items()]
        listed += [("blender", "import, export, regen, testpiece"), ("freecad", "check a STEP, try FCStd params")]
        for command, text in listed:
            print(f"  {command:14} {text}")
        return 0 if name in ("", "-h", "--help") else 1
    module = importlib.import_module(MODULES[name][0])
    sys.argv = [f"golem {name}"] + args
    if name == "record":
        return module._record(args)
    if name == "compare":
        return module.main(args)
    if name == "gridfinity":
        return module._main(args)
    return module.main()


if __name__ == "__main__":
    sys.exit(main())
