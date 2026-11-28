FROM node:22-bookworm-slim AS frontend-build

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build


FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bubblewrap \
        ca-certificates \
        git \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g @openai/codex \
    && python3 -m venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN useradd --create-home --uid 10001 nexa \
    && mkdir -p /data/codex /tmp/nexa \
    && chown -R nexa:nexa /data /tmp/nexa

WORKDIR /app
COPY --chown=nexa:nexa backend/app ./app
COPY --from=frontend-build /frontend/dist ./app/static

USER nexa
ENV HOME=/home/nexa \
    CODEX_HOME=/data/codex \
    SQLITE_PATH=/data/nexa.db \
    WORK_ROOT=/tmp/nexa

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
