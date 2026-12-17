# Imagem de produção: Linux x86_64 + CUDA, sem pesos embutidos.
FROM python:3.12-slim

# uv fixado na mesma versão usada para gerar o uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    YOLO_PESOS=/modelos/best.pt \
    DEPTH_CHECKPOINT=/modelos/depth_pro.pt \
    DIR_IMAGENS=/dados/imagens \
    AMBIENTE=producao \
    DATABASE_URL=file:/data/database.db \
    UPLOADS_DIR=/data/uploads

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# No Linux x86_64 o lock resolve torch/torchvision +cu128.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY scripts ./scripts
COPY frontend ./frontend

ENV PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /modelos /dados/imagens /data \
    && chown -R appuser:appuser /app /modelos /dados /data

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
    CMD /app/.venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

# /data guarda o SQLite e as fotos: monte aqui um volume ou disco persistente.
# Um único worker (e uma única instância): os modelos são carregados uma vez e a GPU não é duplicada.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
