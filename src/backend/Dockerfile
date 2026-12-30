# syntax=docker/dockerfile:1
# API con la web app y el asistente. El procesador y las tareas programadas usan esta misma imagen con otro comando:
#   python -m app.expedientes.procesador | app.tareas.retencion | app.tareas.evaluacion
#
# El contexto de construcción es src/, para incluir la web app: docker build -f src/backend/Dockerfile src

FROM python:3.12-slim-trixie AS dependencias
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

FROM python:3.12-slim-trixie
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WEB_DIR=/app/web
COPY --from=dependencias /app/.venv .venv
COPY backend/app app
COPY web/public web
USER 10001
EXPOSE 8000
# Un proceso por réplica: Container Apps escala agregando réplicas. El ingreso termina TLS, por eso se confía en sus cabeceras.
CMD ["uvicorn", "--factory", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
