"""Endpoints for player accounts. The account token travels in X-Account-Token."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app import schemas
from app.accounts import AccountService
from app.api.routes import Manager, Player
from app.game.turn_manager import GameError
from app.models import AccountRow

router = APIRouter(prefix="/api/account")
AccountToken = Annotated[str | None, Header(alias="X-Account-Token", max_length=100)]


def _service(request: Request) -> AccountService:
    return request.app.state.accounts


Accounts = Annotated[AccountService, Depends(_service)]


def _address(request: Request) -> str:
    # nginx sets X-Real-IP, and the API itself listens on loopback only.
    peer = request.client.host if request.client else ""
    return request.headers.get("x-real-ip", peer)


async def get_account(accounts: Accounts, token: AccountToken = None) -> AccountRow:
    if not token:
        raise GameError("Log in first", 401)
    return await accounts.identify(token)


Account = Annotated[AccountRow, Depends(get_account)]


@router.post("/register", status_code=201)
async def register(
    body: schemas.Registration, request: Request, accounts: Accounts
) -> dict:
    return await accounts.register(body.username, body.password, _address(request))


@router.post("/login")
async def login(body: schemas.Login, request: Request, accounts: Accounts) -> dict:
    return await accounts.login(body.username, body.password, _address(request))


@router.get("/me")
async def me(account: Account, accounts: Accounts) -> dict:
    return {"username": account.username, "games": await accounts.games(account.id)}


@router.post("/logout")
async def logout(accounts: Accounts, token: AccountToken = None) -> dict:
    if token:
        await accounts.logout(token)
    return {}


@router.post("/password")
async def change_password(
    body: schemas.PasswordChange, request: Request, account: Account,
    accounts: Accounts, token: AccountToken = None,
) -> dict:
    await accounts.change_password(
        account, token, body.current_password, body.new_password, _address(request)
    )
    return {}


@router.post("/games/{session_id}/resume")
async def resume(session_id: UUID, account: Account, manager: Manager) -> dict:
    """Take your seat again, on this device."""
    return await manager.resume_seat(account.id, str(session_id))


@router.post("/claim")
async def claim(player: Player, account: Account, manager: Manager) -> dict:
    """Keep the seat this browser holds (the bearer token) under your account."""
    return await manager.claim_seat(player, account.id)
