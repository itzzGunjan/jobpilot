# jobpilot web app (the public demo runs this with JOBPILOT_DEMO=1).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY profile.example.yaml ./
RUN uv sync --frozen --no-dev

# Hosting platforms set PORT; locally it's 8765.
EXPOSE 8765
CMD ["sh", "-c", "uv run --no-dev jobpilot ui --no-open --host 0.0.0.0 --port ${PORT:-8765}"]
