"""Run a model's script again, with params changed.

    golem rebuild <model.glb> [--param k=v ...]
    golem rebuild <model.glb> --prebuild

The command comes from the model's scene.json, written by the script's own export. Params changed
here live in the built model only; the script's defaults stay until someone edits them.

Its `source` record may list the folders the command writes (`dirs`, the first is `{out}`, the
others `{dir1}`, `{dir2}` in the command). With `prebuild: true`, --prebuild builds every variant one
choice away from the current params into a cache, and a later rebuild to one of them copies the
cached files in instead of running the script, so a toggle in the viewer lands at once.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CACHE = Path(os.environ.get("GOLEM_HOME") or Path.home() / ".golem") / "cache" / "variants"


def _source(glb):
    info = glb.with_name(glb.name[: -len(".glb")] + ".scene.json")
    source = (json.loads(info.read_text()) if info.exists() else {}).get("source")
    if not source:
        sys.exit(f"{glb.name} has no script on record; rebuild it with the tool that made it")
    return source


def _dirs(source, glb):
    return [str(d) for d in source.get("dirs") or [source.get("out") or str(glb.parent)]]


def _argv(source, params, dirs):
    argv = []
    for a in source["rebuild"]:
        if a == "{params}":
            for k, v in params.items():
                argv += ["--param", f"{k}={v}"]
            continue
        a = a.replace("{python}", source.get("python") or sys.executable).replace("{out}", dirs[0])
        for i, d in enumerate(dirs[1:], 1):
            a = a.replace(f"{{dir{i}}}", d)
        argv.append(a)
    return argv


def _run(source, params, dirs):
    env = {**os.environ, "GOLEM_PARAMS": json.dumps({k: str(v) for k, v in params.items()})}
    return subprocess.run(_argv(source, params, dirs), cwd=source["cwd"], env=env,
                          capture_output=True, text=True)


def _stamp(source, params):
    """What a cached variant was built from: the viewer lists only those that still match."""
    import golem
    script = source.get("script") or ""
    return {"version": golem.__version__, "script": script, "rebuild": source["rebuild"],
            "stamp": os.path.getmtime(script) if os.path.exists(script) else 0,
            "params": {k: str(v) for k, v in params.items()}}


def _slot(glb, source, params):
    """The cache folder for one set of params. The key covers the script and golem's version, so
    a change to either builds afresh."""
    st = _stamp(source, params)
    key = json.dumps([st["version"], st["script"], st["stamp"], st["rebuild"], sorted(st["params"].items())])
    model = hashlib.sha1(str(glb).encode()).hexdigest()[:12]
    return CACHE / model / hashlib.sha1(key.encode()).hexdigest()[:16]


def _done(slot, source, params):
    (slot / "variant.json").write_text(json.dumps(_stamp(source, params)))
    (slot / "done").touch()


def _from_cache(slot, dirs):
    """Copy a cached variant in, pointing its records back at the real folders."""
    if not (slot / "done").exists():
        return False
    for i, real in enumerate(dirs):
        for f in (slot / f"d{i}").iterdir():
            dest = Path(real) / f.name
            if f.suffix == ".json":
                text = f.read_text()
                for j, d in enumerate(dirs):
                    text = text.replace(str(slot / f"d{j}"), d)
                dest.write_text(text)
            else:
                shutil.copyfile(f, dest)
    return True


def _keep(slot, like, dirs, source, params):
    """Save the model's current files into slot, named as in the variant like, so going back to
    the current params is a cache hit too."""
    if (slot / "done").exists():
        return
    for i, real in enumerate(dirs):
        (slot / f"d{i}").mkdir(parents=True, exist_ok=True)
        for f in (like / f"d{i}").iterdir():
            src = Path(real) / f.name
            if not src.exists():
                return
            if f.suffix == ".json":
                text = src.read_text()
                for j, d in enumerate(dirs):
                    text = text.replace(d, str(slot / f"d{j}"))
                (slot / f"d{i}" / f.name).write_text(text)
            else:
                shutil.copyfile(src, slot / f"d{i}" / f.name)
    _done(slot, source, params)


def rebuild(glb, changes):
    glb = Path(glb).resolve()
    source = _source(glb)
    unknown = set(changes) - set(source.get("defaults", {}))
    if unknown:
        sys.exit(f"unknown params {sorted(unknown)}; known: {sorted(source.get('defaults', {}))}")
    params = {**source.get("params", {}), **{k: str(v) for k, v in changes.items()}}
    dirs = _dirs(source, glb)
    slot = _slot(glb, source, params) if source.get("prebuild") else None
    if slot and (slot / "done").exists():
        current = source.get("params", {})
        _keep(_slot(glb, source, current), slot, dirs, source, current)
    if slot and _from_cache(slot, dirs):
        print(f"{glb.name}: from the prebuilt variant")
        return 0
    done = _run(source, params, dirs)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


def neighbours(source):
    """Every params set one choice away from the current one."""
    params = source.get("params", {})
    for k, options in (source.get("choices") or {}).items():
        for v in options:
            if str(v) != str(params.get(k)):
                yield {**params, k: str(v)}


def prebuild(glb):
    glb = Path(glb).resolve()
    source = _source(glb)
    if not source.get("prebuild"):
        return 0
    made = 0
    for params in neighbours(source):
        slot = _slot(glb, source, params)
        if (slot / "done").exists():
            continue
        shutil.rmtree(slot, ignore_errors=True)
        dirs = [str(slot / f"d{i}") for i in range(len(_dirs(source, glb)))]
        for d in dirs:
            os.makedirs(d)
        if _run(source, params, dirs).returncode == 0:
            _done(slot, source, params)
            made += 1
    print(f"{glb.name}: {made} variants prebuilt")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="golem rebuild", description=__doc__.split("\n")[0])
    ap.add_argument("model")
    ap.add_argument("--param", action="append", default=[])
    ap.add_argument("--prebuild", action="store_true", help="build the variants one choice away into the cache")
    a = ap.parse_args(argv)
    if a.prebuild:
        return prebuild(a.model)
    return rebuild(a.model, dict(p.split("=", 1) for p in a.param))


if __name__ == "__main__":
    sys.exit(main())
