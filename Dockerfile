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
# Stage 2: Unified App Runner (Python 3.12 + Node.js 26 runtime for the Next.js server)
# ==============================================================================
FROM python:3.12-slim AS runner
WORKDIR /app

# Node.js 26 runs the Next.js standalone server; libpq5 is the native library psycopg
# (LangGraph Postgres checkpointer) loads at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates bash libpq5 && \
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

# Search MCP servers run by the backend as stdio subprocesses (backend/app/agent/providers).
# fli (Google Flights): the commit approved by the Security Gatekeeper, locked dependencies.
ADD --keep-git-dir=false https://github.com/punitarani/fli.git#f43a92d85fcab34d80ea822c6cb0870aaeb33d90 /opt/fli
RUN cd /opt/fli && uv sync --frozen --no-dev --extra mcp --no-cache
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
