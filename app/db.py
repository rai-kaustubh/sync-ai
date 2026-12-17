from psycopg_pool import ConnectionPool

from app import config

_pool: ConnectionPool | None = None


def open_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        # prepare_threshold=None: no server-side prepared statements, so this is safe behind
        # PgBouncer in transaction mode. We only use transaction-scoped state.
        _pool = ConnectionPool(
            config.database_url(),
            min_size=1,
            max_size=config.pool_max_size(),
            kwargs={"prepare_threshold": None},
            check=ConnectionPool.check_connection,
            open=False,
        )
        _pool.open(wait=False)
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def get_pool() -> ConnectionPool:
    return open_pool()
