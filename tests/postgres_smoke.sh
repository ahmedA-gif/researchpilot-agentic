#!/bin/sh
# Start a disposable, socket-only PostgreSQL instance. Run from the repository root.
set -eu
d=$(mktemp -d /tmp/researchpilot-pg.XXXXXX)
cleanup() {
    if [ -f "$d/pg/postmaster.pid" ]; then
        pg_ctl -D "$d/pg" -m fast -w stop || return
    fi
    rm -rf -- "$d"
}
trap cleanup EXIT
initdb -D "$d/pg" -A trust --no-locale -E UTF8 >/dev/null
pg_ctl -D "$d/pg" -l "$d/server.log" -o "-k $d -c listen_addresses='' -p 55439" -w start
export DATABASE_URL="postgresql+psycopg:///postgres?host=$d&port=55439" DATA_DIR="$d" NVIDIA_API_KEY="" INLINE_WORKER=false
export RP_DISPOSABLE_TEST_URL="$DATABASE_URL"
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m pytest tests/test_journey.py -q
