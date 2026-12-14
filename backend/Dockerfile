# --- build the SPA ---
FROM node:22-alpine AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- backend runtime ---
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /srv
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir .
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/docker-entrypoint.sh ./
COPY --from=frontend /fe/dist ./static
RUN mkdir -p /data && chown app:app /data && chmod +x docker-entrypoint.sh
USER app
ENV DATA_DIR=/data STATIC_DIR=/srv/static
EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]
