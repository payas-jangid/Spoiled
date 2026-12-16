import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, BookMarked, Send, ShieldAlert, ShieldCheck, Sparkles, Zap } from "lucide-react";
import { streamAskQuestion } from "../../api/client";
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
      {
        label: "Future Probe: Who is Mateo?",
        query: "Who is Mateo?",
        isSpoilerProbe: true,
      },
      {
        label: "Future Probe: Containment core?",
        query: "What happened to the containment core?",
        isSpoilerProbe: true,
      },
    ];
  }
  if (slug === "study-in-scarlet") {
    return [
      { label: "Where did they live?", query: "Where do Sherlock Holmes and Watson share rooms?" },
      { label: "What does RACHE mean?", query: "What does the word RACHE written on the wall mean?" },
      {
        label: "Future Probe: Jefferson Hope?",
        query: "Who is Jefferson Hope?",
        isSpoilerProbe: true,
      },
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
            <h2 className="panel-title">Spoiler-Safe Q&amp;A</h2>
            <p className="muted-note">
              Hybrid search strictly bounded up to <strong>{currentUnit?.label ?? "—"}</strong>
            </p>
          </div>
          {currentUnit ? (
            <span className="pill">
              <ShieldCheck size={13} />
              Gated &le; {currentUnit.label}
            </span>
          ) : null}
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
                ? `Ask anything about ${title.name} up to ${currentUnit.label}...`
                : "Select a title and unit first..."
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
            <Send size={14} />
            {isStreaming ? "Streaming..." : "Ask"}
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
              <span className="pill pill-warn">
                <AlertTriangle size={13} /> Error
              </span>
            </div>
            <p className="answer-text">{error}</p>
          </div>
        ) : (
          <div
            className={`answer-card ${isAbstained ? "answer-card-abstained" : ""}`}
            data-testid="qa-answer-card"
          >
            <div className="answer-meta">
              <div style={{ display: "flex", gap: 7, flexWrap: "wrap", alignItems: "center" }}>
                {isAbstained ? (
                  <span className="pill pill-warn">
                    <ShieldAlert size={13} />
                    No Spoilers Yet (Abstained)
                  </span>
                ) : finalResponse ? (
                  <span className="pill pill-accent">
                    <Sparkles size={13} />
                    Grounded Answer
                  </span>
                ) : (
                  <span className="pill">Ready</span>
                )}

                {finalResponse?.cached ? (
                  <span className="pill">
                    <Zap size={12} />
                    Redis Cached
                  </span>
                ) : null}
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
                Ask a question about events up to <strong>{currentUnit?.label ?? "your cursor"}</strong>, or try a{" "}
                <strong>Future Probe</strong> prompt to verify locked content never leaks.
              </p>
            )}

            {finalResponse && finalResponse.citations.length > 0 ? (
              <div>
                <div className="muted-note" style={{ marginBottom: 7, fontWeight: 500 }}>
                  Citations (click badge to highlight source passage):
                </div>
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
              </div>
            ) : null}
          </div>
        )}
      </div>

      <aside className="panel citations-drawer" aria-label="Retrieved Story Evidence">
        <div className="panel-header" style={{ marginBottom: 4 }}>
          <h3 className="panel-title">
            <BookMarked size={15} style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
            Grounded Evidence ({finalResponse?.citations.length ?? 0})
          </h3>
        </div>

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
          <p className="muted-note">
            Supporting subtitle lines or book paragraphs appear here alongside clickable{" "}
            <code>[Unit]</code> citations.
          </p>
        )}
      </aside>
    </div>
  );
}
