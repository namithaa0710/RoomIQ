FROM node:22-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ROOMIQ_ENV=production ROOMIQ_CACHE_DIR=/app/data/cache \
    ROOMIQ_QUOTA_LEDGER_PATH=/app/data/cache/quota_ledger.json
WORKDIR /app
COPY backend/requirements-production.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt \
    && addgroup --system roomiq && adduser --system --ingroup roomiq roomiq \
    && mkdir -p /app/data/cache && chown -R roomiq:roomiq /app/data
COPY backend/app /app/backend/app
COPY --from=ui /build/dist /app/frontend/dist
COPY room_test_images /app/room_test_images
COPY test_results/phase_1b /app/test_results/phase_1b
COPY test_results/phase_3 /app/test_results/phase_3
USER roomiq
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready',timeout=3)" || exit 1
CMD ["python","-m","uvicorn","app.main:app","--app-dir","backend","--host","0.0.0.0","--port","8000","--workers","1"]
