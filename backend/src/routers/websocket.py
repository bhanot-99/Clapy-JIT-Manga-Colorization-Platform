"""src/routers/websocket.py

Purpose: WebSocket push endpoint for the reader (PRD F-4.3). A client opens
         `/ws/reader/{user_id}` once per session; the server pushes
         `page_colorized` events (`src/schemas/websocket.py`, P6.5) through
         `ConnectionManager` (P6.3) as pages finish colorizing.

         Auth follows Architecture.md §10 ("WebSocket connections
         authenticate via short-lived token in query string"): a JWT is
         passed as `?token=...` and must decode to a `sub` claim matching
         the `user_id` path parameter — reusing `decode_access_token`
         (P1.5) rather than inventing a second auth mechanism.
PRD: F-4.3
Phase: P6.4
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from src.config.security import decode_access_token
from src.websocket.connection_manager import connection_manager

logger = structlog.get_logger()

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/reader/{user_id}")
async def reader_socket(websocket: WebSocket, user_id: str) -> None:
    """Reader WebSocket endpoint — pushes `page_colorized` events to one user.

    Query params:
        token: Short-lived JWT whose `sub` claim must equal *user_id*.

    Behavior:
        Accepts the connection only after token validation, registers it
        with the shared `connection_manager`, then blocks receiving client
        frames (no client->server message contract exists yet — this loop
        exists only to detect disconnects) until the client disconnects or
        sends a close frame.

        Auth rejection surfaces as a plain HTTP 403 at the handshake, not
        a WS close frame with a custom code — live-verified against a real
        `websockets` client (Session 21): calling `websocket.close(...)`
        before `websocket.accept()` makes uvicorn/Starlette reject the
        upgrade outright (403), discarding any close code passed. This is
        arguably the better behavior anyway (never allocates a live WS
        connection for unauthenticated traffic), so the code was fixed to
        match reality instead of the other way around — an earlier
        revision claimed a "4401" close code here that no real client
        could ever observe.
    """
    token = websocket.query_params.get("token")
    if not token or not _token_matches_user(token, user_id):
        await websocket.close(code=1008, reason="Invalid or missing token.")
        return

    await connection_manager.connect(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await connection_manager.disconnect(user_id, websocket)


def _token_matches_user(token: str, user_id: str) -> bool:
    """Decode *token* and confirm its `sub` claim equals *user_id*.

    Args:
        token:   Compact JWT string from the `?token=` query param.
        user_id: The path parameter this connection claims to belong to.

    Returns:
        True if the token is valid and its subject matches *user_id*.
        False on any decode failure or subject mismatch — this function
        never raises, since the caller always treats False as "reject
        the handshake", not as an error to propagate.
    """
    try:
        payload = decode_access_token(token)
    except (
        Exception
    ) as exc:  # noqa: BLE001 -- any decode failure means "reject", not "crash the handshake"
        logger.warning("ws_token_rejected", user_id=user_id, error=str(exc))
        return False
    return payload.get("sub") == user_id
