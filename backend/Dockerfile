# BrowseX Backend - Autonomous Browser Research Engine
# Uses official Playwright Python image with Chromium pre-configured
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend

# Install Python dependencies
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt && \
    playwright install --with-deps chromium

# Copy backend source code
COPY app ./app
COPY pyproject.toml .

# Create persistent storage directories
RUN mkdir -p /app/backend/data /app/screenshots /app/traces

EXPOSE 8000

ENV HOST=0.0.0.0 \
    PORT=8000 \
    DB_PATH=/app/backend/data/browsex.db \
    SCREENSHOT_DIR=/app/screenshots \
    TRACES_DIR=/app/traces

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
