# syntax=docker/dockerfile:1
# Tarea que sincroniza la base de conocimiento con el índice de búsqueda. Incluye los documentos del repositorio.

FROM python:3.12-slim-trixie AS dependencias
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

FROM python:3.12-slim-trixie
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencias /app/.venv .venv
COPY ingesta ingesta
COPY conocimiento conocimiento
USER 10001
CMD ["python", "-m", "ingesta"]
