# The jeweller's app, built once with Node.
FROM node:24-slim AS web
WORKDIR /web
RUN npm install -g pnpm@12
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

# The server, which also serves the built app.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY sonasetu/ sonasetu/
COPY --from=web /web/dist web/dist
RUN useradd --create-home sonasetu && mkdir -p data && chown sonasetu data
USER sonasetu
ENV SONASETU_DB=/app/data/sonasetu.db MEDIA_DIR=/app/data/media PYTHONUNBUFFERED=1
EXPOSE 8000
# One process: the database is a single SQLite file. PORT is set by the host.
CMD ["sh", "-c", "exec uvicorn sonasetu.app:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
