# Multi-stage production Dockerfile for Ibrv Platform (AWS ECS Fargate + Amazon Bedrock)

# Stage 1: Build React + TypeScript Control Center UI
FROM node:22-alpine AS ui-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Slim Python runtime serving FastAPI + compiled UI + Amazon Bedrock (boto3)
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    IBRV_AWS_ACCOUNT_ID=635891300000 \
    IBRV_AWS_REGION=us-east-1 \
    IBRV_LLM_PROVIDER=bedrock

WORKDIR /app

# Create non-root user for container security
RUN useradd --create-home --uid 10001 ibrv

COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir fastapi "uvicorn[standard]" pydantic pydantic-settings httpx pyjwt cryptography duckdb pyyaml mcp boto3

COPY config/ ./config/
COPY backend/ ./backend/
COPY mcp_server/ ./mcp_server/
COPY --from=ui-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/data && chown -R ibrv:ibrv /app
USER ibrv

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "ibrv.main:app", "--host", "0.0.0.0", "--port", "8000"]
