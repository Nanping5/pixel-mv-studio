# Stage 1: Build React + Vite + TypeScript Brutalist UI into static assets
FROM node:22-slim AS frontend-builder
WORKDIR /web
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend ./
RUN npm run build

# Stage 2: Python 3.12 + FFmpeg runtime
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIXEL_MV_SKILL_DIR=/app/skill_engine \
    PIXEL_MV_DATA_DIR=/app/data \
    RENDER_WORKERS=2 \
    MAX_CONCURRENT_RENDERS=1 \
    PREVIEW_REGEN_LIMIT=3 \
    FILE_TTL_SECONDS=7200

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /app/backend
COPY skill_engine /app/skill_engine
COPY --from=frontend-builder /web/dist /app/frontend/dist

RUN mkdir -p /app/data/jobs

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
