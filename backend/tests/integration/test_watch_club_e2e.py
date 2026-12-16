"""Integration tests for Watch-Club PostgreSQL persistence and Redis Pub/Sub fan-out."""

import asyncio
from uuid import uuid4

import redis.asyncio as redis
from sqlalchemy import delete

from app.adapters.cache.event_bus import RedisPubSubEventBus
from app.adapters.db.models import MediaTitleORM
from app.adapters.db.repositories import PostgresTitleRepository
from app.adapters.db.session import build_engine, build_session_factory
from app.adapters.db.watch_club_repository import PostgresWatchClubRepository
from app.config import get_settings
from app.domain.models import MediaTitle, MediaType, ProgressCursor
from app.services.watch_club import WatchClubService


async def test_watch_club_postgres_and_redis_pubsub_spoiler_masking() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    redis_client = redis.from_url(settings.redis_url)

    slug = f"wc-e2e-{uuid4().hex[:8]}"
    title_id = None

    try:
        title_repo = PostgresTitleRepository(session_factory)
        title = await title_repo.upsert_title(
            MediaTitle(slug=slug, name="Watch Club Mystery", media_type=MediaType.TV_SHOW)
        )
        title_id = title.id

        service = WatchClubService(
            title_repo=title_repo,
            room_repo=PostgresWatchClubRepository(session_factory),
            event_bus=RedisPubSubEventBus(client=redis_client),
        )
        room = await service.create_room(slug, "main-chat", "Main Watch Party")

        s1e3 = ProgressCursor.from_episode(1, 3)
        s2e1 = ProgressCursor.from_episode(2, 1)

        early_received = []
        late_received = []

        async def _consume(cursor: ProgressCursor, bucket: list) -> None:
            async for msg in service.stream_room_events(room.id, lambda: cursor):
                bucket.append(msg)
                if len(bucket) >= 1:
                    break

        t_early = asyncio.create_task(_consume(s1e3, early_received))
        t_late = asyncio.create_task(_consume(s2e1, late_received))
        await asyncio.sleep(0.15)

        saved = await service.post_message(
            room.id,
            author="Maya",
            body="Watchmaker Julian is Mateo!",
            spoiler_cursor=s2e1,
        )
        await asyncio.wait_for(asyncio.gather(t_early, t_late), timeout=5.0)

        assert early_received[0].locked is True
        assert early_received[0].body is None
        assert late_received[0].locked is False
        assert late_received[0].body == "Watchmaker Julian is Mateo!"

        # Check Postgres history + explicit reveal persistence.
        early_hist = await service.get_history(room.id, s1e3, viewer_id="viewer-1")
        assert len(early_hist) == 1
        assert early_hist[0].locked is True
        assert early_hist[0].body is None

        await service.reveal_spoiler(room.id, saved.id, "viewer-1", s1e3)
        unlocked_hist = await service.get_history(room.id, s1e3, viewer_id="viewer-1")
        assert unlocked_hist[0].revealed is True
        assert unlocked_hist[0].body == "Watchmaker Julian is Mateo!"

        other_hist = await service.get_history(room.id, s1e3, viewer_id="viewer-2")
        assert other_hist[0].locked is True
        assert other_hist[0].body is None
    finally:
        await redis_client.aclose()
        if title_id is not None:
            async with session_factory() as session:
                await session.execute(delete(MediaTitleORM).where(MediaTitleORM.id == title_id))
                await session.commit()
        await engine.dispose()
