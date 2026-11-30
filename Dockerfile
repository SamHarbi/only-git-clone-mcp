# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080 \
    GIT_BINARY=git \
    GIT_HOST=github.com \
    CLONE_ROOT=/data/repos \
    TRANSPORT=streamable-http \
    MCP_PATH=/mcp

# git is the only system dependency; ca-certificates is needed for HTTPS clones.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --create-home app

WORKDIR /app

# Separated so dependency installs are cached across source changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY git_clone.py mcp_git_server.py ./

RUN mkdir -p /data/repos && chown -R app:app /data

USER app

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/health', timeout=3)"

ENTRYPOINT ["python", "-u", "mcp_git_server.py"]
