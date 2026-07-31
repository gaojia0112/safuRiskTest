"""PostgreSQL query helper with connection pooling and automatic retry.

When the remote PostgreSQL server runs out of connection slots (common on
shared test databases), non-superuser connections are rejected with:
    FATAL: remaining connection slots are reserved for roles with the
    SUPERUSER attribute

This module maintains a small pool of persistent connections per database,
reusing them across queries instead of opening a new connection every time.
This drastically reduces the number of simultaneous connections to the
remote database.

No external dependencies beyond psycopg itself.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from queue import Queue, Empty
from time import sleep
from typing import Any, Generator

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)

# Maximum number of persistent connections per database
_MAX_POOL_SIZE = 3
# How long to wait for a connection from the pool before giving up (seconds)
_POOL_TIMEOUT = 30

# Pool registry: key → (Queue, lock)
_pools: dict[str, tuple[Queue, threading.Lock]] = {}
_pools_lock = threading.Lock()


def _pool_key(**kwargs: Any) -> str:
    return f"{kwargs.get('host','')}:{kwargs.get('port',5432)}/{kwargs.get('dbname','')}/{kwargs.get('user','')}"


def _create_connection(**connect_kwargs: Any) -> psycopg.Connection:
    connect_kwargs.setdefault("connect_timeout", 20)
    connect_kwargs.setdefault("row_factory", dict_row)
    return psycopg.connect(**connect_kwargs)


def _get_pool(**connect_kwargs: Any) -> Queue:
    """Get or create a connection pool for the given connection parameters."""
    key = _pool_key(**connect_kwargs)
    with _pools_lock:
        if key not in _pools:
            q: Queue = Queue(maxsize=_MAX_POOL_SIZE)
            lock = threading.Lock()
            _pools[key] = (q, lock)
            logger.info(
                "Created connection pool for %s (max_size=%d)",
                key,
                _MAX_POOL_SIZE,
            )
        return _pools[key][0]


@contextmanager
def _borrow_connection(**connect_kwargs: Any) -> Generator[psycopg.Connection, None, None]:
    """Borrow a connection from the pool, creating one if needed.

    Returns the connection to the pool on exit. If the connection is
    broken, it is discarded and a fresh one will be created on next borrow.
    """
    pool = _get_pool(**connect_kwargs)

    # Try to get an existing connection from the pool
    conn: psycopg.Connection | None = None
    try:
        conn = pool.get_nowait()
    except Empty:
        # Pool is empty, create a new connection (up to max_size)
        conn = None

    if conn is None:
        conn = _create_connection(**connect_kwargs)
    elif conn.closed:
        # Stale connection, create a new one
        conn = _create_connection(**connect_kwargs)

    try:
        # Ensure row_factory is set
        conn.row_factory = dict_row
        yield conn
        # Return healthy connection to pool
        if not conn.closed and pool.qsize() < _MAX_POOL_SIZE:
            pool.put_nowait(conn)
        elif not conn.closed:
            conn.close()
    except psycopg.OperationalError:
        # Connection is broken, discard it
        try:
            conn.close()
        except Exception:
            pass
        raise


def pg_query_with_retry(
    *,
    query: str,
    params: tuple | list | None = None,
    fetch: str = "all",
    max_retries: int = 5,
    retry_delay: float = 3.0,
    **connect_kwargs: Any,
) -> list[dict] | dict | None:
    """Execute a PostgreSQL query using a pooled connection with retry.

    Parameters
    ----------
    query
        SQL statement to execute.
    params
        Optional bind parameters.
    fetch
        "all" (default) returns cursor.fetchall(), "one" returns cursor.fetchone().
    max_retries
        Maximum number of attempts before giving up (default: 5).
    retry_delay
        Base delay in seconds; actual delay grows linearly (attempt * delay).
        Total max wait: 3+6+9+12 = 30s.
    **connect_kwargs
        Connection params (host, port, dbname, user, password, etc.).
    """
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            with _borrow_connection(**connect_kwargs) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, params or ())
                    if fetch == "one":
                        return cursor.fetchone()
                    return cursor.fetchall()
        except psycopg.OperationalError as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "PostgreSQL query failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt,
                    max_retries,
                    retry_delay * attempt,
                    e,
                )
                sleep(retry_delay * attempt)
            else:
                logger.error(
                    "PostgreSQL query failed after %d attempts: %s",
                    max_retries,
                    e,
                )
    raise last_error  # type: ignore[misc]


@contextmanager
def pg_connect_with_retry(
    *,
    max_retries: int = 5,
    retry_delay: float = 3.0,
    **connect_kwargs: Any,
) -> Generator[psycopg.Connection, None, None]:
    """Context manager that yields a pooled connection with retry.

    Use this when multiple queries need to run on the same connection.
    The connection is automatically returned to the pool on exit.

    Example::

        with pg_connect_with_retry(host=..., ...) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query1)
                cursor.execute(query2)
    """
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            with _borrow_connection(**connect_kwargs) as connection:
                yield connection
                return
        except psycopg.OperationalError as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "PostgreSQL connect failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt,
                    max_retries,
                    retry_delay * attempt,
                    e,
                )
                sleep(retry_delay * attempt)
            else:
                logger.error(
                    "PostgreSQL connect failed after %d attempts: %s",
                    max_retries,
                    e,
                )
                raise last_error
