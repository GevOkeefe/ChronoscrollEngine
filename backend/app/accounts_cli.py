"""For whoever runs the server: give a player who forgot their password a new one.

    docker compose exec api python -m app.accounts_cli USERNAME
"""

import asyncio
import secrets
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.accounts import AccountService
from app.config import Settings


async def reset(username: str) -> int:
    engine = create_async_engine(Settings().database_url)
    password = secrets.token_urlsafe(12)
    try:
        service = AccountService(async_sessionmaker(engine, expire_on_commit=False))
        if not await service.set_password(username, password):
            print(f"No account called {username!r}.")
            return 1
    finally:
        await engine.dispose()
    print(f"New password for {username.lower()}: {password}")
    print("Every device was logged out. The player should change it after logging in.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.accounts_cli USERNAME")
    sys.exit(asyncio.run(reset(sys.argv[1])))
