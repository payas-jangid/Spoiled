"""Unit tests for WatchClubService masking, audit reveals, and InMemoryEventBus."""

import asyncio
from uuid import UUID

import pytest

from app.adapters.cache.event_bus import InMemoryEventBus
from app.domain.errors import InvalidProgressError, NotFoundError
from app.domain.models import (
    MediaTitle,
    MediaType,
    ProgressCursor,
    SpoilerRevealLog,
    WatchMessage,
    WatchRoom,
)
from app.services.watch_club import WatchClubService
from tests.unit.test_ingestion_service import InMemoryTitleRepo


class InMemoryWatchClubRepo:
    def __init__(self) -> None:
        self.rooms: dict[UUID, WatchRoom] = {}
        self.messages: list[WatchMessage] = []
        self.reveals: list[SpoilerRevealLog] = []

    async def create_or_get_room(self, room: WatchRoom) -> WatchRoom:
        for existing in self.rooms.values():
            if existing.title_id == room.title_id and existing.slug == room.slug:
                return existing
        self.rooms[room.id] = room
        return room

    async def get_room(self, room_id: UUID) -> WatchRoom | None:
        return self.rooms.get(room_id)

    async def list_rooms(self, title_id: UUID) -> list[WatchRoom]:
        return [r for r in self.rooms.values() if r.title_id == title_id]

    async def save_message(self, message: WatchMessage) -> WatchMessage:
        self.messages.append(message)
        return message

    async def get_message(self, room_id: UUID, message_id: UUID) -> WatchMessage | None:
        return next(
            (m for m in self.messages if m.room_id == room_id and m.id == message_id),
            None,
        )

    async def list_messages(self, room_id: UUID, limit: int = 50) -> list[WatchMessage]:
        room_msgs = [m for m in self.messages if m.room_id == room_id]
        return room_msgs[-limit:]

    async def record_reveal(self, reveal: SpoilerRevealLog) -> SpoilerRevealLog:
        self.reveals.append(reveal)
        return reveal

    async def list_revealed_message_ids(self, room_id: UUID, viewer_id: str) -> set[UUID]:
        return {
            r.message_id
            for r in self.reveals
            if r.room_id == room_id and r.viewer_id == viewer_id
        }


async def _build_watch_service() -> tuple[WatchClubService, InMemoryWatchClubRepo, WatchRoom]:
    title_repo = InMemoryTitleRepo()
    await title_repo.upsert_title(
        MediaTitle(slug="clockwork", name="Clockwork", media_type=MediaType.TV_SHOW)
    )
    room_repo = InMemoryWatchClubRepo()
    service = WatchClubService(
        title_repo=title_repo,
        room_repo=room_repo,
        event_bus=InMemoryEventBus(),
    )
    room = await service.create_room("clockwork", "friday-watch", "Friday Watch Party")
    return service, room_repo, room


async def test_history_masks_future_spoilers_and_audit_reveal_unlocks_per_viewer() -> None:
    service, room_repo, room = await _build_watch_service()
    ep1 = ProgressCursor.from_episode(1, 1)
    ep3 = ProgressCursor.from_episode(1, 3)
    s2 = ProgressCursor.from_episode(2, 1)

    await service.post_message(room.id, "Alice", "Great opening clock scene!", ep1)
    twist_msg = await service.post_message(room.id, "Bob", "Julian is Mateo!", s2)

    alice_history = await service.get_history(room.id, ep3, viewer_id="alice")
    assert len(alice_history) == 2
    assert alice_history[0].locked is False
    assert alice_history[0].body == "Great opening clock scene!"
    assert alice_history[1].locked is True
    assert alice_history[1].body is None  # Redacted on server!

    # Alice explicitly toggles "Reveal Spoiler" -> logged & unlocked ONLY for Alice.
    revealed = await service.reveal_spoiler(room.id, twist_msg.id, "alice", ep3)
    assert revealed.locked is False
    assert revealed.revealed is True
    assert revealed.body == "Julian is Mateo!"
    assert len(room_repo.reveals) == 1

    # Bob's friend Charlie (still at S01E03) must still see the spoiler masked.
    charlie_history = await service.get_history(room.id, ep3, viewer_id="charlie")
    assert charlie_history[1].locked is True
    assert charlie_history[1].body is None


async def test_live_stream_projects_events_by_each_subscribers_progress() -> None:
    service, _, room = await _build_watch_service()
    alice_cursor = ProgressCursor.from_episode(1, 3)
    bob_cursor = ProgressCursor.from_episode(2, 1)

    alice_received = []
    bob_received = []

    async def _collect(cursor_fn, bucket: list) -> None:
        async for msg in service.stream_room_events(room.id, cursor_fn):
            bucket.append(msg)
            if len(bucket) >= 1:
                break

    t_alice = asyncio.create_task(_collect(lambda: alice_cursor, alice_received))
    t_bob = asyncio.create_task(_collect(lambda: bob_cursor, bob_received))
    await asyncio.sleep(0.02)

    await service.post_message(
        room.id,
        "Carol",
        "Aris sabotaged the containment core!",
        bob_cursor,
    )
    await asyncio.gather(t_alice, t_bob)

    assert alice_received[0].locked is True
    assert alice_received[0].body is None
    assert bob_received[0].locked is False
    assert bob_received[0].body == "Aris sabotaged the containment core!"


async def test_watch_club_validation_and_missing_entities() -> None:
    service, _, _ = await _build_watch_service()
    with pytest.raises(NotFoundError):
        await service.create_room("missing-slug", "r1", "Room 1")

    with pytest.raises(InvalidProgressError):
        WatchMessage(
            room_id=UUID(int=1),
            title_id=UUID(int=2),
            author=" ",
            body="hello",
            spoiler_unit_order=10001,
            spoiler_unit_label="S01E01",
        )
