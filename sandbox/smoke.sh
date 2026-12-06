#!/usr/bin/env bash
# Run the smoke checks (tests/smoke/run.py) against the running sandbox in a one-off container of the smoke service
# (compose.yaml, profile smoke), never on the host: the scenarios under tests/smoke/scenarios are agent-written code.
# The container is on the sandbox's network only, gets tests/smoke and the two env files read-only, and holds no
# credential of the host.
#
#   bash sandbox/smoke.sh            # every scenario
#   bash sandbox/smoke.sh lfs_1      # the scenarios whose file name matches, as run.py selects them
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
. ./env.sh
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths such as /work intact

dc() { docker compose --env-file .env -f compose.yaml --profile smoke "$@"; }
dc build smoke
dc run --rm --no-deps -T smoke python tests/smoke/run.py "$@"
