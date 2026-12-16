import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WatchClubPanel } from "./features/watch-club/WatchClubPanel";
import type { MediaTitle, MediaUnit } from "./types/api";

class MockWebSocket {
  static OPEN = 1;
  static instances: MockWebSocket[] = [];

  readyState = MockWebSocket.OPEN;
  url: string;
  sent: string[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
    queueMicrotask(() => {
      this.onopen?.(new Event("open"));
      this.onmessage?.(
        new MessageEvent("message", {
          data: JSON.stringify({
            type: "history",
            cursor_unit_order: 10002,
            cursor_label: "S01E02",
            messages: [
              {
                id: "m1",
                room_id: "r1",
                author: "Aarav",
                spoiler_unit_order: 10001,
                spoiler_unit_label: "S01E01",
                locked: false,
                body: "Harbor clock froze at 04:17!",
                revealed: false,
                created_at: "2026-12-01T12:00:00Z",
              },
              {
                id: "m2",
                room_id: "r1",
                author: "Rohan",
                spoiler_unit_order: 20001,
                spoiler_unit_label: "S02E01",
                locked: true,
                body: null,
                revealed: false,
                created_at: "2026-12-01T12:05:00Z",
              },
            ],
          }),
        })
      );
    });
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = 3;
  }
}

describe("WatchClubPanel", () => {
  const sampleTitle: MediaTitle = {
    id: "t1",
    slug: "clockwork-paradox",
    name: "The Clockwork Paradox",
    media_type: "tv_show",
    description: "Mystery series",
    created_at: "2026-12-01T00:00:00Z",
  };
  const units: MediaUnit[] = [
    { id: "u1", title_id: "t1", unit_order: 10001, label: "S01E01", name: "Frozen Meridian" },
    { id: "u2", title_id: "t1", unit_order: 10002, label: "S01E02", name: "Twelve Minutes Early" },
    { id: "u3", title_id: "t1", unit_order: 20001, label: "S02E01", name: "The Other Regulator" },
  ];

  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify([
          {
            id: "r1",
            title_id: "t1",
            slug: "signal-bay-watch",
            name: "Signal Bay Watch Party",
            created_at: "2026-12-01T00:00:00Z",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders visible vs locked blurred spoiler cards and sends reveal_spoiler over WebSocket", async () => {
    render(<WatchClubPanel title={sampleTitle} units={units} currentUnit={units[1]} />);

    await waitFor(() => {
      expect(screen.getByText("Harbor clock froze at 04:17!")).toBeInTheDocument();
    });

    const revealBtn = screen.getByRole("button", { name: /reveal spoiler \(s02e01\)/i });
    expect(revealBtn).toBeInTheDocument();

    fireEvent.click(revealBtn);

    const ws = MockWebSocket.instances[0];
    expect(ws.sent.some((raw) => JSON.parse(raw).type === "reveal_spoiler")).toBe(true);
  });
});
