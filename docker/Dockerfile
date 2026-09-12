# ClamAV runner/service with ntfy.sh notifications.
# Inherits from official ClamAV image; adds curl, python3, deps, runner, and service.
# Build from repo root: docker build -f docker/Dockerfile -t clamav-ntfy .

ARG CLAMAV_IMAGE=clamav/clamav-debian:latest
FROM ${CLAMAV_IMAGE}

USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl python3 python3-pip python3-venv \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --break-system-packages --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY clamav-ntfy-runner.sh /usr/local/bin/clamav-ntfy-runner.sh
COPY clamav_ntfy_service.py /usr/local/bin/clamav_ntfy_service.py
RUN chmod +x /usr/local/bin/clamav-ntfy-runner.sh /usr/local/bin/clamav_ntfy_service.py

USER clamav
ENV NTFY_TOPIC=""
ENV NTFY_TOKEN=""
ENV SCAN_PATH=/scan
ENV SCAN_ROOT=/scan
ENV SCAN_INTERVAL=86400
ENV WEBHOOK_HOST=0.0.0.0
ENV WEBHOOK_PORT=8080
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/clamav_ntfy_service.py"]
CMD []
