#!/bin/bash
# The hosted demo in one container. Order: Postgres, migrations, sample data
# and API, worker.
set -e
export PORT="${PORT:-10000}"

rm -f "$PGDATA/postmaster.pid" # left behind if the container was killed
postgres &
database=$!
until pg_isready -q -h 127.0.0.1 -d orderrelay_demo; do
  kill -0 "$database" # Postgres could not start: give up, and the host tries again
  sleep 0.2
done

# The worker waits for the API, which loads the sample data before it listens.
# A worker that dies is started again. If that does not help, replies stay
# undecided and /healthz fails. It also fails if Postgres dies. The host then
# restarts the container.
(
  until (exec 3<> "/dev/tcp/127.0.0.1/$PORT") 2> /dev/null; do sleep 0.5; done
  while true; do
    python -m app.worker || true
    echo "worker stopped, starting it again"
    sleep 2
  done
) &

exec python serve.py # migrations, sample data, API
