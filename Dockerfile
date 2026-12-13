FROM node:24-bookworm-slim AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/public/assets ./public/assets
COPY frontend/src ./src
RUN npm run build

FROM python:3.11-slim
WORKDIR /srv/irl
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/main.py backend/demo.py backend/migrate.py backend/sample_events.py ./
COPY --from=frontend /web/dist ./dist
USER 10001:10001
EXPOSE 8000
CMD ["python", "demo.py"]
