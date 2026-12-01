FROM python:3.12-slim

# Tesseract enables OCR for scanned PDFs.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir ".[ocr]"
COPY alembic.ini ./
COPY alembic ./alembic

ENV STORAGE_DIR=/data/storage
RUN useradd --create-home minesage && mkdir -p /data/storage && chown -R minesage /data
USER minesage

EXPOSE 8000
# Single worker: evaluations run in an in-process background thread (see docs/SETUP_GUIDE.md).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
