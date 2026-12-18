# Immagine Python dei servizi di Passo. Un'immagine separata per servizio:
#   docker build -f docker/python.Dockerfile --build-arg PACKAGE=passo-core .
# Le dipendenze vengono dal lockfile del workspace (uv.lock), senza dipendenze di sviluppo.
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.11.32

ARG PACKAGE
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PASSO_SYNTHETIC_DIR=/app/synthetic

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY services services
COPY db db
COPY eval eval
RUN test -n "$PACKAGE" && uv sync --frozen --no-dev --no-editable --package "$PACKAGE" \
    && useradd --system --uid 10001 passo \
    && mkdir -p /var/passo/blobs && chown passo /var/passo/blobs

# Catalogo sintetico in sola lettura. Il web non lo riceve mai: lo serve il core.
COPY --chown=root:root synthetic /app/synthetic

USER passo
