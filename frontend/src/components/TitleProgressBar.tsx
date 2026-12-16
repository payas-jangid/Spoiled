import { BookOpen, ChevronLeft, ChevronRight, Lock, Plus, ShieldCheck, Tv } from "lucide-react";
import type { MediaTitle, MediaUnit } from "../types/api";

interface TitleProgressBarProps {
  titles: MediaTitle[];
  selectedSlug: string;
  units: MediaUnit[];
  currentUnit: MediaUnit | null;
  onSelectTitle: (slug: string) => void;
  onSelectUnitOrder: (unitOrder: number) => void;
  onOpenIngest: () => void;
}

function mediaIcon(mediaType: MediaTitle["media_type"]) {
  if (mediaType === "book" || mediaType === "manga") {
    return <BookOpen size={15} />;
  }
  return <Tv size={15} />;
}

export function TitleProgressBar({
  titles,
  selectedSlug,
  units,
  currentUnit,
  onSelectTitle,
  onSelectUnitOrder,
  onOpenIngest,
}: TitleProgressBarProps) {
  const currentIndex = currentUnit
    ? units.findIndex((u) => u.unit_order === currentUnit.unit_order)
    : -1;
  const hiddenCount = currentIndex >= 0 ? Math.max(0, units.length - currentIndex - 1) : 0;

  return (
    <section className="progress-banner" aria-label="Story and Progress Selector">
      <div className="scrubber-header">
        <span className="muted-note" style={{ fontWeight: 600 }}>
          1. Pick a story & set how far you&apos;ve watched or read
        </span>
        <button type="button" className="btn" onClick={onOpenIngest}>
          <Plus size={15} />
          Ingest Episode / Chapter
        </button>
      </div>

      <div className="title-strip">
        {titles.map((title) => {
          const active = title.slug === selectedSlug;
          return (
            <button
              key={title.id}
              type="button"
              className={`title-card ${active ? "title-card-active" : ""}`}
              onClick={() => onSelectTitle(title.slug)}
            >
              <div className="title-card-head">
                <span className="title-card-name">{title.name}</span>
                <span className={`pill ${active ? "pill-amber" : ""}`}>
                  {mediaIcon(title.media_type)}
                  {title.media_type.replace("_", " ")}
                </span>
              </div>
              <p className="title-card-desc">{title.description || `Indexed title: ${title.slug}`}</p>
            </button>
          );
        })}
      </div>

      {units.length > 0 && currentUnit ? (
        <div className="scrubber-row">
          <div className="scrubber-header">
            <div className="scrubber-label-group">
              <span className="muted-note" style={{ fontWeight: 600 }}>
                2. Active Spoiler Boundary:
              </span>
              <span className="cursor-badge" data-testid="cursor-badge">
                {currentUnit.label}
                {currentUnit.name ? ` · ${currentUnit.name}` : ""}
              </span>
              {hiddenCount > 0 ? (
                <span className="pill pill-rose">
                  <Lock size={13} />
                  {hiddenCount} future {hiddenCount === 1 ? "unit" : "units"} strictly blocked
                </span>
              ) : (
                <span className="pill pill-emerald">
                  <ShieldCheck size={13} />
                  Caught up to latest indexed unit
                </span>
              )}
            </div>

            <div className="topbar-controls">
              <button
                type="button"
                className="btn"
                disabled={currentIndex <= 0}
                onClick={() => onSelectUnitOrder(units[currentIndex - 1].unit_order)}
              >
                <ChevronLeft size={15} />
                Prev
              </button>
              <button
                type="button"
                className="btn"
                disabled={currentIndex < 0 || currentIndex >= units.length - 1}
                onClick={() => onSelectUnitOrder(units[currentIndex + 1].unit_order)}
              >
                Next
                <ChevronRight size={15} />
              </button>
            </div>
          </div>

          <input
            aria-label="Progress scrubber"
            className="slider-input"
            type="range"
            min={0}
            max={units.length - 1}
            value={Math.max(0, currentIndex)}
            onChange={(e) => {
              const idx = Number(e.target.value);
              const target = units[idx];
              if (target) onSelectUnitOrder(target.unit_order);
            }}
          />

          <div className="unit-pills">
            {units.map((unit, idx) => {
              const isCurrent = unit.unit_order === currentUnit.unit_order;
              const isLocked = idx > currentIndex;
              const stateClass = isCurrent
                ? "unit-pill-current"
                : isLocked
                  ? "unit-pill-locked"
                  : "unit-pill-unlocked";
              return (
                <button
                  key={unit.id}
                  type="button"
                  className={`unit-pill ${stateClass}`}
                  onClick={() => onSelectUnitOrder(unit.unit_order)}
                >
                  {isLocked ? <Lock size={12} /> : <ShieldCheck size={12} />}
                  <strong>{unit.label}</strong>
                  {unit.name ? <span>{unit.name}</span> : null}
                </button>
              );
            })}
          </div>
        </div>
      ) : (
        <p className="muted-note">No episodes or chapters indexed for this title yet.</p>
      )}
    </section>
  );
}
