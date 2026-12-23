import type {
  AddRelationPayload,
  AskResponse,
  CatalogImportPayload,
  CatalogImportResponse,
  CatalogSearchResult,
  CreateTriviaPayload,
  GraphExtractResponse,
  IngestSyncResponse,
  IngestUnitPayload,
  MediaTitle,
  MediaType,
  MediaUnit,
  PlotEnrichResponse,
  ReadinessStatus,
  SimilarTitlesResponse,
  StoryGraph,
  StoryTrivia,
  TriviaFeed,
  ViewerWatchMessage,
  WatchRoom,
} from "../types/api";

const API_HOST = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const API_BASE = `${API_HOST}/api/v1`;

export function getMetricsUrl(): string {
  return `${API_HOST}/metrics`;
}

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload?.detail) detail = payload.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchReadiness(): Promise<ReadinessStatus> {
  const response = await fetch(`${API_HOST}/ready`);
  if (!response.ok && response.status !== 503) {
    throw new Error(`Readiness probe failed (${response.status})`);
  }
  return (await response.json()) as ReadinessStatus;
}

export async function fetchTitles(): Promise<MediaTitle[]> {
  const response = await fetch(`${API_BASE}/titles`);
  return parseJson<MediaTitle[]>(response);
}

export async function fetchTitleUnits(slug: string): Promise<MediaUnit[]> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/units`);
  return parseJson<MediaUnit[]>(response);
}

export async function ingestTitleUnit(
  slug: string,
  payload: IngestUnitPayload
): Promise<IngestSyncResponse> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/ingest`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, async_mode: false }),
  });
  return parseJson<IngestSyncResponse>(response);
}

export async function updateTitlePoster(slug: string, posterUrl: string): Promise<MediaTitle> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/poster`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ poster_url: posterUrl }),
  });
  return parseJson<MediaTitle>(response);
}

export interface StreamAskParams {
  slug: string;
  query: string;
  unitOrder: number;
  unitLabel: string;
  topK?: number;
  signal?: AbortSignal;
  onToken: (token: string) => void;
  onCitations: (response: AskResponse) => void;
  onDone?: () => void;
}

export function parseSseFrame(
  rawFrame: string
): { eventName: string; data: Record<string, unknown> } | null {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }

  if (dataLines.length === 0) return null;
  try {
    const data = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    return { eventName, data };
  } catch {
    return null;
  }
}

export async function streamAskQuestion({
  slug,
  query,
  unitOrder,
  unitLabel,
  topK = 5,
  signal,
  onToken,
  onCitations,
  onDone,
}: StreamAskParams): Promise<void> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    signal,
    body: JSON.stringify({
      query,
      unit_order: unitOrder,
      unit_label: unitLabel,
      top_k: topK,
      stream: true,
    }),
  });

  if (!response.ok) {
    await parseJson(response);
  }
  if (!response.body) {
    throw new Error("Streaming response body unavailable.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const frames = buffer.split(/\r?\n\r?\n/);
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      if (!frame.trim()) continue;
      const parsed = parseSseFrame(frame);
      if (!parsed) continue;

      if (parsed.eventName === "token" && typeof parsed.data.token === "string") {
        onToken(parsed.data.token);
      } else if (parsed.eventName === "citations") {
        onCitations(parsed.data as unknown as AskResponse);
      } else if (parsed.eventName === "done") {
        onDone?.();
      }
    }
  }

  if (buffer.trim()) {
    const parsed = parseSseFrame(buffer);
    if (parsed?.eventName === "citations") {
      onCitations(parsed.data as unknown as AskResponse);
    } else if (parsed?.eventName === "done") {
      onDone?.();
    }
  }
}

export async function fetchCharacterGraph(
  slug: string,
  unitOrder: number,
  unitLabel?: string
): Promise<StoryGraph> {
  const params = new URLSearchParams({ unit_order: String(unitOrder) });
  if (unitLabel) params.set("unit_label", unitLabel);
  const response = await fetch(
    `${API_BASE}/titles/${encodeURIComponent(slug)}/graph?${params.toString()}`
  );
  return parseJson<StoryGraph>(response);
}

export async function fetchWatchRooms(slug: string): Promise<WatchRoom[]> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/rooms`);
  return parseJson<WatchRoom[]>(response);
}

export async function createWatchRoom(
  slug: string,
  roomSlug: string,
  name: string
): Promise<WatchRoom> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/rooms`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ room_slug: roomSlug, name }),
  });
  return parseJson<WatchRoom>(response);
}

export async function revealWatchSpoiler(
  roomId: string,
  messageId: string,
  viewerId: string,
  viewerUnitOrder: number,
  viewerUnitLabel: string
): Promise<ViewerWatchMessage> {
  const response = await fetch(
    `${API_BASE}/rooms/${encodeURIComponent(roomId)}/messages/${encodeURIComponent(
      messageId
    )}/reveal`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        viewer_id: viewerId,
        viewer_unit_order: viewerUnitOrder,
        viewer_unit_label: viewerUnitLabel,
      }),
    }
  );
  return parseJson<ViewerWatchMessage>(response);
}

export function buildWatchRoomSocketUrl(
  roomId: string,
  unitOrder: number,
  unitLabel: string,
  viewerId: string
): string {
  const params = new URLSearchParams({
    unit_order: String(unitOrder),
    unit_label: unitLabel,
    viewer_id: viewerId,
  });
  const explicitWs = (import.meta.env.VITE_WS_BASE_URL || "").replace(/\/$/, "");
  if (explicitWs) {
    return `${explicitWs}/api/v1/ws/rooms/${encodeURIComponent(roomId)}?${params.toString()}`;
  }
  if (API_HOST.startsWith("http://") || API_HOST.startsWith("https://")) {
    const wsOrigin = API_HOST.replace(/^http/, "ws");
    return `${wsOrigin}/api/v1/ws/rooms/${encodeURIComponent(roomId)}?${params.toString()}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${API_BASE}/ws/rooms/${encodeURIComponent(
    roomId
  )}?${params.toString()}`;
}

export async function fetchTriviaFeed(
  slug: string,
  unitOrder: number,
  unitLabel?: string
): Promise<TriviaFeed> {
  const params = new URLSearchParams({ unit_order: String(unitOrder) });
  if (unitLabel) params.set("unit_label", unitLabel);
  const response = await fetch(
    `${API_BASE}/titles/${encodeURIComponent(slug)}/trivia?${params.toString()}`
  );
  return parseJson<TriviaFeed>(response);
}

export async function createTriviaItem(
  slug: string,
  payload: CreateTriviaPayload
): Promise<StoryTrivia> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/trivia`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<StoryTrivia>(response);
}

export async function fetchSimilarTitles(
  slug: string,
  limit = 6
): Promise<SimilarTitlesResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  const response = await fetch(
    `${API_BASE}/titles/${encodeURIComponent(slug)}/similar?${params.toString()}`
  );
  return parseJson<SimilarTitlesResponse>(response);
}

export async function discoverCatalogTitles(
  query: string,
  mediaType?: MediaType,
  limit = 8
): Promise<CatalogSearchResult[]> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  if (mediaType) params.set("media_type", mediaType);
  const response = await fetch(`${API_BASE}/catalog/discover?${params.toString()}`);
  return parseJson<CatalogSearchResult[]>(response);
}

export async function importCatalogTitle(
  payload: CatalogImportPayload
): Promise<CatalogImportResponse> {
  const response = await fetch(`${API_BASE}/catalog/import`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<CatalogImportResponse>(response);
}

export async function addGraphRelation(
  slug: string,
  payload: AddRelationPayload
): Promise<GraphExtractResponse> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/graph/relations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<GraphExtractResponse>(response);
}

export async function extractGraphFromNotes(
  slug: string,
  unitOrder: number,
  unitLabel: string,
  rawContent: string
): Promise<GraphExtractResponse> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/graph/extract`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      unit_order: unitOrder,
      unit_label: unitLabel,
      raw_content: rawContent,
    }),
  });
  return parseJson<GraphExtractResponse>(response);
}

export async function enrichGraphFromPlot(
  slug: string,
  rawText?: string
): Promise<PlotEnrichResponse> {
  const response = await fetch(`${API_BASE}/titles/${encodeURIComponent(slug)}/graph/enrich`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: rawText || null }),
  });
  return parseJson<PlotEnrichResponse>(response);
}
