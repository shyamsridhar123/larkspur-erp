#!/usr/bin/env bash
# Bring up the Larkspur sandbox, install the larkspur app, and bootstrap the firm.
# Safe to re-run: every step checks what already exists.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a

dc() { docker compose --env-file .env -f compose.yaml "$@"; }

dc build --build-arg "LARKSPUR_REVISION=${LARKSPUR_REVISION:-$(git -C .. rev-parse --short HEAD 2>/dev/null || echo dev)}"
dc up -d
echo "waiting for create-site ..."
dc wait create-site

if ! dc exec -T backend bench --site "$SITE_NAME" list-apps | grep -qw larkspur; then
  dc exec -T backend bench --site "$SITE_NAME" install-app larkspur
fi
dc exec -T backend bench --site "$SITE_NAME" migrate
dc exec -T backend bench --site "$SITE_NAME" execute larkspur.setup.firm.bootstrap \
  --kwargs "{\"persona_password\": \"${PERSONA_PASSWORD}\"}"

curl -fsS "http://localhost:${HTTP_PORT}/api/method/ping"
echo
echo "sandbox up: http://localhost:${HTTP_PORT}"
