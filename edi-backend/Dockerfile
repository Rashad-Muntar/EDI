FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_HTTP_TIMEOUT=90

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    poppler-utils \
    tesseract-ocr \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.6.12 /uv /usr/local/bin/uv

WORKDIR /app

ENV UV_PROJECT_ENVIRONMENT=/opt/edi-venv
COPY pyproject.toml uv.lock* ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

COPY . .

ENV SENTENCE_TRANSFORMERS_HOME=/opt/edi-embedding-cache \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HUB_DISABLE_XET=1
RUN --mount=type=cache,id=edi-minilm-1110a243,target=/tmp/edi-model-cache \
    EMBEDDING_CACHE_PATH=/tmp/edi-model-cache /opt/edi-venv/bin/python -c \
    "from app.modules.ingestion.indexing import get_embedding_provider; get_embedding_provider(download=True)" \
    && mkdir -p "$SENTENCE_TRANSFORMERS_HOME" \
    && cp -a /tmp/edi-model-cache/. "$SENTENCE_TRANSFORMERS_HOME/"

ENV PATH="/opt/edi-venv/bin:${PATH}"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
