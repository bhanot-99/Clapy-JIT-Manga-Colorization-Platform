"""src/websocket/connection_manager.py

Purpose: ConnectionManager — in-process registry of live WebSocket
         connections keyed by user_id (PRD F-4.3). Supports multiple
         simultaneous connections per user (e.g. phone + desktop tabs) and
         broadcasts a JSON-serializable event to every connection for a
         user.

         Lives entirely in the FastAPI process's memory — per CLAUDE.md's
         "stateless API" invariant, this registry is NOT a source of truth
         for anything; a disconnect just means that one device stops
         receiving live pushes; reconnecting rebuilds state from a normal
         REST fetch. Because it's process-local, a Celery worker process
         (a separate process) cannot reach it directly — bridging a
         Celery task's completion to a live push (e.g. via Redis Pub/Sub)
         is not yet wired, the same "built ahead of its caller" situation
         documented for `PriorityRouter`/`LookaheadEngine` before Phase 8
         existed to call them.
PRD: F-4.3
Phase: P6.3
"""

from __future__ import annotations

import asyncio

import structlog
from fastapi import WebSocket

logger = structlog.get_logger()


class ConnectionManager:
    """Registry of live WebSocket connections, keyed by user_id.

    Example::

        manager = ConnectionManager()
        await manager.connect(user_id, websocket)
        await manager.send_to_user(user_id, {"event": "page_colorized", ...})
        await manager.disconnect(user_id, websocket)
    """

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()
        self._log = logger.bind(service="ConnectionManager")

    async def connect(self, user_id: str, websocket: WebSocket) -> None:
        """Accept and register a new WebSocket connection for *user_id*.

        Args:
            user_id:   Authenticated user identifier this socket belongs to.
            websocket: The (not-yet-accepted) FastAPI WebSocket.
        """
        await websocket.accept()
        async with self._lock:
            self._connections.setdefault(user_id, set()).add(websocket)
        self._log.info(
            "ws_connected", user_id=user_id, connection_count=self.connection_count(user_id)
        )

    async def disconnect(self, user_id: str, websocket: WebSocket) -> None:
        """Remove *websocket* from *user_id*'s registered connections.

        Args:
            user_id:   User identifier the socket was registered under.
            websocket: The socket to remove. A no-op if not registered.
        """
        async with self._lock:
            connections = self._connections.get(user_id)
            if connections is not None:
                connections.discard(websocket)
                if not connections:
                    del self._connections[user_id]
        self._log.info(
            "ws_disconnected", user_id=user_id, connection_count=self.connection_count(user_id)
        )

    async def send_to_user(self, user_id: str, message: dict[str, object]) -> int:
        """Broadcast a JSON-serializable message to every live connection for *user_id*.

        Args:
            user_id: Target user identifier.
            message: JSON-serializable payload (e.g. a `PageColorizedEvent`
                     dump via `.model_dump(mode="json")`).

        Returns:
            Number of connections the message was sent to. A send failure
            on one dead connection is logged and that connection is
            dropped, without aborting delivery to the user's other
            connections (fail open — a missed push just means that one
            device falls back to its next REST poll/reconnect).
        """
        async with self._lock:
            targets = list(self._connections.get(user_id, ()))

        sent = 0
        for ws in targets:
            try:
                await ws.send_json(message)
                sent += 1
            except (
                Exception
            ) as exc:  # noqa: BLE001 -- one dead socket must not block delivery to the rest
                self._log.warning("ws_send_failed", user_id=user_id, error=str(exc))
                await self.disconnect(user_id, ws)
        return sent

    def connection_count(self, user_id: str) -> int:
        """Number of live connections currently registered for *user_id*."""
        return len(self._connections.get(user_id, ()))


# Module-level singleton — the FastAPI app and its WebSocket router share
# one registry per process (mirrors `celery_app`/`engine`'s status as the
# only allowed global singletons per Architecture.md §5.1).
connection_manager = ConnectionManager()
