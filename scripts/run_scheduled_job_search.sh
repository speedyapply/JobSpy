#!/bin/sh
# Run a chosen profile from cron without relying on an interactive shell.
set -eu
if [ "$#" -lt 1 ]; then
  printf 'Usage: sh %s CONFIG [--collect|--run]\n' "$0" >&2
  exit 2
fi
task_profile=$1
shift
task_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
task_python=${JOBSPY_PYTHON:-"$task_root/.venv/bin/python"}
task_timeout=${JOBSPY_RUN_TIMEOUT:-4h}
cd "$task_root"
exec /usr/bin/timeout --kill-after=30s "$task_timeout" \
  "$task_python" "$task_root/scripts/daily_job_search.py" \
  --config "$task_profile" "$@"
