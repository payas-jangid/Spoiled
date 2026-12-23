import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { parseSseFrame } from "./api/client";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      for (const frame of frames) {
        controller.enqueue(encoder.encode(frame));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

describe("parseSseFrame", () => {
  it("parses event name and JSON data frame", () => {
    const parsed = parseSseFrame('event: token\ndata: {"token":"Elena "}');
    expect(parsed).toEqual({
      eventName: "token",
      data: { token: "Elena " },
    });
  });
});

describe("Spoiled App UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders title progress boundary, streams Q&A with citations, and switches to graph view", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);

      if (url.endsWith("/ready")) {
        return jsonResponse({
          status: "ready",
          checks: [
            { name: "postgres", healthy: true, detail: "ok" },
            { name: "redis", healthy: true, detail: "ok" },
          ],
        });
      }

      if (url.endsWith("/api/v1/titles")) {
        return jsonResponse([
          {
            id: "11111111-1111-1111-1111-111111111111",
            slug: "clockwork-paradox",
            name: "The Clockwork Paradox",
            media_type: "tv_show",
            description: "Signal Bay mystery.",
            created_at: "2026-12-01T00:00:00Z",
            poster_url: "/posters/clockwork-paradox.svg",
          },
        ]);
      }

      if (url.includes("/api/v1/titles/clockwork-paradox/units")) {
        return jsonResponse([
          {
            id: "u1",
            title_id: "11111111-1111-1111-1111-111111111111",
            unit_order: 10001,
            label: "S01E01",
            name: "Frozen Meridian",
          },
          {
            id: "u2",
            title_id: "11111111-1111-1111-1111-111111111111",
            unit_order: 10002,
            label: "S01E02",
            name: "Twelve Minutes Early",
          },
          {
            id: "u3",
            title_id: "11111111-1111-1111-1111-111111111111",
            unit_order: 20001,
            label: "S02E01",
            name: "The Other Regulator",
          },
        ]);
      }

      if (url.includes("/api/v1/titles/clockwork-paradox/ask")) {
        return sseResponse([
          'event: token\ndata: {"token":"Every clock stopped at 04:17."}\n\n',
          `event: citations\ndata: ${JSON.stringify({
            title_slug: "clockwork-paradox",
            cursor_label: "S01E02",
            cursor_unit_order: 10002,
            answer: "Every clock stopped at 04:17 [S01E01].",
            abstained: false,
            cached: false,
            citations: [
              {
                chunk_id: "c1",
                unit_order: 10001,
                unit_label: "S01E01",
                excerpt: "Elena checks the harbor barometer—every clock stopped at 04:17.",
                score: 0.0321,
                scene_ref: "00:01:05",
              },
            ],
          })}\n\n`,
          "event: done\ndata: {}\n\n",
        ]);
      }

      if (url.includes("/api/v1/titles/clockwork-paradox/graph")) {
        return jsonResponse({
          title_slug: "clockwork-paradox",
          cursor_label: "S01E02",
          cursor_unit_order: 10002,
          entities: [
            {
              id: "e1",
              canonical_name: "Elena Vance",
              entity_type: "character",
              description: "Signal Bay investigator.",
              introduced_at_unit_order: 10001,
              introduced_unit_label: "S01E01",
              image_url: "/characters/elena-vance.svg",
            },
            {
              id: "e2",
              canonical_name: "Julian",
              entity_type: "character",
              description: "Watchmaker holding the brass regulator.",
              introduced_at_unit_order: 10001,
              introduced_unit_label: "S01E01",
              image_url: "/characters/julian.svg",
            },
          ],
          relations: [
            {
              id: "r1",
              source_entity_id: "e2",
              target_entity_id: "e1",
              relation_type: "gives_artifact_to",
              summary: "Hands Elena the cracked brass regulator.",
              revealed_at_unit_order: 10001,
              revealed_unit_label: "S01E01",
            },
          ],
        });
      }

      if (url.includes("/api/v1/titles/clockwork-paradox/trivia")) {
        return jsonResponse({
          title_slug: "clockwork-paradox",
          cursor_label: "S01E02",
          cursor_unit_order: 10002,
          locked_count: 1,
          items: [
            {
              id: "tr1",
              title_id: "11111111-1111-1111-1111-111111111111",
              category: "quiz",
              prompt: "Why did clocks stop at 04:17?",
              fact: "Nod to 1994 archive page 417.",
              revealed_at_unit_order: 10001,
              revealed_unit_label: "S01E01",
              scene_ref: "00:01:05",
              author: "Spoiled Curated",
              created_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }

      if (url.includes("/api/v1/titles/clockwork-paradox/similar")) {
        return jsonResponse({
          title_slug: "clockwork-paradox",
          recommendations: [
            {
              slug: "glass-observatory",
              name: "The Glass Observatory",
              media_type: "movie",
              description: "Snowbound Alpine mystery.",
              genres: ["Sci-Fi", "Mystery"],
              mood_tags: ["atmospheric"],
              match_reason: "Shares Sci-Fi themes (pgvector library match)",
              similarity_score: 0.91,
              source: "local_pgvector",
              in_library: true,
              poster_url: "/posters/glass-observatory.svg",
            },
          ],
        });
      }

      return jsonResponse({});
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("cursor-badge")).toHaveTextContent("S01E02");
    });
    expect(screen.getByText(/1 future unit locked/i)).toBeInTheDocument();
    expect(screen.getAllByRole("img", { name: "The Clockwork Paradox poster" })).toHaveLength(2);
    expect(screen.getByText("Signal Bay mystery.")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("img", { name: "Elena Vance portrait" })).toHaveAttribute(
        "src",
        "/characters/elena-vance.svg"
      );
    });

    const collapseBtn = screen.getByRole("button", { name: /collapse sidebar/i });
    fireEvent.click(collapseBtn);
    expect(screen.getByRole("button", { name: /expand sidebar/i })).toHaveAttribute(
      "aria-expanded",
      "false"
    );
    fireEvent.click(screen.getByRole("button", { name: /expand sidebar/i }));
    expect(screen.getByRole("button", { name: /collapse sidebar/i })).toHaveAttribute(
      "aria-expanded",
      "true"
    );

    const input = screen.getByLabelText(/ask a spoiler-safe question/i);
    fireEvent.change(input, { target: { value: "What time did the harbor clocks stop?" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("qa-answer-card")).toHaveTextContent(
        "Every clock stopped at 04:17 [S01E01]."
      );
    });
    expect(screen.getByText(/Grounded Evidence \(1\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /character graph/i }));
    await waitFor(() => {
      expect(screen.getByRole("img", { name: /character relationship graph/i })).toBeInTheDocument();
    });
    expect(screen.getAllByText("Elena Vance").length).toBeGreaterThanOrEqual(3);
    expect(screen.getAllByRole("img", { name: "Elena Vance portrait" }).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Hands Elena the cracked brass regulator.")).toBeInTheDocument();

    const expandGraphBtn = screen.getByRole("button", { name: /expand character graph/i });
    fireEvent.click(expandGraphBtn);
    expect(screen.getByRole("button", { name: /collapse character graph/i })).toHaveAttribute(
      "aria-expanded",
      "true"
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("button", { name: /expand character graph/i })).toHaveAttribute(
      "aria-expanded",
      "false"
    );

    fireEvent.click(screen.getByRole("tab", { name: /trivia/i }));
    await waitFor(() => {
      expect(screen.getByText("Why did clocks stop at 04:17?")).toBeInTheDocument();
    });
    expect(screen.getByText(/1 future card hidden/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /reveal answer/i }));
    expect(screen.getByText("Nod to 1994 archive page 417.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /similar titles/i }));
    await waitFor(() => {
      expect(screen.getByText("The Glass Observatory")).toBeInTheDocument();
    });
    expect(screen.getByText(/91% match/i)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "The Glass Observatory poster" })).toHaveAttribute(
      "src",
      "/posters/glass-observatory.svg"
    );
    expect(fetchMock).toHaveBeenCalled();
  });
});
