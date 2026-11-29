FROM node:22-bookworm-slim AS frontend
WORKDIR /frontend
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt
COPY backend ./backend
COPY scripts ./scripts
COPY --from=frontend /frontend/dist ./dist
ENV STATIC_DIR=/app/dist
ENV PYTHONUNBUFFERED=1
ENV DATA_DIR=/app/data
ENV TELEGRAM_SESSION_PATH=/app/data/telegram
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-proxy-headers"]
