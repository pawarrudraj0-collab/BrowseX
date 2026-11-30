# BrowseX Root Dockerfile (for single-service PaaS deployments such as Render / Railway)
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt && \
    playwright install --with-deps chromium

COPY backend/app ./app
COPY backend/pyproject.toml .

RUN mkdir -p /app/backend/data /app/screenshots /app/traces

EXPOSE 8000

ENV HOST=0.0.0.0 \
    PORT=8000 \
    ENVIRONMENT=production \
    DB_PATH=/app/backend/data/browsex.db \
    SCREENSHOT_DIR=/app/screenshots \
    TRACES_DIR=/app/traces

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
