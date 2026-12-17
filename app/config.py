import os


def database_url() -> str:
    """Runtime URL (pooled Neon endpoint in production)."""
    return os.environ["DATABASE_URL"]


def direct_database_url() -> str:
    """Migrations / seeding URL: direct endpoint; falls back to DATABASE_URL."""
    return os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]


def pool_max_size() -> int:
    return int(os.environ.get("DB_POOL_MAX", "10"))
