# The hosted demo: pages, API, worker and Postgres in one container.
# For a throwaway demo only: all data is made up and is lost at every restart.
# Docker Compose does not use this file; there Postgres is a separate service.
FROM node:lts-alpine AS pages
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY benchmarks/results /src/benchmarks/results
COPY frontend .
RUN VITE_HOSTED=true npm run build

FROM python:3.13-slim-trixie
WORKDIR /srv
RUN mkdir -p /etc/postgresql-common \
    && echo "create_main_cluster = false" > /etc/postgresql-common/createcluster.conf \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-17 \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/alembic.ini .
COPY backend/migrations migrations
COPY backend/app app
RUN python -m compileall -q app migrations \
    && useradd --system app && install -d -o app -m 700 pgdata

# Postgres trusts every local connection, so there is no password to leak.
# It listens on localhost only, inside this container.
ENV PATH=/usr/lib/postgresql/17/bin:$PATH PGDATA=/srv/pgdata PYTHONUNBUFFERED=1 \
    DATABASE_URL=postgresql+psycopg://app@127.0.0.1:5432/orderrelay_demo \
    DEMO_MODE=true LLM_PROVIDER=recorded
COPY deploy/postgresql.conf deploy/start.sh deploy/serve.py ./
USER app
# Done while building, so that waking up is quick.
RUN initdb --auth=trust --encoding=UTF8 --locale=C.UTF-8 --wal-segsize=4 > /dev/null \
    && cat postgresql.conf >> pgdata/postgresql.conf \
    && pg_ctl start -w -l /tmp/build.log \
    && createdb -h 127.0.0.1 orderrelay_demo \
    && alembic upgrade head \
    && python -c "from app.demo import start_clean; start_clean()" \
    && pg_ctl stop -w && rm /tmp/build.log
COPY --from=pages /src/frontend/dist static
CMD ["./start.sh"]
