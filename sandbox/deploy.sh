#!/usr/bin/env bash
# Release the current checkout to the Larkspur sandbox:
# build the image from this commit, recreate the containers, migrate, wait for HTTP.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
[ -f .env ] || cp .env.example .env
set -a; . ./.env; set +a

rev="$(git -C .. rev-parse --short HEAD 2>/dev/null || echo dev)"
# The image is built from the working tree, so a dirty tree would deploy code that the
# revision label does not describe. Refuse unless explicitly allowed for local experiments.
if [ -n "$(git -C .. status --porcelain -- . ':(exclude)factory-runs' 2>/dev/null)" ] && [ "${ALLOW_DIRTY:-0}" != "1" ]; then
  echo "refusing to deploy: working tree has uncommitted changes (set ALLOW_DIRTY=1 to override)" >&2
  exit 2
fi
dc() { docker compose --env-file .env -f compose.yaml "$@"; }

dc build --build-arg "LARKSPUR_REVISION=${rev}"
dc up -d --remove-orphans
dc wait create-site >/dev/null
dc exec -T backend bench --site "$SITE_NAME" migrate
dc exec -T backend bench --site "$SITE_NAME" clear-cache

for _ in $(seq 1 90); do
  if curl -fsS "http://localhost:${HTTP_PORT}/api/method/ping" >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS "http://localhost:${HTTP_PORT}/api/method/ping"
echo
deployed="$(docker inspect "$(dc ps -q backend)" --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}')"
echo "deployed revision ${deployed} (checkout ${rev})"
[ "$deployed" = "$rev" ]
