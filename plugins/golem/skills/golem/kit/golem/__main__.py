"""One command for golem's library: python -m golem <command> [args]."""
import importlib
import sys

COMMANDS = {
    "review": ("golem.review", "notes pinned in the viewer: wait, list, reply"),
    "check": ("golem.printcheck", "can it print: thin walls per nozzle"),
    "supports": ("golem.overhang", "overhangs and ceilings"),
    "swaps": ("golem.swaps", "color changes by layer"),
    "lod": ("golem.lod", "levels of detail"),
    "record": ("golem.part", "write a manifest for a file another tool made"),
    "compare": ("golem.meshcheck", "do two STLs match"),
    "gridfinity": ("golem.gridfinity", "bins, labels, baseplates"),
}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in COMMANDS:
        print(__doc__)
        for command, (_, text) in COMMANDS.items():
            print(f"  {command:11} {text}")
        return 0 if name in ("", "-h", "--help") else 1
    module = importlib.import_module(COMMANDS[name][0])
    sys.argv = [f"golem {name}"] + sys.argv[2:]
    if name == "record":
        return module._record(sys.argv[1:])
    if name == "compare":
        return module.main(sys.argv[1:])
    if name == "gridfinity":
        return module._main(sys.argv[1:])
    return module.main()


if __name__ == "__main__":
    sys.exit(main())
