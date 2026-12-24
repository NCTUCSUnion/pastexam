#!/bin/bash
# Usage: retry.sh <command...>
# Runs the command up to four times. Docker Hub sometimes refuses a download for a moment,
# which failed the tests before they had started.

for wait in 15 45 90; do
  "$@" && exit 0
  echo "Failed, trying again in $wait seconds: $*" >&2
  sleep "$wait"
done
exec "$@"
