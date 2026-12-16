import { useEffect, useMemo, useRef, useState } from "react";
import { streamAskQuestion } from "../../api/client";
import { SendIcon } from "../../components/Icons";
import type { AskResponse, MediaTitle, MediaUnit } from "../../types/api";

interface QaWorkspaceProps {
  title: MediaTitle | null;
  currentUnit: MediaUnit | null;
}

interface PromptSuggestion {
  label: string;
  query: string;
  isSpoilerProbe?: boolean;
}

function getPromptSuggestions(slug: string | undefined): PromptSuggestion[] {
  if (slug === "clockwork-paradox") {
    return [
      { label: "Harbor clock time", query: "What time did the harbor clocks stop in Signal Bay?" },
      { label: "Brass regulator", query: "Who handed Elena the cracked brass regulator?" },
      { label: "Future probe: Who is Mateo?", query: "Who is Mateo?", isSpoilerProbe: true },
    ];
  }
  if (slug === "study-in-scarlet") {
    return [
      { label: "Where did they live?", query: "Where do Sherlock Holmes and Watson share rooms?" },
      { label: "Meaning of RACHE", query: "What does the word RACHE written on the wall mean?" },
      { label: "Future probe: Jefferson Hope?", query: "Who is Jefferson Hope?", isSpoilerProbe: true },
    ];
  }
  if (slug === "glass-observatory") {
    return [
      { label: "Acoustic footsteps", query: "What did Marcus Reyes play back on the hydrophone logs?" },
      { label: "Glass dome arrival", query: "What did Clara Hayes discover at the snowbound observatory?" },
      { label: "Future probe: Whistleblower?", query: "Why did Marcus use the harmonic array?", isSpoilerProbe: true },
    ];
  }
  return [
    { label: "Summarize so far", query: "What happened up to this point?" },
    { label: "Key characters", query: "Who are the main characters introduced so far?" },
  ];
}

export function QaWorkspace({ title, currentUnit }: QaWorkspaceProps) {
  const [query, setQuery] = useState("");
  const [streamedText, setStreamedText] = useState("");
  const [finalResponse, setFinalResponse] = useState<AskResponse | null>(null);
  const [selectedChunkId, setSelectedChunkId] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const suggestions = useMemo(() => getPromptSuggestions(title?.slug), [title?.slug]);

  useEffect(() => {
    abortRef.current?.abort();
    setStreamedText("");
    setFinalResponse(null);
    setSelectedChunkId(null);
    setError(null);
    setLatencyMs(null);
    setIsStreaming(false);
  }, [title?.slug, currentUnit?.unit_order]);

  async function runQuery(textToAsk: string) {
    if (!title || !currentUnit || !textToAsk.trim()) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    const startedAt = performance.now();
    setQuery(textToAsk);
    setStreamedText("");
    setFinalResponse(null);
    setSelectedChunkId(null);
    setError(null);
    setLatencyMs(null);
    setIsStreaming(true);

    try {
      await streamAskQuestion({
        slug: title.slug,
        query: textToAsk.trim(),
        unitOrder: currentUnit.unit_order,
        unitLabel: currentUnit.label,
        signal: controller.signal,
        onToken: (token) => {
          setStreamedText((prev) => prev + token);
        },
        onCitations: (response) => {
          setFinalResponse(response);
          setStreamedText(response.answer);
          if (response.citations.length > 0) {
            setSelectedChunkId(response.citations[0].chunk_id);
          }
          setLatencyMs(Math.round(performance.now() - startedAt));
        },
        onDone: () => {
          setIsStreaming(false);
        },
      });
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      setError((err as Error).message || "Failed to stream answer.");
    } finally {
      setIsStreaming(false);
    }
  }

  const displayedAnswer = finalResponse?.answer ?? streamedText;
  const isAbstained = finalResponse?.abstained ?? false;

  return (
    <div className="qa-grid">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Ask Anything</h2>
            <p className="muted-note">
              Answers strictly capped at <strong>{currentUnit?.label ?? "—"}</strong>
            </p>
          </div>
          {currentUnit ? <span className="pill">&le; {currentUnit.label}</span> : null}
        </div>

        <form
          className="ask-form"
          onSubmit={(e) => {
            e.preventDefault();
            void runQuery(query);
          }}
        >
          <input
            id="qa-query-input"
            name="query"
            aria-label="Ask a spoiler-safe question"
            className="input-field"
            placeholder={
              title && currentUnit
                ? `Ask about ${title.name} up to ${currentUnit.label}...`
                : "Select a story..."
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={!title || !currentUnit}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!title || !currentUnit || !query.trim() || isStreaming}
          >
            {isStreaming ? "..." : "Ask"}
            <SendIcon size={13} />
          </button>
        </form>

        <div className="prompt-chips">
          {suggestions.map((item) => (
            <button
              key={item.label}
              type="button"
              className="prompt-chip"
              onClick={() => void runQuery(item.query)}
              disabled={!title || !currentUnit || isStreaming}
            >
              {item.isSpoilerProbe ? <span className="probe-dot" aria-hidden="true" /> : null}
              {item.label}
            </button>
          ))}
        </div>

        {error ? (
          <div className="answer-card answer-card-abstained" role="alert">
            <div className="answer-meta">
              <span className="pill pill-warn">Error</span>
            </div>
            <p className="answer-text">{error}</p>
          </div>
        ) : (
          <div
            className={`answer-card ${isAbstained ? "answer-card-abstained" : ""}`}
            data-testid="qa-answer-card"
          >
            <div className="answer-meta">
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                {isAbstained ? (
                  <span className="pill pill-warn">No Spoilers Yet (Abstained)</span>
                ) : finalResponse ? (
                  <span className="pill pill-accent">Grounded</span>
                ) : (
                  <span className="pill">Ready</span>
                )}

                {finalResponse?.cached ? <span className="pill">Cached</span> : null}
              </div>

              {latencyMs !== null ? (
                <span className="muted-note" style={{ fontFamily: "var(--font-mono)" }}>
                  {latencyMs} ms
                </span>
              ) : null}
            </div>

            {displayedAnswer ? (
              <p className="answer-text">{displayedAnswer}</p>
            ) : (
              <p className="muted-note">
                Ask about events so far or click a sample prompt above.
              </p>
            )}

            {finalResponse && finalResponse.citations.length > 0 ? (
              <div className="citation-badges">
                {finalResponse.citations.map((cit) => (
                  <button
                    key={cit.chunk_id}
                    type="button"
                    className={`citation-badge ${
                      selectedChunkId === cit.chunk_id ? "citation-badge-selected" : ""
                    }`}
                    onClick={() => setSelectedChunkId(cit.chunk_id)}
                  >
                    [{cit.unit_label}]
                    {cit.scene_ref ? ` · ${cit.scene_ref}` : ""}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        )}
      </div>

      <aside className="panel citations-drawer" aria-label="Retrieved Story Evidence">
        <h3 className="panel-title">Grounded Evidence ({finalResponse?.citations.length ?? 0})</h3>

        {finalResponse && finalResponse.citations.length > 0 ? (
          finalResponse.citations.map((cit) => {
            const active = selectedChunkId === cit.chunk_id;
            return (
              <div
                key={cit.chunk_id}
                className={`citation-card ${active ? "citation-card-active" : ""}`}
                onClick={() => setSelectedChunkId(cit.chunk_id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") setSelectedChunkId(cit.chunk_id);
                }}
              >
                <div className="panel-header" style={{ marginBottom: 6 }}>
                  <span className="pill pill-accent">{cit.unit_label}</span>
                  <span className="muted-note" style={{ fontFamily: "var(--font-mono)" }}>
                    {cit.scene_ref ? `${cit.scene_ref} · ` : ""}RRF {cit.score.toFixed(4)}
                  </span>
                </div>
                <p style={{ margin: 0, lineHeight: 1.55, color: "var(--text-primary)" }}>
                  {cit.excerpt}
                </p>
              </div>
            );
          })
        ) : (
          <p className="muted-note">Matching passages appear here with episode citations.</p>
        )}
      </aside>
    </div>
  );
}
