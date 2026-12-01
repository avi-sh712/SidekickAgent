FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.16 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PLAYWRIGHT_BROWSERS_PATH=/opt/chromium \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --extra browser --no-cache \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY sidekick.py sidekick_tools.py server.py start.py jobs.py artifacts.py notifications.py hosted_browser.py telemetry.py ./
CMD ["python", "start.py"]
