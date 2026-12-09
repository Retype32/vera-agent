FROM rust:1-bookworm AS rust-builder
WORKDIR /build/core
COPY core/Cargo.toml core/Cargo.lock ./
COPY core/src ./src
RUN cargo build --release

FROM node:22-slim AS ui-builder
WORKDIR /build/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    VERA_WORK_DIR=/app/work \
    VERA_CORE=/app/bin/vera-core \
    VERA_SQL_DIR=/app/sql

COPY --from=rust-builder /build/core/target/release/vera-core /app/bin/vera-core
COPY --from=ui-builder /build/ui/dist /app/ui/dist
COPY sql /app/sql
COPY docs /app/docs
COPY agent /app/agent

RUN pip install --no-cache-dir -e "./agent[dev]" && mkdir -p /app/work

EXPOSE 8756
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8756/api/health')" || exit 1

CMD ["vera", "serve", "--host", "0.0.0.0", "--port", "8756"]
