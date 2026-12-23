FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY config.yaml ./
COPY app ./app
COPY reports ./reports

ENV PATH="/app/.venv/bin:$PATH" \
    PRAG_DATA_DIR=/data \
    OLLAMA_BASE_URL=http://host.docker.internal:11434

EXPOSE 8101
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8101"]
