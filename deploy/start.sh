#!/bin/sh
# The hosted demo in one container: migrations, then the worker and web server.
set -e
alembic upgrade head

# A worker that dies is started again. If that does not help, replies stay
# undecided, /healthz fails and the host restarts the container.
(
  while true; do
    python -m app.worker || true
    echo "worker stopped, starting it again"
    sleep 2
  done
) &

exec uvicorn app.site:site --host 0.0.0.0 --port "${PORT:-10000}" --no-access-log
