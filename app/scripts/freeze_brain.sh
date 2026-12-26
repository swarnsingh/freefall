#!/bin/sh
# A copy of the brain at one commit, for the app built from that commit:
# editing this folder, or going back to an older app, then never pairs an app
# with a brain it was not tested with.
#
#   sh app/scripts/freeze_brain.sh COMMIT    prints the folder
#
# The copy has its own small Python environment that borrows the packages
# already installed in this checkout's .venv. Nothing is downloaded.
#   FREEFALL_SUPPORT_DIR   Freefall's data folder, for a trial
set -eu
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SUPPORT="${FREEFALL_SUPPORT_DIR:-$HOME/Library/Application Support/Freefall}"
C="$(git -C "$REPO" rev-parse --short=12 --verify "$1^{commit}")"
OUT="$SUPPORT/brains/$C"
PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || { echo "error: no Python environment in $REPO/.venv" >&2; exit 1; }
if [ ! -f "$OUT/commit" ]; then
  [ ! -e "$OUT" ] || { echo "error: $OUT exists but is not finished" >&2; exit 1; }
  TMP="$SUPPORT/brains/.$C.$$"
  mkdir -p "$TMP"
  git -C "$REPO" archive "$C" src pyproject.toml | tar x -C "$TMP"
  "$PY" -m venv --without-pip "$TMP/.venv"
  SITE="$(echo "$TMP"/.venv/lib/python3*/site-packages)"
  PACKAGES="$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
  printf '%s\n%s\n' "$OUT/src" "$PACKAGES" > "$SITE/freefall-brain.pth"
  echo "$C" > "$TMP/commit"
  mv "$TMP" "$OUT"
fi
# -Es as the speech worker runs: no PYTHONPATH, no user packages.
GOT="$(cd / && "$OUT/.venv/bin/python" -Es -B -c 'import freefall, websockets; print(freefall.__file__)')"
[ "$GOT" = "$OUT/src/freefall/__init__.py" ] || { echo "error: the copy runs $GOT" >&2; exit 1; }
echo "$OUT"
