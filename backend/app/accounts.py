"""Player accounts, so a seat and its character can be reached from any browser.

Passwords are stored only as salted scrypt hashes, and log-in tokens only as hashes.
"""

import asyncio
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.game.turn_manager import GameError, ProposalLimiter, hash_token
from app.models import (
    AccountRow, AccountTokenRow, CharacterRow, PlayerRow, SessionRow, TurnRow, new_id,
)

TOKEN_LIFETIME = timedelta(days=90)
_COST, _BLOCK, _PARALLEL = 2 ** 14, 8, 1
_HASHES_AT_ONCE = 4  # each one takes about 16 MB


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8", "surrogatepass"), salt=salt, n=_COST, r=_BLOCK,
        p=_PARALLEL,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, _ = stored.split("$")
        expected = hash_password(password, bytes.fromhex(salt))
    except ValueError:
        return False
    return hmac.compare_digest(expected, stored)


# Checked when a username is unknown, so that both mistakes take as long.
_NOBODY = hash_password(secrets.token_urlsafe(16))


def _limiter(most: int, window: float, complaint: str) -> ProposalLimiter:
    return ProposalLimiter(0.001, max_per_window=most, window=window, complaint=complaint)


class AccountService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]):
        self._sessions = sessions
        self._hashing = asyncio.Semaphore(_HASHES_AT_ONCE)
        # Failed log-ins, per address and name, and per address.
        self._guesses = _limiter(8, 600, "Too many failed log-ins")
        self._address_guesses = _limiter(30, 600, "Too many failed log-ins")
        self._registrations = _limiter(10, 3600, "Too many new accounts from here")

    async def _hash(self, function, *args):
        async with self._hashing:
            return await asyncio.to_thread(function, *args)

    async def register(self, username: str, password: str, address: str) -> dict:
        self._registrations.check(address)
        self._registrations.record(address)
        row = AccountRow(
            id=new_id(), username=username.lower(),
            password_hash=await self._hash(hash_password, password),
        )
        try:
            async with self._sessions.begin() as db:
                db.add(row)
        except IntegrityError as exc:
            raise GameError("That username is taken", 409) from exc
        return await self._issue(row)

    async def login(self, username: str, password: str, address: str) -> dict:
        name = username.lower()
        key = f"{address}|{name}"
        self._guesses.check(key)
        self._address_guesses.check(address)
        async with self._sessions() as db:
            row = await db.scalar(select(AccountRow).where(AccountRow.username == name))
        stored = row.password_hash if row else _NOBODY
        if not await self._hash(verify_password, password, stored) or row is None:
            self._guesses.record(key)
            self._address_guesses.record(address)
            raise GameError("Wrong username or password", 401)
        return await self._issue(row)

    async def _issue(self, account: AccountRow) -> dict:
        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        async with self._sessions.begin() as db:
            await db.execute(delete(AccountTokenRow).where(AccountTokenRow.expires_at < now))
            db.add(AccountTokenRow(
                token_hash=hash_token(token), account_id=account.id,
                expires_at=now + TOKEN_LIFETIME,
            ))
        return {"account_token": token, "username": account.username}

    async def identify(self, token: str) -> AccountRow:
        async with self._sessions() as db:
            row = await db.scalar(
                select(AccountRow)
                .join(AccountTokenRow, AccountTokenRow.account_id == AccountRow.id)
                .where(
                    AccountTokenRow.token_hash == hash_token(token),
                    AccountTokenRow.expires_at > datetime.now(UTC),
                )
            )
        if row is None:
            raise GameError("Please log in again", 401)
        return row

    async def logout(self, token: str) -> None:
        async with self._sessions.begin() as db:
            await db.execute(
                delete(AccountTokenRow).where(AccountTokenRow.token_hash == hash_token(token))
            )

    async def change_password(
        self, account: AccountRow, token: str, current: str, new: str, address: str
    ) -> None:
        """Change it and log every other device out."""
        key = f"{address}|{account.username}"
        self._guesses.check(key)
        if not await self._hash(verify_password, current, account.password_hash):
            self._guesses.record(key)
            raise GameError("Your current password is wrong", 403)
        await self.set_password(account.username, new, keep=token)

    async def set_password(self, username: str, password: str, keep: str = "") -> bool:
        """Set a password and end log-ins (all but `keep`). False if there is no such user."""
        hashed = await self._hash(hash_password, password)
        async with self._sessions.begin() as db:
            row = await db.scalar(
                select(AccountRow).where(AccountRow.username == username.lower())
            )
            if row is None:
                return False
            row.password_hash = hashed
            await db.execute(delete(AccountTokenRow).where(
                AccountTokenRow.account_id == row.id,
                AccountTokenRow.token_hash != hash_token(keep),
            ))
        return True

    async def games(self, account_id: str) -> list[dict]:
        """The games this account has a seat in, most recently played first."""
        played = (
            select(TurnRow.session_id, func.max(TurnRow.created_at).label("at"))
            .group_by(TurnRow.session_id).subquery()
        )
        last = func.coalesce(played.c.at, SessionRow.created_at)
        query = (
            select(
                SessionRow.id, SessionRow.title, PlayerRow.is_host,
                PlayerRow.display_name, CharacterRow.name, CharacterRow.class_name,
                CharacterRow.level, last,
            )
            .join(PlayerRow, PlayerRow.session_id == SessionRow.id)
            .outerjoin(CharacterRow, (CharacterRow.player_id == PlayerRow.id)
                       & CharacterRow.retired_at.is_(None))
            .outerjoin(played, played.c.session_id == SessionRow.id)
            .where(PlayerRow.account_id == account_id, PlayerRow.removed_at.is_(None))
            .order_by(last.desc())
        )
        async with self._sessions() as db:
            rows = (await db.execute(query)).all()
        return [
            {
                "session_id": session_id, "title": title, "is_host": is_host,
                "player_name": player_name,
                "character": (
                    {"name": name, "class_name": class_name, "level": level}
                    if name else None
                ),
                "last_played": at.isoformat(),
            }
            for session_id, title, is_host, player_name, name, class_name, level, at in rows
        ]
