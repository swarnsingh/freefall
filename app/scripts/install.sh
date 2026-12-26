#!/bin/sh
# Installs a built Freefall.app as the ONLY copy on this Mac.
#
#   FREEFALL_SIGNING=stable sh app/scripts/bundle.sh && sh app/scripts/install.sh
#
# Every install: quits Freefall, keeps a zip of the old app for rollback, moves
# every other installed copy to the Trash, moves the new one in, and removes
# the old copies from macOS's list of apps. Permissions carry over when the new
# app is signed like the old one. When it is not, macOS would keep showing the
# old grant as "on" although it no longer works, so that entry is cleared and
# the new app asks once.
#
#   $1                     the app to install (default app/build/Freefall.app)
#   FREEFALL_INSTALL_DIR   install here instead of /Applications, for a trial:
#                          leaves the running app, settings and permissions alone
#   FREEFALL_SUPPORT_DIR   Freefall's data folder (brain.json, History), for a trial
#
# The app and its brain are installed as a pair, both from this commit
# (freeze_brain.sh). What was there goes to one folder under .../previous:
# app, brain, settings, History and a record of commit, signature and
# fingerprint. sh app/scripts/rollback.sh puts it back.
#   FREEFALL_WAS=COMMIT    the commit the app being replaced was built from, for
#                          one installed before these records were kept
set -eu
ID=ai.freefall.app
HERE="$(cd "$(dirname "$0")/.." && pwd)"
NEW="${1:-$HERE/build/Freefall.app}"
TRIAL="${FREEFALL_INSTALL_DIR:-}"
DIR="${TRIAL:-/Applications}"
DEST="$DIR/Freefall.app"
[ -z "$TRIAL" ] || [ -n "${FREEFALL_SUPPORT_DIR:-}" ] || { echo "error: a trial needs FREEFALL_SUPPORT_DIR too" >&2; exit 1; }
SUPPORT="${FREEFALL_SUPPORT_DIR:-$HOME/Library/Application Support/Freefall}"
KEEP="$SUPPORT/previous/$(date +%Y%m%d-%H%M%S)"
REPO="$(cd "$HERE/.." && pwd)"
LSREG=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

die() { echo "error: $*" >&2; exit 1; }
bundle_id() { /usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$1/Contents/Info.plist" 2>/dev/null || true; }
signer() { codesign -d -r- "$1" 2>/dev/null | sed -n 's/^.*designated => //p'; }
json() {  # FILE KEY VALUE [KEY VALUE ...]
  f="$1"; shift; plutil -create xml1 "$f"
  while [ $# -gt 1 ]; do plutil -insert "$1" -string "$2" "$f"; shift 2; done
  plutil -convert json "$f"
}
record() {  # APP COMMIT FILE
  json "$3" commit "$2" sha256 "$(shasum -a 256 "$1/Contents/MacOS/Freefall" | cut -d' ' -f1)" \
    cdhash "$(codesign -dvvv "$1" 2>&1 | sed -n 's/^CDHash=//p')" signer "$(signer "$1")"
}

[ -d "$NEW" ] || die "no app at $NEW (build it first)"
[ "$(bundle_id "$NEW")" = "$ID" ] || die "$NEW is not Freefall"
codesign --verify --strict "$NEW" || die "$NEW has a broken signature"
[ "$NEW" != "$DEST" ] || die "$NEW is the installed app"
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no -- app src)" ] || die "app or src has changes that are not committed"
COMMIT="$(git -C "$REPO" rev-parse --short=12 HEAD)"
[ "$(plutil -extract FreefallCommit raw "$NEW/Contents/Info.plist" 2>/dev/null)" = "$COMMIT" ] || die "$NEW was not built from $COMMIT; build it again"
# Before anything is touched: the new brain starts, and so does the old one.
BRAIN="$(sh "$HERE/scripts/freeze_brain.sh" "$COMMIT")"
if [ -d "$DEST" ]; then
  WAS="$(plutil -extract commit raw "$SUPPORT/build.json" 2>/dev/null)" || WAS="${FREEFALL_WAS:-}"
  [ -n "$WAS" ] || die "which commit is the installed app from? Set FREEFALL_WAS"
  OLD_BRAIN="$(sh "$HERE/scripts/freeze_brain.sh" "$WAS")"
fi

if [ -z "$TRIAL" ]; then
  if pgrep -x Freefall >/dev/null; then
    osascript -e "tell application id \"$ID\" to quit" || true
    n=0; while pgrep -x Freefall >/dev/null; do
      n=$((n + 1)); [ "$n" -lt 40 ] || die "Freefall did not quit; nothing was changed"
      sleep 0.5
    done
  fi
fi

old_signer=""
[ -d "$DEST" ] && old_signer="$(signer "$DEST")"
mkdir -p "$KEEP"
if [ -d "$DEST" ]; then
  record "$DEST" "$(basename "$OLD_BRAIN")" "$KEEP/build.json"
  json "$KEEP/brain.json" python "$OLD_BRAIN/.venv/bin/python" root "$OLD_BRAIN"
  for f in history.json readiness.json; do [ ! -f "$SUPPORT/$f" ] || cp -p "$SUPPORT/$f" "$KEEP/$f"; done
  if [ -z "$TRIAL" ]; then
    defaults export "$ID" "$KEEP/settings.plist"
    [ ! -f "$HOME/.freefall/memory.json" ] || cp -p "$HOME/.freefall/memory.json" "$KEEP/memory.json"
  fi
  chmod -R go-rwx "$KEEP"
fi
[ -n "$TRIAL" ] && set -- "$DIR"/Freefall*.app || set -- /Applications/Freefall*.app "$HOME"/Applications/Freefall*.app
for old in "$@"; do
  [ -d "$old" ] && [ "$(bundle_id "$old")" = "$ID" ] || continue
  zip="$KEEP/$(basename "$old" .app).zip"
  [ ! -e "$zip" ] || zip="$KEEP/$(basename "$old" .app)-other-$$.zip"
  ditto -c -k --keepParent "$old" "$zip" && unzip -tq "$zip" >/dev/null || die "could not back up $old; it was left in place"
  /usr/bin/trash "$old"
  echo "removed $old (way back: $KEEP)"
done

mv "$NEW" "$DEST"
codesign --verify --strict "$DEST" || die "the installed app has a broken signature"
json "$SUPPORT/brain.json" python "$BRAIN/.venv/bin/python" root "$BRAIN"
record "$DEST" "$COMMIT" "$SUPPORT/build.json"

if [ -z "$TRIAL" ]; then
  # Old copies stay on macOS's list after they are trashed or deleted.
  # macOS lists a trashed app again a moment after the move, so wait for that.
  sleep 4
  "$LSREG" -dump 2>/dev/null | sed -n 's/^path: *\(\/.*\/Freefall[^/]*\.app[^/ ]*\)\( (0x.*\)\{0,1\}$/\1/p' | sort -u | while IFS= read -r p; do
    [ "$p" = "$DEST" ] || "$LSREG" -u "$p" >/dev/null 2>&1 || true
  done
  "$LSREG" -gc >/dev/null 2>&1 || true
  "$LSREG" -f "$DEST"
  defaults write "$ID" liveOn -bool false  # never start listening because of an install
  if [ -n "$old_signer" ] && [ "$old_signer" != "$(signer "$DEST")" ]; then
    for s in ScreenCapture Accessibility Microphone; do tccutil reset "$s" "$ID" >/dev/null || true; done
    echo "signed differently from the old app: old permissions cleared, turn them on once for this one"
  else
    echo "permissions carry over"
  fi
fi
echo "installed $DEST (commit $COMMIT)"
