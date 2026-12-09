FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PRIVY_LOG_STDOUT=true \
    PORT=8080
WORKDIR /app

COPY backend/requirements.txt backend/constraints.txt ./
RUN pip install -r requirements.txt \
    && python -m spacy download en_core_web_sm

COPY backend/ ./
COPY --from=frontend-build /build/frontend/dist ./frontend_dist

EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
