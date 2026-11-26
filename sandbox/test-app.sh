#!/usr/bin/env bash
# Run the larkspur app's Frappe tests inside the sandbox on a separate throwaway site,
# the same way CI does. The live site (larkspur.localhost) is never used for tests.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a
TEST_SITE="${TEST_SITE:-test.localhost}"

dc() { docker compose --env-file .env -f compose.yaml "$@"; }

if ! dc exec -T backend test -d "sites/${TEST_SITE}"; then
  dc exec -T backend bench new-site "$TEST_SITE" \
    --mariadb-user-host-login-scope='%' \
    --admin-password "$ADMIN_PASSWORD" \
    --db-root-username root --db-root-password "$DB_ROOT_PASSWORD" \
    --install-app erpnext --install-app larkspur
fi
dc exec -T backend bench --site "$TEST_SITE" migrate
dc exec -T backend bench --site "$TEST_SITE" set-config allow_tests true
dc exec -T backend bench --site "$TEST_SITE" run-tests --app larkspur "$@"
