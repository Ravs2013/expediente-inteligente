# syntax=docker/dockerfile:1
# Gateway MCP de solo lectura sobre los datos de los expedientes.

FROM python:3.15-slim-trixie AS dependencias
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

FROM python:3.15-slim-trixie
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencias /app/.venv .venv
COPY gateway gateway
USER 10001
EXPOSE 8080
CMD ["uvicorn", "--factory", "gateway.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
