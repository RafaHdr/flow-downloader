FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TUBEFLOW_DATA_DIR=/app/data \
    PORT=8765

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt

COPY config.py downloader.py server.py ./
COPY web ./web

RUN mkdir -p /app/data/web_downloads

EXPOSE 8765

CMD ["sh", "-c", "uvicorn server:create_web_app --factory --host 0.0.0.0 --port ${PORT:-8765}"]
