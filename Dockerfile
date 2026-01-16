# 1. Base Image
FROM python:3.11-slim-bookworm

# 2. Production Environment Variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GRADIO_SERVER_NAME="0.0.0.0" \
    GRADIO_SERVER_PORT=7860

WORKDIR /app

# 3. System dependencies for Playwright/Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates libnss3 libatk-bridge2.0-0 libxkbcommon0 libgtk-3-0 libgbm1 libasound2 \
    && rm -rf /var/lib/apt/lists/*

# 4. Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# 5. Copy only dependency files (Optimizes cache)
COPY pyproject.toml uv.lock ./

# 6. Create a dedicated .venv and install dependencies
# We remove the /usr/local override and let uv manage the .venv
RUN uv sync --frozen --no-dev --no-install-project

# 7. Install Playwright browsers
RUN uv run playwright install --with-deps chromium

# 8. Add virtualenv to PATH so 'python' always uses the .venv
ENV PATH="/app/.venv/bin:$PATH"

# 9. Copy Source Code (Done LAST to keep builds fast)
COPY . .

EXPOSE 7860

CMD ["python", "app.py"]