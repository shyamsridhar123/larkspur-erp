# Sourced by up.sh, deploy.sh, test-app.sh and smoke.sh from sandbox/. Makes .env from .env.example on first use,
# then exports each KEY=VALUE line of it as data. Until 2026-12-05 the scripts sourced .env as shell code, so a
# $(command) in a value ran on the host. Here a value is never run: other lines, comments among them, are skipped,
# and quotes stay part of the value.
[ -f .env ] || cp .env.example .env
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  if [[ "$line" =~ ^([A-Z_][A-Z0-9_]*)=(.*)$ ]]; then
    export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
  fi
done < .env
