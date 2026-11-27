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

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN useradd --create-home --uid 10001 codex \
    && mkdir -p /data/codex /tmp/pr-review-service \
    && chown -R codex:codex /data /tmp/pr-review-service

WORKDIR /app
COPY --chown=codex:codex app ./app

USER codex
ENV HOME=/home/codex \
    CODEX_HOME=/data/codex \
    SQLITE_PATH=/data/reviews.db \
    WORK_ROOT=/tmp/pr-review-service

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
