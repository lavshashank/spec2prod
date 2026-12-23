FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
# bubblewrap is the sandbox; python3 is the interpreter that runs generated code inside it.
RUN apt-get update && apt-get install -y --no-install-recommends bubblewrap python3 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY spec2prod/ spec2prod/
COPY --from=web /web/out spec2prod/web/
ENV SPEC2PROD_MODE=cloud SPEC2PROD_DATA=/data PORT=8080
EXPOSE 8080
CMD ["/app/.venv/bin/python", "-m", "spec2prod", "serve"]
