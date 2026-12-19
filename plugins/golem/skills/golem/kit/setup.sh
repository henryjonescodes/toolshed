#!/bin/sh
# Install, repair or refresh golem's local environment in $GOLEM_HOME (default ~/.golem):
#   venv/         Python with build123d and CadQuery on one OCP kernel, cq-gridfinity
#   lib/golem/    the golem helper package (the `golem` command's code), on the venv's path
#   bin/golem     the one command
#   config.md     machine values: models folder, Blender and Bambu Studio paths
#   viewer/       the review viewer (Vite + React Three Fiber), node_modules installed in place
#   vendor/gridfinity_extended_openscad/   Gridfinity Extended at GFE_COMMIT, run through OpenSCAD
#
#   sh setup.sh            build or repair everything (downloads packages when the pins changed)
#   sh setup.sh --check    report only, change nothing
#   sh setup.sh --quick    offline refresh for the session hook: update lib/golem from this
#                          plugin version, and say in one line when a full setup is needed
#
# A venv on other pins is moved to venv.old, never deleted.
set -eu

MODE="${1:-}"
KIT="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="${GOLEM_HOME:-$HOME/.golem}"
VENV="$HOME_DIR/venv"
LIB="$HOME_DIR/lib"
PINS="$KIT/requirements.txt"
CONFIG="$HOME_DIR/config.md"
GFE_REPO="https://github.com/ostat/gridfinity_extended_openscad.git"
GFE_COMMIT="94d5a3e2d39e0b90894c042a255fc487cfcc9197"
GFE="$HOME_DIR/vendor/gridfinity_extended_openscad"

version_of() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1" 2>/dev/null; }

# a session on an older plugin copy must not replace newer helpers or viewer
installed_is_newer() {
  have="$(version_of "$LIB/golem/__init__.py")"
  mine="$(version_of "$KIT/golem/__init__.py")"
  [ -n "$have" ] && [ "$have" != "$mine" ] &&
    [ "$(printf '%s\n%s\n' "$have" "$mine" | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)" = "$have" ]
}

sync_viewer() {
  mkdir -p "$HOME_DIR/viewer"
  if ! diff -rq -x node_modules "$KIT/viewer" "$HOME_DIR/viewer" >/dev/null 2>&1; then
    if ! cmp -s "$KIT/viewer/package.json" "$HOME_DIR/viewer/package.json"; then
      VIEWER_DEPS=changed
    fi
    rsync -a --exclude node_modules "$KIT/viewer/" "$HOME_DIR/viewer/"
    echo "golem: viewer updated"
  fi
}

write_command() {
  mkdir -p "$HOME_DIR/bin"
  printf '#!/bin/sh\nexec "%s/bin/python" -m golem "$@"\n' "$VENV" > "$HOME_DIR/bin/golem"
  chmod +x "$HOME_DIR/bin/golem"
}

sync_lib() {
  mkdir -p "$LIB/golem"
  if ! diff -rq -x __pycache__ "$KIT/golem" "$LIB/golem" >/dev/null 2>&1; then
    rsync -a --delete --exclude __pycache__ "$KIT/golem/" "$LIB/golem/"
    echo "golem: helpers updated to $(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$LIB/golem/__init__.py")"
  fi
}

if [ "$MODE" = "--quick" ]; then
  if [ ! -x "$VENV/bin/python" ]; then
    echo "golem: not installed on this machine. Run: sh \"$KIT/setup.sh\""
  elif ! cmp -s "$PINS" "$HOME_DIR/requirements.txt"; then
    echo "golem: package pins changed in this plugin version. Run: sh \"$KIT/setup.sh\""
  fi
  if [ -d "$HOME_DIR" ] && installed_is_newer; then
    echo "golem: this session's plugin is older than the installed helpers; left them alone"
  elif [ -d "$HOME_DIR" ]; then
    sync_lib
    write_command
    VIEWER_DEPS=
    sync_viewer
    if [ -n "$VIEWER_DEPS" ] || [ ! -d "$HOME_DIR/viewer/node_modules" ]; then
      echo "golem: viewer packages need installing. Run: npm install --prefix \"$HOME_DIR/viewer\""
    fi
  fi
  exit 0
fi

pick_python() {
  for p in python3.12 python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.13 python3.11; do
    if command -v "$p" >/dev/null 2>&1; then echo "$p"; return; fi
  done
  echo "no Python 3.11 to 3.13 found; install one (brew install python@3.12)" >&2
  exit 1
}

pins_ok() {
  [ -x "$VENV/bin/python" ] || return 1
  "$VENV/bin/python" - "$PINS" <<'EOF'
import sys
from importlib.metadata import version, PackageNotFoundError
bad = []
for line in open(sys.argv[1]):
    line = line.split("#")[0].strip()
    if "==" not in line:
        continue
    name, want = line.split("==")
    try:
        have = version(name)
    except PackageNotFoundError:
        have = None
    if have != want:
        bad.append(f"{name} {have} (want {want})")
print("pins: " + (", ".join(bad) if bad else "all match"))
sys.exit(1 if bad else 0)
EOF
}

if [ "$MODE" = "--check" ]; then
  pins_ok || { echo "venv needs setup: $VENV"; exit 1; }
  diff -rq -x __pycache__ "$KIT/golem" "$LIB/golem" >/dev/null 2>&1 || { echo "helpers out of date: $LIB/golem"; exit 1; }
  echo "golem ok: $HOME_DIR"
  exit 0
fi

mkdir -p "$HOME_DIR"
if pins_ok; then
  echo "venv ok: $VENV"
else
  if [ -e "$VENV" ]; then
    [ -e "$HOME_DIR/venv.old" ] && mv "$HOME_DIR/venv.old" "$HOME_DIR/venv.old.$(date +%s)"
    mv "$VENV" "$HOME_DIR/venv.old"
    echo "moved the previous venv to $HOME_DIR/venv.old"
  fi
  PY="$(pick_python)"
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install -q --upgrade pip
  "$VENV/bin/python" -m pip install -q -r "$PINS"
  pins_ok
fi
cp "$PINS" "$HOME_DIR/requirements.txt"

sync_lib
write_command
VIEWER_DEPS=
sync_viewer
if command -v npm >/dev/null 2>&1; then
  if [ -n "$VIEWER_DEPS" ] || [ ! -d "$HOME_DIR/viewer/node_modules" ]; then
    npm install --prefix "$HOME_DIR/viewer" --no-audit --no-fund --silent && echo "viewer packages installed"
  fi
else
  echo "viewer: npm not found, so the review viewer is not installed"
fi
if [ "$(git -C "$GFE" rev-parse HEAD 2>/dev/null)" != "$GFE_COMMIT" ]; then
  [ -d "$GFE/.git" ] || git clone -q --filter=blob:none "$GFE_REPO" "$GFE"
  git -C "$GFE" fetch -q --depth 1 origin "$GFE_COMMIT" && git -C "$GFE" checkout -q "$GFE_COMMIT" &&
    echo "gridfinity extended: $GFE_COMMIT"
fi
SITE="$("$VENV/bin/python" -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")"
echo "$LIB" > "$SITE/golem.pth"

BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
STUDIO="${BAMBU_STUDIO:-/Applications/BambuStudio.app/Contents/MacOS/BambuStudio}"
if [ ! -e "$CONFIG" ]; then
  sed -e "s|@BLENDER@|$BLENDER|" -e "s|@STUDIO@|$STUDIO|" -e "s|@HOME_DIR@|$HOME_DIR|" \
    "$KIT/config.template.md" > "$CONFIG"
  echo "wrote $CONFIG: fill in the models folder"
fi

"$VENV/bin/python" -c "import build123d, cadquery, cqgridfinity, trimesh, manifold3d, golem.scene, golem; print('imports ok: build123d', build123d.__version__, 'cadquery', cadquery.__version__, 'trimesh', trimesh.__version__, 'golem', golem.__version__)"
[ -x "$BLENDER" ] && echo "blender: $BLENDER" || echo "blender: not found (set BLENDER)"
[ -x "$STUDIO" ] && echo "bambu studio: $STUDIO" || echo "bambu studio: not found (set BAMBU_STUDIO)"
OPENSCAD="${OPENSCAD:-/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD}"
[ -x "$OPENSCAD" ] && echo "openscad: $OPENSCAD" ||
  echo "openscad: not found; gridfinity bins need it: brew install --cask openscad@snapshot"
