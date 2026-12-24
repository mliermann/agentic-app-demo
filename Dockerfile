# syntax=docker/dockerfile:1

FROM python:3.11-slim-bookworm

# Install uv from official Astral distribution for deterministic packaging & venv management
COPY --from=ghcr.io/astral-sh/uv:0.5.14 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    BFRPG_HOST="0.0.0.0" \
    BFRPG_PORT="3000" \
    BFRPG_MAX_WORKERS="64" \
    BFRPG_LISTEN_BACKLOG="256" \
    BFRPG_DATA_DIR="/app/data" \
    BFRPG_PLUGINS_DIR="/app/plugins" \
    BFRPG_STORAGE_DIR="/var/lib/bfrpg/storage" \
    BFRPG_STORAGE_BACKEND="sqlite" \
    LOG_FORMAT="json" \
    LOG_LEVEL="INFO"

WORKDIR /app

# Create non-root runtime user and persistent storage mount directory
RUN groupadd --system --gid 10001 bfrpg \
    && useradd --system --uid 10001 --gid bfrpg --create-home bfrpg \
    && mkdir -p /var/lib/bfrpg/storage \
    && chown -R bfrpg:bfrpg /app /var/lib/bfrpg

# Copy project packaging metadata and Python application source
COPY --chown=bfrpg:bfrpg pyproject.toml README.md server.py ./
COPY --chown=bfrpg:bfrpg bfrpg/ ./bfrpg/
COPY --chown=bfrpg:bfrpg plugins/ ./plugins/
COPY --chown=bfrpg:bfrpg data/ ./data/

# Clean any ephemeral local sessions if copied and ensure writable storage dir
RUN rm -rf /app/data/sessions/* /app/data/parties/* /app/data/saved_characters/* /app/data/saved_rosters/* /app/data/encounter_sessions/* \
    && uv sync --no-dev --no-editable \
    && chown -R bfrpg:bfrpg /app/.venv

USER bfrpg

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:3000/health', timeout=3); assert r.status == 200"]

ENTRYPOINT ["bfrpg-folio"]
CMD ["--host", "0.0.0.0", "--port", "3000"]
