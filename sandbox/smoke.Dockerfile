# The smoke service's image (compose.yaml, profile smoke; sandbox/smoke.sh): Debian's Python 3.12, and Debian's
# chromium for the Desk check of LFS-1, which drives a headless browser through its DevTools port. The checks use
# the standard library only. Chromium's own sandbox needs user namespaces, which Docker's default seccomp profile
# refuses, so it runs with --no-sandbox; the container is the isolation.
FROM python:3.12-slim@sha256:7a8b475003c4fe15a2cd4e55e5cfc2f3560bdc9333d624f24cdd6d4340fd7a17
RUN apt-get update \
    && apt-get install --yes --no-install-recommends chromium \
    && rm -rf /var/lib/apt/lists/* \
    && printf 'export CHROMIUM_FLAGS="$CHROMIUM_FLAGS --no-sandbox"\n' > /etc/chromium.d/no-sandbox
USER 1000:1000
WORKDIR /work
