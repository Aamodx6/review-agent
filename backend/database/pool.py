"""Asyncpg pool helper that safely handles URL-encoded credentials."""

from urllib.parse import unquote, urlparse

import asyncpg


def _parse_dsn(dsn: str) -> dict[str, object]:
    """Parse postgres:// URL, safely handling %40 or extra @ in passwords."""
    scheme_sep = dsn.find("://")
    rest = dsn[scheme_sep + 3 :] if scheme_sep != -1 else dsn
    at_idx = rest.rfind("@")
    if at_idx != -1 and ":" in rest[:at_idx]:
        userinfo, hostpart = rest[:at_idx], rest[at_idx + 1 :]
        user, password = userinfo.split(":", 1)
        parsed = urlparse(f"postgres://{hostpart}")
        return {
            "host": parsed.hostname or "localhost",
            "port": parsed.port or 5432,
            "user": unquote(user),
            "password": unquote(password),
            "database": (parsed.path or "/postgres").lstrip("/"),
            "ssl": "require" if "sslmode=require" in (parsed.query or "") else None,
        }
    parsed = urlparse(dsn)
    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 5432,
        "user": unquote(parsed.username or "postgres"),
        "password": unquote(parsed.password or ""),
        "database": (parsed.path or "/postgres").lstrip("/"),
        "ssl": "require" if "sslmode=require" in (parsed.query or "") else None,
    }


async def create_tiger_pool(dsn: str) -> asyncpg.Pool:
    """Create an asyncpg connection pool from TIGER_DATABASE_URL."""
    params = _parse_dsn(dsn)
    return await asyncpg.create_pool(
        host=str(params["host"]),
        port=int(str(params["port"])),
        user=str(params["user"]),
        password=str(params["password"]),
        database=str(params["database"]),
        ssl=params["ssl"],
        min_size=1,
        max_size=10,
    )
