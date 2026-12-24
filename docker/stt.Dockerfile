# Immagine di passo-stt (CR-004), con il motore di trascrizione (extra «whisper»). Separata da python.Dockerfile:
# le altre immagini e la CI non scaricano faster-whisper.
#   docker build -f docker/stt.Dockerfile .
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.11.32

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    HF_HOME=/var/passo/models \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY services services
COPY db db
COPY eval eval
# Le cartelle dei volumi nascono qui, così il volume nominato eredita il proprietario.
RUN uv sync --frozen --no-dev --no-editable --package passo-stt --extra whisper \
    && useradd --system --uid 10001 passo \
    && mkdir -p /var/passo/models /var/passo/model && chown passo /var/passo/models /var/passo/model

USER passo
CMD ["python", "-m", "passo_stt"]
