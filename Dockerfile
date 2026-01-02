# 1. Base image (lightweight Linux + Python)
FROM python:3.10-slim

# 2. Environment safety flags
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# 3. Set working directory inside container
WORKDIR /app

# 4. Install system dependencies (required for Playwright)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    wget \
    gnupg \
    ca-certificates \
    libnss3 \
    libatk-bridge2.0-0 \
    libxkbcommon0 \
    libgtk-3-0 \
    libgbm1 \
    libasound2 \
    libxshmfence1 \
    && rm -rf /var/lib/apt/lists/*

# 5. Copy dependency metadata first (for caching)
COPY pyproject.toml uv.lock ./

# 6. Install uv
RUN pip install --no-cache-dir uv

# 7. Install Python dependencies
RUN uv sync --frozen

# 8. Copy project code
COPY . .

# 9. Install Playwright browser
RUN uv run playwright install chromium

# 10. Expose Gradio port
EXPOSE 7860

# 11. Start the app
CMD ["uv", "run", "python", "app.py"]
