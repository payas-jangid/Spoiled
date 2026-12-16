import { useEffect, useRef, useState } from "react";
import { Eye, Lock, MessageSquarePlus, Radio, Send, ShieldCheck, Users } from "lucide-react";
import {
  buildWatchRoomSocketUrl,
  createWatchRoom,
  fetchWatchRooms,
  revealWatchSpoiler,
} from "../../api/client";
import type {
  MediaTitle,
  MediaUnit,
  ViewerWatchMessage,
  WatchRoom,
  WatchSocketEvent,
} from "../../types/api";

interface WatchClubPanelProps {
  title: MediaTitle | null;
  units: MediaUnit[];
  currentUnit: MediaUnit | null;
}

export function WatchClubPanel({ title, units, currentUnit }: WatchClubPanelProps) {
  const [rooms, setRooms] = useState<WatchRoom[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ViewerWatchMessage[]>([]);
  const [wsStatus, setWsStatus] = useState<"idle" | "connecting" | "connected" | "disconnected">(
    "idle"
  );
  const [viewerName, setViewerName] = useState<string>(() => {
    try {
      if (typeof window !== "undefined" && typeof window.localStorage?.getItem === "function") {
        return window.localStorage.getItem("spoiled_viewer_name") || "Payas";
      }
    } catch {
      // ignore storage errors
    }
    return "Payas";
  });
  const [draftBody, setDraftBody] = useState("");
  const [spoilerUnitOrder, setSpoilerUnitOrder] = useState<number>(1);
  const [newRoomName, setNewRoomName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (currentUnit) {
      setSpoilerUnitOrder(currentUnit.unit_order);
    }
  }, [currentUnit?.unit_order]);

  useEffect(() => {
    try {
      if (typeof window !== "undefined" && typeof window.localStorage?.setItem === "function") {
        window.localStorage.setItem("spoiled_viewer_name", viewerName);
      }
    } catch {
      // ignore storage errors
    }
  }, [viewerName]);

  useEffect(() => {
    let cancelled = false;
    if (!title) {
      setRooms([]);
      setSelectedRoomId(null);
      return;
    }

    setError(null);
    fetchWatchRooms(title.slug)
      .then((list) => {
        if (cancelled) return;
        setRooms(list);
        setSelectedRoomId((prev) =>
          prev && list.some((r) => r.id === prev) ? prev : list[0]?.id ?? null
        );
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      });

    return () => {
      cancelled = true;
    };
  }, [title?.slug]);

  useEffect(() => {
    if (!selectedRoomId || !currentUnit) {
      setMessages([]);
      setWsStatus("idle");
      return;
    }

    setWsStatus("connecting");
    const url = buildWatchRoomSocketUrl(
      selectedRoomId,
      currentUnit.unit_order,
      currentUnit.label,
      viewerName.trim() || "guest"
    );
    const ws = new WebSocket(url);
    socketRef.current = ws;

    ws.onopen = () => {
      setWsStatus("connected");
      setError(null);
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as WatchSocketEvent;
        if (data.type === "history") {
          setMessages(data.messages);
        } else if (data.type === "message") {
          setMessages((prev) =>
            prev.some((m) => m.id === data.message.id) ? prev : [...prev, data.message]
          );
        } else if (data.type === "revealed") {
          setMessages((prev) =>
            prev.map((m) => (m.id === data.message.id ? data.message : m))
          );
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onerror = () => {
      setWsStatus("disconnected");
    };

    ws.onclose = () => {
      if (socketRef.current === ws) {
        setWsStatus("disconnected");
      }
    };

    return () => {
      socketRef.current = null;
      ws.close();
    };
  }, [selectedRoomId, viewerName]);

  useEffect(() => {
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && currentUnit) {
      ws.send(
        JSON.stringify({
          type: "update_progress",
          unit_order: currentUnit.unit_order,
          unit_label: currentUnit.label,
        })
      );
    }
  }, [currentUnit?.unit_order, currentUnit?.label]);

  async function handleCreateRoom(e: React.FormEvent) {
    e.preventDefault();
    if (!title || !newRoomName.trim()) return;
    const roomSlug = newRoomName
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    try {
      const created = await createWatchRoom(title.slug, roomSlug || "club-room", newRoomName.trim());
      setRooms((prev) => (prev.some((r) => r.id === created.id) ? prev : [...prev, created]));
      setSelectedRoomId(created.id);
      setNewRoomName("");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function handleSendMessage(e: React.FormEvent) {
    e.preventDefault();
    const ws = socketRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN || !draftBody.trim() || !currentUnit) return;

    const taggedUnit = units.find((u) => u.unit_order === spoilerUnitOrder) ?? currentUnit;
    ws.send(
      JSON.stringify({
        type: "post_message",
        author: viewerName.trim() || "Guest",
        body: draftBody.trim(),
        spoiler_unit_order: taggedUnit.unit_order,
        spoiler_unit_label: taggedUnit.label,
      })
    );
    setDraftBody("");
  }

  async function handleReveal(messageId: string) {
    if (!selectedRoomId || !currentUnit) return;
    const viewer = viewerName.trim() || "guest";
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "reveal_spoiler", message_id: messageId }));
      return;
    }
    const unlocked = await revealWatchSpoiler(
      selectedRoomId,
      messageId,
      viewer,
      currentUnit.unit_order,
      currentUnit.label
    );
    setMessages((prev) => prev.map((m) => (m.id === unlocked.id ? unlocked : m)));
  }

  const activeRoom = rooms.find((r) => r.id === selectedRoomId) ?? null;

  return (
    <div className="watch-layout">
      <aside className="panel watch-sidebar">
        <div>
          <h3 style={{ margin: "0 0 6px", fontSize: "1rem", fontFamily: "var(--font-display)" }}>
            <Users size={16} style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
            Watch-Club Rooms
          </h3>
          <p className="muted-note">Messages ahead of your cursor blur automatically.</p>
        </div>

        <label className="field-label" htmlFor="watch-viewer-name">
          Your Display Name
          <input
            id="watch-viewer-name"
            name="viewerName"
            className="input-field"
            value={viewerName}
            onChange={(e) => setViewerName(e.target.value)}
            maxLength={40}
          />
        </label>

        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {rooms.map((room) => (
            <button
              key={room.id}
              type="button"
              className={`title-card ${room.id === selectedRoomId ? "title-card-active" : ""}`}
              onClick={() => setSelectedRoomId(room.id)}
            >
              <div style={{ fontWeight: 700, fontSize: "0.9rem" }}>{room.name}</div>
              <div className="muted-note" style={{ fontFamily: "var(--font-mono)" }}>
                #{room.slug}
              </div>
            </button>
          ))}
        </div>

        <form onSubmit={(e) => void handleCreateRoom(e)} style={{ display: "flex", gap: 6 }}>
          <input
            id="watch-new-room"
            name="newRoomName"
            aria-label="New room name"
            className="input-field"
            placeholder="New room name..."
            value={newRoomName}
            onChange={(e) => setNewRoomName(e.target.value)}
          />
          <button type="submit" className="btn" disabled={!title || !newRoomName.trim()}>
            <MessageSquarePlus size={15} />
          </button>
        </form>
      </aside>

      <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="scrubber-header">
          <div>
            <h2 style={{ margin: 0, fontSize: "1.08rem", fontFamily: "var(--font-display)" }}>
              {activeRoom ? activeRoom.name : "Select or create a watch room"}
            </h2>
            <p className="muted-note">
              Viewing at <strong>{currentUnit?.label ?? "—"}</strong> · Redacting spoilers &gt;{" "}
              {currentUnit?.label ?? "—"}
            </p>
          </div>
          <span
            className={`pill ${
              wsStatus === "connected"
                ? "pill-emerald"
                : wsStatus === "disconnected"
                  ? "pill-rose"
                  : "pill-amber"
            }`}
          >
            <Radio size={13} />
            {wsStatus === "connected"
              ? "Live WebSocket"
              : wsStatus === "connecting"
                ? "Connecting..."
                : "Offline"}
          </span>
        </div>

        {error ? <p className="pill pill-rose">{error}</p> : null}

        <div className="watch-messages" data-testid="watch-messages-list">
          {messages.length === 0 ? (
            <p className="muted-note">No messages in this room yet. Start the discussion below!</p>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`msg-card ${msg.locked ? "msg-card-locked" : ""}`}
              >
                <div className="scrubber-header" style={{ marginBottom: 6 }}>
                  <div className="topbar-controls">
                    <strong>{msg.author}</strong>
                    <span className={`pill ${msg.locked ? "pill-rose" : "pill-amber"}`}>
                      {msg.locked ? <Lock size={12} /> : <ShieldCheck size={12} />}
                      Tagged {msg.spoiler_unit_label}
                    </span>
                    {msg.revealed ? (
                      <span className="pill pill-sky">Explicitly Revealed</span>
                    ) : null}
                  </div>
                  <span className="muted-note" style={{ fontSize: "0.75rem" }}>
                    {new Date(msg.created_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                </div>

                {msg.locked ? (
                  <div className="scrubber-header">
                    <span className="msg-blurred">
                      Future spoiler hidden beyond your current episode boundary.
                    </span>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => void handleReveal(msg.id)}
                    >
                      <Eye size={14} />
                      Reveal Spoiler ({msg.spoiler_unit_label})
                    </button>
                  </div>
                ) : (
                  <p style={{ margin: 0, lineHeight: 1.5, fontSize: "0.92rem" }}>{msg.body}</p>
                )}
              </div>
            ))
          )}
        </div>

        <form className="ask-form" onSubmit={handleSendMessage}>
          <select
            id="watch-spoiler-tag"
            name="spoilerUnitOrder"
            aria-label="Message spoiler episode tag"
            className="input-field"
            style={{ flex: "0 0 155px" }}
            value={spoilerUnitOrder}
            onChange={(e) => setSpoilerUnitOrder(Number(e.target.value))}
            disabled={units.length === 0}
          >
            {units.map((u) => (
              <option key={u.id} value={u.unit_order}>
                Tag: {u.label}
              </option>
            ))}
          </select>
          <input
            id="watch-message-body"
            name="messageBody"
            aria-label="Watch-club message"
            className="input-field"
            placeholder={
              activeRoom
                ? "Post a reaction tagged to an episode/chapter..."
                : "Select a room first..."
            }
            value={draftBody}
            onChange={(e) => setDraftBody(e.target.value)}
            disabled={!activeRoom || wsStatus !== "connected"}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!activeRoom || wsStatus !== "connected" || !draftBody.trim()}
          >
            <Send size={15} />
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
