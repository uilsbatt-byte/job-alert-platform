"""Small PostgreSQL helper with a connection pool and start-up retries."""
import logging
import os
import threading
import time
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

log = logging.getLogger("db")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://jobs:jobs@postgres:5432/jobs")
POOL_MAX = int(os.getenv("DB_POOL_MAX", "10"))
POOL_WAIT_SECONDS = float(os.getenv("DB_POOL_WAIT_SECONDS", "5"))

# psycopg2's pool raises an error at once when all connections are busy.
# This semaphore makes extra requests wait (up to POOL_WAIT_SECONDS) for a
# free connection instead of failing, so short load spikes queue up.
_slots = threading.BoundedSemaphore(POOL_MAX)

_pool: ThreadedConnectionPool | None = None


def _get_pool() -> ThreadedConnectionPool:
    global _pool
    if _pool is None:
        for attempt in range(1, 31):
            try:
                _pool = ThreadedConnectionPool(1, POOL_MAX, DATABASE_URL)
                log.info("connected to database")
                break
            except psycopg2.OperationalError as exc:
                log.warning("database not ready (attempt %s/30): %s", attempt, exc)
                time.sleep(2)
        if _pool is None:
            raise RuntimeError("could not connect to the database")
    return _pool


@contextmanager
def cursor():
    if not _slots.acquire(timeout=POOL_WAIT_SECONDS):
        raise RuntimeError("database busy: no free connection")
    try:
        pool = _get_pool()
        conn = pool.getconn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            pool.putconn(conn)
    finally:
        _slots.release()


def ping() -> bool:
    with cursor() as cur:
        cur.execute("SELECT 1")
    return True
