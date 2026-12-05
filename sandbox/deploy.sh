#!/usr/bin/env bash
# Release the current checkout to the Larkspur sandbox:
# build the image from this commit, recreate the containers, migrate, wait for HTTP.
#
#   bash sandbox/deploy.sh             # build and release this checkout
#   bash sandbox/deploy.sh --good      # after a passing smoke: tag the running image as the last good one
#   bash sandbox/deploy.sh --rollback  # the release guard: run the last good image again, with no build
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a

image="${LARKSPUR_IMAGE:-larkspur/erpnext:dev}"
good="${image%:*}:good"
dc() { docker compose --env-file .env -f compose.yaml "$@"; }
deployed() { docker inspect "$(dc ps -q backend)" --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}'; }
wait_http() {
  for _ in $(seq 1 90); do
    if curl -fsS "http://localhost:${HTTP_PORT}/api/method/ping" >/dev/null 2>&1; then break; fi
    sleep 2
  done
  curl -fsS "http://localhost:${HTTP_PORT}/api/method/ping"
  echo
}

if [ "${1:-}" = "--good" ]; then
  docker tag "$(docker inspect "$(dc ps -q backend)" --format '{{ .Image }}')" "$good"
  echo "last good image ${good}: revision $(deployed)"
  exit 0
fi
if [ "${1:-}" = "--rollback" ]; then
  docker image inspect "$good" >/dev/null 2>&1 || { echo "no last good image ${good} to roll back to" >&2; exit 3; }
  docker tag "$good" "$image"
  dc up -d --no-build --remove-orphans
  dc wait create-site >/dev/null
  dc exec -T backend bench --site "$SITE_NAME" clear-cache
  wait_http
  echo "rolled back to the last good image: revision $(deployed)"
  exit 0
fi

rev="$(git -C .. rev-parse --short HEAD 2>/dev/null || echo dev)"
# The image is built from the working tree, so a dirty tree would deploy code that the
# revision label does not describe. Refuse unless explicitly allowed for local experiments.
if [ -n "$(git -C .. status --porcelain -- . ':(exclude)factory-runs' 2>/dev/null)" ] && [ "${ALLOW_DIRTY:-0}" != "1" ]; then
  echo "refusing to deploy: working tree has uncommitted changes (set ALLOW_DIRTY=1 to override)" >&2
  exit 2
fi

dc build --build-arg "LARKSPUR_REVISION=${rev}"
dc up -d --remove-orphans
dc wait create-site >/dev/null
dc exec -T backend bench --site "$SITE_NAME" migrate
dc exec -T backend bench --site "$SITE_NAME" clear-cache
wait_http
deployed="$(deployed)"
echo "deployed revision ${deployed} (checkout ${rev})"
[ "$deployed" = "$rev" ]
