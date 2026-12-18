# syntax=docker/dockerfile:1.7
FROM python:3.15-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_PYTHON_DOWNLOADS=never

RUN pip install --no-cache-dir uv==0.14.0

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

FROM python:3.15-slim AS runtime

ARG VERSION=unknown
ARG GIT_SHA=unknown
ARG BUILD_TIME=unknown

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    PATH=/app/.venv/bin:$PATH \
    GIT_SHA=${GIT_SHA} \
    BUILD_TIME=${BUILD_TIME}

LABEL org.opencontainers.image.title="StaffLoop" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_TIME}" \
      org.opencontainers.image.source="https://github.com/DKovalchuk/StaffLoop" \
      org.opencontainers.image.licenses="PolyForm-Noncommercial-1.0.0"

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY alembic.ini ./
COPY migrations ./migrations
COPY config ./config
COPY templates ./templates
COPY static ./static

RUN chmod -R a+rX /app/src /app/config /app/templates /app/static /app/alembic.ini /app/migrations \
    && mkdir -p /app/var \
    && chown -R app:app /app/var \
    && python -c "import staffloop; print(staffloop.__version__)"

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["python", "-m", "staffloop"]
