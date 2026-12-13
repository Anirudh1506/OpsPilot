#!/usr/bin/env bash
# Local PostgreSQL + pgvector without Docker: a project-local cluster in .local/pgdata.
# Usage: scripts/dev-db.sh start|stop|status
set -euo pipefail
cd "$(dirname "$0")/.."
PGDATA=.local/pgdata
PORT=${DB_PORT:-5432}
export PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH"

case "${1:-start}" in
  start)
    if [ ! -d "$PGDATA" ]; then
      mkdir -p .local
      initdb -D "$PGDATA" -U opspilot --auth=trust -E UTF8 >/dev/null
    fi
    pg_ctl -D "$PGDATA" -o "-p $PORT -k /tmp" -l .local/postgres.log status >/dev/null 2>&1 \
      || pg_ctl -D "$PGDATA" -o "-p $PORT -k /tmp" -l .local/postgres.log -w start >/dev/null
    for db in opspilot opspilot_test; do  # opspilot_test is used by the automated tests
      psql -h localhost -p "$PORT" -U opspilot -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 \
        || createdb -h localhost -p "$PORT" -U opspilot "$db"
    done
    psql -h localhost -p "$PORT" -U opspilot -d opspilot -qc "ALTER ROLE opspilot PASSWORD 'opspilot'"
    echo "PostgreSQL running on localhost:$PORT (dbs: opspilot, opspilot_test; user: opspilot)"
    ;;
  stop) pg_ctl -D "$PGDATA" stop ;;
  status) pg_ctl -D "$PGDATA" status ;;
  *) echo "usage: $0 start|stop|status" >&2; exit 1 ;;
esac
