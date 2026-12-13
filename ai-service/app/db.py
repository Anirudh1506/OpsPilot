import os

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://opspilot:opspilot@localhost:5432/opspilot")


def connect() -> psycopg.Connection:
    # ponytail: one connection per request; add psycopg_pool when request volume makes connects show up in latency.
    return psycopg.connect(DATABASE_URL, connect_timeout=2, row_factory=dict_row)
