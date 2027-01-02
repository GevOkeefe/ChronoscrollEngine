"""Application assembly."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.accounts import AccountService
from app.api import accounts as accounts_api
from app.api import routes, ws
from app.config import Settings
from app.game.session_actor import Hub, QueueFull
from app.game.turn_manager import GameError, GameTurnManager
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError, ProviderRegistry
from app.llm.mock import MockProvider
from app.llm.openai_compat import OpenAICompatProvider
from app.request_log import RequestLogMiddleware, setup_logging
from app.rules.character import RuleError
from app.rules.dice import DiceError, RandomSource


def build_registry(settings: Settings) -> ProviderRegistry:
    cap = settings.max_reply_tokens
    providers = [AnthropicProvider(settings.anthropic_api_key, max_reply_tokens=cap)]
    if settings.lmstudio_base_url:
        providers.append(OpenAICompatProvider(
            "lmstudio", "LM Studio (local)", settings.lmstudio_base_url,
            max_reply_tokens=cap,
        ))
    if settings.openai_compat_base_url:
        providers.append(OpenAICompatProvider(
            "custom", settings.openai_compat_name or "OpenAI-compatible",
            settings.openai_compat_base_url, settings.openai_compat_api_key,
            max_reply_tokens=cap,
        ))
    providers.append(MockProvider())
    return ProviderRegistry(providers)


def _error(status: int, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": detail, **extra}, status_code=status)


def _register_errors(app: FastAPI) -> None:
    @app.exception_handler(GameError)
    async def game_error(request: Request, exc: GameError):
        return _error(exc.status, str(exc))

    @app.exception_handler(RuleError)
    async def rule_error(request: Request, exc: RuleError):
        return _error(422, str(exc))

    @app.exception_handler(DiceError)
    async def dice_error(request: Request, exc: DiceError):
        return _error(422, str(exc))

    @app.exception_handler(LLMError)
    async def llm_error(request: Request, exc: LLMError):
        return _error(502, str(exc), retryable=exc.retryable)

    @app.exception_handler(QueueFull)
    async def queue_full(request: Request, exc: QueueFull):
        return _error(429, "Too many actions are waiting in this game")


def create_app(
    settings: Settings | None = None,
    registry: ProviderRegistry | None = None,
    rng: RandomSource | None = None,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_async_engine(settings.database_url, pool_pre_ping=True)
        app.state.settings = settings
        app.state.registry = registry or build_registry(settings)
        app.state.hub = Hub()
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        app.state.accounts = AccountService(sessions)
        app.state.manager = GameTurnManager(
            sessions,
            app.state.registry, app.state.hub,
            settings.default_provider, settings.default_model, rng,
            settings.proposal_cooldown_seconds,
        )
        try:
            yield
        finally:
            await app.state.manager.stop_clocks()
            await app.state.manager.stop_journals()
            await app.state.manager.stop_places()
            await app.state.manager.stop_merits()
            await app.state.registry.aclose()
            await engine.dispose()

    app = FastAPI(
        title="Chronoscroll Engine", version="1.0.0", lifespan=lifespan,
        docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
    )
    setup_logging(settings.log_dir)
    app.add_middleware(RequestLogMiddleware, log_bodies=settings.log_request_bodies)
    app.include_router(routes.router)
    app.include_router(ws.router)
    app.include_router(accounts_api.router)
    _register_errors(app)
    return app
