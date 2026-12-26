#!/bin/sh
# Run any command with a fresh, empty Freefall data folder, so a trial never
# touches your real tasks, history, saved skills or notes.
#
#   scripts/trial_profile.sh .venv/bin/python -m freefall.cli doctor
#
# The folder is a new directory under the system temp folder. It is printed on
# stderr and left in place when the command ends (nothing is deleted here);
# remove it yourself when you no longer need it.
set -eu
if [ "$#" -eq 0 ]; then
  echo "usage: $0 COMMAND [ARGS...]" >&2
  exit 2
fi
dir=$(mktemp -d "${TMPDIR:-/tmp}/freefall-trial.XXXXXX")
chmod 700 "$dir"
echo "trial profile: $dir" >&2
FREEFALL_DATA_DIR="$dir" exec "$@"
