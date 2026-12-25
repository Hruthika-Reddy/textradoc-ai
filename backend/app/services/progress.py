"""Ingestion progress events, fanned out over Redis pub/sub to SSE clients."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

from redis.asyncio import Redis

from app.db.models import DocumentStatus

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    """One status change of one document."""

    workspace_id: uuid.UUID
    document_id: uuid.UUID
    status: DocumentStatus
    progress: int
    error: str | None = None

    def to_json(self) -> str:
        """Serialise for the wire."""
        return json.dumps(
            {
                "workspace_id": str(self.workspace_id),
                "document_id": str(self.document_id),
                "status": self.status.value,
                "progress": self.progress,
                "error": self.error,
            }
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> ProgressEvent:
        """Parse an event produced by :meth:`to_json`."""
        data = json.loads(raw)
        return cls(
            workspace_id=uuid.UUID(data["workspace_id"]),
            document_id=uuid.UUID(data["document_id"]),
            status=DocumentStatus(data["status"]),
            progress=int(data["progress"]),
            error=data.get("error"),
        )


class Subscription(Protocol):
    """A live feed of events for one workspace. ``start`` before reading."""

    async def start(self) -> None:
        """Begin receiving (events published before this are not delivered)."""

    def events(self) -> AsyncIterator[ProgressEvent]:
        """Iterate events until the subscription is closed."""

    async def close(self) -> None:
        """Stop receiving and release the connection."""


class ProgressBroker(Protocol):
    """Publishes and subscribes to document progress."""

    async def publish(self, event: ProgressEvent) -> None:
        """Broadcast an event. Never raises: progress is best-effort."""

    def subscribe(self, workspace_id: uuid.UUID) -> Subscription:
        """Create a (not yet started) subscription for a workspace."""


def channel_name(workspace_id: uuid.UUID) -> str:
    """Redis channel carrying a workspace's document events."""
    return f"documind:workspace:{workspace_id}:documents"


class RedisSubscription:
    """Redis pub/sub subscription (holds its own connection)."""

    def __init__(self, redis: Redis, channel: str) -> None:
        self._pubsub: Any = redis.pubsub()
        self._channel = channel

    async def start(self) -> None:
        """Subscribe to the channel."""
        await self._pubsub.subscribe(self._channel)

    async def events(self) -> AsyncIterator[ProgressEvent]:
        """Yield events as they arrive."""
        async for message in self._pubsub.listen():
            if message.get("type") != "message":
                continue
            try:
                yield ProgressEvent.from_json(message["data"])
            except (ValueError, KeyError):
                logger.warning("dropping malformed progress event")

    async def close(self) -> None:
        """Unsubscribe and close the connection."""
        await self._pubsub.unsubscribe(self._channel)
        await self._pubsub.aclose()


class RedisProgressBroker:
    """Progress over Redis pub/sub: works across API and worker processes."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def publish(self, event: ProgressEvent) -> None:
        """Publish; failures are logged, not raised."""
        try:
            await self._redis.publish(channel_name(event.workspace_id), event.to_json())
        except Exception:
            logger.warning("failed to publish progress event", exc_info=True)

    def subscribe(self, workspace_id: uuid.UUID) -> Subscription:
        """Subscription to a workspace channel."""
        return RedisSubscription(self._redis, channel_name(workspace_id))
