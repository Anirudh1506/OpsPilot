"""Versioned SQL migrations for the schemas Python owns (sim, ai). Spring Boot's Flyway owns public.

Files in ai-service/migrations named V<NNN>__<name>.sql run once, in order, inside a transaction each,
under a Postgres advisory lock so concurrent starts can't race.
"""

import re
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
_LOCK_ID = 7_301_001  # arbitrary, fixed


def pending(applied: set[str]) -> list[tuple[str, Path]]:
    files = sorted(MIGRATIONS_DIR.glob("V*__*.sql"))
    out = []
    for f in files:
        m = re.match(r"V(\d+)__", f.name)
        if not m:
            raise ValueError(f"bad migration name: {f.name}")
        if m.group(1) not in applied:
            out.append((m.group(1), f))
    return out


def migrate(conn: psycopg.Connection) -> list[str]:
    conn.autocommit = True
    conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS public.ai_schema_migrations (version text PRIMARY KEY, name text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())")
        applied = {r[0] if isinstance(r, tuple) else r["version"] for r in conn.execute("SELECT version FROM public.ai_schema_migrations").fetchall()}
        done = []
        for version, path in pending(applied):
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("INSERT INTO public.ai_schema_migrations (version, name) VALUES (%s, %s)", (version, path.name))
            done.append(path.name)
        return done
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
