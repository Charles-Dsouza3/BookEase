FROM node:22-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ticket_app ./ticket_app
COPY --from=frontend /app/frontend/dist /app/frontend/dist
ENV TICKET_FRONTEND_DIR=/app/frontend/dist \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn ticket_app.main:create_default_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
