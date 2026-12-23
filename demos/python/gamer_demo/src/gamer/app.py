"""The HTTP layer: routes, static files and the error format.

The rules about sessions live in `gamer.sessions`. Handlers are async and never
await around a call to the store, so each request changes a session atomically.
Request bodies are read and validated before a handler starts.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, FastAPI, Header, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictInt, StringConstraints
from starlette.exceptions import HTTPException
from starlette.types import Receive, Scope, Send

from gamer.game import Game
from gamer.games import GAMES
from gamer.sessions import Mode, SessionError, SessionStore

STATIC_DIR = Path(__file__).parent / "static"

ERROR_STATUS = {
    "game_not_found": 404,
    "session_not_found": 404,
    "bad_token": 403,
    "session_waiting": 409,
    "session_full": 409,
    "session_over": 409,
    "stale_version": 409,
    "wrong_turn": 409,
    "illegal_move": 422,
    "invalid_request": 422,
}

PlayerName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)
]
Token = Annotated[str | None, Header(alias="X-Player-Token")]


class CreateRequest(BaseModel):
    name: PlayerName
    mode: Mode


class JoinRequest(BaseModel):
    name: PlayerName


class MoveRequest(BaseModel):
    version: StrictInt  # not true, "3" or 3.0
    move: dict[str, Any]  # its contents are for the game to read


def create_app(
    games: Sequence[Game] = GAMES,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    registry = {game.id: game for game in games}
    store = SessionStore(clock)
    api = APIRouter(prefix="/api")

    def find_game(game_id: str) -> Game:
        game = registry.get(game_id)
        if game is None:
            raise SessionError("game_not_found", "This game does not exist.")
        return game

    @api.get("/games")
    async def list_games() -> list[dict[str, str]]:
        return [{"id": game.id, "name": game.name} for game in registry.values()]

    @api.get("/games/{game_id}/sessions")
    async def list_waiting(game_id: str) -> list[dict[str, Any]]:
        return store.waiting(find_game(game_id).id)

    @api.post("/games/{game_id}/sessions", status_code=201)
    async def create_session(game_id: str, body: CreateRequest) -> dict[str, str]:
        return asdict(store.create(find_game(game_id), body.name, body.mode))

    @api.post("/sessions/{session_id}/join")
    async def join_session(session_id: str, body: JoinRequest) -> dict[str, str]:
        return asdict(store.join(session_id, body.name))

    @api.get("/sessions/{session_id}")
    async def get_state(session_id: str, token: Token = None) -> dict[str, Any]:
        return store.state(session_id, token)

    @api.post("/sessions/{session_id}/moves")
    async def send_move(
        session_id: str, body: MoveRequest, token: Token = None
    ) -> dict[str, Any]:
        return store.move(session_id, token, body.version, body.move)

    @api.post("/sessions/{session_id}/leave")
    async def leave_session(session_id: str, token: Token = None) -> dict[str, Any]:
        return store.leave(session_id, token)

    app = FastAPI(title="Gamer")
    app.include_router(api)
    _add_error_handlers(app)

    # Order matters: the first full match wins, and "/" matches everything.
    app.mount("/api", _unmatched_api(api))
    for game in registry.values():
        app.mount(f"/games/{game.id}", StaticFiles(directory=game.static_dir))
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))
    return app


def _error(
    code: str,
    message: str,
    status: int | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}},
        status_code=status or ERROR_STATUS[code],
        headers=headers,
    )


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SessionError)
    async def session_error(request: Request, error: SessionError) -> Response:
        return _error(error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, error: RequestValidationError
    ) -> Response:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"] if part != "body")
        message = f"{field}: {first['msg']}" if field else first["msg"]
        return _error("invalid_request", message)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> Response:
        # FastAPI answers 400 to a body it cannot decode at all.
        if error.status_code == 400 and request.url.path.startswith("/api/"):
            return _error("invalid_request", "The request body could not be read.")
        return await http_exception_handler(request, error)


def _unmatched_api(api: APIRouter):
    """Answer /api/ requests that no route takes, instead of the static files.

    The error table has no code for these, so they use `invalid_request` with
    the usual HTTP status.
    """

    async def respond(scope: Scope, receive: Receive, send: Send) -> None:
        path = Request(scope).url.path
        allowed = sorted(
            method
            for route in api.routes
            if route.path_regex.match(path)
            for method in route.methods
        )
        if allowed:
            response = _error(
                "invalid_request",
                "This method is not allowed here.",
                status=405,
                headers={"Allow": ", ".join(allowed)},
            )
        else:
            response = _error(
                "invalid_request", "There is no such API address.", status=404
            )
        await response(scope, receive, send)

    return respond
