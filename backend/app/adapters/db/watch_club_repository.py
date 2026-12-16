"""PostgreSQL repository implementation for watch-club rooms, messages, and reveals."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.db.models import SpoilerRevealAuditORM, WatchMessageORM, WatchRoomORM
from app.domain.models import SpoilerRevealLog, WatchMessage, WatchRoom


def _to_room(row: WatchRoomORM) -> WatchRoom:
    return WatchRoom(
        id=row.id,
        title_id=row.title_id,
        slug=row.slug,
        name=row.name,
        created_at=row.created_at,
    )


def _to_message(row: WatchMessageORM) -> WatchMessage:
    return WatchMessage(
        id=row.id,
        room_id=row.room_id,
        title_id=row.title_id,
        author=row.author,
        body=row.body,
        spoiler_unit_order=row.spoiler_unit_order,
        spoiler_unit_label=row.spoiler_unit_label,
        created_at=row.created_at,
    )


def _to_reveal(row: SpoilerRevealAuditORM) -> SpoilerRevealLog:
    return SpoilerRevealLog(
        id=row.id,
        room_id=row.room_id,
        message_id=row.message_id,
        viewer_id=row.viewer_id,
        viewer_unit_order=row.viewer_unit_order,
        message_unit_order=row.message_unit_order,
        revealed_at=row.revealed_at,
    )


class PostgresWatchClubRepository:
    """PostgreSQL adapter implementing WatchClubRepository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create_or_get_room(self, room: WatchRoom) -> WatchRoom:
        stmt = (
            pg_insert(WatchRoomORM)
            .values(
                id=room.id,
                title_id=room.title_id,
                slug=room.slug,
                name=room.name,
                created_at=room.created_at,
            )
            .on_conflict_do_update(
                constraint="uq_watch_rooms_title_slug",
                set_={"name": WatchRoomORM.name},
            )
            .returning(WatchRoomORM)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_room(row)

    async def get_room(self, room_id: UUID) -> WatchRoom | None:
        async with self._session_factory() as session:
            row = await session.get(WatchRoomORM, room_id)
            return _to_room(row) if row is not None else None

    async def list_rooms(self, title_id: UUID) -> list[WatchRoom]:
        stmt = (
            select(WatchRoomORM)
            .where(WatchRoomORM.title_id == title_id)
            .order_by(WatchRoomORM.created_at.asc())
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_room(row) for row in rows]

    async def save_message(self, message: WatchMessage) -> WatchMessage:
        row = WatchMessageORM(
            id=message.id,
            room_id=message.room_id,
            title_id=message.title_id,
            author=message.author,
            body=message.body,
            spoiler_unit_order=message.spoiler_unit_order,
            spoiler_unit_label=message.spoiler_unit_label,
            created_at=message.created_at,
        )
        async with self._session_factory() as session:
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _to_message(row)

    async def get_message(self, room_id: UUID, message_id: UUID) -> WatchMessage | None:
        stmt = select(WatchMessageORM).where(
            WatchMessageORM.room_id == room_id,
            WatchMessageORM.id == message_id,
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
            return _to_message(row) if row is not None else None

    async def list_messages(self, room_id: UUID, limit: int = 50) -> list[WatchMessage]:
        stmt = (
            select(WatchMessageORM)
            .where(WatchMessageORM.room_id == room_id)
            .order_by(WatchMessageORM.created_at.desc())
            .limit(limit)
        )
        async with self._session_factory() as session:
            rows = list((await session.execute(stmt)).scalars().all())
        rows.reverse()
        return [_to_message(row) for row in rows]

    async def record_reveal(self, reveal: SpoilerRevealLog) -> SpoilerRevealLog:
        stmt = (
            pg_insert(SpoilerRevealAuditORM)
            .values(
                id=reveal.id,
                room_id=reveal.room_id,
                message_id=reveal.message_id,
                viewer_id=reveal.viewer_id,
                viewer_unit_order=reveal.viewer_unit_order,
                message_unit_order=reveal.message_unit_order,
                revealed_at=reveal.revealed_at,
            )
            .on_conflict_do_update(
                constraint="uq_spoiler_reveal_viewer_msg",
                set_={
                    "viewer_unit_order": reveal.viewer_unit_order,
                    "revealed_at": reveal.revealed_at,
                },
            )
            .returning(SpoilerRevealAuditORM)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one()
            await session.commit()
            return _to_reveal(row)

    async def list_revealed_message_ids(self, room_id: UUID, viewer_id: str) -> set[UUID]:
        stmt = select(SpoilerRevealAuditORM.message_id).where(
            SpoilerRevealAuditORM.room_id == room_id,
            SpoilerRevealAuditORM.viewer_id == viewer_id,
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            return set(rows)
