FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
# Write logs straight to the container output instead of buffering them
ENV PYTHONUNBUFFERED=1
# Trust X-Forwarded-For from nginx, the only service that can reach the backend
ENV FORWARDED_ALLOW_IPS="*"

ENV UV_LINK_MODE=copy

# Reads the text of scanned exams (app/utils/pdf_processing.py)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-chi-tra \
    && rm -rf /var/lib/apt/lists/*
# The image is built without the dev group; keep `uv run` from syncing it back in
# (which downloads from PyPI on every container start)
ENV UV_NO_SYNC=1

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"

ENTRYPOINT []

# uvicorn reads its worker count from WEB_CONCURRENCY
ENV WEB_CONCURRENCY=4

# CMD ["fastapi", "dev", "--host", "0.0.0.0", "main.py", "--root-path", "/api"]
# Migrate and seed once, then start uvicorn with its workers skipping that step
CMD ["sh", "-c", "python -m app.db.init_db && SKIP_DB_INIT=1 exec uvicorn app.main:app --host 0.0.0.0 --root-path /api"]

