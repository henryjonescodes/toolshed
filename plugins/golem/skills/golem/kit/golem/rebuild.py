"""Run a model's script again, with params changed.

    golem rebuild <model.glb> [--param k=v ...]

The command comes from the model's scene.json, written by the script's own export. Params changed
here live in the built model only; the script's defaults stay until someone edits them.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def rebuild(glb, changes):
    glb = Path(glb).resolve()
    info_path = glb.with_name(glb.name[: -len(".glb")] + ".scene.json")
    source = (json.loads(info_path.read_text()) if info_path.exists() else {}).get("source")
    if not source:
        sys.exit(f"{glb.name} has no script on record; rebuild it with the tool that made it")
    unknown = set(changes) - set(source.get("defaults", {}))
    if unknown:
        sys.exit(f"unknown params {sorted(unknown)}; known: {sorted(source.get('defaults', {}))}")
    params = {**source.get("params", {}), **changes}
    argv = []
    for a in source["rebuild"]:
        if a == "{params}":
            for k, v in params.items():
                argv += ["--param", f"{k}={v}"]
        else:
            argv.append(a.replace("{python}", source.get("python") or sys.executable)
                        .replace("{out}", source.get("out") or str(glb.parent)))
    env = {**os.environ, "GOLEM_PARAMS": json.dumps({k: str(v) for k, v in params.items()})}
    done = subprocess.run(argv, cwd=source["cwd"], env=env)
    return done.returncode


def main(argv=None):
    ap = argparse.ArgumentParser(prog="golem rebuild", description=__doc__.split("\n")[0])
    ap.add_argument("model")
    ap.add_argument("--param", action="append", default=[])
    a = ap.parse_args(argv)
    return rebuild(a.model, dict(p.split("=", 1) for p in a.param))


if __name__ == "__main__":
    sys.exit(main())
