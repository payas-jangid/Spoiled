"""REST catch-up and WebSocket endpoints for spoiler-safe watch-club rooms."""

import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from app.container import get_watch_club_service
from app.domain.errors import InvalidProgressError, NotFoundError
from app.domain.models import ProgressCursor, ViewerWatchMessage, WatchMessage, WatchRoom
from app.services.watch_club import WatchClubService

router = APIRouter(tags=["watch_club"])


class CreateRoomRequest(BaseModel):
    """Payload to create or retrieve a watch-club room."""

    room_slug: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)


class WatchRoomDTO(BaseModel):
    """Serialized watch-club room."""

    id: UUID
    title_id: UUID
    slug: str
    name: str
    created_at: datetime


class PostMessageRequest(BaseModel):
    """Payload to post a spoiler-tagged watch-club message."""

    author: str = Field(min_length=1, max_length=128)
    body: str = Field(min_length=1, max_length=2000)
    spoiler_unit_order: int = Field(ge=1)
    spoiler_unit_label: str = Field(min_length=1, max_length=32)


class WatchMessageDTO(BaseModel):
    """Serialized persisted message returned to the poster."""

    id: UUID
    room_id: UUID
    title_id: UUID
    author: str
    body: str
    spoiler_unit_order: int
    spoiler_unit_label: str
    created_at: datetime


class ViewerMessageDTO(BaseModel):
    """Viewer-projected message with future spoiler bodies masked as null."""

    id: UUID
    room_id: UUID
    author: str
    spoiler_unit_order: int
    spoiler_unit_label: str
    locked: bool
    body: str | None
    revealed: bool
    created_at: datetime


class RevealSpoilerRequest(BaseModel):
    """Payload recording an explicit spoiler-reveal action by a viewer."""

    viewer_id: str = Field(min_length=1, max_length=128)
    viewer_unit_order: int = Field(ge=1)
    viewer_unit_label: str = Field(default="Current", min_length=1, max_length=32)


def _room_dto(room: WatchRoom) -> WatchRoomDTO:
    return WatchRoomDTO(
        id=room.id,
        title_id=room.title_id,
        slug=room.slug,
        name=room.name,
        created_at=room.created_at,
    )


def _message_dto(msg: WatchMessage) -> WatchMessageDTO:
    return WatchMessageDTO(
        id=msg.id,
        room_id=msg.room_id,
        title_id=msg.title_id,
        author=msg.author,
        body=msg.body,
        spoiler_unit_order=msg.spoiler_unit_order,
        spoiler_unit_label=msg.spoiler_unit_label,
        created_at=msg.created_at,
    )


def _viewer_dto(msg: ViewerWatchMessage) -> ViewerMessageDTO:
    return ViewerMessageDTO(
        id=msg.id,
        room_id=msg.room_id,
        author=msg.author,
        spoiler_unit_order=msg.spoiler_unit_order,
        spoiler_unit_label=msg.spoiler_unit_label,
        locked=msg.locked,
        body=msg.body,
        revealed=msg.revealed,
        created_at=msg.created_at,
    )


@router.post("/titles/{slug}/rooms", response_model=WatchRoomDTO)
async def create_or_get_room(
    slug: str,
    body: CreateRoomRequest,
    service: WatchClubService = Depends(get_watch_club_service),
) -> WatchRoomDTO:
    """Create or return a watch-club room scoped to a title."""
    try:
        room = await service.create_room(slug, body.room_slug, body.name)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _room_dto(room)


@router.get("/titles/{slug}/rooms", response_model=list[WatchRoomDTO])
async def list_title_rooms(
    slug: str,
    service: WatchClubService = Depends(get_watch_club_service),
) -> list[WatchRoomDTO]:
    """List watch-club rooms for a title."""
    try:
        rooms = await service.list_rooms(slug)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [_room_dto(r) for r in rooms]


@router.get("/rooms/{room_id}/messages", response_model=list[ViewerMessageDTO])
async def get_room_history(
    room_id: UUID,
    unit_order: int = Query(..., ge=1),
    unit_label: str = Query(default="Current", min_length=1, max_length=32),
    viewer_id: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    service: WatchClubService = Depends(get_watch_club_service),
) -> list[ViewerMessageDTO]:
    """Fetch recent room messages masked beyond the viewer's progress cursor."""
    cursor = ProgressCursor(unit_order=unit_order, label=unit_label)
    try:
        messages = await service.get_history(
            room_id,
            cursor,
            viewer_id=viewer_id,
            limit=limit,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [_viewer_dto(m) for m in messages]


@router.post(
    "/rooms/{room_id}/messages",
    response_model=WatchMessageDTO,
    status_code=status.HTTP_201_CREATED,
)
async def post_room_message(
    room_id: UUID,
    body: PostMessageRequest,
    service: WatchClubService = Depends(get_watch_club_service),
) -> WatchMessageDTO:
    """Post a new spoiler-tagged message to a watch-club room and fan out over EventBus."""
    try:
        cursor = ProgressCursor(
            unit_order=body.spoiler_unit_order,
            label=body.spoiler_unit_label,
        )
        saved = await service.post_message(room_id, body.author, body.body, cursor)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidProgressError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _message_dto(saved)


@router.post(
    "/rooms/{room_id}/messages/{message_id}/reveal",
    response_model=ViewerMessageDTO,
)
async def reveal_room_spoiler(
    room_id: UUID,
    message_id: UUID,
    body: RevealSpoilerRequest,
    service: WatchClubService = Depends(get_watch_club_service),
) -> ViewerMessageDTO:
    """Audit and unlock a specific locked spoiler message for viewer_id."""
    cursor = ProgressCursor(
        unit_order=body.viewer_unit_order,
        label=body.viewer_unit_label,
    )
    try:
        revealed = await service.reveal_spoiler(room_id, message_id, body.viewer_id, cursor)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _viewer_dto(revealed)


@router.websocket("/ws/rooms/{room_id}")
async def watch_room_websocket(
    websocket: WebSocket,
    room_id: UUID,
    unit_order: int = Query(..., ge=1),
    unit_label: str = Query(default="Current", min_length=1, max_length=32),
    viewer_id: str | None = Query(default=None, max_length=128),
    service: WatchClubService = Depends(get_watch_club_service),
) -> None:
    """Live spoiler-gated WebSocket room streaming masked messages via EventBus."""
    await websocket.accept()
    try:
        await service.get_room(room_id)
    except NotFoundError:
        await websocket.close(code=4004, reason="Watch room not found")
        return

    active_cursor = ProgressCursor(unit_order=unit_order, label=unit_label)

    async def _send_history() -> None:
        history = await service.get_history(room_id, active_cursor, viewer_id=viewer_id)
        await websocket.send_json(
            {
                "type": "history",
                "cursor_unit_order": active_cursor.unit_order,
                "cursor_label": active_cursor.label,
                "messages": [_viewer_dto(m).model_dump(mode="json") for m in history],
            }
        )

    await _send_history()

    async def _forward_pubsub() -> None:
        async for projected in service.stream_room_events(
            room_id,
            lambda: active_cursor,
            viewer_id=viewer_id,
        ):
            await websocket.send_json(
                {
                    "type": "message",
                    "message": _viewer_dto(projected).model_dump(mode="json"),
                }
            )

    async def _receive_commands() -> None:
        nonlocal active_cursor
        while True:
            payload = await websocket.receive_json()
            msg_type = payload.get("type")
            if msg_type == "post_message":
                spoiler_cursor = ProgressCursor(
                    unit_order=int(payload["spoiler_unit_order"]),
                    label=str(payload["spoiler_unit_label"]),
                )
                await service.post_message(
                    room_id=room_id,
                    author=str(payload["author"]),
                    body=str(payload["body"]),
                    spoiler_cursor=spoiler_cursor,
                )
            elif msg_type == "update_progress":
                active_cursor = ProgressCursor(
                    unit_order=int(payload["unit_order"]),
                    label=str(payload.get("unit_label") or f"Unit {payload['unit_order']}"),
                )
                await _send_history()
            elif msg_type == "reveal_spoiler" and viewer_id:
                target_id = UUID(str(payload["message_id"]))
                revealed = await service.reveal_spoiler(
                    room_id, target_id, viewer_id, active_cursor
                )
                await websocket.send_json(
                    {
                        "type": "revealed",
                        "message": _viewer_dto(revealed).model_dump(mode="json"),
                    }
                )

    pub_task = asyncio.create_task(_forward_pubsub())
    recv_task = asyncio.create_task(_receive_commands())
    try:
        done, pending = await asyncio.wait(
            {pub_task, recv_task},
            return_when=asyncio.FIRST_COMPLETED,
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
        for task in (pub_task, recv_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(pub_task, recv_task, return_exceptions=True)
