import { useEffect, useMemo, useState } from "react";
import { createTriviaItem, fetchTriviaFeed } from "../../api/client";
import { PlusIcon } from "../../components/Icons";
import type { MediaTitle, MediaUnit, TriviaCategory, TriviaFeed } from "../../types/api";

interface TriviaPanelProps {
  title: MediaTitle | null;
  units: MediaUnit[];
  currentUnit: MediaUnit | null;
}

const CATEGORY_LABELS: Record<TriviaCategory | "all", string> = {
  all: "All",
  production: "Behind the Scenes",
  easter_egg: "Easter Egg",
  callback: "Callback",
  quiz: "Quiz",
};

export function TriviaPanel({ title, units, currentUnit }: TriviaPanelProps) {
  const [feed, setFeed] = useState<TriviaFeed | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<TriviaCategory | "all">("all");
  const [revealedQuizIds, setRevealedQuizIds] = useState<Record<string, boolean>>({});
  const [composerOpen, setComposerOpen] = useState(false);
  const [newCategory, setNewCategory] = useState<TriviaCategory>("easter_egg");
  const [newUnitOrder, setNewUnitOrder] = useState<number>(1);
  const [newSceneRef, setNewSceneRef] = useState("");
  const [newPrompt, setNewPrompt] = useState("");
  const [newFact, setNewFact] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (currentUnit) {
      setNewUnitOrder(currentUnit.unit_order);
    }
  }, [currentUnit?.unit_order]);

  useEffect(() => {
    let cancelled = false;
    if (!title || !currentUnit) {
      setFeed(null);
      return;
    }

    setLoading(true);
    setError(null);
    fetchTriviaFeed(title.slug, currentUnit.unit_order, currentUnit.label)
      .then((data) => {
        if (!cancelled) setFeed(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [title?.slug, currentUnit?.unit_order, currentUnit?.label]);

  const filteredItems = useMemo(() => {
    const list = feed?.items ?? [];
    if (categoryFilter === "all") return list;
    return list.filter((item) => item.category === categoryFilter);
  }, [feed?.items, categoryFilter]);

  async function handleSubmitTrivia(e: React.FormEvent) {
    e.preventDefault();
    if (!title || !currentUnit || !newPrompt.trim() || !newFact.trim()) return;
    const chosenUnit = units.find((u) => u.unit_order === newUnitOrder) ?? currentUnit;
    setError(null);
    try {
      await createTriviaItem(title.slug, {
        category: newCategory,
        prompt: newPrompt.trim(),
        fact: newFact.trim(),
        revealed_at_unit_order: chosenUnit.unit_order,
        revealed_unit_label: chosenUnit.label,
        scene_ref: newSceneRef.trim() || undefined,
      });
      setNewPrompt("");
      setNewFact("");
      setNewSceneRef("");
      setComposerOpen(false);
      const updated = await fetchTriviaFeed(title.slug, currentUnit.unit_order, currentUnit.label);
      setFeed(updated);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Trivia &amp; Easter Eggs</h2>
            <p className="muted-note">
              Unlocked up to <strong>{currentUnit?.label ?? "—"}</strong>
              {feed && feed.locked_count > 0
                ? ` · ${feed.locked_count} future ${feed.locked_count === 1 ? "card" : "cards"} hidden`
                : " · All indexed trivia unlocked"}
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className="pill">{loading ? "Loading..." : `${filteredItems.length} cards`}</span>
            <button
              type="button"
              className="btn"
              onClick={() => setComposerOpen((prev) => !prev)}
              disabled={!title || !currentUnit}
            >
              <PlusIcon size={13} />
              Add Trivia
            </button>
          </div>
        </div>

        <div className="filter-bar">
          {(Object.keys(CATEGORY_LABELS) as Array<TriviaCategory | "all">).map((key) => (
            <button
              key={key}
              type="button"
              className={`prompt-chip ${categoryFilter === key ? "chip-selected" : ""}`}
              onClick={() => setCategoryFilter(key)}
            >
              {CATEGORY_LABELS[key]}
            </button>
          ))}
        </div>

        {composerOpen ? (
          <form
            onSubmit={(e) => void handleSubmitTrivia(e)}
            className="answer-card"
            style={{ marginTop: 14 }}
          >
            <div className="form-grid">
              <label className="field-label" htmlFor="trivia-category-select">
                Category
                <select
                  id="trivia-category-select"
                  className="input-field"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value as TriviaCategory)}
                >
                  <option value="easter_egg">Easter Egg</option>
                  <option value="production">Behind the Scenes</option>
                  <option value="callback">Callback</option>
                  <option value="quiz">Quiz Question</option>
                </select>
              </label>
              <label className="field-label" htmlFor="trivia-unit-select">
                Unlock at Progress
                <select
                  id="trivia-unit-select"
                  className="input-field"
                  value={newUnitOrder}
                  onChange={(e) => setNewUnitOrder(Number(e.target.value))}
                >
                  {units.map((u) => (
                    <option key={u.id} value={u.unit_order}>
                      {u.label}
                      {u.name ? ` · ${u.name}` : ""}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="field-label" htmlFor="trivia-prompt-input">
              Headline or Quiz Prompt
              <input
                id="trivia-prompt-input"
                className="input-field"
                placeholder="e.g., Why did every clock read 04:17?"
                value={newPrompt}
                onChange={(e) => setNewPrompt(e.target.value)}
                required
              />
            </label>
            <label className="field-label" htmlFor="trivia-fact-input">
              Trivia Detail or Quiz Answer
              <textarea
                id="trivia-fact-input"
                className="input-field"
                rows={3}
                placeholder="Share the detail without spoiling later episodes..."
                value={newFact}
                onChange={(e) => setNewFact(e.target.value)}
                required
              />
            </label>
            <div className="panel-header" style={{ marginBottom: 0 }}>
              <input
                aria-label="Scene reference"
                className="input-field"
                style={{ maxWidth: 220 }}
                placeholder="Scene / timestamp (optional)"
                value={newSceneRef}
                onChange={(e) => setNewSceneRef(e.target.value)}
              />
              <button type="submit" className="btn btn-primary">
                Save Trivia
              </button>
            </div>
          </form>
        ) : null}

        {error ? (
          <p className="pill pill-warn" style={{ marginTop: 12 }}>
            {error}
          </p>
        ) : null}
      </div>

      {filteredItems.length === 0 ? (
        <div className="panel">
          <p className="muted-note">
            No trivia cards match this filter up to {currentUnit?.label ?? "this point"}.
          </p>
        </div>
      ) : (
        <div className="cards-grid">
          {filteredItems.map((item) => {
            const isQuiz = item.category === "quiz";
            const answerVisible = !isQuiz || Boolean(revealedQuizIds[item.id]);
            return (
              <article key={item.id} className="msg-card" data-testid="trivia-card">
                <div className="panel-header" style={{ marginBottom: 8 }}>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <span className="pill pill-accent">{CATEGORY_LABELS[item.category]}</span>
                    <span className="pill">{item.revealed_unit_label}</span>
                  </div>
                  {item.scene_ref ? (
                    <span className="muted-note" style={{ fontFamily: "var(--font-mono)", fontSize: "0.73rem" }}>
                      {item.scene_ref}
                    </span>
                  ) : null}
                </div>

                <h3 style={{ margin: "0 0 8px", fontSize: "0.94rem", fontWeight: 600 }}>
                  {item.prompt}
                </h3>

                {answerVisible ? (
                  <p style={{ margin: 0, fontSize: "0.875rem", lineHeight: 1.6, color: "var(--text-secondary)" }}>
                    {item.fact}
                  </p>
                ) : (
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
                    <span className="msg-blurred">Spoiler-safe answer hidden until you flip.</span>
                    <button
                      type="button"
                      className="btn btn-compact"
                      onClick={() =>
                        setRevealedQuizIds((prev) => ({ ...prev, [item.id]: true }))
                      }
                    >
                      Reveal Answer
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
