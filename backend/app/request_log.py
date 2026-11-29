"""Logging of requests that change things, as one JSON object per line.

Secrets are redacted. Player-written text in request bodies is kept unless
LOG_REQUEST_BODIES is turned off.
"""

import json
import logging
import time
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# "message" is party chat, which is private between the players.
SECRET_KEYS = {
    "token", "join_code", "api_key", "password", "authorization", "message",
    "current_password", "new_password", "account_token",
}
MAX_BODY_BYTES = 8_000
MAX_FILE_BYTES = 5_000_000
BACKUP_FILES = 5
LOG_NAME = "server.log"

logger = logging.getLogger("chronoscroll")
request_logger = logging.getLogger("chronoscroll.requests")


def setup_logging(log_dir: str = "") -> None:
    """Send the app's logs to stdout and, if a directory is given, a rotating file."""
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    problem = None
    if log_dir:
        try:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            handlers.append(RotatingFileHandler(
                Path(log_dir) / LOG_NAME, maxBytes=MAX_FILE_BYTES,
                backupCount=BACKUP_FILES, encoding="utf-8",
            ))
        except OSError as exc:  # logging must never stop the game from starting
            problem = exc
    formatter = logging.Formatter("%(asctime)s %(name)s %(message)s")
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if problem:
        logger.warning("Cannot write logs to %s: %s", log_dir, problem)


def redact(value):
    if isinstance(value, dict):
        return {
            key: "[redacted]" if str(key).lower() in SECRET_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def _describe_body(body: bytes, size: int):
    if size == 0:
        return None
    if size > MAX_BODY_BYTES:
        return f"[{size} bytes, too large to log]"
    try:
        return redact(json.loads(body))
    except (ValueError, RecursionError):
        # Unparsed text could hold a secret in any shape, so only its size is kept.
        return f"[{size} bytes, not JSON]"


class RequestLogMiddleware:
    """Plain ASGI middleware, so the body can be observed without consuming it."""

    def __init__(self, app, log_bodies: bool = True):
        self.app = app
        self.log_bodies = log_bodies

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in LOGGED_METHODS:
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        body = bytearray()
        size = 0
        status = 500  # what the client sees if the app raises before responding

        async def observe_receive():
            nonlocal size
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                size += len(chunk)
                if len(body) < MAX_BODY_BYTES:
                    body.extend(chunk[:MAX_BODY_BYTES - len(body)])
            return message

        async def observe_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        scope.setdefault("state", {})
        try:
            await self.app(scope, observe_receive, observe_send)
        finally:
            headers = dict(scope.get("headers", []))
            client = scope.get("client") or ("", 0)
            entry = {
                "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "method": scope["method"],
                "path": scope["path"][:200],
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000),
                "client": headers.get(b"x-real-ip", client[0].encode()).decode("latin-1"),
                "player_id": scope["state"].get("player_id"),
            }
            if self.log_bodies:
                # Rejected requests from unknown callers get no body, so strangers
                # cannot fill the log and push out real history.
                trusted = entry["player_id"] or status < 400
                entry["body"] = (
                    _describe_body(bytes(body), size) if trusted else f"[{size} bytes]"
                )
            # json.dumps escapes newlines, so a request cannot forge extra log lines.
            request_logger.info(json.dumps(entry))
