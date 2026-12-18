# syntax=docker/dockerfile:1
# ==============================================================================
# Stage 1: Build Next.js Frontend
# ==============================================================================
FROM node:26-alpine AS frontend-builder
WORKDIR /app

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ==============================================================================
# Stage 2: mcp-sandbox, the fixed-UID wrapper for the stdio MCP servers
# ==============================================================================
FROM python:3.12-slim AS sandbox-builder
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && \
    apt-get clean && rm -rf /var/lib/apt/lists/*
COPY sandbox/mcp-sandbox.c /src/
RUN gcc -O2 -Wall -Werror -o /src/mcp-sandbox /src/mcp-sandbox.c

# ==============================================================================
# Stage 3: Unified App Runner (Python 3.12 + Node.js 26 runtime for the Next.js server)
# ==============================================================================
FROM python:3.12-slim AS runner
WORKDIR /app

# Node.js 26 runs the Next.js standalone server; libpq5 is the native library psycopg
# (LangGraph Postgres checkpointer) loads at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates bash libpq5 libcap2-bin && \
    curl -fsSL https://deb.nodesource.com/setup_26.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /bin/uv

# Create a writable home directory for the non-root user (1000:1000)
RUN mkdir -p /home/app && chown -R 1000:1000 /home/app

ENV HOME=/home/app
ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV BACKEND_URL=http://127.0.0.1:8000

# Python backend: exact versions from uv.lock (fails if the lock is out of date)
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PATH="/app/backend/.venv/bin:$PATH"
COPY backend/pyproject.toml backend/uv.lock ./backend/
RUN cd backend && uv sync --frozen --no-dev --no-cache
COPY backend/app ./backend/app

# The stdio MCP servers run as UID/GID 1001 so they cannot read the backend's
# /proc/<pid>/environ (secrets). mcp-sandbox (sandbox/mcp-sandbox.c) can switch only to the
# fixed UID/GID 1001, with CAP_SETUID/CAP_SETGID, executable only by GID 1000 (the backend):
# the sandboxed server cannot run it again. The container needs SETUID/SETGID in its
# capability set and no "no-new-privileges" security option.
COPY --from=sandbox-builder /src/mcp-sandbox /tmp/mcp-sandbox
RUN groupadd -g 1001 mcp && useradd -u 1001 -g 1001 -m -d /home/mcp -s /usr/sbin/nologin mcp && \
    install -o root -g 1000 -m 0750 /tmp/mcp-sandbox /usr/local/sbin/mcp-sandbox && \
    rm /tmp/mcp-sandbox && \
    setcap cap_setuid,cap_setgid=ep /usr/local/sbin/mcp-sandbox
ENV MCP_STDIO_SANDBOX=/usr/local/sbin/mcp-sandbox

# Search MCP servers run by the backend as stdio subprocesses (backend/app/agent/providers).
# fli (Google Flights): the commit approved by the Security Gatekeeper, with our own lock
# (backend/mcp-servers/fli/uv.lock, `uv lock --upgrade` of that commit) instead of upstream's,
# whose pins had known advisories (pip-audit). requires-python is raised to >=3.12 (the image's
# Python) so the lock has no fork for older Pythons with versions that cannot be fixed.
ADD --keep-git-dir=false https://github.com/punitarani/fli.git#f43a92d85fcab34d80ea822c6cb0870aaeb33d90 /opt/fli
COPY backend/mcp-servers/fli/uv.lock /opt/fli/uv.lock
RUN cd /opt/fli && \
    sed -i 's/^requires-python = ">=3.10"$/requires-python = ">=3.12"/' pyproject.toml && \
    grep -qx 'requires-python = ">=3.12"' pyproject.toml && \
    uv lock --check && \
    uv sync --frozen --no-dev --extra mcp --no-cache
# Open-Meteo: open-meteo-mcp-server 2.5.7 from the lockfile, without install scripts.
COPY backend/mcp-servers/open-meteo/package.json backend/mcp-servers/open-meteo/package-lock.json /opt/open-meteo-mcp/
RUN cd /opt/open-meteo-mcp && npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY backend/alembic ./backend/alembic
COPY backend/alembic.ini ./backend/

# Copy frontend standalone build
COPY --from=frontend-builder /app/.next/standalone ./frontend/
COPY --from=frontend-builder /app/.next/static ./frontend/.next/static
COPY --from=frontend-builder /app/public ./frontend/public

# Copy entrypoint script
COPY entrypoint.sh ./
RUN chmod +x entrypoint.sh && chown -R 1000:1000 /app

EXPOSE 3000 8000
USER 1000:1000

CMD ["./entrypoint.sh"]
