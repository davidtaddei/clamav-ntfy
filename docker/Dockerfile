# ClamAV scan service + Nuxt web UI in one image.
# Build from repo root: docker build -f docker/Dockerfile -t clamav-ntfy .

ARG NODE_IMAGE=node:22-bookworm
ARG CLAMAV_IMAGE=clamav/clamav-debian:latest

# -----------------------------------------------------------------------------
# Web UI build
# -----------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS web

WORKDIR /src
RUN corepack enable

COPY web/package.json web/yarn.lock web/.yarnrc.yml ./
RUN yarn install --immutable

COPY web/ ./
ENV NUXT_PUBLIC_API_BASE=/api
RUN yarn generate

# -----------------------------------------------------------------------------
# Runtime: ClamAV + API + static UI
# -----------------------------------------------------------------------------
FROM ${CLAMAV_IMAGE}

USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl python3 python3-pip python3-venv \
    && rm -rf /var/lib/apt/lists/*

COPY api/requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --break-system-packages --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY api /opt/clamav-ntfy/api
COPY --from=web /src/.output/public /opt/clamav-ntfy/web
RUN chmod +x /opt/clamav-ntfy/api/clamav-ntfy-runner.sh \
    && chown -R clamav:clamav /opt/clamav-ntfy

USER clamav
ENV PYTHONPATH=/opt/clamav-ntfy
ENV NTFY_TOPIC=""
ENV NTFY_TOKEN=""
ENV SCAN_PATH=/scan
ENV SCAN_ROOT=/scan
ENV SCAN_INTERVAL=86400
ENV WEBHOOK_HOST=0.0.0.0
ENV WEBHOOK_PORT=8080
ENV QUARANTINE_PATH=
ENV WEB_DIST=/opt/clamav-ntfy/web
ENV RUNNER_PATH=/opt/clamav-ntfy/api/clamav-ntfy-runner.sh
EXPOSE 8080
ENTRYPOINT ["python3", "-m", "api"]
CMD []
