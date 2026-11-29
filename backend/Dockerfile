FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

FROM base AS test
RUN pip install --no-cache-dir "pytest>=8,<10"
COPY tests ./tests
USER nobody
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests"]

FROM base AS runtime
# A named volume mounted here inherits this ownership.
RUN mkdir -p /var/log/chronoscroll && chown nobody /var/log/chronoscroll
USER nobody
# One worker only: turn ordering and WebSocket rooms live in this process.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:create_app --factory --host 127.0.0.1 --port ${API_PORT:-8000} --ws-max-size 4096 --no-proxy-headers"]
