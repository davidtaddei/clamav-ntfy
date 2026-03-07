# ClamAV runner with ntfy.sh notifications.
# Inherits from official ClamAV image; adds curl and the runner script.
# Build from repo root: docker build -f docker/Dockerfile -t clamav-ntfy .

ARG CLAMAV_IMAGE=clamav/clamav-debian:latest
FROM ${CLAMAV_IMAGE}

USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY clamav-ntfy-runner.sh /usr/local/bin/clamav-ntfy-runner.sh
RUN chmod +x /usr/local/bin/clamav-ntfy-runner.sh

USER clamav
ENV NTFY_TOPIC=""
ENV NTFY_TOKEN=""
ENTRYPOINT ["/usr/local/bin/clamav-ntfy-runner.sh"]
CMD ["--", "--recursive", "/scan"]
