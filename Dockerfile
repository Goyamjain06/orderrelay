# The hosted demo: pages, API and worker in one container. See render.yaml.
# Docker Compose does not use this file.
FROM node:lts-alpine AS pages
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY benchmarks/results /src/benchmarks/results
COPY frontend .
RUN VITE_HOSTED=true npm run build

FROM python:3.13-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/alembic.ini .
COPY backend/migrations migrations
COPY backend/app app
# Compiled now, so that waking up on a small CPU is quicker.
RUN python -m compileall -q app migrations && useradd --system app
COPY --from=pages /src/frontend/dist static
COPY deploy/start.sh .
USER app
CMD ["./start.sh"]
