"""The agent's side of the viewer's review notes.

    golem review wait [<folder or model.glb>] [--timeout S]   block until the person presses Send
    golem review list [<folder or model.glb>] [--all]         open notes, without waiting
    golem review reply <model.glb> <n> "<text>"               answer note n; the person resolves it

Without a path, the models folder is GOLEM_MODELS, else the Models line of golem's config.md.
The viewer keeps <name>.comments.json (the notes) and <name>.review.json (when they were sent) beside
each model, and reads the .golem-listening heartbeat this writes while it waits.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

SKIP = {"node_modules", ".git", "_old", "downloads"}
HEARTBEAT = ".golem-listening"


def models_root():
    if os.environ.get("GOLEM_MODELS"):
        return Path(os.environ["GOLEM_MODELS"])
    home = Path(os.environ.get("GOLEM_HOME") or Path.home() / ".golem")
    config = home / "config.md"
    found = re.search(r"^- Models: `([^`<]+)`", config.read_text() if config.exists() else "", re.M)
    if not found:
        sys.exit("no models folder: pass a path, set GOLEM_MODELS, or fill in the Models line of config.md")
    return Path(found.group(1))


def viewer_url(model):
    """The viewer's link to a model, or None when it sits outside the models folder."""
    try:
        rel = Path(model).resolve().relative_to(models_root().resolve())
    except (SystemExit, ValueError):
        return None
    home = Path(os.environ.get("GOLEM_HOME") or Path.home() / ".golem")
    config = home / "config.md"
    port = re.search(r"^- Viewer port: `(\d+)`", config.read_text() if config.exists() else "", re.M)
    return f"http://localhost:{port.group(1) if port else 3940}/?f={quote(rel.as_posix())}"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _read(path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def _files(target, suffix):
    if target.is_file():
        stem = target.name.split(".")[0]
        path = target.with_name(stem + suffix)
        return [path] if path.exists() else []
    found = []
    for folder, dirs, names in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        found += [Path(folder) / n for n in names if n.endswith(suffix)]
    return sorted(found)


def _model(comments_file):
    return comments_file.with_name(comments_file.name[: -len(".comments.json")] + ".glb")


def _rebuilt_since(model, note):
    built = note.get("model_built")
    if not built or not model.exists():
        return False
    seen = datetime.fromisoformat(built.replace("Z", "+00:00")).timestamp()
    return model.stat().st_mtime - seen > 1


def waiting(note):
    """An open note whose last word is the person's."""
    thread = note.get("thread") or []
    if note.get("status") == "resolved":
        return False
    if thread:
        return thread[-1].get("by") != "agent"
    return not note.get("reply")


def describe(comments_file, notes):
    model = _model(comments_file)
    lines = [f"{model}"]
    if viewer_url(model):
        lines.append(f"  viewer: {viewer_url(model)}")
    source = _read(model.with_name(model.name[: -len(".glb")] + ".scene.json"), {}).get("source")
    if source:
        lines.append(f"  built by {source['script']}")
        changed = [f"{k}={v} (script default {source['defaults'].get(k)})" for k, v in source.get("params", {}).items()
                   if str(v) != str(source.get("defaults", {}).get(k))]
        if changed:
            lines.append(f"  params changed in the viewer, not yet in the script: {', '.join(changed)}")
    for note in notes:
        lines.append(f"  #{note['n']} on {note.get('part')} ({note.get('slot')}) at {note.get('point')}: {note.get('text')}")
        face = note.get("face")
        if face:
            feature = f"feature {face['feature']}, " if face.get("feature") else ""
            params = f", shaped by {', '.join(face['params'])}" if face.get("params") else ""
            size = " x ".join(f"{v:g}" for v in face.get("size", []))
            lines.append(f"      face: {feature}{face.get('label')} (centre {face.get('center')}, {size} mm{params})")
        if note.get("reply"):
            lines.append(f"      agent: {note['reply']}")
        for entry in note.get("thread") or []:
            lines.append(f"      {entry.get('by')}: {entry.get('text')}")
        if note.get("shot"):
            lines.append(f"      screenshot: {model.parent / note['shot']}")
        if _rebuilt_since(model, note):
            lines.append("      the model was rebuilt after this note was pinned")
    open_ones = [n for n in notes if waiting(n)]
    if open_ones:
        lines.append(f"  next: change the script, rebuild, then for each note: golem review reply {model} {open_ones[0]['n']} \"what changed\"")
    return "\n".join(lines)


def open_notes(target, everything=False):
    out = []
    for path in _files(target, ".comments.json"):
        notes = [n for n in _read(path, []) if everything or n.get("status") != "resolved"]
        if notes:
            out.append((path, notes))
    return out


def take_sent(target):
    """Review files sent since the last take, marked as seen."""
    sent = []
    for path in _files(target, ".review.json"):
        state = _read(path, {})
        if state.get("sent", "") > state.get("seen", ""):
            state["seen"] = state["sent"]
            _write(path, state)
            sent.append(path.with_name(path.name[: -len(".review.json")] + ".comments.json"))
    return sent


def wait(target, timeout):
    folder = target if target.is_dir() else target.parent
    try:
        root = models_root()   # the viewer looks for the heartbeat at the top of its models folder
    except SystemExit:
        root = folder
    beat = root / HEARTBEAT
    end = time.monotonic() + timeout if timeout else None
    try:
        while True:
            beat.write_text(_now())
            sent = take_sent(target)
            if sent:
                for path in sent:
                    notes = [n for n in _read(path, []) if waiting(n)]
                    print(describe(path, notes) if notes else f"{_model(path)}\n  sent with no unanswered notes: the person is done with this round")
                return 0
            if end and time.monotonic() > end:
                print("nothing sent")
                return 2
            time.sleep(1)
    finally:
        beat.unlink(missing_ok=True)


def reply(target, number, text):
    model = target.with_name(target.name.split(".")[0] + ".glb")
    path = model.with_suffix(".comments.json")
    notes = _read(path, [])
    for note in notes:
        if note.get("n") == number:
            note.setdefault("thread", []).append({"by": "agent", "text": text, "at": _now()})
            _write(path, notes)
            print(f"replied to #{number} in {path}")
            return 0
    sys.exit(f"no note #{number} in {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="golem review", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("wait")
    w.add_argument("path", nargs="?")
    w.add_argument("--timeout", type=float, default=0)
    listing = sub.add_parser("list")
    listing.add_argument("path", nargs="?")
    listing.add_argument("--all", action="store_true")
    r = sub.add_parser("reply")
    r.add_argument("path")
    r.add_argument("n", type=int)
    r.add_argument("text")
    args = parser.parse_args(argv)
    if args.command == "reply":
        return reply(Path(args.path).resolve(), args.n, args.text)
    target = Path(args.path).resolve() if args.path else models_root().resolve()
    if not target.exists():
        sys.exit(f"not found: {target}")
    if args.command == "wait":
        return wait(target, args.timeout)
    found = open_notes(target, args.all)
    print("\n".join(describe(p, n) for p, n in found) if found else "no open notes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
