from __future__ import annotations

import asyncio
import contextlib
import re
import secrets
import uuid
from collections.abc import Callable

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import _allowed_origin
from app.db.session import get_db
from app.modules.auth.jwt import verify_jwt_token
from app.modules.auth.service import get_active_membership
from app.modules.realtime.publisher import hotel_channel, stay_channel
from app.modules.stays.dependencies import GUEST_SESSION_COOKIE_NAME, get_current_guest, get_guest_session_token
from app.modules.stays.schemas import GuestMeOut
from app.modules.stays.service import hash_guest_token, resolve_active_guest_session_by_hash

router = APIRouter(tags=["realtime"])
GUEST_WS_PROTOCOL = "stayos-guest-v1"


def _guest_ticket_key(ticket: str) -> str:
    return f"stayos:guest_ws:{hash_guest_token(ticket)}"


def build_async_redis_client(redis_url: str) -> aioredis.Redis:
    return aioredis.from_url(
        redis_url,
        socket_connect_timeout=5,
        socket_timeout=5,
        decode_responses=True,
    )


def _extract_bearer_or_query_token(websocket: WebSocket) -> str | None:
    query_token = websocket.query_params.get("token", "").strip()
    if query_token:
        return query_token
    auth_header = websocket.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


@contextlib.contextmanager
def _short_lived_db(websocket: WebSocket):
    provider = websocket.app.dependency_overrides.get(get_db, get_db)
    gen = provider()
    db = next(gen)
    try:
        yield db
    finally:
        with contextlib.suppress(Exception):
            gen.close()


async def _stream_channel(
    websocket: WebSocket, channel: str, authorize: Callable[[], GuestMeOut] | None = None,
) -> None:
    settings = get_settings()
    if not settings.normalized_redis_url:
        await websocket.close(code=1011)
        return

    redis_client = build_async_redis_client(settings.normalized_redis_url)
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)

    async def forward_redis() -> None:
        while True:
            msg = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=1.0
            )
            if msg and msg.get("type") == "message":
                data = msg.get("data")
                if isinstance(data, str):
                    if authorize is not None:
                        try:
                            await run_in_threadpool(authorize)
                        except AppError:
                            await websocket.close(code=4401)
                            return
                    await websocket.send_text(data)
            await asyncio.sleep(0.05)

    async def read_client() -> None:
        while True:
            text = await websocket.receive_text()
            if text == "ping":
                await websocket.send_text("pong")

    forward_task = asyncio.create_task(forward_redis())
    client_task = asyncio.create_task(read_client())
    try:
        done, pending = await asyncio.wait(
            {forward_task, client_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, WebSocketDisconnect):
                raise exc
    except WebSocketDisconnect:
        pass
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
            await redis_client.aclose()


@router.websocket("/ws/hotels/{hotel_id}")
async def ws_hotel_events(websocket: WebSocket, hotel_id: uuid.UUID) -> None:
    token = _extract_bearer_or_query_token(websocket)
    if not token:
        await websocket.close(code=4401)
        return

    try:
        user = verify_jwt_token(token)
    except AppError:
        await websocket.close(code=4401)
        return

    with _short_lived_db(websocket) as db:
        membership = get_active_membership(
            db, hotel_id=hotel_id, auth_user_id=user.user_id
        )
    if membership is None:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    await _stream_channel(websocket, hotel_channel(hotel_id))


@router.post("/guest/realtime-ticket")
async def create_guest_realtime_ticket(
    _guest: GuestMeOut = Depends(get_current_guest),
    raw_token: str = Depends(get_guest_session_token),
) -> dict[str, str]:
    redis_url = get_settings().normalized_redis_url
    if not redis_url:
        raise AppError(503, "realtime_unavailable", "Live updates are temporarily unavailable")
    ticket = secrets.token_urlsafe(24)
    try:
        async with build_async_redis_client(redis_url) as client:
            await client.set(_guest_ticket_key(ticket), hash_guest_token(raw_token.strip()), ex=30)
    except RedisError as exc:
        raise AppError(503, "realtime_unavailable", "Live updates are temporarily unavailable") from exc
    return {"ticket": ticket}


@router.websocket("/ws/guest")
async def ws_guest_events(websocket: WebSocket) -> None:
    protocols = websocket.scope.get("subprotocols", [])
    selected_protocol = None
    if protocols and protocols[0] == GUEST_WS_PROTOCOL:
        settings = get_settings()
        if (
            len(protocols) != 2
            or not re.fullmatch(r"[A-Za-z0-9_-]{32}", protocols[1])
            or not _allowed_origin(websocket.headers.get("origin", ""), settings)
            or not settings.normalized_redis_url
        ):
            await websocket.close(code=4401)
            return
        try:
            async with build_async_redis_client(settings.normalized_redis_url) as client:
                session_hash = await client.getdel(_guest_ticket_key(protocols[1]))
        except RedisError:
            await websocket.close(code=1011)
            return
        selected_protocol = GUEST_WS_PROTOCOL
    else:
        # Preserve existing guests and API clients during the frontend rollout.
        raw_token = _extract_bearer_or_query_token(websocket) or websocket.cookies.get(
            GUEST_SESSION_COOKIE_NAME, ""
        ).strip()
        session_hash = hash_guest_token(raw_token) if raw_token else None

    if not session_hash:
        await websocket.close(code=4401)
        return

    def authorize() -> GuestMeOut:
        with _short_lived_db(websocket) as db:
            return resolve_active_guest_session_by_hash(db, session_hash)

    try:
        guest = await run_in_threadpool(authorize)
    except AppError:
        await websocket.close(code=4401)
        return

    await websocket.accept(subprotocol=selected_protocol)
    await _stream_channel(websocket, stay_channel(guest.stay_id), authorize)
