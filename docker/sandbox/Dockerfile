FROM python:3.14-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 repairpilot \
    && python -m pip install --no-cache-dir pytest==9.2.0

WORKDIR /workspace
USER 10001:10001

CMD ["python", "--version"]
