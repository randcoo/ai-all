FROM node:22-bookworm-slim AS frontend-build

WORKDIR /frontend
ARG VITE_WORKSPACE_ID
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN test -n "$VITE_WORKSPACE_ID" && npm run build


FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bubblewrap \
        ca-certificates \
        curl \
        gh \
        git \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://qoder.com/install -o /tmp/qoder-install.sh \
    && bash /tmp/qoder-install.sh --version 1.1.100 --skip-path \
    && install -m 0755 "$(find /root/.qoder/bin/qodercli -maxdepth 1 -type f -name 'qodercli-*' | head -n 1)" /usr/local/bin/qoder \
    && rm -f /tmp/qoder-install.sh \
    && python3 -m venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN useradd --create-home --uid 10001 nexa \
    && mkdir -p /data/qoder /tmp/nexa \
    && chown -R nexa:nexa /data /tmp/nexa

WORKDIR /app
COPY --chown=nexa:nexa backend/app ./app
COPY --chown=nexa:nexa backend/alembic ./alembic
COPY --chown=nexa:nexa backend/alembic.ini ./alembic.ini
COPY --from=frontend-build /frontend/dist ./app/static

USER nexa
ENV HOME=/home/nexa \
    QODER_CONFIG_DIR=/data/qoder \
    WORK_ROOT=/tmp/nexa

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
