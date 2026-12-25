FROM node:24-slim AS page
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/
WORKDIR /app/server
COPY server/pyproject.toml server/uv.lock ./
COPY server/groundplan groundplan
RUN uv sync --frozen --no-dev --compile-bytecode
COPY --from=page /web/dist /app/web/dist
RUN useradd --system groundplan && mkdir /app/data && chown groundplan /app/data
USER groundplan
ENV PATH="/app/server/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "groundplan.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
