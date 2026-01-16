# 1. Use a lightweight Python base image
FROM python:3.11-slim-bookworm

# 2. Set environment variables for production reliability
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/usr/local \
    GRADIO_SERVER_NAME="0.0.0.0"

# 3. Set working directory
WORKDIR /app

# 4. Install system dependencies required for Playwright and uv
# These libraries are essential for running Chromium in a headless Linux environment
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    libnss3 \
    libatk-bridge2.0-0 \
    libxkbcommon0 \
    libgtk-3-0 \
    libgbm1 \
    libasound2 \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# 5. Install uv for high-speed, reliable dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# 6. Copy only dependency files first to leverage Docker layer caching
COPY pyproject.toml uv.lock ./

# 7. Install dependencies exactly as they are in your lockfile
RUN uv sync --frozen --no-dev --no-install-project

# 8. Install Playwright's Chromium browser and its specific dependencies
RUN uv run playwright install --with-deps chromium

# 9. Copy the rest of your project files (sidekick.py, sidekick_tools.py, etc.)
COPY . .

# 10. Expose the default Gradio port
EXPOSE 7860

# 11. Launch the app using uv to ensure the correct environment
CMD ["uv", "run", "python", "app.py"]