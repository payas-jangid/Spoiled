"""Application service for spoiler-safe real-time watch-club rooms."""

import json
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from uuid import UUID

from app.domain.errors import NotFoundError
from app.domain.models import (
    ProgressCursor,
    SpoilerRevealLog,
    ViewerWatchMessage,
    WatchMessage,
    WatchRoom,
)
from app.domain.ports import EventBus, MetricsRecorder, TitleRepository, WatchClubRepository
from app.services.metrics import NoOpMetricsRecorder


def room_channel(room_id: UUID) -> str:
    """Return the EventBus Pub/Sub channel name for a watch-club room."""
    return f"spoiled:watch_room:{room_id}"


def serialize_watch_message(message: WatchMessage) -> str:
    """Serialize a WatchMessage for EventBus fan-out."""
    return json.dumps(
        {
            "id": str(message.id),
            "room_id": str(message.room_id),
            "title_id": str(message.title_id),
            "author": message.author,
            "body": message.body,
            "spoiler_unit_order": message.spoiler_unit_order,
            "spoiler_unit_label": message.spoiler_unit_label,
            "created_at": message.created_at.isoformat(),
        },
        separators=(",", ":"),
    )


def deserialize_watch_message(payload: str) -> WatchMessage:
    """Deserialize a WatchMessage published on EventBus."""
    data = json.loads(payload)
    return WatchMessage(
        id=UUID(data["id"]),
        room_id=UUID(data["room_id"]),
        title_id=UUID(data["title_id"]),
        author=data["author"],
        body=data["body"],
        spoiler_unit_order=int(data["spoiler_unit_order"]),
        spoiler_unit_label=data["spoiler_unit_label"],
        created_at=datetime.fromisoformat(data["created_at"]),
    )


class WatchClubService:
    """Coordinates watch-club rooms, masked message history, live Pub/Sub, and spoiler reveals."""

    def __init__(
        self,
        title_repo: TitleRepository,
        room_repo: WatchClubRepository,
        event_bus: EventBus,
        metrics: MetricsRecorder | None = None,
    ) -> None:
        self._title_repo = title_repo
        self._room_repo = room_repo
        self._event_bus = event_bus
        self._metrics = metrics or NoOpMetricsRecorder()

    async def create_room(self, title_slug: str, room_slug: str, name: str) -> WatchRoom:
        """Create or return a watch-club room for a title."""
        title = await self._title_repo.get_title_by_slug(title_slug)
        if title is None:
            raise NotFoundError(f"Title '{title_slug}' not found")
        room = WatchRoom(title_id=title.id, slug=room_slug.strip().lower(), name=name.strip())
        return await self._room_repo.create_or_get_room(room)

    async def list_rooms(self, title_slug: str) -> list[WatchRoom]:
        """List all watch-club rooms for a title."""
        title = await self._title_repo.get_title_by_slug(title_slug)
        if title is None:
            raise NotFoundError(f"Title '{title_slug}' not found")
        return await self._room_repo.list_rooms(title.id)

    async def get_room(self, room_id: UUID) -> WatchRoom:
        """Fetch a watch-club room or raise NotFoundError."""
        room = await self._room_repo.get_room(room_id)
        if room is None:
            raise NotFoundError(f"Watch room '{room_id}' not found")
        return room

    async def post_message(
        self,
        room_id: UUID,
        author: str,
        body: str,
        spoiler_cursor: ProgressCursor,
    ) -> WatchMessage:
        """Persist a room message and broadcast it on EventBus."""
        room = await self.get_room(room_id)
        message = WatchMessage(
            room_id=room.id,
            title_id=room.title_id,
            author=author.strip(),
            body=body.strip(),
            spoiler_unit_order=spoiler_cursor.unit_order,
            spoiler_unit_label=spoiler_cursor.label,
        )
        saved = await self._room_repo.save_message(message)
        await self._event_bus.publish(room_channel(room.id), serialize_watch_message(saved))
        return saved

    async def get_history(
        self,
        room_id: UUID,
        viewer_cursor: ProgressCursor,
        *,
        viewer_id: str | None = None,
        limit: int = 50,
    ) -> list[ViewerWatchMessage]:
        """Return message history with future spoilers redacted unless revealed."""
        await self.get_room(room_id)
        messages = await self._room_repo.list_messages(room_id, limit=limit)
        revealed_ids: set[UUID] = set()
        if viewer_id:
            revealed_ids = await self._room_repo.list_revealed_message_ids(room_id, viewer_id)
        projected: list[ViewerWatchMessage] = []
        for msg in messages:
            view = msg.for_viewer(viewer_cursor, revealed_ids)
            if view.locked:
                self._metrics.record_masked_spoiler()
            projected.append(view)
        return projected

    async def reveal_spoiler(
        self,
        room_id: UUID,
        message_id: UUID,
        viewer_id: str,
        viewer_cursor: ProgressCursor,
    ) -> ViewerWatchMessage:
        """Record an audit entry and return the unmasked message for viewer_id."""
        await self.get_room(room_id)
        msg = await self._room_repo.get_message(room_id, message_id)
        if msg is None:
            raise NotFoundError(f"Message '{message_id}' not found in room '{room_id}'")

        await self._room_repo.record_reveal(
            SpoilerRevealLog(
                room_id=room_id,
                message_id=message_id,
                viewer_id=viewer_id,
                viewer_unit_order=viewer_cursor.unit_order,
                message_unit_order=msg.spoiler_unit_order,
            )
        )
        return msg.for_viewer(viewer_cursor, revealed_ids={msg.id})

    async def stream_room_events(
        self,
        room_id: UUID,
        viewer_cursor_getter: Callable[[], ProgressCursor],
        *,
        viewer_id: str | None = None,
    ) -> AsyncIterator[ViewerWatchMessage]:
        """Stream live room messages projected against the viewer's active cursor."""
        await self.get_room(room_id)
        async for raw_payload in self._event_bus.subscribe(room_channel(room_id)):
            message = deserialize_watch_message(raw_payload)
            revealed_ids: set[UUID] = set()
            if viewer_id and not viewer_cursor_getter().allows(message.spoiler_unit_order):
                revealed_ids = await self._room_repo.list_revealed_message_ids(
                    room_id, viewer_id
                )
            view = message.for_viewer(viewer_cursor_getter(), revealed_ids)
            if view.locked:
                self._metrics.record_masked_spoiler()
            yield view
