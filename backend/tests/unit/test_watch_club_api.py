"""Unit tests for Watch-Club REST catch-up, reveal audit, and WebSocket masking."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.adapters.cache.event_bus import InMemoryEventBus
from app.container import get_watch_club_service
from app.domain.models import MediaTitle, MediaType
from app.main import create_app
from app.services.watch_club import WatchClubService
from tests.unit.test_ingestion_service import InMemoryTitleRepo
from tests.unit.test_watch_club_service import InMemoryWatchClubRepo


@pytest.fixture
def watch_app() -> Iterator[tuple[FastAPI, WatchClubService]]:
    app = create_app()
    title_repo = InMemoryTitleRepo()
    title = MediaTitle(slug="clockwork", name="Clockwork", media_type=MediaType.TV_SHOW)
    title_repo.titles_by_slug[title.slug] = title
    service = WatchClubService(
        title_repo=title_repo,
        room_repo=InMemoryWatchClubRepo(),
        event_bus=InMemoryEventBus(),
    )
    app.dependency_overrides[get_watch_club_service] = lambda: service
    yield app, service
    app.dependency_overrides.clear()


async def test_watch_club_rest_history_and_reveal_endpoint(
    watch_app: tuple[FastAPI, WatchClubService],
) -> None:
    app, _ = watch_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        room_resp = await client.post(
            "/api/v1/titles/clockwork/rooms",
            json={"room_slug": "general", "name": "General Watch"},
        )
        assert room_resp.status_code == 200
        room_id = room_resp.json()["id"]

        msg1 = await client.post(
            f"/api/v1/rooms/{room_id}/messages",
            json={
                "author": "Alice",
                "body": "The barometer stopped at 04:17!",
                "spoiler_unit_order": 10001,
                "spoiler_unit_label": "S01E01",
            },
        )
        assert msg1.status_code == 201

        msg2 = await client.post(
            f"/api/v1/rooms/{room_id}/messages",
            json={
                "author": "Bob",
                "body": "Julian is Mateo!",
                "spoiler_unit_order": 20001,
                "spoiler_unit_label": "S02E01",
            },
        )
        assert msg2.status_code == 201
        msg2_id = msg2.json()["id"]

        early_hist = await client.get(
            f"/api/v1/rooms/{room_id}/messages?unit_order=10003&viewer_id=alice"
        )
        assert early_hist.status_code == 200
        items = early_hist.json()
        assert items[0]["locked"] is False
        assert items[0]["body"] == "The barometer stopped at 04:17!"
        assert items[1]["locked"] is True
        assert items[1]["body"] is None

        reveal_resp = await client.post(
            f"/api/v1/rooms/{room_id}/messages/{msg2_id}/reveal",
            json={
                "viewer_id": "alice",
                "viewer_unit_order": 10003,
                "viewer_unit_label": "S01E03",
            },
        )
        assert reveal_resp.status_code == 200
        assert reveal_resp.json()["revealed"] is True
        assert reveal_resp.json()["body"] == "Julian is Mateo!"


def test_websocket_live_spoiler_masking_and_progress_upgrade(
    watch_app: tuple[FastAPI, WatchClubService],
) -> None:
    app, _ = watch_app
    with TestClient(app) as client:
        room_resp = client.post(
            "/api/v1/titles/clockwork/rooms",
            json={"room_slug": "live-club", "name": "Live Club"},
        )
        room_id = room_resp.json()["id"]

        with (
            client.websocket_connect(
                f"/api/v1/ws/rooms/{room_id}?unit_order=10003&unit_label=S01E03&viewer_id=alice"
            ) as ws_alice,
            client.websocket_connect(
                f"/api/v1/ws/rooms/{room_id}?unit_order=20001&unit_label=S02E01&viewer_id=bob"
            ) as ws_bob,
        ):
            init_alice = ws_alice.receive_json()
            init_bob = ws_bob.receive_json()
            assert init_alice["type"] == "history"
            assert init_bob["type"] == "history"

            # Bob posts an S02E01 spoiler while connected.
            ws_bob.send_json(
                {
                    "type": "post_message",
                    "author": "Bob",
                    "body": "Aris sabotaged the containment core!",
                    "spoiler_unit_order": 20001,
                    "spoiler_unit_label": "S02E01",
                }
            )

            ev_alice = ws_alice.receive_json()
            ev_bob = ws_bob.receive_json()
            assert ev_alice["type"] == "message"
            assert ev_alice["message"]["locked"] is True
            assert ev_alice["message"]["body"] is None

            assert ev_bob["type"] == "message"
            assert ev_bob["message"]["locked"] is False
            assert ev_bob["message"]["body"] == "Aris sabotaged the containment core!"

            # Alice finishes S02E01 and updates her live progress -> unlocked history arrives.
            ws_alice.send_json(
                {
                    "type": "update_progress",
                    "unit_order": 20001,
                    "unit_label": "S02E01",
                }
            )
            refreshed = ws_alice.receive_json()
            assert refreshed["type"] == "history"
            assert refreshed["messages"][0]["locked"] is False
            assert refreshed["messages"][0]["body"] == "Aris sabotaged the containment core!"
