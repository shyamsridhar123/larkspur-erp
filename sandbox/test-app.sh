#!/usr/bin/env bash
# Run the larkspur app's Frappe tests against the CHECKED-OUT code, on a separate throwaway site
# (test.localhost), the way CI does. The live site (larkspur.localhost) is never used, and the
# running services keep the deployed image.
#
# Each bench command runs in a one-off container from the deployed image with a copy of this repository's
# working tree bind-mounted over the app baked into the image, so a branch's new code, patches and
# tests are what get migrated and tested. (Until 2026-11-26 this script ran tests inside the live
# backend container, which held the last deployed commit, not the branch under test.)
#
#   bash sandbox/test-app.sh                                   # all larkspur tests
#   bash sandbox/test-app.sh --module larkspur.setup.test_x    # extra args go to bench run-tests
#   bash sandbox/test-app.sh --drop                            # drop the throwaway site and its database
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
. ./env.sh
TEST_SITE="${TEST_SITE:-test.localhost}"
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths such as /home/frappe intact

# The container gets a copy of the files git lists (tracked ones, and untracked ones .gitignore does not cover), never
# the checkout: the tests are agent-written code, and the checkout's .git holds hooks and config that git runs on the
# host. The copy goes when this script ends.
copy="$(mktemp -d)"
trap 'rm -rf "$copy"' EXIT
git -C .. -c core.hooksPath=/dev/null -c core.fsmonitor=false ls-files -z --cached --others --exclude-standard \
  | tar -C .. --null -T - --ignore-failed-read -cf - | tar -C "$copy" -xf -
repo="$(cd "$copy" && (pwd -W 2>/dev/null || pwd))"  # a Windows path for Docker Desktop under Git Bash
app=/home/frappe/frappe-bench/apps/larkspur

dc() { docker compose --env-file .env -f compose.yaml "$@"; }
bench_run() {  # each container ends itself after an hour, so one that outlives the factory's run ends too
  dc run --rm --no-deps -T -e PYTHONDONTWRITEBYTECODE=1 -v "${repo}:${app}" \
    --entrypoint timeout backend -s KILL 3600 bash -c "cd /home/frappe/frappe-bench && $1"
}

if [ "${1:-}" = "--drop" ]; then  # a site that was never created is already dropped
  if bench_run "test -d sites/${TEST_SITE}"; then
    bench_run "bench drop-site ${TEST_SITE} --db-root-username root --db-root-password '${DB_ROOT_PASSWORD}' \
      --no-backup --force"
  fi
  exit 0
fi

if ! bench_run "test -d sites/${TEST_SITE}"; then
  bench_run "bench new-site ${TEST_SITE} --mariadb-user-host-login-scope='%' \
    --admin-password '${ADMIN_PASSWORD}' --db-root-username root --db-root-password '${DB_ROOT_PASSWORD}' \
    --install-app erpnext --install-app larkspur"
fi
bench_run "bench --site ${TEST_SITE} migrate && bench --site ${TEST_SITE} set-config allow_tests true \
  && bench --site ${TEST_SITE} run-tests --app larkspur $*"
