#!/bin/sh
# Puts back the app and the brain that an install replaced.
#
#   sh app/scripts/rollback.sh            the newest one
#   sh app/scripts/rollback.sh FOLDER     that one (a folder under .../previous)
#
# Settings, History and memory stay as they are now: the older app reads them.
# The copies from before the install are in the same folder if it cannot.
# The app being replaced is zipped and moved to the Trash, never deleted.
#   FREEFALL_INSTALL_DIR, FREEFALL_SUPPORT_DIR   for a trial, as in install.sh
set -eu
ID=ai.freefall.app
TRIAL="${FREEFALL_INSTALL_DIR:-}"
DEST="${TRIAL:-/Applications}/Freefall.app"
[ -z "$TRIAL" ] || [ -n "${FREEFALL_SUPPORT_DIR:-}" ] || { echo "error: a trial needs FREEFALL_SUPPORT_DIR too" >&2; exit 1; }
SUPPORT="${FREEFALL_SUPPORT_DIR:-$HOME/Library/Application Support/Freefall}"
die() { echo "error: $*" >&2; exit 1; }
if [ $# -gt 0 ]; then SET="$1"; else SET="$(ls -d "$SUPPORT"/previous/*/ 2>/dev/null | sort | tail -1)"; fi
SET="${SET%/}"
[ -f "$SET/Freefall.zip" ] && [ -f "$SET/brain.json" ] && [ -f "$SET/build.json" ] || die "no earlier app to go back to"

TMP="$(mktemp -d)"
ditto -x -k "$SET/Freefall.zip" "$TMP"
OLD="$TMP/Freefall.app"
codesign --verify --strict "$OLD" || die "the saved app has a broken signature; nothing was changed"
WANT="$(plutil -extract sha256 raw "$SET/build.json")"
[ "$(shasum -a 256 "$OLD/Contents/MacOS/Freefall" | cut -d' ' -f1)" = "$WANT" ] || die "the saved app is not the one recorded; nothing was changed"
PY="$(plutil -extract python raw "$SET/brain.json")"
(cd / && "$PY" -Es -B -c 'import freefall') || die "the saved brain does not start; nothing was changed"

if [ -z "$TRIAL" ] && pgrep -x Freefall >/dev/null; then
  osascript -e "tell application id \"$ID\" to quit" || true
  n=0; while pgrep -x Freefall >/dev/null; do
    n=$((n + 1)); [ "$n" -lt 40 ] || die "Freefall did not quit; nothing was changed"
    sleep 0.5
  done
fi
if [ -d "$DEST" ]; then
  ditto -c -k --keepParent "$DEST" "$SET/replaced-$(date +%Y%m%d-%H%M%S).zip"
  /usr/bin/trash "$DEST"
fi
mv "$OLD" "$DEST"
cp "$SET/brain.json" "$SUPPORT/brain.json"
cp "$SET/build.json" "$SUPPORT/build.json"
codesign --verify --strict "$DEST" || die "the restored app has a broken signature"
[ -n "$TRIAL" ] || defaults write "$ID" liveOn -bool false
echo "back to the app from commit $(plutil -extract commit raw "$SET/build.json")"
